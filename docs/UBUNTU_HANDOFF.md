# Ubuntu engineering handoff

This explains the actual changes for independent study. The work was AI-assisted;
this document is not a claim of independently handwritten implementation or a
job application answer. Use the [audit](UBUNTU_AUDIT.md) for exact reproductions.

## Five decisions to understand

| Decision | Intended behavior and implementation | Evidence and limit |
|---|---|---|
| Anchor group cleanup | A launched child owns a new POSIX session/group. `waitid(..., WNOWAIT)` detects exit without reaping the leader until the last group signal, preventing numeric group reuse. | Cleanup regressions reject already-reaped/non-session leaders and preserve unrelated processes. Sole waiter, trusted same-group descendants required. |
| Adopt and reap descendants | A scoped Linux subreaper adopts orphan descendants; cleanup waits only owned same-group children before leader wait and pipe drain. | Repeated success/failure tests require procfs entries to disappear, not merely become zombies. Abrupt supervisor death, escaped groups and uninterruptible tasks need an outer manager. |
| Stable fault controls | Tests freeze parents before enumeration and validate parent/start identity around `pidfd_open`; signals use pidfds. Stale marker PIDs never authorize termination. | Pre-fix stale-marker reproduction killed a controlled unrelated process; repaired tests preserve it. Linux procfs/pidfd support required; Windows uses taskkill. |
| Credential separation | Worker launcher strips infrastructure/operator keys case-insensitively; computation gets only the existing OS environment allowlist. | Mixed-case retention failed before repair; credential tests pass afterward. Same-UID trusted computation is not an OS security sandbox. |
| Keep distributed authority unchanged | Process lifecycle improvements never substitute for PostgreSQL lease/generation checks. Clock tests separate sampled-time effects from durable expiry/fencing. | Injected backsteps can change eligibility/replay before settlement, but cannot reopen durable expiry or replace accepted authority. Host realtime instability remains. |

## Linux and Python lifecycle

A process is an operating-system execution instance with a PID, memory, open
handles and credentials. A parent creates a child; process groups collect related
processes for signaling. A PID can be reused after termination and reaping, so a
stored numeric PID is not durable proof of ownership.

Relay uses `subprocess.Popen` to launch the trusted Python workload with explicit
working directory, environment and stdout/stderr pipes. On POSIX,
`start_new_session=True` establishes the child's session/group. SIGTERM requests
cooperative exit; SIGKILL forcibly terminates and cannot be caught. Cleanup uses
bounded waits and escalates within the owned group while its leader remains an
unreaped direct child. Piped output must be drained; a descendant retaining a pipe
can otherwise prevent EOF even after the immediate child exits.

A zombie has exited but still has waitable status; reaping collects that status.
An orphan has lost its parent and can still be running. Linux subreaper mode makes
the supervisor adopt eligible orphans instead of leaving them to PID 1. The mode
is process-wide, scoped/restored by a context manager, and supported here for one
workload at a time. It is not a general-purpose embedded process manager.

`compute_child` wraps the workload in that context. Its `finally` terminates/reaps
the child and drains pipes when computation, maintenance checks or parsing fail;
temporary directories are context-managed too. Cleanup failure is surfaced rather
than counted as success. Windows retains `taskkill /T /F` and Windows launch flags;
Linux group/wait semantics cannot simply be copied to Windows. Full post-repair
Windows service behavior has not been rerun.

The supervisor owns HTTP sessions and bootstrap/session credentials. The workload
environment excludes Relay/DB/store tokens. A separate maintenance thread renews
ownership and emits telemetry while the main thread computes. It uses monotonic
local deadlines conservatively derived from acknowledged DB time. The main path
checks authority and stops computation on loss; maintenance is joined in `finally`.
Heartbeat telemetry does not grant ownership. Renewal stops before completion to
avoid racing the successful state transition. Database fencing remains decisive.

## Distributed authority

Leases make ownership temporary so crashed workers cannot block work forever.
A frozen or disconnected worker can still compute after its lease has expired;
termination on one host cannot be the distributed correctness boundary. Every
fresh claim creates a new generation, so a late previous owner is distinguishable.

PostgreSQL atomically locks/checks the job, partition, attempt, generation, lease,
hard deadline and accepted result. Uploading bytes creates a stored artifact;
verification establishes exact identity/integrity, not permission to publish.
Only the fenced completion transaction accepts an authoritative result. Recovery
independently expires abandoned attempts and readies eligible retries; a later
claim, not recovery itself, creates the next generation. Duplicate computation
is allowed; at most one authoritative result per partition is the safety target.

## Defects, evidence and remaining uncertainty

The original cleanup could reap a leader before final group signaling. The fix
retains the waitable anchor. Original tests also accepted zombies as cleanup;
stronger tests first failed, then passed with descendant adoption/reaping.
A stale marker could authorize killing an unrelated PID; ownership now comes from
Popen ancestry and pidfds, and the controlled unrelated process survives. Mixed-case
infrastructure environment names survived sanitization; uppercase comparison now
removes them. The audit records exact pre-fix and post-fix counts/commands.

Local sequential DB queries observed backwards wall-clock samples up to 663 ms;
raw timestamp text and client realtime moved backwards while client monotonic time
advanced. This is real observed host/VM realtime instability, not established as a
parsing artifact. Its exact Windows/WSL/VM/NTP source was not isolated. It is
consistent with the historical hard-deadline replay and initial no-work failures,
but their exact causes remain unproven. A later passing run does not resolve that.

The contract allows clock jumps to shift expiry timing. Test-only injected times
show cached renewal replay can become eligible again before durable settlement;
a committed EXPIRED attempt cannot reopen, and generation fencing still rejects
stale publication. There is no strict elapsed-time expiry SLA from these results.
Do not add a grace period, weaken assertions or claim the clock problem is solved.

## Git and CI

`main` retains the starting checkpoint until owner-approved merge. The Ubuntu
branch contains four logical implementation/audit commits:

- `76b04c7`: worker cleanup and credential handling.
- `ca6b9f5`: stable fault controls and clock regressions.
- `4da8246`: isolated setup and pinned Ubuntu CI tooling.
- `73e645e`: setup, audit and historical evidence documentation.

Subsequent publication documentation or concrete CI fixes are additive commits.
The PR proposes the combined diff for review; it does not itself merge it.
GitHub Actions runs Python 3.12.3 with locked dependencies and real pinned services,
all backend suites serially, plus Node 22.23.5 frontend tests/typecheck/lint/build.
Setup actions are commit-pinned with read-only permissions and no persisted token.
GitHub manages the runner image and Docker tools; this is not fully hermetic.
Screenshot generation, full Windows services, macOS/BSD and production certification
are outside that workflow. See actual PR checks for the tested SHA and outcome.

## Five likely interview areas and personal demonstrations

1. Explain PID/PGID reuse, demonstrate a child spawning a descendant, and collect
   both exit statuses without signaling an unrelated process.
2. Trace `Popen`, environments, pipe EOF, context managers and exceptions through
   `compute_child`; explain why a zombie is not a successful cleanup.
3. Walk through maintenance-thread authority loss while computation runs, and
   explain monotonic scheduling versus authoritative database wall-clock checks.
4. Demonstrate stale generation rejection after recovery and distinguish a
   verified orphan artifact from an accepted result in database/UI evidence.
5. Reproduce a regression on a topic branch, interpret CI logs for the exact SHA,
   and separate observed evidence, causal hypotheses and untested platforms.

Be able to run these demonstrations and explain the invariants personally; test
counts alone do not establish understanding or production readiness.
