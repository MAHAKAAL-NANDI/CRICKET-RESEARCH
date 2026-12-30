"""Canonical report role grouping; unknown or unverified labels fail closed.""" 
import re


def normalize_player_role(role, verified=False):
    """Map only explicitly verified roles into report groups."""
    if verified is not True:
        return "Role unverified"
    normalized = re.sub(r"[^a-z]+", " ", str(role or "").casefold()).strip()
    if any(term in normalized for term in ("all round", "allround")):
        return "All rounder"
    if any(term in normalized for term in ("bowl", "spinner", "pace", "fast bowler")):
        return "Bowler"
    if any(term in normalized for term in ("bat", "batter", "batsman", "opening", "keeper", "wicketkeeper")):
        return "Batsman"
    return "Role unverified"
