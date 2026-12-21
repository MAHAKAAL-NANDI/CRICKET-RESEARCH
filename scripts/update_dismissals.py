#!/usr/bin/env python3
"""Apply confirmed dismissals from a normalized live scorecard to research.json.

Input contract:
{
  "match_status": "live",
  "source": "provider/scorecard identifier",
  "teams": [{"name": "Team", "players": [{"name": "Player", "status": "out"}]}]
}
Only status="out" is treated as a confirmed dismissal. Names must match the
registered XI exactly after case/whitespace normalization. No fuzzy matching.
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "data" / "research.json"


def norm(value):
    return " ".join(str(value or "").casefold().split())


# Cricbuzz may expand a commonly shortened player name in live scorecards.
# This narrowly scoped canonical alias avoids fuzzy matching.
ALIASES = {
    "mitchell marsh": "mitch marsh",
    # Cricbuzz scorecards sometimes expand Mac Wright to his registered full name.
    "macalister wright": "mac wright",
}

def canonical(value):
    key = norm(value)
    return ALIASES.get(key, key)


def collect_confirmed_out(scorecard):
    if str(scorecard.get("match_status", "")).casefold() not in {"live", "in_progress"}:
        raise ValueError("Refusing to apply dismissals unless match_status is live/in_progress.")
    names = set()
    for team in scorecard.get("teams", []):
        for player in team.get("players", []):
            if str(player.get("status", "")).casefold() == "out":
                name = canonical(player.get("name"))
                if name:
                    names.add(name)
    if not names:
        return set()
    return names


def apply_dismissals(research, scorecard):
    confirmed = collect_confirmed_out(scorecard)
    registered = {}
    for team in research.get("teams", []):
        for player in team.get("players", []):
            key = canonical(player.get("name"))
            if key:
                registered.setdefault(key, player.get("name"))
    unknown = sorted(name for name in confirmed if name not in registered)
    if unknown:
        raise ValueError("Dismissed names not found in the registered playing XI: " + ", ".join(unknown))
    state = research.setdefault("live_state", {})
    existing = {canonical(x): x for x in state.get("dismissed_players", []) if canonical(x)}
    newly_confirmed = confirmed - set(existing)
    if not newly_confirmed:
        return []
    for key in newly_confirmed:
        existing[key] = registered[key]
    state["dismissed_players"] = sorted(existing.values(), key=lambda x: norm(x))
    state["last_updated"] = datetime.now(timezone.utc).isoformat()
    state["source"] = scorecard.get("source") or "normalized live scorecard"
    return sorted(registered[k] for k in newly_confirmed)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scorecard", required=True, help="Path to normalized live scorecard JSON")
    args = parser.parse_args()
    scorecard = json.loads(Path(args.scorecard).read_text(encoding="utf-8"))
    research = json.loads(RESEARCH.read_text(encoding="utf-8"))
    newly_confirmed = apply_dismissals(research, scorecard)
    RESEARCH.write_text(json.dumps(research, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"newly_confirmed_dismissals": newly_confirmed,
                      "active_list_excludes": research["live_state"]["dismissed_players"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
