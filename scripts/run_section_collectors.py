#!/usr/bin/env python3
"""Run independent section collectors directly against their source providers.

Every collector owns its provider access, fallback, parsing, validation and
write into data/research.json. Provider failures are isolated. Google discovery
runs after the independent collectors and before any optional Statsguru player
history fallback, so Statsguru cannot delay or gate Google gap filling.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOTAL_BUDGET_SECONDS = 45 * 60
GOOGLE_DOMAIN_RESEARCH = (("Google sequential 50-domain gap research", "google_domain_research.py", 600),)
GOOGLE_RESERVE_SECONDS = 1380  # Existing Google collectors + 10-minute sequential domain discovery

# Collect match-level report panels first. Long player-history providers must
# not delay H2H, team form, venue samples or Google-eligible scorecards.
# These remain sequential because each provider writes to shared research.json.
PRIMARY_COLLECTORS = (
    ("team last-five / Cricsheet", "fetch_team_last_5_cricsheet.py", 180),
    ("head-to-head / Cricsheet", "fetch_h2h_cricsheet.py", 300),
    ("match research / OpenCricket", "fetch_opencricket_research.py", 360),
    ("venue section / Fenstats", "fetch_fenstats_venue.py", 180),
    ("official league fixture research", "fetch_official_league_sources.py", 180),
    ("player histories / Cricsheet", "fetch_cricsheet_histories.py", 240),
    ("player histories / NZC official archive", "fetch_nzc_archive_player_histories.py", 480),
    ("player histories / Northern Territory Top End", "fetch_northern_territory_top_end_histories.py", 300),
    ("player histories / Cricbuzz", "fetch_cricbuzz_player_histories.py", 420),
    ("player histories / ESPN", "fetch_espn_player_histories.py", 240),
    ("player histories / OpenCricket", "fetch_opencricket_profiles.py", 420),
    ("player histories / Cricket Australia", "fetch_cricket_australia_histories.py", 600),
    ("player histories / PCB Top End", "fetch_pcb_top_end_histories.py", 300),
    ("player histories / Pavilion T20 Max", "fetch_pavilion_t20_max_histories.py", 480),
    ("player histories / BigBallsData", "fetch_bigballsdata_histories.py", 480),
)

# Google scorecards fill match panels before the longer Google player-history
# sweep, while all evidence still passes the exact-ground and format validators.
GOOGLE_GAP_FILL = (
    ("Google gap-fill / independently validated scorecards", "google_it_bridge.py", 180),
    ("Google gap-fill / player-scoped T20 histories", "fetch_google_player_histories.py", 420),
)

# Optional player-history supplementation only. It runs after Google and all
# independent alternatives; its availability is never a readiness prerequisite.
OPTIONAL_FALLBACK_COLLECTORS = (
    ("optional player-history fallback / ESPN Statsguru", "fetch_espncricinfo_statsguru_direct.py", 480),
)

# This is an evidence audit, not a new history source. It runs after Google
# gap filling; any later optional Statsguru record causes the short-career
# reconciliation gate to fail safely.
SHORT_CAREER_AUDITS = (
    ("short-career audit / AdvanceCricket", "audit_advancecricket_short_careers.py", 180),
)


def _report_is_ready():
    """Persist the latest player ledger, then stop collection only on full validation."""
    ledger = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "update_player_history_ledger.py")],
        cwd=ROOT, capture_output=True, text=True, timeout=60, check=False,
    )
    if ledger.returncode:
        print("Readiness checkpoint: player-history ledger is not yet valid; continuing.", flush=True)
        if getattr(ledger, "stdout", ""):
            print(getattr(ledger, "stdout", "")[-1500:], flush=True)
        if getattr(ledger, "stderr", ""):
            print(getattr(ledger, "stderr", "")[-1500:], flush=True)
        return False
    check = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate_squad_preview.py")],
        cwd=ROOT, capture_output=True, text=True, timeout=60, check=False,
    )
    if check.returncode == 0:
        print("EARLY STOP: complete published-squad report passed every readiness gate.", flush=True)
        if getattr(check, "stdout", ""):
            print(getattr(check, "stdout", "").strip(), flush=True)
        return True
    detail = (getattr(check, "stdout", "") or getattr(check, "stderr", "") or "required report data is still incomplete").strip().splitlines()
    print("Readiness checkpoint: still collecting; " + (detail[-1] if detail else "validation pending"), flush=True)
    return False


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
        try:
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / script)],
                cwd=ROOT, env=run_env,
                timeout=min(cap, max(1, int(remaining - reserve_seconds))),
                check=False,
            )
        except subprocess.TimeoutExpired:
            failures.append((label, script, "timeout"))
            print(f"WARNING: {label} timed out; continuing.", flush=True)
            continue
        if result.returncode:
            failures.append((label, script, f"exit {result.returncode}"))
            print(f"WARNING: {label} failed ({result.returncode}); continuing.", flush=True)
        else:
            print(f"OK: {label} completed.", flush=True)
        # Each provider writes verified evidence directly. Refresh the ledger
        # and validate the complete report now; do not run later providers once
        # every required section and published-squad history is already ready.
        if _report_is_ready():
            return True
    return False


def run_collectors():
    deadline = time.monotonic() + TOTAL_BUDGET_SECONDS
    failures = []
    env = os.environ.copy()
    for _, script, _ in PRIMARY_COLLECTORS:
        if script == "fetch_opencricket_profiles.py":
            env["OPENCRICKET_MAX_PLAYERS"] = "40"
        elif script == "fetch_opencricket_research.py":
            env["OPENCRICKET_MAX_DETAILS"] = "20"
        elif script == "fetch_bigballsdata_histories.py":
            env["BIGBALLSDATA_MAX_MATCHES"] = "120"

    ready = _report_is_ready()
    if not ready:
        ready = _run_group(
            PRIMARY_COLLECTORS, deadline=deadline, failures=failures, env=env,
            reserve_seconds=GOOGLE_RESERVE_SECONDS,
            label_prefix="INDEPENDENT COLLECTOR: ",
        )
    if not ready:
        ready = _run_group(
            GOOGLE_GAP_FILL, deadline=deadline, failures=failures,
            label_prefix="GOOGLE GAP-FILL: ",
        )
    if not ready:
        ready = _run_group(
            GOOGLE_DOMAIN_RESEARCH, deadline=deadline, failures=failures,
            label_prefix="GOOGLE DOMAIN RESEARCH: ",
        )
    if not ready:
        ready = _run_group(
            SHORT_CAREER_AUDITS, deadline=deadline, failures=failures,
            label_prefix="POST-COLLECTION AUDIT: ",
        )
    if not ready:
        _run_group(
            OPTIONAL_FALLBACK_COLLECTORS, deadline=deadline, failures=failures,
            label_prefix="OPTIONAL FALLBACK (AFTER GOOGLE): ",
        )

    print()
    print("=== INDEPENDENT SECTION COLLECTOR SUMMARY ===")
    planned = len(PRIMARY_COLLECTORS) + len(GOOGLE_GAP_FILL) + len(GOOGLE_DOMAIN_RESEARCH) + len(OPTIONAL_FALLBACK_COLLECTORS) + len(SHORT_CAREER_AUDITS)
    print(f"Collectors planned: {planned}; failures/skips: {len(failures)}")
    for label, script, reason in failures:
        print(f"- {label} ({script}): {reason}")
    # Failures are isolated; the strict section completeness gate controls report readiness.
    return 0


if __name__ == "__main__":
    raise SystemExit(run_collectors())
