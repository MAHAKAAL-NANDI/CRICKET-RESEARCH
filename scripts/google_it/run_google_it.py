#!/usr/bin/env python3
"""Run the copied GOOGLE IT collectors against GOOGLE IT-only storage."""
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


def main() -> int:
    if not FIXTURE.is_file():
        print(json.dumps({"status": "missing_google_it_fixture", "path": str(FIXTURE)}))
        return 2
    if not RESEARCH.is_file():
        print(json.dumps({"status": "missing_google_it_research", "path": str(RESEARCH)}))
        return 2

    from scripts.google_it.google_scorecard_bridge import run_bridge

    bridge = run_bridge(FIXTURE, RESEARCH, CACHE)
    print(json.dumps({"collector": "google_scorecard_bridge", **bridge}, sort_keys=True))

    env = os.environ.copy()
    env["GOOGLE_IT_RESEARCH_PATH"] = str(RESEARCH)
    player = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "google_it" / "fetch_espncricinfo_statsguru_direct.py")],
        cwd=ROOT, env=env, check=False,
    )
    print(json.dumps({
        "collector": "google_player_history_statsguru",
        "exit_code": player.returncode,
    }, sort_keys=True))

    # The copied PrimeCaptain aggregate discovery module is intentionally not
    # run here: its rows are aggregate summaries, not scorecard-reconciled
    # evidence and therefore cannot satisfy the strict venue sample gate.
    return 0 if bridge.get("exit_code") == 0 and player.returncode == 0 and squad.returncode == 0 and acceptance.get("status") == "complete_verified" else 1


if __name__ == "__main__":
    raise SystemExit(main())
