"""Shared cricket scorecard metric parsers."""
import re


def overs_to_legal_balls(value):
    """Convert cricket overs notation (e.g. 3.4) to legal balls; malformed values return 0."""
    raw = str(value or "0").strip()
    match = re.fullmatch(r"(\\d+)(?:\\.(\\d))?", raw)
    if not match:
        return 0
    completed_overs = int(match.group(1))
    balls_in_partial_over = int(match.group(2) or 0)
    if balls_in_partial_over > 5:
        return 0
    return completed_overs * 6 + balls_in_partial_over
