"""Linux child ownership. Never reap the group anchor before its last signal."""
import ctypes
import os
import signal
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

_reaper_lock = threading.RLock()
PR_SET_CHILD_SUBREAPER = 36
PR_GET_CHILD_SUBREAPER = 37


@contextmanager
def child_reaper():
    """Adopt orphaned workload descendants; reap only their anchored group.

    prctl is process-wide. Relay runs one workload per worker; the lock also
    serializes in-process callers. This does not reap unrelated child groups.
    """
    if sys.platform != "linux":
        yield
        return
    with _reaper_lock:
        libc = ctypes.CDLL(None, use_errno=True)
        previous = ctypes.c_int()
        if libc.prctl(PR_GET_CHILD_SUBREAPER, ctypes.byref(previous), 0, 0, 0) != 0:
            raise OSError(ctypes.get_errno(), "get_child_subreaper")
        if libc.prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) != 0:
            raise OSError(ctypes.get_errno(), "set_child_subreaper")
        try:
            yield
        finally:
            if libc.prctl(PR_SET_CHILD_SUBREAPER, previous.value, 0, 0, 0) != 0:
                raise OSError(ctypes.get_errno(), "restore_child_subreaper")


def child_exited(child):
    # The sole Popen owner must not call poll()/wait() until stop_group finishes.
    if child.returncode is not None:
        raise RuntimeError("child_identity_reaped")
    return os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None


def stop_group(child):
    # A waitable direct child pins the numeric PID/PGID through both signals.
    child_exited(child)  # Also rejects an already reaped/foreign identity.
    if os.getpgid(child.pid) != child.pid or os.getsid(child.pid) != child.pid:
        raise RuntimeError("child_not_session_leader")
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(child.pid, sig)
        except ProcessLookupError:
            pass
        if sig == signal.SIGTERM:
            deadline = time.monotonic() + 2
            while not child_exited(child) and time.monotonic() < deadline:
                time.sleep(.01)
    if sys.platform == "linux":
        # Keep the leader waitable throughout descendant reaping too: its PID
        # pins the session/group number until every member is gone.
        deadline = time.monotonic() + 2
        while True:
            remaining = False
            for entry in Path("/proc").glob("[0-9]*/stat"):
                try:
                    fields = entry.read_text().rsplit(")", 1)[1].split()
                    pid = int(entry.parent.name)
                    if int(fields[2]) != child.pid or pid == child.pid:
                        continue
                    remaining = True
                    if int(fields[1]) == os.getpid():
                        # An adopted waitable child cannot be recycled before
                        # this wait. Never reap an unrelated Popen child/group.
                        os.waitpid(pid, os.WNOHANG)
                except (FileNotFoundError, ProcessLookupError, PermissionError):
                    continue
            if not remaining:
                break
            if time.monotonic() >= deadline:
                raise RuntimeError("child_reap_timeout")
            time.sleep(.01)
    child.wait(timeout=2)
