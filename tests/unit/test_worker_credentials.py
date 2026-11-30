"""Observe the CLI's actual environment at its worker handoff, without HTTP."""
import json
import os
import subprocess
import sys
from pathlib import Path


def test_worker_cli_removes_mixed_case_ambient_credentials():
    env = {k: v for k, v in os.environ.items()
           if k.upper() in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP")}
    env.update(RELAY_WORKER_BOOTSTRAP_TOKEN="test-bootstrap",
               postgres_PASSWORD="test-db", aWs_SECRET_ACCESS_KEY="test-aws",
               s3_RUNTIME_SECRET_KEY="test-store", rElAy_OpErAtOr_ToKeN="test-operator")
    probe = '''
import os, runpy, sys, types
module = types.ModuleType("relay.worker.process")
def run(url, bootstrap, **kwargs):
    return {"phase": "NO_WORK", "bootstrap_received": bootstrap == "test-bootstrap",
            "ambient_credentials": any(k.upper().startswith(("POSTGRES_", "S3_", "AWS_"))
                or k.upper() == "RELAY_OPERATOR_TOKEN" for k in os.environ),
            "bootstrap_in_environment": "RELAY_WORKER_BOOTSTRAP_TOKEN" in os.environ}
module.run = run
sys.modules["relay.worker.process"] = module
sys.argv = [sys.argv[1]]
runpy.run_path(sys.argv[0], run_name="__main__")
'''
    script = Path(__file__).resolve().parents[2] / "scripts/run_worker.py"
    result = subprocess.run([sys.executable, "-c", probe, str(script)], env=env,
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == dict(phase="NO_WORK", bootstrap_received=True,
        ambient_credentials=False, bootstrap_in_environment=False)
