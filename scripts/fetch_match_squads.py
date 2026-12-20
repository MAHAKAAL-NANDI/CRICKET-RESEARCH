#!/usr/bin/env python3
"""Validate and normalize sourced published squads for the current target fixture.

This step deliberately does not fetch or invent squad names. It uses the fixture-
specific roster already populated by the independent squad collector and verifies
that both teams, source URLs, and player lists match the current target fixture.
Official playing XI confirmation remains a separate gate.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    expected = [str(match.get("team_1") or "").strip(), str(match.get("team_2") or "").strip()]
    date = str(match.get("date") or "").strip()
    if not all(expected) or not date:
        raise SystemExit("Squad population blocked: target fixture is missing team names or date.")

    fixture_key = "|".join(expected + [date])
    source_record = data.get("squad_source") or {}
    source = str(source_record.get("source") or "").strip()
    secondary = str(source_record.get("secondary_source") or "").strip()
    prior_key = str(source_record.get("fixture_key") or "").strip()
    status = str(source_record.get("status") or "").strip()

    if prior_key != fixture_key:
        raise SystemExit(
            "Squad population blocked: sourced squad data belongs to a different fixture "
            f"(saved={prior_key!r}, target={fixture_key!r})."
        )
    if not source.startswith("https://") or not secondary.startswith("https://"):
        raise SystemExit("Squad population blocked: both primary and secondary HTTPS sources are required.")
    if status not in {"published_squad", "published_match_squads"}:
        raise SystemExit(f"Squad population blocked: unsupported squad-source status {status!r}.")

    teams = data.get("teams") or []
    if len(teams) != 2 or [str(team.get("name") or "").strip() for team in teams] != expected:
        raise SystemExit("Squad population blocked: team roster records do not match the current target fixture.")

    for team in teams:
        players = [str(player.get("name") or "").strip() for player in team.get("players", [])]
        players = [name for name in players if name]
        if not 11 <= len(players) <= 18 or len({name.casefold() for name in players}) != len(players):
            raise SystemExit(
                f"Squad population blocked: {team.get('name')} needs 11–18 distinct published squad names; "
                f"found {len(players)}."
            )
        player_sources = {
            str(player.get("squad_source") or team.get("squad_source") or source).strip()
            for player in team.get("players", [])
        }
        if any(not item.startswith("https://") for item in player_sources):
            raise SystemExit(f"Squad population blocked: {team.get('name')} has an invalid player source.")
        team["squad_source"] = source
        team["squad_checked_at"] = datetime.now(timezone.utc).isoformat()

    data["squad_source"] = {
        **source_record,
        "source": source,
        "secondary_source": secondary,
        "status": "published_match_squads",
        "fixture_key": fixture_key,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "note": "Fixture-matched published squad lists validated from the recorded primary and secondary sources; these are not official playing XI.",
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Validated fixture-matched published squads for both teams. This is not an official XI confirmation.")


if __name__ == "__main__":
    main()
