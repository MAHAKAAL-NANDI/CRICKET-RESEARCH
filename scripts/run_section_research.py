#!/usr/bin/env python3
"""Run independent report-section collectors against one shared Sources Hub.

Legacy adapters write to data/research.json, so they are deliberately serialized
to prevent lost updates. Each section has its own ordered provider list. After
each provider the canonical hub is rebuilt and that section's contract is
rechecked. A section stops only when complete or its configured providers are
exhausted; one failed provider never prevents later providers from running.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATUS = ROOT / "output" / "section_research_status.json"
PYTHON = sys.executable

# Each section owns an explicit source-search plan. Providers listed here are
# existing repository adapters; candidate-only registry entries are not treated
# as usable until a real adapter is implemented and tested.
SECTION_ENGINES = {
    "h2h_last_5": [
        ("scripts/fetch_h2h_cricsheet.py", 300),
        ("scripts/fetch_opencricket_research.py", 360),
        ("scripts/fetch_cricsheet_histories.py", 900),
        ("scripts/fetch_official_league_sources.py", 480),
    ],
    "team_form_last_5": [
        ("scripts/fetch_team_last_5_cricsheet.py", 300),
        ("scripts/fetch_opencricket_research.py", 360),
        ("scripts/fetch_cricsheet_histories.py", 900),
        ("scripts/fetch_official_league_sources.py", 480),
    ],
    "venue_last_10": [
        ("scripts/fetch_google_discovered_venue.py", 300),
        ("scripts/fetch_opencricket_research.py", 360),
        ("scripts/fetch_cricsheet_histories.py", 900),
        ("scripts/fetch_official_league_sources.py", 480),
    ],
    "same_ground_each_team_last_5": [
        ("scripts/fetch_google_discovered_venue.py", 300),
        ("scripts/fetch_opencricket_research.py", 360),
        ("scripts/fetch_cricsheet_histories.py", 900),
        ("scripts/fetch_official_league_sources.py", 480),
    ],
    # Fetch the complete published squads before player histories so every
    # listed squad member is included in the history coverage audit.
    "squads": [
        ("scripts/fetch_match_squads.py", 180),
    ],
    "player_histories": [
        ("scripts/fetch_nzc_archive_histories.py", 600),
        ("scripts/fetch_cricsheet_histories.py", 900),
        ("scripts/fetch_espn_player_histories.py", 480),
        ("scripts/fetch_espncricinfo_statsguru_direct.py", 600),
        ("scripts/fetch_cricbuzz_player_histories.py", 180),
        ("scripts/fetch_opencricket_profiles.py", 120),
        ("scripts/fetch_cricket_australia_histories.py", 480),
        ("scripts/fetch_pcb_top_end_histories.py", 300),
        ("scripts/fetch_pavilion_t20_max_histories.py", 480),
        ("scripts/fetch_bigballsdata_histories.py", 300),
        # Google independently searches each remaining squad member for up to 50 rounds.
        ("scripts/fetch_google_player_histories.py", 18000),
    ],
}

def run(command, timeout):
    """Run one adapter; failures are isolated so fallback sources still run."""
    print(f"\n[data-room] Running {command}", flush=True)
    try:
        result = subprocess.run([PYTHON, command], cwd=ROOT, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        print(f"::warning::DATA ROOM source timed out: {command}", flush=True)
        return False
    if result.returncode:
        print(f"::warning::DATA ROOM source failed ({result.returncode}): {command}", flush=True)
        return False
    return True

def rebuild_hub_and_status():
    # Hub construction and contract audit are mandatory orchestration steps.
    # If either fails, stop rather than treating stale hub data as current.
    subprocess.run([PYTHON, "scripts/source_hub.py"], cwd=ROOT, timeout=180, check=True)
    subprocess.run([PYTHON, "scripts/section_research_engines.py"], cwd=ROOT, timeout=120, check=True)
    if not STATUS.exists():
        raise RuntimeError(f"Section audit did not produce {STATUS}")
    return json.loads(STATUS.read_text(encoding="utf-8"))

def main():
    # Build from existing shared data before searching, so prior collectors'
    # verified records can satisfy a section without unnecessary refetching.
    status = rebuild_hub_and_status()
    attempted = set()
    failures = []

    for section, providers in SECTION_ENGINES.items():
        row = next((item for item in status.get("sections", [])
                    if item.get("section") == section), None)
        if row is None:
            raise RuntimeError(f"No completeness contract registered for section: {section}")
        if row.get("complete"):
            print(f"[data-room] {section}: already complete; no collection needed.")
            continue

        print(f"[data-room] {section}: incomplete; trying {len(providers)} configured sources.", flush=True)
        for command, timeout in providers:
            # A shared legacy adapter writes to the common research store. Run it
            # once per workflow to avoid duplicate work and concurrent file writes.
            if command in attempted:
                status = rebuild_hub_and_status()
                row = next(item for item in status["sections"] if item["section"] == section)
                if row.get("complete"):
                    break
                continue

            attempted.add(command)
            if not run(command, timeout):
                failures.append((section, command))
            status = rebuild_hub_and_status()
            row = next(item for item in status["sections"] if item["section"] == section)
            if row.get("complete"):
                print(f"[data-room] {section}: complete after {command}.")
                break
        else:
            print(f"::warning::DATA ROOM exhausted configured sources for {section}; section remains incomplete.", flush=True)

    # Reconcile NZC's official career totals after all fallback sources have
    # had their turn, then aggregate the complete history set.
    if not run("scripts/mark_nzc_archive_career_coverage.py", 120):
        failures.append(("player_histories", "scripts/mark_nzc_archive_career_coverage.py"))

    # Canonical player-history aggregation runs after every configured player
    # source has had its turn. It merges provider-specific scorecard IDs into
    # unique appearances and retains the ten latest eligible T20 records for
    # every member of the full published squads.
    if not run("scripts/aggregate_player_histories.py", 120):
        failures.append(("player_histories", "scripts/aggregate_player_histories.py"))

    # Final status is always rebuilt from the canonical store, never inferred
    # from adapter exit codes. This is the only completion signal.
    status = rebuild_hub_and_status()
    incomplete = [item["section"] for item in status.get("sections", [])
                  if not item.get("complete")]
    print("\n=== DATA ROOM COLLECTION SUMMARY ===")
    print(f"Sections: {len(status.get('sections', []))}; incomplete: {len(incomplete)}; adapter failures: {len(failures)}")
    for section in incomplete:
        print(f"- INCOMPLETE: {section}")
    for section, command in failures:
        print(f"- SOURCE FAILURE: {section} / {command}")
    if status.get("complete") and not failures:
        print("[data-room] All registered section contracts are complete.")
    elif status.get("complete"):
        print("[data-room] All contracts are complete; one or more sources failed but alternatives supplied the required data.")
    else:
        print("[data-room] NOT COMPLETE. Downstream readiness validation must block final report delivery.")
    # Keep factual incompleteness as an explicit state. Strict downstream report
    # readiness remains responsible for blocking final report/Telegram delivery.
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
