#!/usr/bin/env python3
"""Execute the isolated GOOGLE IT research workflow and its fail-closed gate."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data" / "google_it"
FIXTURE = Path(os.environ.get("GOOGLE_IT_FIXTURE_PATH", DATA_DIR / "fixture.json"))
RESEARCH = Path(os.environ.get("GOOGLE_IT_RESEARCH_PATH", DATA_DIR / "research.json"))
CACHE = Path(os.environ.get("GOOGLE_IT_SCORECARD_CACHE_PATH", DATA_DIR / "scorecard-cache.sqlite"))

def _run_child(label: str, path: Path, env: dict) -> int:
    result = subprocess.run([sys.executable, str(path)], cwd=ROOT, env=env, check=False)
    print(json.dumps({"collector": label, "exit_code": result.returncode}, sort_keys=True))
    return result.returncode

def main() -> int:
    if not FIXTURE.is_file():
        print(json.dumps({"status": "missing_google_it_fixture", "path": str(FIXTURE)}))
        return 2
    if not RESEARCH.is_file():
        print(json.dumps({"status": "missing_google_it_research", "path": str(RESEARCH)}))
        return 2

    env = os.environ.copy()
    env["GOOGLE_IT_FIXTURE_PATH"] = str(FIXTURE)
    env["GOOGLE_IT_RESEARCH_PATH"] = str(RESEARCH)
    env["GOOGLE_IT_SCORECARD_CACHE_PATH"] = str(CACHE)

    # Run independently targeted Google search rounds for every section first.
    from scripts.google_it.section_search_loops import run_section_search_loops
    search = run_section_search_loops(FIXTURE, RESEARCH)
    print(json.dumps({"collector": "section_specific_google_search", **search}, sort_keys=True))
    if search.get("exit_code") != 0:
        return int(search.get("exit_code", 2))

    from scripts.google_it.google_scorecard_bridge import run_bridge
    bridge = run_bridge(FIXTURE, RESEARCH, CACHE)
    print(json.dumps({"collector": "google_scorecard_bridge", **bridge}, sort_keys=True))

    # Discover published squads before running player-history enrichment. This
    # ordering ensures the history stage sees the latest roster state rather
    # than only a stale/pre-existing player list.
    squad_exit = _run_child(
        "google_published_squads",
        ROOT / "scripts" / "google_it" / "published_squad_collector.py",
        env,
    )
    player_exit = _run_child(
        "google_player_history_statsguru",
        ROOT / "scripts" / "google_it" / "fetch_espncricinfo_statsguru_direct.py",
        env,
    )

    from scripts.google_it.end_to_end_gate import evaluate_report
    fixture_data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    research_data = json.loads(RESEARCH.read_text(encoding="utf-8"))
    acceptance = evaluate_report(research_data, fixture_data)
    print(json.dumps({"collector": "report_wide_acceptance_gate", **acceptance}, sort_keys=True))

    # Aggregate-only venue summaries are excluded: they cannot prove a validated
    # individual-scorecard ten-match sample. No Telegram send exists in this runner.
    return 0 if (
        bridge.get("exit_code") == 0
        and player_exit == 0
        and squad_exit == 0
        and acceptance.get("status") == "complete_verified"
        and acceptance.get("telegram_allowed") is False
    ) else 1

if __name__ == "__main__":
    raise SystemExit(main())
