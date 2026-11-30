# Contributing to Relay

Relay is an individual engineering project. Small, reproducible changes and
clear evidence make reviews useful. Relay-owned code and documentation use
[Apache-2.0](LICENSE). Contributions intentionally submitted for inclusion are
under that license unless explicitly stated otherwise, as described in its
contribution terms. Preserve upstream licenses and attribution; see the
[licensing review](docs/LICENSING.md).

## Checkout and setup

```bash
mkdir -p ~/projects
cd ~/projects
git clone https://github.com/ADITHYA-SANJEEVI/relay-contract.git
cd relay-contract
# Until the Ubuntu PR is merged:
git switch feature/ubuntu-native-runtime
```

Use Ubuntu 24.04 / WSL2, Linux Python 3.12 (CI: 3.12.3), uv 0.12.21,
Docker with Compose, and Node 22.23.5 with bundled npm. Keep a WSL checkout on
the Linux filesystem. Follow the [Ubuntu guide](docs/UBUNTU.md) to verify Docker
access from the actual session, install locked dependencies and provision an
isolated project. Do not share virtual environments with Windows. The README
retains Windows commands; the full post-repair Windows backend is unverified.

Preserve an existing `.env` and its data. Choose a unique Compose namespace and
unused ports when creating an environment. Never commit `.env`, tokens, database
URLs containing passwords, generated artifacts or caches. Do not print expanded
Compose configuration. Provisioning scripts are privileged setup tools, not an
idempotent installer; read the guide before repeating them. No gate requires
deleting volumes or changing Docker socket permissions.

## Validation

After provisioning the real services from the guide, from the repository root:

```bash
bash scripts/test_backend.sh
cd frontend
PUPPETEER_SKIP_DOWNLOAD=true npm ci --no-audit --no-fund
npm run typecheck
npm run lint
npm test
npm run build
```

Backend gates run serially against disposable test databases on the real
PostgreSQL and versioned MinIO services. Use an isolated development environment;
tests are not intended for production databases. For a narrow change, run its
relevant pytest paths with `.venv/bin/python -m pytest <paths> -q --maxfail=1`.
The full runner is the CI gate. Screenshot capture is separate and needs a
compatible browser and Linux libraries. Do not weaken assertions, substitute
SQLite/mocks for service contracts, or add retries/skips to hide failures.
Record the exact command, commit, platform, pass/fail/skip counts and limitations.
The [audit](docs/UBUNTU_AUDIT.md) distinguishes historical from post-repair tests.

## Correctness and review

Read [invariants](docs/INVARIANTS.md), [state machines](docs/STATE_MACHINES.md),
[specification](docs/SPEC.md) and [failure model](docs/FAILURE_MODEL.md) before
changing lifecycle behavior. Preserve transactional generation fencing, immutable
accepted results, exact artifact version/digest checks, durable request identity,
lock ordering and credential boundaries. Artifact verification alone never grants
publication authority. Process cleanup must not infer ownership from a PID file.

Match nearby Python/TypeScript style. Keep fixes focused; add a regression that
reproduces a concrete behavior when changing correctness logic. Do not add tools
or dependencies solely for formatting. Keep lockfiles synchronized when dependency
changes are necessary. Use descriptive imperative commit subjects; separate runtime,
test and documentation changes when that improves review.

Create a topic branch from the intended base and open a PR to `main`. Explain the
problem, resulting behavior, validation and remaining risks. Do not rewrite shared
history or merge without owner review. For contributions to the Ubuntu PR, agree
on the base first rather than mixing unrelated changes into its release branch.

## Bug reports

Open a GitHub issue with expected/actual behavior, exact commit, OS/Python/Docker
versions, a minimal reproduction and sanitized logs. Include failing commands and
clock observations for timing failures. Report pass/fail/skip counts honestly;
a later pass does not establish the cause of an earlier failure. Never post real
credentials or private data. For a suspected secret exposure, contact the repository
owner through an available private GitHub channel before publishing sensitive
reproduction details; no dedicated private reporting service is promised here.
