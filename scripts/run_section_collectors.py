#!/usr/bin/env python3
"""Run independent source collectors, then repeat section-specific Google research until complete.

Each Google collector fetches and parses source pages into verified evidence.
The published-squad validator is the completion gate between Google passes;
report generation runs only after this script returns.
"""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOTAL_BUDGET_SECONDS = 45 * 60
GOOGLE_RESERVE_SECONDS = 900
HEARTBEAT_SECONDS = 60

PRIMARY_COLLECTORS = (
    ("player histories / Cricsheet", "fetch_cricsheet_histories.py", 240),
    ("team last-five / Cricsheet", "fetch_team_last_5_cricsheet.py", 180),
    ("head-to-head / Cricsheet", "fetch_h2h_cricsheet.py", 300),
    ("player histories / Cricbuzz", "fetch_cricbuzz_player_histories.py", 420),
    ("player histories / ESPN", "fetch_espn_player_histories.py", 240),
    ("player histories / OpenCricket", "fetch_opencricket_profiles.py", 360),
    ("match research / OpenCricket", "fetch_opencricket_research.py", 360),
    ("player histories / Cricket Australia", "fetch_cricket_australia_histories.py", 600),
    ("player histories / PCB Top End", "fetch_pcb_top_end_histories.py", 300),
    ("player histories / Pavilion T20 Max", "fetch_pavilion_t20_max_histories.py", 480),
    ("player histories / BigBallsData", "fetch_bigballsdata_histories.py", 480),
    ("venue section / Fenstats", "fetch_fenstats_venue.py", 180),
    ("official league fixture research", "fetch_official_league_sources.py", 180),
)

GOOGLE_GAP_FILL = (
    ("Google search / venue section and source-page extraction", "fetch_google_discovered_venue.py", 180),
    ("Google search / each published-squad player history", "fetch_google_player_histories.py", 420),
    ("Google search / H2H, each team form, venue and same-ground scorecards", "google_it_bridge.py", 240),
)


# Optional player-history supplementation only. It runs after Google and all
# independent alternatives; its availability is never a readiness prerequisite.
OPTIONAL_FALLBACK_COLLECTORS = (
    ("optional player-history fallback / ESPN Statsguru", "fetch_espncricinfo_statsguru_direct.py", 480),
)


def _terminate_process_tree(process):
    """Stop a timed-out collector and any network/browser helpers it spawned."""
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def _run_group(group, *, deadline, failures, env=None, reserve_seconds=0, label_prefix=""):
    for label, script, cap in group:
        remaining = deadline - time.monotonic()
        if remaining <= reserve_seconds:
            failures.append((label, script, "skipped; remaining time reserved for later research stages"))
            print("Collection window exhausted; preserving time for later research stages.", flush=True)
            break
        print()
        print(f"=== {label_prefix}{label} ===", flush=True)
        run_env = (env or os.environ.copy()).copy()
        if run_env.get("FORCE_REFRESH", "").casefold() == "true":
            if script == "fetch_cricsheet_histories.py":
                run_env["FORCE_HISTORY_REFRESH"] = "1"
            elif script == "fetch_bigballsdata_histories.py":
                run_env["FORCE_HISTORY_REFRESH"] = "true"

        started = time.monotonic()
        collector_deadline = min(deadline - reserve_seconds, started + cap)
        try:
            process = subprocess.Popen(
                [sys.executable, str(ROOT / "scripts" / script)],
                cwd=ROOT, env=run_env, start_new_session=True,
            )
        except OSError as exc:
            failures.append((label, script, f"could not start: {exc}"))
            print(f"WARNING: {label} could not start; continuing.", flush=True)
            continue

        last_heartbeat = started
        returncode = None
        while returncode is None:
            left = collector_deadline - time.monotonic()
            if left <= 0:
                _terminate_process_tree(process)
                failures.append((label, script, "timeout; process group terminated"))
                print(f"WARNING: {label} exceeded its {cap}s cap; terminated its process group and continuing.", flush=True)
                break
            try:
                returncode = process.wait(timeout=min(HEARTBEAT_SECONDS, max(1, left)))
            except subprocess.TimeoutExpired:
                now = time.monotonic()
                if now - last_heartbeat >= HEARTBEAT_SECONDS:
                    elapsed = int(now - started)
                    print(f"HEARTBEAT: {label} still running ({elapsed}s elapsed; {int(max(0, collector_deadline-now))}s budget remains).", flush=True)
                    last_heartbeat = now

        if returncode is None:
            continue
        if returncode:
            failures.append((label, script, f"exit {returncode}"))
            print(f"WARNING: {label} failed ({returncode}); continuing.", flush=True)
        else:
            print(f"OK: {label} completed.", flush=True)


def _google_sections_complete():
    """Use the same full-squad section validator that gates preview generation."""
    try:
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "validate_squad_preview.py")],
            cwd=ROOT, capture_output=True, text=True, timeout=90,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"Google completeness check could not finish: {exc}", flush=True)
        return False
    if result.returncode == 0:
        return True
    detail = (result.stdout + "\\n" + result.stderr).strip().splitlines()
    if detail:
        print("Google section completeness check: " + detail[-1][:400], flush=True)
    return False


def run_collectors():
    deadline = time.monotonic() + TOTAL_BUDGET_SECONDS
    failures = []
    env = os.environ.copy()
    for _, script, _ in PRIMARY_COLLECTORS:
        if script == "fetch_opencricket_profiles.py":
            env["OPENCRICKET_MAX_PLAYERS"] = "5"
        elif script == "fetch_opencricket_research.py":
            env["OPENCRICKET_MAX_DETAILS"] = "20"
        elif script == "fetch_bigballsdata_histories.py":
            env["BIGBALLSDATA_MAX_MATCHES"] = "120"

    _run_group(
        PRIMARY_COLLECTORS, deadline=deadline, failures=failures, env=env,
        reserve_seconds=GOOGLE_RESERVE_SECONDS,
        label_prefix="INDEPENDENT COLLECTOR: ",
    )
    google_round = 0
    while time.monotonic() < deadline:
        google_round += 1
        print()
        print(f"=== GOOGLE SECTION RESEARCH ROUND {google_round} ===", flush=True)
        _run_group(
            GOOGLE_GAP_FILL, deadline=deadline, failures=failures,
            label_prefix=f"GOOGLE ROUND {google_round}: ",
        )
        if _google_sections_complete():
            print("All published-squad report sections passed verification; Google research is complete.", flush=True)
            break
        if time.monotonic() >= deadline:
            break
        print("One or more report sections remain incomplete; repeating independent Google searches.", flush=True)
    else:
        print("Google research time budget exhausted before all sections passed verification.", flush=True)

    _run_group(
        OPTIONAL_FALLBACK_COLLECTORS, deadline=deadline, failures=failures,
        label_prefix="OPTIONAL FALLBACK (AFTER GOOGLE): ",
    )

    print()
    print("=== INDEPENDENT SECTION COLLECTOR SUMMARY ===")
    planned = len(PRIMARY_COLLECTORS) + len(GOOGLE_GAP_FILL) + len(OPTIONAL_FALLBACK_COLLECTORS)
    print(f"Collectors planned: {planned}; failures/skips: {len(failures)}")
    for label, script, reason in failures:
        print(f"- {label} ({script}): {reason}")
    # Failures are isolated; the strict section completeness gate controls report readiness.
    return 0


if __name__ == "__main__":
    raise SystemExit(run_collectors())
