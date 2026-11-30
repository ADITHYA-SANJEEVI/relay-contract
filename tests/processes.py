"""Crash controls for harness-owned Popen trees, with Linux pidfd identities."""
import os
import select
import signal
import subprocess
import sys
import time
from pathlib import Path


def _stat(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return int(fields[1]), int(fields[19])  # Parent and kernel start time.


def freeze_tree(process):
    """Freeze before enumerating descendants; caller owns and must close fds.

    The harness is the sole waiter for this Popen. A waitable root pins its PID;
    every descendant is verified around pidfd_open before any signal is sent.
    """
    if sys.platform != "linux":
        raise RuntimeError("Linux pidfds required for tree controls")
    if process.returncode is not None:
        return []
    os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
    handles = []
    seen = set()

    def freeze(pid, parent):
        try:
            before = _stat(pid)
            if before[0] != parent or (pid, before[1]) in seen:
                return
            fd = os.pidfd_open(pid)
            try:
                if _stat(pid) != before:
                    os.close(fd)
                    return
            except BaseException:
                os.close(fd)
                raise
        except (FileNotFoundError, ProcessLookupError):
            return
        handles.append((pid, fd))
        seen.add((pid, before[1]))
        try:
            signal.pidfd_send_signal(fd, signal.SIGSTOP)
        except ProcessLookupError:
            pass  # A waitable zombie is still a stable identity to reap.
        deadline = time.monotonic() + 5
        while True:
            fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
            if fields[0] in ("T", "t", "Z", "X"):
                break
            if time.monotonic() >= deadline:
                raise RuntimeError("test_process_stop_timeout")
            time.sleep(.01)
        # Refresh after each pass: a child that exited during discovery can
        # reparent its own descendants to the frozen supervisor subreaper.
        while True:
            count = len(seen)
            for entry in Path("/proc").glob("[0-9]*/stat"):
                try:
                    descendant = int(entry.parent.name)
                    if _stat(descendant)[0] == pid:
                        freeze(descendant, pid)
                except (FileNotFoundError, ProcessLookupError, PermissionError):
                    continue
            if count == len(seen):
                break
    try:
        freeze(process.pid, os.getpid())
        return handles
    except BaseException:
        resume_tree(handles)
        raise


def resume_tree(handles):
    try:
        for _, fd in reversed(handles):
            try:
                signal.pidfd_send_signal(fd, signal.SIGCONT)
            except ProcessLookupError:
                pass
    finally:
        for _, fd in handles:
            os.close(fd)


def kill_tree(process):
    if process.returncode is not None:
        return
    if os.name == "nt":
        if process.poll() is not None:
            return
        root = next(v for k, v in os.environ.items() if k.upper() == "SYSTEMROOT")
        result = subprocess.run([str(Path(root) / "System32/taskkill.exe"),
            "/PID", str(process.pid), "/T", "/F"], capture_output=True,
            timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
        assert result.returncode == 0, "Owned process tree termination failed"
        process.wait(timeout=5)
        return
    handles = freeze_tree(process)
    try:
        for _, fd in reversed(handles):
            try:
                signal.pidfd_send_signal(fd, signal.SIGKILL)
            except ProcessLookupError:
                pass
        for _, fd in handles:
            waiter = select.poll()
            waiter.register(fd, select.POLLIN)
            if not waiter.poll(5000):
                raise RuntimeError("test_process_exit_timeout")
        process.wait(timeout=5)
        # Harness classes enter child_reaper() before spawning. Reap adopted
        # descendants by stable fd; never wait on unrelated children/PIDs.
        for pid, fd in reversed(handles):
            if pid != process.pid:
                try:
                    os.waitid(os.P_PIDFD, fd, os.WEXITED)
                except ChildProcessError:
                    pass  # Its original parent already reaped it.
    finally:
        for _, fd in handles:
            os.close(fd)
