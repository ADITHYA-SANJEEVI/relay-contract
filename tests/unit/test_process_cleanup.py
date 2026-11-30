"""Exercise Linux workload descendants through the production child boundary."""
import json
import ctypes
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from relay.worker.process import compute_child, stop_child
from relay.worker.posix import child_reaper


def subreaper_value():
    value = ctypes.c_int()
    assert ctypes.CDLL(None).prctl(37, ctypes.byref(value), 0, 0, 0) == 0
    return value.value


@pytest.mark.skipif(sys.platform != "linux", reason="Linux process-group lifecycle")
@pytest.mark.parametrize("leader_exits", [False, True])
def test_authority_loss_stops_descendants_and_drains_pipes(tmp_path, monkeypatch, leader_exits):
    marker = tmp_path / "ready.json"
    child_script = tmp_path / "child.py"
    child_script.write_text('''
import json, os, signal, subprocess, sys, time
from pathlib import Path
signal.signal(signal.SIGTERM, signal.SIG_IGN)
grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
marker = Path(sys.argv[1])
marker.with_suffix(".tmp").write_text(json.dumps({
    "leader": os.getpid(), "descendant": grandchild.pid,
    "credentials": any(k.upper().startswith(("RELAY_", "AWS_", "S3_", "POSTGRES_")) for k in os.environ)}))
marker.with_suffix(".tmp").replace(marker)
if sys.argv[2] == "exit":
    raise SystemExit(0)
time.sleep(60)
''')
    monkeypatch.setenv("RELAY_OPERATOR_TOKEN", "test-only-must-not-reach-child")
    for name in ("RELAY_WORKER_BOOTSTRAP_TOKEN", "POSTGRES_PASSWORD", "S3_RUNTIME_SECRET_KEY",
                 "AWS_SECRET_ACCESS_KEY", "reLaY_mixed_case"):
        monkeypatch.setenv(name, "test-only-must-not-reach-child")
    deadline = time.monotonic() + 10

    class Maintenance:
        def check(self):
            if marker.exists():
                if leader_exits:
                    leader = Path(f"/proc/{json.loads(marker.read_text())['leader']}/stat")
                    if leader.exists() and leader.read_text().rsplit(")", 1)[1].split()[0] not in ("Z", "X"):
                        return
                raise RuntimeError("authority_lost")
            if time.monotonic() >= deadline:
                raise RuntimeError("child_start_deadline")

    unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        with child_reaper():
            try:
                with pytest.raises(RuntimeError, match="^authority_lost$"):
                    compute_child(None, {}, {"inputs": []}, Maintenance(), lambda _: [
                        sys.executable, str(child_script), str(marker), "exit" if leader_exits else "wait"])
                assert subreaper_value() == 1  # Nested cleanup restored its caller's setting.
                identity = json.loads(marker.read_text())
                assert not identity["credentials"]
                for pid in (identity["leader"], identity["descendant"]):
                    assert not Path(f"/proc/{pid}").exists(), "Owned process/zombie was not reaped"
                assert unrelated.poll() is None
            finally:
                if marker.exists():
                    pid = json.loads(marker.read_text())["descendant"]
                    try:
                        os.waitpid(pid, os.WNOHANG)
                    except ChildProcessError:
                        pass
    finally:
        unrelated.kill(); unrelated.wait(timeout=5)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux owned group identity")
def test_reaped_leader_is_never_signalled(monkeypatch):
    child = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
    child.wait(timeout=5)
    signals = []
    monkeypatch.setattr(os, "killpg", lambda *args: signals.append(args))
    with pytest.raises(RuntimeError, match="child_identity_reaped"):
        stop_child(child)
    assert signals == []


@pytest.mark.skipif(sys.platform != "linux", reason="Linux owned group identity")
def test_child_without_owned_session_is_never_group_signalled(monkeypatch):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    signals = []
    monkeypatch.setattr(os, "killpg", lambda *args: signals.append(args))
    try:
        with pytest.raises(RuntimeError, match="child_not_session_leader"):
            stop_child(child)
        assert signals == []
    finally:
        child.kill(); child.wait(timeout=5)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux waitable group anchor")
def test_normal_exit_keeps_anchor_waitable_through_last_signal(tmp_path, monkeypatch):
    actual = os.killpg
    sent = []

    def checked(pgid, sig):
        assert os.waitid(os.P_PID, pgid, os.WEXITED | os.WNOWAIT | os.WNOHANG) is not None
        sent.append(sig)
        actual(pgid, sig)

    monkeypatch.setattr(os, "killpg", checked)

    class Maintenance:
        def check(self):
            pass

    code = '''
import json, pathlib, sys
task = json.loads(pathlib.Path(sys.argv[1]).read_text())
pathlib.Path(task["output"]).write_bytes(b"test-output")
print(json.dumps({"credential_environment_present": False}))
'''
    previous = subreaper_value()
    unrelated = subprocess.Popen([sys.executable, "-c", "raise SystemExit(7)"])
    try:
        data, _ = compute_child(None, {}, {"inputs": []}, Maintenance(),
                                lambda task: [sys.executable, "-c", code, str(task)])
        assert data == b"test-output" and sent == [signal.SIGTERM, signal.SIGKILL]
        assert subreaper_value() == previous
        assert os.waitid(os.P_PID, unrelated.pid, os.WEXITED | os.WNOWAIT) is not None
        assert unrelated.wait(timeout=5) == 7  # Its wait status was not stolen.
    finally:
        if unrelated.poll() is None:
            unrelated.kill(); unrelated.wait(timeout=5)
