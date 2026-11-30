# Ubuntu implementation audit

Audited on **30 November 2026 (Asia/Calcutta)**, on
`feature/ubuntu-native-runtime`, against starting commit
`91cb859b03a5d269b48a0d52854e2d2ecd6ed511`. No push, merge, or main-branch
change was performed. These are bounded compatibility results, not a release
or production-readiness claim.

## Scope: all 16 original changed files

The original working-tree versions and SHA-256 inventory were preserved under
ignored `.cache/ubuntu-audit/original/` and `original-files.json` before repair.
The tracked diff and every untracked file were read, including their callers.

| Original file | Audit finding / disposition |
|---|---|
| `.env.example` | Namespace is explicit; legacy defaults remain collision-prone without distinct project/ports. |
| `README.md` | Corrected bootstrap to measured standalone uv; links to current limits. |
| `scripts/init_env.py` | Exclusive creation, validated namespace/ports, no secret output; 0600 on Linux. Windows setup exercised. |
| `src/relay/worker/process.py` | Fixed premature reaping before group signals; added explicit Linux descendant reaping. |
| `tests/concurrency/test_m2.py` | Failure-only deadline diagnostics; expiry assertions retained. |
| `tests/concurrency/test_supervisor.py` | Removed unsafe stale-marker PID termination; scoped harness subreaper and pipe draining. |
| `tests/faults/helpers.py` | Uses verified pidfd identities for crashes and reaps adopted descendants. |
| `tests/faults/test_process_faults.py` | Pause/resume now uses pidfds rather than unpinned marker PIDs. |
| `tests/integration/test_m1b.py` | Failure-only eligibility diagnostics; immediate-claim assertion retained. |
| `.github/workflows/ubuntu.yml` | Action SHAs verified upstream; disabled credential persistence; pinned/tested Node 22.23.5. |
| `docs/UBUNTU.md` | Corrected cleanup, credential handoff, bootstrap, platform and clock claims. |
| `docs/UBUNTU_EVIDENCE.md` | Preserved as historical evidence; explicitly superseded by this audit. |
| `scripts/test_backend.sh` | Serial, fail-fast, complete suite list; no destructive teardown, retry or skip. |
| `tests/processes.py` | Replaced numeric-PID snapshot kills with freeze/verify/pidfd signalling. |
| `tests/unit/test_init_env.py` | Checks refusal to overwrite, validation, POSIX mode and output redaction. |
| `tests/unit/test_process_cleanup.py` | Previously accepted zombies; now requires disappearance and checks anchored signals. |

Additional defect repairs introduce `worker/posix.py`, credential and harness
unit regressions, two clock-state regressions, and the read-only clock probe.
`scripts/run_worker.py` now strips mixed-case ambient credential names too.
No schema, publication predicate, lock order, lease policy, artifact policy,
role grant implementation, application lockfile or application dependency pin
was changed.

## Defects independently reproduced before repair

- **Unrelated termination:** a completed worker's stale marker was pointed at
  a separate live test process. The old cleanup terminated that unrelated
  process with SIGTERM (`returncode=-15`). The repaired code ignores marker
  PIDs as termination authority.
- **Recycled group identity window:** old polling/waiting reaped the leader
  before the last `killpg`. Numeric PID/PGID identity could therefore be reused.
  A regression showed an already-reaped leader was still group-signalled.
  No actual high-volume PID-reuse attack was attempted. The repair keeps the
  direct leader waitable using WNOWAIT through both signals and descendant
  cleanup, verifies its session/group, and rejects already-reaped leaders.
- **Incomplete reaping:** two strengthened workload tests failed because owned
  descendant process entries survived cleanup. The old tests counted zombies
  as success. A scoped Linux subreaper now adopts orphans; cleanup waits only
  on owned same-group descendants before reaping the anchor. Tests require
  their `/proc` entries to disappear and preserve an unrelated process.
- **Ambient credential retention:** the real CLI handed mixed-case DB/store/
  AWS/operator variable names to its supervisor. A regression failed before
  case-insensitive stripping was applied. The computation-child allowlist
  already excluded these variables and remains restricted.
- **Documentation/CI:** shell substitution could expose a bootstrap token
  under xtrace; the guide now uses a Python subprocess environment handoff.
  Floating Node 22 and persistent checkout credentials were replaced by an
  exact tested Node version and `persist-credentials: false`.

Pre-repair logs: `cleanup-before.log` (3 failed), `harness-before.log` (1 failed),
`credentials-before.log` (1 failed), all under ignored `.cache/ubuntu-audit`.
These failures are retained; passing reruns did not erase them.

## Clock investigation and classification

The earlier 200-after-deadline-poll and 204-first-claim failures lacked the
authoritative request-time samples needed to prove their individual causes.
They remain **unproven historical causes**, not discarded test failures.

The new probe makes ordered synchronous SELECTs on one backend, collecting
both raw PostgreSQL timestamp text and decoded datetimes, with client wall and
monotonic samples. In **3,500 samples** it independently observed:

| Previous UTC DB time | Next UTC DB time | Step |
|---|---|---|
| 2026-11-29 19:59:49.657662 | 2026-11-29 19:59:49.159343 | -498.319 ms |
| 2026-11-29 19:59:49.314492 | 2026-11-29 19:59:48.651274 | -663.218 ms |

Both used backend PID 9462. Raw text agreed with the decoded times; client wall
time stepped backward too, while client monotonic time advanced by about 12 ms.
This is evidence of **real host/VM wall-clock instability**, not just a datetime
decoder, transaction-start clock, concurrent query ordering, or test fixture
artifact. The clock-correction source (Windows, WSL, virtualization or time
synchronization) was not isolated or changed.

The accepted [failure model](FAILURE_MODEL.md) already allows delayed expiry
after backward DB clock jumps. Real-DB regressions now reproduce the relevant
states with test-only time samples/eligibility, without changing host clocks:

1. A fresh post-lock sample at/after the deadline rejects renewal. A later
   sample before it may acknowledge a historical renewal while the attempt is
   still ACTIVE, without extending its lease or adding a renewal event.
2. Once recovery settles EXPIRED, backward samples cannot reopen the attempt;
   after reassignment, the old generation remains fenced out.
3. READY work with future eligibility returns 204. That no-work idempotency
   receipt remains historical; after eligibility passes, a fresh key claims
   exactly generation 1, with no fabricated result.

Thus these outcomes are compatible with the specified clock-relative protocol,
but the host clock is an **unresolved operational risk**. A previous poll or
HTTP rejection is not a permanent expiry tombstone before settlement. There
is no strict elapsed-time expiry/recovery guarantee on this host. Stable DB
host time, or an explicit future contract change, is required for stronger
timing guarantees. No runtime predicate was weakened, no clock settings were
changed, and no retries, grace periods or skips were added to hide failures.

See [PostgreSQL current-clock semantics](https://www.postgresql.org/docs/18/functions-datetime.html),
[WNOWAIT ownership](https://man7.org/linux/man-pages/man2/waitpid.2.html), and
[Linux subreaper behavior](https://man7.org/linux/man-pages/man2/PR_SET_CHILD_SUBREAPER.2const.html).

## Actual audit validation

All commands below start in the repository root. Invocations overlap; their
counts must not be added into a claimed full-suite pass.

| Invocation / check | Observed result |
|---|---|
| `.venv/bin/python -m pytest tests/unit -q --maxfail=1` | 20 passed in 4.97s |
| `pytest tests/concurrency/test_supervisor.py tests/faults/test_process_faults.py -q --maxfail=1` using `.venv/bin/python -m` | 13 passed in 137.82s |
| `pytest tests/concurrency/test_clock_steps.py tests/concurrency/test_m2.py::test_hard_deadline_cap_and_actual_expiry_no_bypass tests/operator_visibility/test_visibility.py::test_event_forward_backward_filters_and_frontiers -q --maxfail=1` using the same interpreter | 4 passed in 94.63s |
| Final targeted command below | 8 passed in 56.40s |
| Windows Python 3.12.10: setup + CLI credential tests, workspace-local `--basetemp` | 3 passed in 5.40s |
| Node 22.23.5 / npm 10.9.9: `npm ci`, typecheck, lint, Vitest, build | Passed; 26 frontend tests |
| `uv sync --locked --python /usr/bin/python3 --cache-dir .cache/uv`, uv 0.12.21 | Passed; lockfiles unchanged |
| Collection | 285 tests collected; not all rerun during this audit |
| compileall, Bash syntax, actionlint 1.7.12, diff whitespace | Passed |
| API readiness on documented port 8000; documented credential handoff | HTTP 200; CLI NO_WORK |
| Independent recovery `--once` | One empty batch completed |
| `docker compose build --no-cache minio` | Passed; cached base image blobs still present |

```bash
.venv/bin/python -m pytest \
  tests/unit/test_harness_cleanup.py \
  tests/integration/test_m1b.py::test_m1b_precursor_independent_worker_process \
  tests/concurrency/test_supervisor.py::test_supervisor_rejected_renew_terminates_child_no_artifact \
  tests/faults/test_process_faults.py::test_t02_real_os_worker_crash_expiry_recovery_and_new_worker \
  tests/faults/test_process_faults.py::test_whole_worker_pause_expiry_reassignment_and_resume \
  -q --maxfail=1

.venv/bin/python scripts/probe_db_clock.py --samples 3500 --interval .01
```

The Node archive was checked against the official release SHA-256 list.
The fresh-build and running MinIO binaries have the same SHA-256:
`cc37058e1a5ac9122584fe5246bc5e8afd12ce03637157f2c42afa245403412c`.
Services/volumes were not recreated for that binary comparison.
Existing frontend React Router future-flag and locked-package deprecation
warnings remain; dependency upgrades are outside this audit.

Raw logs are ignored local files under `.cache/ubuntu-audit/`: `unit-final.log`,
`process-services.log`, `clock-regressions.log`, `final-targeted.log`,
`windows-targeted.log`, `frontend.log`, `clock-probe.json`, and
`minio-cold-build.log`. The earlier 276-test implementation-run total remains
historical; it is not a claim of a complete post-repair 285-test run.

## Setup, privacy and portability limits

- Bootstrap/shell scripts contain no filesystem/volume delete commands, sudo,
  socket permission changes or remote writes. Tests retain their existing
  disposable database/object and allocated temporary-directory cleanup; those
  test-owned deletions are not a promise of read-only test execution.
  Provisioning can create roles/databases
  and reapply credentials/policies; it must target the intended isolated stack.
  Exclusive `.env` creation refuses repetition. Existing files are preserved.
- Compose shell overrides, shared Docker Desktop namespaces, free-port choice,
  retained credentials and Windows ACLs remain operator responsibilities. No
  automatic ownership detection or destructive reset was added.
- Source candidates and staged content are checked for actual generated secret
  values and credential-shaped literals. Env files, logs, caches, binaries,
  node_modules, Parquet output and test data are excluded from commits.
- The default Windows pytest temp directory produced two fixture permission
  errors before test execution. Using a new workspace-local `--basetemp`
  succeeded; the system temp ACL was not changed. Full Windows services and
  taskkill cleanup were not exercised, and macOS/BSD are unverified.
- Linux subreaper state is process-wide and serialized for the supported
  one-workload worker. Arbitrary embedding with unrelated orphan producers is
  not covered. Cleanup assumes trusted same-group descendants, a responsive
  supervisor and normal signal/wait behavior. Escaped groups, uninterruptible
  kernel tasks and an externally SIGKILLed supervisor need an outer reaper/
  service manager. The audit cannot promise universal zombie-free behavior.
- Environment scrubbing is not an OS sandbox. The trusted computation child
  still runs under the same user/filesystem permissions; malicious code with
  access to workspace credentials is outside Relay's trusted-worker boundary.

## CI review and remote verification

Action SHAs match upstream v4 checkout/setup-node and v5 setup-python refs.
Repository permissions are `contents: read`, checkout does not persist tokens,
and there is no privileged PR trigger, deployment, credential artifact upload,
or repository write. Python 3.12.3, uv 0.12.21, Node 22.23.5 and application
locks are fixed. PostgreSQL/base/source artifact digests remain pinned. GitHub's
Ubuntu 24.04 image, Docker engine and Compose are managed, not fully pinned;
external release/registry availability remains necessary.

After explicit push approval: push this feature branch, open a PR targeting
main, and inspect both Ubuntu jobs against the pushed SHA. The backend must
build/provision its fresh isolated services and run all 285 collected tests
without hidden retries/skips; frontend must pass the pinned-Node gates. Inspect
any clock/setup failures rather than rerunning to manufacture green status.
No remote CI success is claimed by this local audit. No merge is authorized.
