"""Reproduce clock-relative states without changing the host or DB clock.

Test-only samples exercise the real transition service and real disposable DB.
They explain possible outcomes, not the missing samples from historical failures.
"""
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa

from relay.api.models import Renewal
from relay.control import leases
from relay.control.common import Rejection
from relay.db import schema as db
from relay.recovery import service as recovery
from tests.faults.helpers import new_job, new_owner, fresh_claim, advance_eligibility
from tests.integration.conftest import claim
from tests.integration.test_m1b import row_for


def test_backward_sample_delays_expiry_but_cannot_reopen_settled_generation(api, monkeypatch):
    new_job(api, lease=60)
    owner = new_owner(api)
    claimed = fresh_claim(api, owner, 1)
    identity = UUID(claimed["attempt_id"])
    worker = UUID(owner["X-Worker-Session"])
    hard = datetime.fromisoformat(claimed["hard_deadline_at"])
    model = Renewal(**{k: claimed[k] for k in ("job_id", "partition_id", "generation")}, sequence="1")
    monkeypatch.setattr(leases, "db_time", lambda _: hard - timedelta(seconds=.5))
    response, outcome = leases.renew(api.engine, worker, identity, model)
    assert outcome == "applied" and response["lease_expires_at"] == claimed["hard_deadline_at"]
    before = row_for(api, db.attempts, claimed["attempt_id"])

    monkeypatch.setattr(leases, "db_time", lambda _: hard + timedelta(milliseconds=1))
    with pytest.raises(Rejection, match="lease_expired"):
        leases.renew(api.engine, worker, identity, model)
    assert row_for(api, db.attempts, claimed["attempt_id"]) == before

    # No durable settlement occurred. A later sample before the deadline can
    # acknowledge the same renewal; it does not extend the lease or add events.
    monkeypatch.setattr(leases, "db_time", lambda _: hard - timedelta(milliseconds=640))
    replay, outcome = leases.renew(api.engine, worker, identity, model)
    assert replay == response and outcome == "ignored"
    assert row_for(api, db.attempts, claimed["attempt_id"]) == before

    candidate = dict(attempt_id=identity, partition_id=UUID(claimed["partition_id"]),
                     job_id=UUID(claimed["job_id"]), generation=1)
    monkeypatch.setattr(recovery, "db_time", lambda _: hard + timedelta(milliseconds=1))
    assert recovery.expire(api.engine, candidate)["outcome"] == "expired"
    with pytest.raises(Rejection, match="attempt_terminal"):
        leases.renew(api.engine, worker, identity, model)
    advance_eligibility(api, claimed)
    next_claim = fresh_claim(api, new_owner(api), 2)
    with pytest.raises(Rejection, match="stale_generation"):
        leases.renew(api.engine, worker, identity, model)
    assert next_claim["partition_id"] == claimed["partition_id"]
    assert row_for(api, db.attempts, claimed["attempt_id"])["status"] == "EXPIRED"


def test_future_eligibility_returns_durable_no_work_then_fresh_key_claims(api):
    job, _ = new_job(api)
    owner = new_owner(api)

    def eligibility(offset):
        # Same relative state as a backstep: READY eligible_at > current DB
        # time. Only this disposable fixture timestamp changes, under locks.
        with api.admin_engine.begin() as c:
            c.execute(sa.select(db.jobs).where(db.jobs.c.id == UUID(job)).with_for_update())
            c.execute(sa.select(db.partitions).where(db.partitions.c.job_id == UUID(job)).with_for_update())
            c.execute(db.partitions.update().where(db.partitions.c.job_id == UUID(job)).values(
                eligible_at=sa.func.clock_timestamp() + offset))

    eligibility(timedelta(hours=1))
    key = str(uuid4())
    assert claim(api, owner, key).status_code == 204
    eligibility(-timedelta(hours=1))
    assert claim(api, owner, key).status_code == 204  # Historical no-work receipt.
    accepted = claim(api, owner)
    assert accepted.status_code == 201 and accepted.json()["generation"] == "1"
    with api.engine.connect() as c:
        assert c.scalar(sa.select(sa.func.count()).select_from(db.attempts)) == 1
        assert c.scalar(sa.select(sa.func.count()).select_from(db.accepted_results)) == 0
