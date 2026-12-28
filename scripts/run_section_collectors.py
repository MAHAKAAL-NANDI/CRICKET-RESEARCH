#!/usr/bin/env python3
"""Run independent section collectors directly against their source providers.

Every collector owns its provider access, fallback, parsing, validation and
write into data/research.json. Provider failures are isolated. Google discovery
is deliberately last and is used only to fill remaining section gaps.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOTAL_BUDGET_SECONDS = 45 * 60
GOOGLE_RESERVE_SECONDS = 180

# This is an execution plan, not a source registry/router. Each item is a
# self-contained section/provider collector that writes its own evidence.
PRIMARY_COLLECTORS = (
    ("player histories / Cricsheet", "fetch_cricsheet_histories.py", 240),
    ("team last-five / Cricsheet", "fetch_team_last_5_cricsheet.py", 180),
    ("head-to-head / Cricsheet", "fetch_h2h_cricsheet.py", 300),
    ("player histories / Cricbuzz", "fetch_cricbuzz_player_histories.py", 120),
    ("player histories / ESPN", "fetch_espn_player_histories.py", 240),
    ("player histories / ESPN Statsguru", "fetch_espncricinfo_statsguru_direct.py", 480),
    ("player histories / OpenCricket", "fetch_opencricket_profiles.py", 360),
    ("match research / OpenCricket", "fetch_opencricket_research.py", 360),
    ("player histories / Cricket Australia", "fetch_cricket_australia_histories.py", 120),
    ("player histories / PCB Top End", "fetch_pcb_top_end_histories.py", 300),
    ("player histories / Pavilion T20 Max", "fetch_pavilion_t20_max_histories.py", 480),
    ("player histories / BigBallsData", "fetch_bigballsdata_histories.py", 480),
    ("venue section / Fenstats", "fetch_fenstats_venue.py", 180),
    ("official league fixture research", "fetch_official_league_sources.py", 180),
)

GOOGLE_GAP_FILL = (\n    ("Google gap-fill / target-ground venue records", "fetch_google_discovered_venue.py", 180),\n    ("Google gap-fill / independently validated scorecards", "google_it_bridge.py", 180),\n)


def run_collectors():
    deadline = time.monotonic() + TOTAL_BUDGET_SECONDS
    failures = []
    plan = list(PRIMARY_COLLECTORS)
    for label, script, cap in plan:
        remaining = deadline - time.monotonic()
        if remaining <= GOOGLE_RESERVE_SECONDS:
            failures.append((label, script, "skipped to preserve Google gap-fill window"))
            print("Primary collection window exhausted; reserving remaining time for Google gap-fill.", flush=True)
            break
        env = os.environ.copy()
        if script == "fetch_opencricket_profiles.py":
            env["OPENCRICKET_MAX_PLAYERS"] = "5"
        elif script == "fetch_opencricket_research.py":
            env["OPENCRICKET_MAX_DETAILS"] = "20"
        elif script == "fetch_bigballsdata_histories.py":
            env["BIGBALLSDATA_MAX_MATCHES"] = "120"
        if env.get("FORCE_REFRESH", "").casefold() == "true":
            if script == "fetch_cricsheet_histories.py":
                env["FORCE_HISTORY_REFRESH"] = "1"
            elif script == "fetch_bigballsdata_histories.py":
                env["FORCE_HISTORY_REFRESH"] = "true"
        print(f"\n=== INDEPENDENT COLLECTOR: {label} ===", flush=True)
        timeout = min(cap, max(1, int(remaining - GOOGLE_RESERVE_SECONDS)))
        try:
            result = subprocess.run([sys.executable, str(ROOT / "scripts" / script)],
                                    cwd=ROOT, env=env, timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            failures.append((label, script, "timeout"))
            print(f"WARNING: {label} timed out; continuing other section collectors.", flush=True)
            continue
        if result.returncode:
            failures.append((label, script, f"exit {result.returncode}"))
            print(f"WARNING: {label} failed with exit {result.returncode}; continuing.", flush=True)
        else:
            print(f"OK: {label} completed.", flush=True)

    for label, script, cap in GOOGLE_GAP_FILL:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            failures.append((label, script, "collection deadline exhausted"))
            continue
        print(f"\\n=== FINAL GOOGLE GAP-FILL: {label} ===", flush=True)
        try:
            result = subprocess.run([sys.executable, str(ROOT / "scripts" / script)],
                                    cwd=ROOT, env=os.environ.copy(),
                                    timeout=min(cap, max(1, int(remaining))), check=False)
            if result.returncode:
                failures.append((label, script, f"exit {result.returncode}"))
        except subprocess.TimeoutExpired:
            failures.append((label, script, "timeout"))

    print("\n=== INDEPENDENT SECTION COLLECTOR SUMMARY ===")
    print(f"Collectors attempted: {len(plan) + len(GOOGLE_GAP_FILL)}; failures/skips: {len(failures)}")
    for label, script, reason in failures:
        print(f"- {label} ({script}): {reason}")
    # Collector errors are isolated. Strict section readiness validators govern
    # whether the report can be marked complete or delivered.
    return 0


if __name__ == "__main__":
    raise SystemExit(run_collectors())
