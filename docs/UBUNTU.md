# Ubuntu and WSL2 development

Use a checkout on the Linux filesystem, such as `/home/adith/projects/relay-ubuntu`,
with a Linux Python 3.12 interpreter. Create a new Linux `.venv`; Windows virtual
environments and `Scripts/python.exe` are not reusable here. Linux cleanup uses
procfs, unprivileged child-subreaper support, and pidfds (kernel 5.4+ for the test
harness); Ubuntu 24.04 / WSL2 is the verified Linux target. The backend runs
natively in Ubuntu; PostgreSQL and the pinned MinIO build run through Compose.
Windows retains its launch/cleanup branch; only setup and credential-handoff
unit tests were rerun on Windows during this audit. macOS/BSD are not validated.

## Verify Docker from the actual execution session

Run these in the same session that will launch Relay or its tests, including a
Codex session:

```bash
cd /home/adith/projects/relay-ubuntu
id
id "$USER"
getent group docker
stat -c '%A %U %G %n' /var/run/docker.sock
docker info --format '{{.ServerVersion}}'
docker compose version
```

For a group-owned Docker socket, `id` must show the socket's group in the current
process credentials. `id "$USER"` and `getent group docker` describe account
membership; they do not prove an already running process inherited that group.
If account membership includes `docker` but plain `id` does not, restart the
Codex/terminal session after the group change. `newgrp docker` changes its new
shell's credentials, not an existing Codex process or a sibling terminal.
Do not use `sudo docker` or make the socket world writable to bypass this check.
If the socket/daemon is missing under WSL2, verify Docker Desktop's integration
with this Ubuntu distribution, then repeat the check from the execution session.

## First setup

Prerequisites: Linux Python 3.12, Docker/Compose access verified above, standalone
uv **0.12.21**, and Node **22.23.5** / its bundled npm for the audited frontend
gates. Follow the
[official uv installation instructions](https://docs.astral.sh/uv/getting-started/installation/)
for a version-pinned standalone binary. This host lacks `ensurepip`; the measured
bootstrap extracted a checksum-verified uv wheel into ignored `.cache/bootstrap`.
The sync below was tested with that binary on PATH. A distro venv/pip bootstrap
is an alternative only when the distro's optional venv package is installed;
that alternative was not completed on this Ubuntu host.

```bash
cd /home/adith/projects/relay-ubuntu
uv --version  # Must be 0.12.21 for these recorded gates.
uv sync --locked --python /usr/bin/python3 --cache-dir .cache/uv

# Choose a namespace and free ports distinct from other checkouts.
.venv/bin/python scripts/init_env.py \
  --project-name relay-ubuntu-local --postgres-port 54329 --s3-port 9001
docker compose config --quiet
docker compose build minio
docker compose up -d --wait postgres minio
docker compose run --rm -T minio-setup < /dev/null
.venv/bin/python scripts/init_db.py
.venv/bin/python scripts/init_api_env.py
PYTHONPATH=src .venv/bin/python -m alembic upgrade head
docker compose ps
```

`init_env.py` creates `.env` exclusively, with mode 0600 on Ubuntu, and never
overwrites existing credentials. Its arguments are optional; legacy defaults
remain `relay-m0`, 54328, and 9000. The generated `COMPOSE_PROJECT_NAME` isolates
containers, networks, and named volumes. An exported shell variable of the same
name overrides `.env`; ensure it names the intended checkout. Exported Compose
variables (including `COMPOSE_FILE`, ports, and credentials) can also override
the file; use a clean configuration environment. This bootstrap does not
automatically detect retained volumes or reserve host ports. Check
`docker compose ls -a` and `docker volume ls` before starting a new checkout:
Docker Desktop shares its daemon and named volumes across Windows and WSL.
Changing ports alone does not isolate retained data.

For an existing `.env`, preserve its values and use its existing namespace and
volumes. Do not regenerate credentials for retained PostgreSQL data. If its
namespace collides with another checkout, stop and establish which environment
owns the data before starting services. Use `docker compose config --quiet` for
validation; unrestricted `docker compose config` prints interpolated secrets.
`docker compose stop` retains data; this workflow never requires volume deletion.
`init_db.py` is privileged provisioning: it can create a DB/role and reset that
runtime role's password from this file. `minio-setup` reapplies the runtime user
and policy. Repeat them only against the intended isolated project with its
original credentials. `init_env.py` intentionally fails on repetition rather
than overwriting; the bootstrap as a whole is not an automatic idempotent installer.
Mode 0600 is a POSIX property; Windows file access still depends on host ACLs.

## API, worker, and recovery

After setup, start the localhost API:

```bash
.venv/bin/python scripts/serve.py --env-file .env --port 8000
```

In another Ubuntu terminal, after a verified input/job exists, launch a worker
with only its bootstrap credential. This reads that one field and passes it
directly in the subprocess environment. Its value never enters shell command
substitution/arguments, even if shell tracing is enabled:

```bash
cd /home/adith/projects/relay-ubuntu
.venv/bin/python - <<'PY'
import os, subprocess, sys
from dotenv import dotenv_values
env = {k: v for k, v in os.environ.items()
       if k.upper() in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP")}
env["RELAY_WORKER_BOOTSTRAP_TOKEN"] = dotenv_values(".env", interpolate=False)["RELAY_WORKER_BOOTSTRAP_TOKEN"]
raise SystemExit(subprocess.call([sys.executable, "scripts/run_worker.py",
    "--base-url", "http://127.0.0.1:8000", "--polls", "1", "--complete"], env=env))
PY
```

Run recovery independently:

```bash
.venv/bin/python scripts/run_recovery.py --env-file .env
# A single discovery batch:
.venv/bin/python scripts/run_recovery.py --env-file .env --once
```

Recovery retains only runtime DB settings. Computation children receive the
existing environment allowlist, without Relay/DB/store credentials. On Ubuntu,
each computation child starts a separate session/process group. Cleanup signals
only that owned group. The sole Popen owner keeps the leader waitable until all
signals finish, preventing PID/PGID recycling. A scoped Linux subreaper adopts
and reaps same-group orphan descendants before reaping the leader and draining
pipes. Its process-wide setting is restored afterward; workers run one workload
at a time. Unrelated child groups are never waited on. Cleanup requires a
responsive supervisor and trusted workloads that stay in their group. Escaped
groups, an uninterruptible kernel wait, and a SIGKILL of the supervisor itself
are outside this cleanup guarantee. A supervisor crash still relies on
lease expiry and recovery for authoritative reassignment; process cleanup does
not grant or revoke database ownership.

## Validation and CI

```bash
cd /home/adith/projects/relay-ubuntu
bash scripts/test_backend.sh
cd frontend
PUPPETEER_SKIP_DOWNLOAD=true npm ci --no-audit --no-fund
npm run typecheck
npm run lint
npm test
npm run build
```

The backend runner compiles Python and runs every suite serially against real
PostgreSQL/MinIO, including independent HTTP/worker/recovery processes. It stops
on a failing suite; no Docker failures become skips or mock fallbacks. Linux
regressions also check descendant cleanup, inherited pipe closure, credential
exclusion, and survival of an unrelated process. Crash tests freeze the owned
supervisor before enumeration, verify parent/start identity around pidfd_open,
and signal pidfds. Marker-file PIDs never authorize termination. Harness
subreapers reap adopted crash descendants. Liveness distinguishes zombies from
running processes, but cleanup tests require owned entries to disappear, and
do not count a zombie as successful cleanup.

The frontend development server remains `npm run dev`, under `/board/`.
`PUPPETEER_SKIP_DOWNLOAD` avoids downloading a browser for unit/build gates;
`npm run screenshots` separately requires a compatible browser and its Linux
libraries. Screenshot generation is not part of the Ubuntu CI gate.

Real-clock expiry tests require a progressing, reasonably managed database host
clock. This WSL/Docker Desktop run observed backward DB clock steps and an
initial deadline-test failure; see the evidence below. A prior poll crossing a
deadline does not guarantee a later transaction's wall-clock sample stays past
it. Investigate host/VM clock synchronization when this occurs. Preserve the
failing trace and exact expiry assertions; do not bypass the test or alter
runtime lease predicates to compensate. The existing [failure model](FAILURE_MODEL.md)
allows clock jumps to affect expiry timing while generation fencing remains in
force.

Reproduce the read-only clock observation independently:

```bash
.venv/bin/python scripts/probe_db_clock.py --samples 3500 --interval .01
```

It reports sequential DB timestamp/text, backend identity and client wall/
monotonic samples for backsteps. It never changes clocks and has no automatic
retry/skip policy. Clock-step regression tests inject test-only time samples or
fixture eligibility into disposable databases; they do not change host time.

The [Ubuntu workflow](../.github/workflows/ubuntu.yml) runs backend and frontend
jobs on `ubuntu-24.04`, with Python 3.12.3, Node 22.23.5, pinned uv, locked dependencies,
isolated Compose services, read-only repository permissions, and commit-pinned
setup actions. It runs on push, pull requests, and manual dispatch, using the
[GitHub Actions workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax).
Checkout does not persist the GitHub token. The runner image and Docker tools
are GitHub-managed, so this is not a fully hermetic build. No workflow run is
claimed until it is actually executed on GitHub.

See [Ubuntu evidence](UBUNTU_EVIDENCE.md) for the measured local results and
limitations. Earlier milestone evidence records its original Windows platform.
The [follow-up audit](UBUNTU_AUDIT.md) supersedes the original cleanup claims and
records defects reproduced before repair, final regression commands, and limits.
