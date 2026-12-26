#!/usr/bin/env python3
"""Run bounded section-targeted fallback collection through the canonical Sources Hub.

The workflow's primary collectors run first. This runner audits their outputs,
then makes at most two bounded supplement rounds for still-missing sections.
It never fabricates data or relaxes report/XI/Telegram readiness gates.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATUS = ROOT / "output" / "section_research_status.json"
PYTHON = sys.executable
MAX_ROUNDS = max(1, min(int(os.getenv("SECTION_RESEARCH_MAX_ROUNDS", "2")), 3))

# These are existing repository collectors, not new/unverified providers.
# A collector can serve several panels; the hub is rebuilt after each round so
# records are reusable across section contracts.
COLLECTORS = {
    "match_panels": [
        ("scripts/fetch_cricsheet_histories.py", 900),
        ("scripts/fetch_opencricket_research.py", 360),
        ("scripts/fetch_team_last_5_cricsheet.py", 300),
    ],
    "venue_panels": [
        ("scripts/fetch_fenstats_venue.py", 300),
        ("scripts/fetch_google_discovered_venue.py", 300),
        ("scripts/calculate_venue_sample_stats.py", 300),
    ],
    "player_histories": [
        ("scripts/fetch_cricsheet_histories.py", 900),
        ("scripts/fetch_cricbuzz_player_histories.py", 180),
        ("scripts/fetch_opencricket_profiles.py", 120),
        ("scripts/fetch_cricket_australia_histories.py", 480),
        ("scripts/fetch_pcb_top_end_histories.py", 300),
        ("scripts/fetch_pavilion_t20_max_histories.py", 480),
        ("scripts/fetch_bigballsdata_histories.py", 300),
    ],
    "squads": [("scripts/fetch_match_squads.py", 180)],
    "official_playing_xi": [("scripts/poll_official_xi.py", 60)],
}

SECTION_GROUPS = {
    "h2h_last_5": ("match_panels",),
    "team_form_last_5": ("match_panels",),
    "venue_last_10": ("venue_panels", "match_panels"),
    "same_ground_each_team_last_5": ("venue_panels", "match_panels"),
    "player_histories": ("player_histories",),
    "squads": ("squads",),
    # XI collection is checked once in this bounded fallback run; the dedicated
    # five-minute watcher is responsible for ongoing polling until declaration.
    "official_playing_xi": ("official_playing_xi",),
}

def run(command, timeout):
    print(f"\n[section-research] Running {command}", flush=True)
    try:
        result = subprocess.run([PYTHON, command], cwd=ROOT, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        print(f"::warning::Section fallback collector timed out: {command}", flush=True)
        return False
    if result.returncode:
        print(f"::warning::Section fallback collector failed ({result.returncode}): {command}", flush=True)
        return False
    return True

def load_status():
    if not STATUS.exists():
        raise RuntimeError(f"Section audit did not produce {STATUS}")
    return json.loads(STATUS.read_text(encoding="utf-8"))

def main():
    run("scripts/source_hub.py", 180)
    run("scripts/section_research_engines.py", 120)
    status = load_status()
    executed = set()
    for round_number in range(1, MAX_ROUNDS + 1):
        missing = [row["section"] for row in status.get("sections", [])
                   if not row.get("complete")]
        if not missing:
            print(f"[section-research] All audit contracts complete after round {round_number - 1}.")
            return 0
        groups = []
        for section in missing:
            for group in SECTION_GROUPS.get(section, ()):
                if group not in groups:
                    groups.append(group)
        # Do not endlessly rerun expensive collectors in the same job. Each
        # collector is attempted at most once here; primary workflow already ran.
        todo = [(path, timeout) for group in groups for path, timeout in COLLECTORS[group]
                if path not in executed]
        if not todo:
            break
        print(f"[section-research] fallback round {round_number}; incomplete sections: {', '.join(missing)}", flush=True)
        for path, timeout in todo:
            executed.add(path)
            run(path, timeout)
        run("scripts/source_hub.py", 180)
        run("scripts/section_research_engines.py", 120)
        status = load_status()
    missing = [row["section"] for row in status.get("sections", []) if not row.get("complete")]
    if missing:
        print("::warning::Section data remains incomplete after bounded fallback: " + ", ".join(missing), flush=True)
        print("[section-research] Strict report readiness and Telegram gates remain in force.", flush=True)
    else:
        print("[section-research] All section audit contracts complete.", flush=True)
    # Incomplete factual data should be represented as an explicit audit outcome,
    # not a workflow crash; the downstream readiness validators decide delivery.
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
