import hashlib
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

from dotenv import dotenv_values


def test_isolated_setup_preserves_credentials_and_private_file_mode(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    script = scripts / "init_env.py"
    shutil.copyfile(Path(__file__).resolve().parents[2] / "scripts/init_env.py", script)
    command = [sys.executable, str(script), "--project-name", "relay-ubuntu-test",
               "--postgres-port", "54329", "--s3-port", "9001"]
    first = subprocess.run(command, capture_output=True, text=True, timeout=10)
    assert first.returncode == 0, first.stderr
    env = tmp_path / ".env"
    values = dotenv_values(env)
    assert (values["COMPOSE_PROJECT_NAME"], values["POSTGRES_PORT"], values["S3_PORT"]) == (
        "relay-ubuntu-test", "54329", "9001")
    if os.name != "nt":
        assert stat.S_IMODE(env.stat().st_mode) == 0o600
    original = hashlib.sha256(env.read_bytes()).digest()
    repeat = subprocess.run(command, capture_output=True, text=True, timeout=10)
    assert repeat.returncode != 0
    assert hashlib.sha256(env.read_bytes()).digest() == original
    for key, value in values.items():
        if key.endswith(("PASSWORD", "TOKEN", "SECRET_KEY", "ACCESS_KEY")):
            assert value not in first.stdout + first.stderr + repeat.stdout + repeat.stderr


def test_invalid_namespace_or_ports_do_not_create_configuration(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    script = scripts / "init_env.py"
    shutil.copyfile(Path(__file__).resolve().parents[2] / "scripts/init_env.py", script)
    for arguments in (["--project-name", "../other"], ["--postgres-port", "0"],
                      ["--s3-port", "65536"], ["--postgres-port", "9000"]):
        result = subprocess.run([sys.executable, str(script), *arguments],
                                capture_output=True, text=True, timeout=10)
        assert result.returncode == 2
        assert not (tmp_path / ".env").exists()
