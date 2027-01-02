#!/usr/bin/env python3
"""Validate only the published-squad player-history section for the active fixture."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.history_verification import verified_records
from scripts.update_player_history_ledger import validate_player_history_ledger
from scripts.validate_research_ready import fixture_gender, validate_player_history_coverage


def main():
    if not DATA.is_file():
        raise SystemExit("Player-history validation blocked: data/research.json is missing.")
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    target_date = str(match.get("date") or "")
    if not target_date:
        raise SystemExit("Player-history validation blocked: fixture date is missing.")
    gender = fixture_gender(match)
    teams = data.get("teams") or []
    if len(teams) != 2:
        raise SystemExit("Player-history validation blocked: expected exactly two fixture teams.")

    rows = []
    for team in teams:
        team_name = str(team.get("name") or "Unknown team")
        players = team.get("players") or []
        for player in players:
            name = str(player.get("name") or "").strip()
            if not name:
                rows.append((team_name, "<missing player name>", 0, "INCOMPLETE", "player name is blank"))
                continue
            verified = verified_records(
                player.get("recent_matches") or [], name,
                before_date=target_date, target_gender=gender,
            )
            valid, reason = validate_player_history_coverage(player, gender)
            status = str(player.get("history_status") or "")
            if valid and len(verified) == 10 and status == "complete_last_10":
                state = "COMPLETE"
            elif valid and status in {"complete_career_under_10", "no_prior_appearances_confirmed"}:
                state = "AUDITED_SHORT_CAREER"
            else:
                state = "INCOMPLETE"
                if not reason:
                    reason = f"{len(verified)}/10 shared-evidence-verified T20-family records; status={status or 'missing'}"
            rows.append((team_name, name, len(verified), state, reason))

    print("PLAYER HISTORY RECOVERY — FIXTURE " + str(match.get("team_1")) + " vs " + str(match.get("team_2")))
    print("Date: " + target_date + " | Gender: " + gender)
    for team, name, count, state, reason in rows:
        suffix = (" — " + str(reason)) if state == "INCOMPLETE" else ""
        print(f"{team} | {name} | {count}/10 verified | {state}{suffix}")

    complete = sum(state == "COMPLETE" for _, _, _, state, _ in rows)
    audited = sum(state == "AUDITED_SHORT_CAREER" for _, _, _, state, _ in rows)
    incomplete = sum(state == "INCOMPLETE" for _, _, _, state, _ in rows)
    print(f"SUMMARY: total={len(rows)} complete={complete} audited_short_career={audited} incomplete={incomplete}")
    ledger_ok, ledger_reason = validate_player_history_ledger(data)
    if not ledger_ok:
        print("LEDGER: BLOCKED — " + ledger_reason)
    if not rows or incomplete or not ledger_ok:
        return 1
    print("PLAYER HISTORY SECTION: VERIFIED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
