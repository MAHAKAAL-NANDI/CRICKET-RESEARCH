"""Fail-closed end-to-end report acceptance gate for GOOGLE IT."""
from __future__ import annotations

from .contracts import VENUE_METRIC_KEYS

def evaluate_report(research: dict, fixture: dict) -> dict:
    target = fixture.get("target_match") or {}
    teams = [str(target.get("team_1") or ""), str(target.get("team_2") or "")]
    statuses = {}
    def rows_count(value):
        return len(value) if isinstance(value, list) else 0
    h2h = research.get("h2h_last_5") or []
    statuses["h2h_last_5"] = rows_count(h2h) >= 5 and all(_verified_row(r) for r in h2h[:5])
    forms = research.get("team_last_5") or {}
    statuses["team_a_form_last_5"] = len(forms.get(teams[0], [])) >= 5 and all(_verified_row(r) for r in forms.get(teams[0], [])[:5]) if teams[0] else False
    statuses["team_b_form_last_5"] = len(forms.get(teams[1], [])) >= 5 and all(_verified_row(r) for r in forms.get(teams[1], [])[:5]) if teams[1] else False
    venue = research.get("venue_last_10_matches") or []
    statuses["venue_last_10"] = len(venue) >= 10 and all(_verified_row(r) for r in venue[:10])
    metrics = research.get("ground_stats") or {}
    statuses["venue_metrics"] = all(_is_numeric(metrics.get(key)) for key in VENUE_METRIC_KEYS)
    same = research.get("same_ground_last_5") or {}
    by_team = same.get("by_team") or {}
    statuses["team_a_same_ground_last_5"] = len(by_team.get(teams[0], [])) >= 5 and all(_verified_row(r) for r in by_team.get(teams[0], [])[:5]) if teams[0] else False
    statuses["team_b_same_ground_last_5"] = len(by_team.get(teams[1], [])) >= 5 and all(_verified_row(r) for r in by_team.get(teams[1], [])[:5]) if teams[1] else False
    squads = research.get("published_squads") or {}
    statuses["published_squads"] = all(
        isinstance(squads.get(team), dict) and squads[team].get("verified") is True
        and isinstance(squads[team].get("players"), list) and len(squads[team]["players"]) >= 11
        for team in teams if team
    ) and len(teams) == 2 and all(teams)
    player_histories = research.get("player_histories") or {}
    expected_players = []
    if statuses["published_squads"]:
        expected_players = [player for team in teams for player in squads[team]["players"]]
    statuses["player_histories"] = bool(expected_players) and all(
        _player_history_complete(player_histories, player) for player in expected_players
    )
    missing = [key for key, value in statuses.items() if value is not True]
    return {
        "status": "complete_verified" if not missing else "incomplete",
        "section_status": statuses,
        "missing_sections": missing,
        "telegram_allowed": False,
    }

def _verified_row(row):
    if not isinstance(row, dict):
        return False
    source = str(row.get("source_url") or row.get("source") or "")
    return row.get("verified") is True and source.startswith("https://") and bool(row.get("date"))

def _is_numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)

def _player_history_complete(records, player):
    if not isinstance(records, dict):
        return False
    key = str(player.get("name") if isinstance(player, dict) else player)
    item = records.get(key)
    if not isinstance(item, dict) or item.get("verified") is not True:
        return False
    batting = item.get("batting")
    bowling = item.get("bowling")
    # "no appearances" is acceptable only when evidenced and explicitly recorded.
    return _history_side_complete(batting) and _history_side_complete(bowling)

def _history_side_complete(side):
    if not isinstance(side, dict) or side.get("verified") is not True:
        return False
    if side.get("status") == "no_appearances":
        return bool(str(side.get("source_url") or "").startswith("https://") and side.get("evidence"))
    return isinstance(side.get("records"), list) and bool(side.get("source_url", "").startswith("https://"))
