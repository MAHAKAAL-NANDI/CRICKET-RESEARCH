#!/usr/bin/env python3
"""Poll first-party XI sources briefly after a manual research workflow starts."""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

try:
    from scripts.xi_validation import validate_official_xi
except ImportError:
    from xi_validation import validate_official_xi

DATA = Path("data/research.json")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout-seconds", type=int, default=300)
    parser.add_argument("--interval-seconds", type=int, default=30)
    args = parser.parse_args()
    timeout = max(0, min(args.timeout_seconds, 900))
    interval = max(5, min(args.interval_seconds, 120))

    data = json.loads(DATA.read_text(encoding="utf-8"))
    target = data.get("target_match") or {}
    competition = str(target.get("competition") or "").casefold()
    ca_pollable = "big bash" in competition or "bbl" in competition

    # Other boards continue to use the strict configured first-party candidate
    # verifier once; do not waste a ten-minute Cricket Australia polling window.
    deadline = time.monotonic() + (timeout if ca_pollable else 0)
    attempt = 0
    while True:
        attempt += 1
        result = subprocess.run(
            [sys.executable, "scripts/verify_official_board_xi.py"],
            check=False,
        )
        if result.returncode != 0:
            print("XI verifier returned a non-zero status; retrying only within the configured window.")
        current = json.loads(DATA.read_text(encoding="utf-8"))
        valid, reason = validate_official_xi(current)
        if valid:
            print("Official XI confirmed for the exact fixture on attempt " + str(attempt) + ".")
            if __import__("os").environ.get("GITHUB_OUTPUT"):
                with open(__import__("os").environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                    output.write("confirmed=true\\n")
            return 0
        if time.monotonic() >= deadline:
            print("No verified official XI yet; retaining the published squad preview only. " + reason)
            if __import__("os").environ.get("GITHUB_OUTPUT"):
                with open(__import__("os").environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                    output.write("confirmed=false\\n")
            return 0
        print("Official XI not published/verified yet; polling again in " + str(interval) + " seconds.")
        time.sleep(interval)


if __name__ == "__main__":
    raise SystemExit(main())
