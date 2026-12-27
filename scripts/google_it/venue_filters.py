"""GOOGLE IT-local exact-ground and innings-length filters."""
import re

from scripts.google_it.venue_names import canonical_ground

ALLOWED_FORMATS = {"T20", "T20I", "IT20"}


def is_exact_ground_t20(item, venue, gender=None):
    fmt = str(item.get("format") or "").strip().upper()
    row_venue = canonical_ground(item.get("venue"))
    target_ground = canonical_ground(venue)
    if target_ground == "optus stadium":
        target_ground = "perth stadium"
    if fmt not in ALLOWED_FORMATS or not target_ground or target_ground not in row_venue:
        return False
    row_gender = str(item.get("gender") or "").casefold()
    if row_gender in {"mixed", "unknown", ""}:
        return False
    source = str(item.get("source_url") or item.get("source") or "").casefold()
    if "fenstats.in" in source and item.get("gender_evidence") != row_gender:
        return False
    return row_gender in {"male", "female"} and (gender is None or row_gender == gender)


def innings_within_t20_limit(score):
    """Reject scorecards where either innings exceeded 20 overs."""
    parts = str(score or "").split(" vs ")
    if len(parts) != 2:
        return False
    for part in parts:
        match = re.search(r"\((\d+)\.(\d)\)", part)
        if not match:
            return False
        legal_balls = int(match.group(1)) * 6 + int(match.group(2))
        if legal_balls > 120:
            return False
    return True
