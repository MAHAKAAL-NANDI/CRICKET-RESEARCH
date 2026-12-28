"""Strict eligibility helpers for direct report-section evidence."""
import re
from datetime import date


def is_completed_match_before_target(record, target_date):
    """Exclude scheduled/undated rows; accept completed scorecards before fixture day."""
    try:
        record_day = date.fromisoformat(str(record.get("date") or "")[:10])
        target_day = date.fromisoformat(str(target_date or "")[:10])
    except (ValueError, TypeError):
        return False
    if record_day >= target_day:
        return False
    teams = str(record.get("teams") or "").lower().split(" vs ")
    scores = str(record.get("score") or "").lower().split(" vs ")
    if len(teams) != 2 or not all(team.strip() for team in teams):
        return False
    if len(scores) != 2 or not all(part.lstrip()[:1].isdigit() for part in scores):
        return False
    result = " ".join(str(record.get("result") or "").casefold().split())
    if not result or result in {"scheduled", "upcoming", "fixture", "not started", "yet to begin", "live", "in progress"}:
        return False
    return True


def is_completed_team_form_before_target(record, target_date):
    """Team-form gate: prior date, opponent, separate scores and completed result."""
    try:
        record_day = date.fromisoformat(str(record.get("date") or "")[:10])
        target_day = date.fromisoformat(str(target_date or "")[:10])
    except (ValueError, TypeError):
        return False
    if record_day >= target_day or not str(record.get("opponent") or "").strip():
        return False
    own_score = str(record.get("score") or "").strip()
    opponent_score = str(record.get("opponent_score") or "").strip()
    if not own_score or not opponent_score:
        return False
    if not re.match(r"^\\d", own_score) or not re.match(r"^\\d", opponent_score):
        return False
    result = " ".join(str(record.get("result") or "").casefold().split())
    if not result or result in {"scheduled", "upcoming", "fixture", "not started", "yet to begin", "live", "in progress", "—", "-"}:
        return False
    return True
