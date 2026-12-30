"""Build a fixture-bound, source-backed live batting/bowling display.

Current players come from Cricbuzz's live miniscore, not inferred scorecard flags.
Expected players are shown only when the provider explicitly identifies them.
"""
import re


def _norm(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def _rows(value):
    if isinstance(value, list):
        return [row for row in value if isinstance(row, dict)]
    if isinstance(value, dict):
        return [row for row in value.values() if isinstance(row, dict)]
    return []


def _name(value):
    if isinstance(value, dict):
        value = value.get("name") or value.get("playerName") or value.get("batName") or value.get("bowlName")
    return str(value or "").strip()


def extract_live_display(scorecard, research, source, live_payload=None):
    """Return current pair/bowler and explicitly identified next players."""
    if not isinstance(scorecard, dict) or not isinstance(research, dict):
        return {}
    innings_list = scorecard.get("scoreCard") or scorecard.get("scorecard") or []
    if isinstance(innings_list, dict):
        innings_list = innings_list.get("scoreCard") or innings_list.get("inningsScoreList") or []
    if not isinstance(innings_list, list):
        return {}

    target = research.get("target_match") or {}
    expected_teams = {_norm(target.get("team_1")), _norm(target.get("team_2"))}
    if len(expected_teams) != 2 or "" in expected_teams:
        return {}

    xi = research.get("official_playing_xi") or {}
    expected_match_key = "|".join(str(target.get(key) or "") for key in ("team_1", "team_2", "date"))
    if str(xi.get("status") or "").casefold() != "confirmed" or xi.get("target_match_key") != expected_match_key:
        return {}
    xi_teams = xi.get("teams") or {}
    registered = {}
    for team in research.get("teams") or []:
        team_name = str(team.get("name") or "")
        names = {_norm(p.get("name")): str(p.get("name")) for p in team.get("players") or [] if isinstance(p, dict) and p.get("name")}
        xi_names = {_norm(n) for n in xi_teams.get(team_name, [])}
        if len(names) == 11 and len(xi_names) == 11 and set(names) == xi_names:
            registered[_norm(team_name)] = names
    if set(registered) != expected_teams:
        return {}

    innings = next((item for item in reversed(innings_list)
                    if isinstance(item, dict) and isinstance(item.get("batTeamDetails"), dict)), None)
    if not innings:
        return {}
    batting = innings.get("batTeamDetails") or {}
    batting_team_name = str(batting.get("batTeamName") or "").strip()
    batting_key = _norm(batting_team_name)
    if batting_key not in expected_teams:
        return {}
    bowling_key = next(iter(expected_teams - {batting_key}))
    team_display_names = {_norm(t.get("name")): str(t.get("name")) for t in research.get("teams") or []}

    # Cricbuzz's /comm/{matchId} miniscore is the authoritative live snapshot:
    # batsmanStriker, batsmanNonStriker and bowlerStriker are the displayed
    # current players. Do not try to infer them from cumulative scorecard rows.
    miniscore = (live_payload or {}).get("miniscore") or {}
    if not isinstance(miniscore, dict):
        miniscore = {}
    dismissed_names = {
        _norm(name) for name in ((research.get("live_state") or {}).get("dismissed_players") or [])
        if _norm(name)
    }
    active = []
    for key in ("batsmanStriker", "batsmanNonStriker"):
        name = _name(miniscore.get(key))
        normalized = _norm(name)
        if normalized and normalized not in dismissed_names and normalized in registered[batting_key]:
            canonical = registered[batting_key][normalized]
            if canonical not in active:
                active.append(canonical)
    current_bowler = ""
    bowler_name = _name(miniscore.get("bowlerStriker"))
    if _norm(bowler_name) in registered[bowling_key]:
        current_bowler = registered[bowling_key][_norm(bowler_name)]

    batters = _rows(batting.get("batsmenData"))
    next_batter = ""
    for row in batters:
        name = _name(row.get("batName") or row.get("name") or row.get("playerName"))
        key = _norm(name)
        status = str(row.get("status") or row.get("batStatus") or "").strip().casefold()
        if key in registered[batting_key] and (
            str(row.get("isYetToBat") or "").casefold() in {"true", "1", "yes"}
            or status in {"did not bat", "dnb", "yet to bat", "not batted"}
        ):
            next_batter = registered[batting_key][key]
            break

    # Some Cricbuzz scorecards omit a DNB status but include all 11 players
    # in batting order. Only in that complete-XI case, the first non-active
    # row with zero runs, zero balls and no dismissal is the next unstarted
    # batter. If the full XI/order is absent, leave the field unconfirmed.
    if not next_batter:
        ordered_names = [
            _norm(_name(row.get("batName") or row.get("name") or row.get("playerName")))
            for row in batters
        ]
        listed_xi = {name for name in ordered_names if name in registered[batting_key]}
        if listed_xi == set(registered[batting_key]) and len(ordered_names) >= 11:
            for row, key in zip(batters, ordered_names):
                if not key or key not in registered[batting_key] or registered[batting_key][key] in active:
                    continue
                dismissal = str(row.get("outDesc") or row.get("dismissal") or "").strip()
                try:
                    balls = int(row.get("balls"))
                    runs = int(row.get("runs"))
                except (TypeError, ValueError):
                    continue
                if not dismissal and balls == 0 and runs == 0:
                    next_batter = registered[batting_key][key]
                    break

    def explicit_next(keys, allowed_team):
        for container in (innings, scorecard, live_payload or {}, miniscore):
            if not isinstance(container, dict):
                continue
            for key in keys:
                candidate = _name(container.get(key))
                normalized = _norm(candidate)
                if normalized and normalized in registered[allowed_team]:
                    return registered[allowed_team][normalized]
        return ""

    next_batter = next_batter or explicit_next(
        ("nextBatter", "next_batter", "upcomingBatter"), batting_key
    )
    next_bowler = explicit_next(
        ("nextBowler", "next_bowler", "upcomingBowler"), bowling_key
    )
    if len(active) > 2:
        return {}
    return {
        "status": "live",
        "batting_team": team_display_names.get(batting_key, batting_team_name),
        "bowling_team": team_display_names.get(bowling_key, ""),
        "current_batters": active,
        "next_expected_batter": next_batter,
        "current_bowler": current_bowler,
        "next_expected_bowler": next_bowler,
        "source": str(source or "Cricbuzz live miniscore"),
    }
