#!/usr/bin/env python3
"""Poll first-party XI sources briefly after a manual research workflow starts."""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

try:
    from scripts.xi_validation import validate_official_xi
except ImportError:
    from xi_validation import validate_official_xi

DATA = Path("data/research.json")
IST = __import__("zoneinfo").ZoneInfo("Asia/Kolkata")
UTC = __import__("zoneinfo").ZoneInfo("UTC")


def parse_kickoff_ist(match):
    date_text = str(match.get("date") or "").strip()
    time_text = str(match.get("time") or "").strip().upper()
    if time_text.endswith(" IST"):
        time_text = time_text[:-4].strip()
        source_tz = IST
    elif time_text.endswith(" UTC"):
        time_text = time_text[:-4].strip()
        source_tz = UTC
    else:
        source_tz = IST
    for fmt in ("%Y-%m-%d %I:%M %p", "%Y-%m-%d %H:%M"):
        try:
            return __import__("datetime").datetime.strptime(
                date_text + " " + time_text, fmt
            ).replace(tzinfo=source_tz).astimezone(IST)
        except ValueError:
            pass
    raise ValueError("Unsupported fixture date/time: " + date_text + " " + time_text)


def xi_watch_window_open(kickoff, now):
    from datetime import timedelta
    return kickoff - timedelta(hours=1) <= now.astimezone(IST) <= kickoff + timedelta(hours=5)


def write_confirmation(value):
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write("confirmed=" + ("true" if value else "false") + "\\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout-seconds", type=int, default=300)
    parser.add_argument("--interval-seconds", type=int, default=30)
    args = parser.parse_args()
    timeout = max(0, min(args.timeout_seconds, 900))
    interval = max(5, min(args.interval_seconds, 120))

    data = json.loads(DATA.read_text(encoding="utf-8"))
    target = data.get("target_match") or {}
    try:
        kickoff = parse_kickoff_ist(target)
    except ValueError as exc:
        print("Cannot establish exact fixture kickoff; refusing to poll XI: " + str(exc))
        write_confirmation(False)
        return 0
    now = __import__("datetime").datetime.now(IST)
    if not xi_watch_window_open(kickoff, now):
        boundary = kickoff - __import__("datetime").timedelta(hours=1)
        print("Outside official-XI watch window; research workflow will not poll. Activation is " + boundary.isoformat())
        write_confirmation(False)
        return 0

    competition = str(target.get("competition") or "").casefold()
    ca_pollable = "big bash" in competition or "bbl" in competition
    # A short Cricket Australia retry is useful only once the mandatory
    # one-hour-before-kickoff watch window has opened.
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
            if os.environ.get("GITHUB_OUTPUT"):
                with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                    output.write("confirmed=true\n")
            return 0
        if time.monotonic() >= deadline:
            print("No verified official XI yet; retaining the published squad preview only. " + reason)
            if os.environ.get("GITHUB_OUTPUT"):
                with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                    output.write("confirmed=false\n")
            return 0
        print("Official XI not published/verified yet; polling again in " + str(interval) + " seconds.")
        time.sleep(interval)


if __name__ == "__main__":
    raise SystemExit(main())
