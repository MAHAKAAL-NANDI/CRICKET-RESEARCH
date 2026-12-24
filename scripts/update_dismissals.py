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

try:
    from scripts.player_name_aliases import canonical_player_name
except ImportError:  # Support direct execution from the scripts directory.
    from player_name_aliases import canonical_player_name

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "data" / "research.json"


def norm(value):
    return " ".join(str(value or "").casefold().split())


# Keep historical exact aliases while sharing the Tom Rogers provider alias.
def canonical(value):
    key = norm(value)
    legacy_aliases = {
        "mitchell marsh": "mitch marsh",
        "macalister wright": "mac wright",
    }
    if key in legacy_aliases:
        key = legacy_aliases[key]
    return canonical_player_name(key)


def collect_confirmed_out(scorecard):
    if str(scorecard.get("match_status", "")).casefold() not in {"live", "in_progress"}:
        raise ValueError("Refusing to apply dismissals unless match_status is live/in_progress.")
    scorecard_teams = scorecard.get("teams", [])
    if not isinstance(scorecard_teams, list) or not scorecard_teams:
        raise ValueError("Refusing to update dismissals from an empty/incomplete scorecard.")
    names = set()
    seen_teams = {norm(team.get("name")) for team in scorecard_teams if team.get("name")}
    expected_teams = {norm(team.get("name")) for team in []}
    for team in scorecard_teams:
        players = team.get("players")
        if not isinstance(players, list) or not players:
            raise ValueError("Refusing to update dismissals: a scorecard team has no player status rows.")
        for player in players:
            if str(player.get("status", "")).casefold() == "out":
                name = canonical(player.get("name"))
                if name:
                    names.add(name)
    return names


def apply_dismissals(research, scorecard, preserve_existing=False):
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
    # Live provider polls are monotonic: a stale later feed must not restore a player already confirmed out.
    previous = {canonical(x) for x in state.get("dismissed_players", []) if canonical(x)}
    effective = (confirmed | previous) if preserve_existing else confirmed
    newly_confirmed = effective - previous
    state["dismissed_players"] = sorted(
        (registered[key] for key in effective if key in registered), key=lambda x: norm(x)
    )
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
