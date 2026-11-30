"""Read-only, ordered DB-clock samples; no clock changes or retry/skip policy."""
import argparse
import json
import sys
import time
from pathlib import Path

import psycopg
from dotenv import dotenv_values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=str(Path(__file__).resolve().parents[1] / ".env"))
    parser.add_argument("--samples", type=int, default=3500)
    parser.add_argument("--interval", type=float, default=.01)
    args = parser.parse_args()
    if not 2 <= args.samples <= 100000 or not 0 <= args.interval <= 1:
        parser.error("samples must be 2..100000 and interval 0..1 seconds")
    values = dotenv_values(args.env_file, interpolate=False)
    # Runtime identity only. Never log settings, connection strings or secrets.
    with psycopg.connect(host="127.0.0.1", port=int(values["POSTGRES_PORT"]),
            dbname="relay", user="relay_runtime", password=values["POSTGRES_RUNTIME_PASSWORD"],
            autocommit=True, connect_timeout=5) as connection:
        previous = None
        result = {"samples": args.samples, "interval": args.interval, "backsteps": [],
                  "minimum_delta_seconds": None}
        for index in range(args.samples):
            wall = time.time_ns()
            monotonic = time.monotonic_ns()
            stamp, raw, backend = connection.execute(
                "SELECT t, t::text, pg_backend_pid() FROM (SELECT clock_timestamp() AS t) AS sample").fetchone()
            sample = dict(index=index, db_time=stamp.isoformat(), db_text=raw,
                          backend_pid=backend, client_wall_ns=wall, client_monotonic_ns=monotonic)
            if previous:
                delta = (stamp - previous[0]).total_seconds()
                minimum = result["minimum_delta_seconds"]
                result["minimum_delta_seconds"] = delta if minimum is None else min(delta, minimum)
                if delta < 0:
                    result["backsteps"].append(dict(seconds=delta, previous=previous[1], current=sample))
            previous = stamp, sample
            time.sleep(args.interval)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps({"error_type": type(error).__name__}), file=sys.stderr)
        raise SystemExit(1)
