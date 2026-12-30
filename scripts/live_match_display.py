"""Build a fixture-bound, source-backed live batting/bowling display.

Only explicit provider flags are treated as current. Expected players are shown
only when the scorecard explicitly identifies the next batter/bowler; no role,
batting-order, or bowling-rotation guesses are made.
"""
import re


def _norm(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def _truthy(value):
    return value is True or str(value or "").strip().casefold() in {"true", "1", "yes", "y"}


def _rows(value):
    if isinstance(value, list):
        return [row for row in value if isinstance(row, dict)]
    if isinstance(value, dict):
        return [row for row in value.values() if isinstance(row, dict)]
    return []


def _name(row, keys):
    for key in keys:
        value = row.get(key)
        if value:
            return str(value).strip()
    return ""


def extract_live_display(scorecard, research, source):
    """Return current pair/bowler and explicitly identified next players."""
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
        names = { _norm(p.get("name")): str(p.get("name")) for p in team.get("players") or [] if p.get("name") }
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
    batting_team_name = str(batting.get("batTeamName") or batting.get("batTeamShortName") or "").strip()
    batting_key = _norm(batting_team_name)
    if batting_key not in expected_teams:
        return {}
    bowling_key = next(iter(expected_teams - {batting_key}))
    team_display_names = {_norm(t.get("name")): str(t.get("name")) for t in research.get("teams") or []}

    batters = _rows(batting.get("batsmenData"))
    active = []
    next_batter = ""
    for row in batters:
        name = _name(row, ("batName", "name", "playerName"))
        key = _norm(name)
        if not key or key not in registered[batting_key]:
            continue
        canonical_name = registered[batting_key][key]
        status = str(row.get("status") or row.get("batStatus") or "").strip().casefold()
        if _truthy(row.get("isBatting")) or _truthy(row.get("isStriker")) or _truthy(row.get("isNonStriker")) or status in {"batting", "striker", "non striker", "non-striker"}:
            if canonical_name not in active:
                active.append(canonical_name)
        elif not next_batter and (
            _truthy(row.get("isYetToBat")) or status in {"did not bat", "dnb", "yet to bat", "not batted"}
        ):
            next_batter = canonical_name

    bowling = innings.get("bowlTeamDetails") or {}
    bowlers = _rows(bowling.get("bowlersData"))
    current_bowler = ""
    for row in bowlers:
        name = _name(row, ("bowlName", "bowlerName", "name", "playerName"))
        key = _norm(name)
        status = str(row.get("status") or "").strip().casefold()
        if key in registered[bowling_key] and (
            _truthy(row.get("isBowling")) or _truthy(row.get("isCurrentBowler")) or status in {"bowling", "current"}
        ):
            current_bowler = registered[bowling_key][key]
            break

    def explicit_next(keys):
        for container in (innings, scorecard):
            for key in keys:
                value = container.get(key) if isinstance(container, dict) else None
                if isinstance(value, dict):
                    value = _name(value, ("name", "playerName", "batName", "bowlName"))
                if isinstance(value, str) and value.strip():
                    candidate = value.strip()
                    if _norm(candidate) in registered[bowling_key] | registered[batting_key]:
                        return registered[bowling_key].get(_norm(candidate), registered[batting_key].get(_norm(candidate), ""))
        return ""

    next_batter = next_batter or explicit_next(("nextBatter", "next_batter", "upcomingBatter"))
    next_bowler = explicit_next(("nextBowler", "next_bowler", "upcomingBowler"))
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
        "source": str(source or "live scorecard"),
    }
