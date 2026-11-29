# Ubuntu compatibility evidence

Historical implementation-run record. The [follow-up audit](UBUNTU_AUDIT.md)
found and repaired defects in the cleanup implementation and its tests. Its
results and limitations supersede the cleanup claims below; the original test
counts and failures are retained without relabeling them as audited results.

Observed **30 November 2026 (Asia/Calcutta)** in Ubuntu 24.04.4 / WSL2, from the
`feature/ubuntu-native-runtime` working tree based on `91cb859`. This records
local compatibility work, not a new runtime milestone or a GitHub CI result.

## Environment and isolation

- Linux Python **3.12.3**; existing `uv.lock` unchanged; uv **0.12.21**.
- Docker Desktop engine **28.3.2**, Compose **2.39.1**.
- Codex's actual WSL execution credentials included `docker` (GID 1001).
  `/var/run/docker.sock` was `root:docker`, mode 0660; unprivileged `docker info`
  succeeded. No sudo or socket permission changes were used.
- Ubuntu services used project **relay-ubuntu-local**, PostgreSQL port **54329**,
  and S3 port **9001**, with separate named volumes and the existing image pins.
- Native Node **20.20.0**, npm **10.8.2** for local frontend gates.

The first `python3 -m venv` attempt found missing distro `ensurepip`/venv
support. A uv 0.12.21 Linux wheel was downloaded from PyPI, checked against its
published SHA-256, and extracted into ignored `.cache/bootstrap`. That binary
created/synced `.venv` using `/usr/bin/python3` and the unchanged lockfile.
No system packages or shell profiles were changed.

The first Compose startup also revealed retained Docker Desktop volumes under
the fixed legacy `relay-m0` namespace. The newly generated PostgreSQL password
was rejected; no database reset or password alteration was attempted. The
temporary additional MinIO runtime identity was removed, the earlier Windows
checkout's service credentials/configuration were restored, and its services
were returned to their initial stopped state. Credential equality against that
checkout's `.env` was verified without printing values. All retained volumes
were preserved. Subsequent verification used only the isolated Ubuntu project.
Setup now accepts explicit namespace/ports, and the Ubuntu guide documents
this collision risk before service startup.

## Changes and safety scope

Linux workload children now start in an owned session/process group. Cleanup
signals that group, escalates to SIGKILL when necessary, reaps the direct child,
and drains inherited pipes even when the group leader exits first. Windows
continues using its existing taskkill/launcher handling.

Crash-test cleanup snapshots descendants rooted at a harness-owned Popen PID;
it no longer kills only the immediate supervisor on Linux. Liveness checks
distinguish zombies from executing processes. New tests cover a descendant
that ignores SIGTERM, an exited leader retaining descendant pipe handles,
credential exclusion, and survival of an unrelated process. Setup tests cover
private file mode, exclusive creation, namespace/port validation, and no secret
values in output.

No database transition predicates, lease checks, lock order, generation rules,
artifact identity rules, role grants, object policies, or dependency pins were
changed. Cleanup remains best effort under the trusted workload model; a
process that deliberately escapes its group is outside this cleanup guarantee.
Lease expiry/fencing remains the authority mechanism after supervisor crashes.

## Measured validation

The backend runner was invoked as `bash scripts/test_backend.sh`, with separate
serial pytest invocations and fail-fast behavior. Two setup tests added during
the run were subsequently included in a fresh unit-suite invocation.

The first runner invocation stopped in concurrency with **16 passed, 1 failed**:
`test_hard_deadline_cap_and_actual_expiry_no_bypass` observed HTTP 200 on a
repeated renewal after its earlier DB-clock poll crossed the hard deadline.
Inspection confirmed production samples `clock_timestamp()` after its locks
and checks expiry before replaying a response. A separate 3,500-sample probe
then observed two actual backward DB-clock steps:

| Previous UTC database time | Next UTC database time | Backward step |
|---|---|---|
| 2026-11-29 19:32:20.286134 | 2026-11-29 19:32:19.982061 | 304.073 ms |
| 2026-11-29 19:32:20.133066 | 2026-11-29 19:32:19.493198 | 639.868 ms |

Those steps are consistent with the failure: a prior crossing is not a permanent
expiry fact until the authoritative transaction samples time or recovery
settles the attempt. The exact clock sample inside the first failed renewal was
not captured, so this is an environmental diagnosis supported by observation,
not proof of that request's internal timing. The isolated diagnostic rerun
passed (**1 passed in 67.10s**) with unchanged expiry assertions; it crossed
19:32:44.750395 UTC for deadline 19:32:44.748511 UTC and rejected renewals and
publication with 409. Failure-only timestamp context was added to the test.
No runtime predicate, deadline, DB clock setting, retry, or skip was added to
make the assertion pass. The original failure remains recorded below as a
limitation even when subsequent suites pass.

The first operator-visibility invocation later stopped with **3 passed, 1 failed**
in `test_event_forward_backward_filters_and_frontiers`: its setup's first claim
returned 204 immediately after submission. A clock step can put a new partition's
`eligible_at` temporarily ahead of current DB time. This is consistent with the
measured clock behavior, but that first failure did not capture eligibility
timestamps, so its cause is not proven. Failure-only eligibility/DB-time context
was added to `active_claim`; the immediate-claim assertion remains unchanged.
The original run is preserved in `.cache/ubuntu-operator_visibility-first.log`.

| Gate | Result |
|---|---|
| Unit, including Linux cleanup and setup regressions | 13 passed |
| Infrastructure | 4 passed |
| Storage contract | 8 passed |
| Persistence | 122 passed |
| Integration | 28 passed |
| Publication | 25 passed |
| Concurrency, final rerun | 25 passed in 180.51s |
| Faults, including native Linux pause/resume | 30 passed in 256.55s |
| Operator visibility, final rerun | 21 passed in 78.79s |

All nine suites passed on their final invocations: **276 backend tests**, zero
skips/xfails in this Ubuntu run. This total combines the separate final suite
runs; it does not describe a single uninterrupted pass of the backend runner.
The two earlier failed invocations remain part of the evidence above.

The native pause test observed both supervisor and computation child in Linux
`T` (stopped) state, crossed the actual lease deadline without renewals, ran
independent recovery, and completed generation 2 against the serial oracle.
After SIGCONT, generation 1 exited with `renewal_authority_lost`; its child
stopped and the sole accepted generation-2 result remained unchanged.

Additional checks:

- Full test collection: **276 tests**, without collection errors.
- `compileall` for `src`, `scripts`, and `tests`: passed.
- `bash -n scripts/test_backend.sh`: passed.
- `actionlint` **1.7.12** against the new workflow: passed; its downloaded
  executable was checked against the release SHA-256 list.
- Native application database migration to head: passed.
- Native API readiness: **HTTP 200**; fresh CLI worker registration/claim:
  **NO_WORK**; independent recovery `--once`: completed one empty batch.
- Frontend `npm ci`, typecheck, lint, **26 tests**, and production build: passed.
  Existing React Router v7 future-flag warnings appeared during Vitest.
- Credential-value scan across tracked/unignored source candidates: zero
  matches for the generated local credentials; `.env`, caches, data, and build
  outputs remain ignored.

The initial backend output is retained in ignored `.cache/ubuntu-backend-first.log`;
the diagnostic rerun and clock probe are `.cache/ubuntu-deadline-diagnostic.log`
and `.cache/ubuntu-clock-probe.json`. Subsequent suites use
`.cache/ubuntu-{concurrency,faults,operator_visibility}.log`.
The final unit rerun is recorded above; no credential values are included here.

## CI and remaining limits

`.github/workflows/ubuntu.yml` defines Ubuntu 24.04 backend and frontend jobs.
The backend uses real pinned Compose PostgreSQL/MinIO and the same serial test
runner. The frontend uses Node 22; local frontend verification used Node 20.
Actions are pinned by commit, repository permissions are read-only, services
are isolated, and logs/credentials are not uploaded as artifacts.

The workflow has been linted locally and has **not run on GitHub**. No push,
merge, release, or benchmark claim is made. The MinIO build command succeeded
using cached build stages; this is not evidence of a cold network build.
Windows was not rerun in this Ubuntu session. Browser screenshot generation
was not run; it is separate from the frontend unit/build gates.
The local DB-clock backsteps were measured, not corrected; a passing rerun does
not establish stable real-time expiry on this host. The existing failure model
already permits delayed expiry after a backward clock jump.

Reproduction commands and session diagnostics are in [UBUNTU.md](UBUNTU.md).
