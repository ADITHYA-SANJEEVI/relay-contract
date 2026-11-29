"""Generate local M0 credentials without displaying or overwriting them."""

import argparse
import os
import re
import secrets
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--project-name", default="relay-m0", help="Distinct Compose namespace for this checkout")
parser.add_argument("--postgres-port", type=int, default=54328)
parser.add_argument("--s3-port", type=int, default=9000)
args = parser.parse_args()
if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", args.project_name):
    parser.error("project name must use lowercase letters, digits, hyphens or underscores")
if not all(1 <= port <= 65535 for port in (args.postgres_port, args.s3_port)):
    parser.error("ports must be between 1 and 65535")
if args.postgres_port == args.s3_port:
    parser.error("PostgreSQL and S3 ports must be distinct")

root = Path(__file__).resolve().parents[1]
values = {
    "COMPOSE_PROJECT_NAME": args.project_name,
    "POSTGRES_PASSWORD": secrets.token_hex(24),
    "POSTGRES_PORT": str(args.postgres_port),
    "POSTGRES_RUNTIME_PASSWORD": secrets.token_hex(24),
    "RELAY_OPERATOR_TOKEN": secrets.token_hex(32),
    "RELAY_WORKER_BOOTSTRAP_TOKEN": secrets.token_hex(32),
    "S3_PORT": str(args.s3_port),
    "S3_BUCKET": "relay-m0-contract",
    "S3_ADMIN_ACCESS_KEY": "admin" + secrets.token_hex(8),
    "S3_ADMIN_SECRET_KEY": secrets.token_hex(24),
    "S3_RUNTIME_ACCESS_KEY": "runtime" + secrets.token_hex(8),
    "S3_RUNTIME_SECRET_KEY": secrets.token_hex(24),
}
# Exclusive creation preserves existing credentials; mode is private on POSIX.
fd = os.open(root / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as file:
    file.write("".join(f"{key}={value}\n" for key, value in values.items()))
print("Created ignored .env with distinct local credentials; values not displayed.")
