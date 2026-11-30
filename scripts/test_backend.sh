#!/usr/bin/env bash
# Run serially: these gates create disposable databases on real Compose services.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
relay_python="${RELAY_PYTHON:-.venv/bin/python}"
"$relay_python" -m compileall -q src scripts tests
for suite in unit infrastructure storage_contract persistence integration publication concurrency faults operator_visibility; do
    "$relay_python" -m pytest "tests/$suite" -q --maxfail=1
done
