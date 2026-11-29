import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.concurrency.test_supervisor import Workers
from tests import processes
from relay.worker.posix import child_reaper


@pytest.mark.skipif(sys.platform != "linux", reason="Linux stale-marker regression")
def test_finished_worker_marker_cannot_kill_an_unrelated_process():
    workers = Workers(None)
    unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    finished = subprocess.Popen([sys.executable, "-c", "pass"])
    finished.wait(timeout=5)
    marker = workers.directory / "stale.json"
    marker.write_text(json.dumps({"child_pid": unrelated.pid}))
    workers.processes.append((finished, {"ready": str(marker)}))
    try:
        workers.close()
        try:
            unrelated.wait(timeout=.1)
        except subprocess.TimeoutExpired:
            pass
        assert unrelated.poll() is None, "Stale marker terminated an unrelated process"
    finally:
        if unrelated.poll() is None:
            unrelated.kill()
        unrelated.wait(timeout=5)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux pidfd crash cleanup")
def test_tree_crash_reaps_adopted_child_and_preserves_unrelated_process(tmp_path):
    marker = tmp_path / "child.pid"
    unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    with child_reaper():
        root = subprocess.Popen([sys.executable, "-c", '''
import pathlib, subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
pathlib.Path(sys.argv[1]).write_text(str(child.pid))
time.sleep(60)
''', str(marker)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            deadline = time.monotonic() + 5
            while not marker.exists() or not marker.read_text():
                assert time.monotonic() < deadline
                time.sleep(.01)
            pid = int(marker.read_text())
            processes.kill_tree(root)
            root.communicate(timeout=5)
            assert not Path(f"/proc/{root.pid}").exists()
            assert not Path(f"/proc/{pid}").exists(), "Adopted descendant zombie remains"
            assert unrelated.poll() is None
        finally:
            processes.kill_tree(root)
            unrelated.kill(); unrelated.wait(timeout=5)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux pidfd identity verification")
def test_identity_change_between_stat_and_pidfd_open_sends_no_signal(monkeypatch):
    root = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    original = processes._stat
    calls = []
    signals = []

    def changed(pid):
        parent, started = original(pid)
        calls.append(pid)
        return parent, started + (1 if len(calls) > 1 else 0)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(processes, "_stat", changed)
            patch.setattr(processes.signal, "pidfd_send_signal", lambda *args: signals.append(args))
            assert processes.freeze_tree(root) == []
        assert signals == []
        assert root.poll() is None
    finally:
        root.kill(); root.wait(timeout=5)
