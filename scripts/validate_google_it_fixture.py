#!/usr/bin/env python3
"""Validate that the selected fixture is an eligible men's T20-family match."""
import json
import re
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "data" / "fixture.json"
TIME_RE = re.compile(r"^(?:[01]?\d|2[0-3]):[0-5]\d(?:\s?(?:AM|PM))?(?:\s+(?:IST|UTC|GMT))?$", re.I)
WOMEN_MARKERS = ("women", "woman", "female", "girls", "u19 women", "women's")


def validate_target(target):
    errors = []
    team_1 = str(target.get("team_1") or "").strip()
    team_2 = str(target.get("team_2") or "").strip()
    if not team_1 or not team_2 or team_1.casefold() == team_2.casefold():
        errors.append("fixture must identify two different teams")
    try:
        date.fromisoformat(str(target.get("date") or "").strip())
    except ValueError:
        errors.append("fixture date must be a valid ISO date (YYYY-MM-DD)")
    time_text = str(target.get("time") or "").strip()
    if not TIME_RE.fullmatch(time_text):
        errors.append("fixture start time must include a valid HH:MM time and an explicit IST/UTC/GMT zone")
    if not str(target.get("venue") or "").strip():
        errors.append("fixture venue/ground is required")
    format_text = str(target.get("format") or "").upper()
    if "T20" not in format_text or any(token in format_text for token in ("ODI", "TEST", "50 OVER")):
        errors.append("GOOGLE IT accepts only T20, T20I or IT20 fixtures")
    gender = str(target.get("gender") or target.get("match_gender") or "").casefold().strip()
    labels = " ".join((team_1, team_2, str(target.get("competition") or ""))).casefold()
    if any(marker in labels for marker in WOMEN_MARKERS) or gender in {"female", "women", "woman", "girls"}:
        errors.append("GOOGLE IT is restricted to men's cricket; women's fixtures are not eligible")
    elif gender and gender not in {"male", "men", "mens", "men's"}:
        errors.append("fixture gender must be explicitly men's/male or inferable from non-women team and competition labels")
    return errors


def main():
    try:
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"GOOGLE IT fixture check failed: cannot read fixture.json: {exc}")
    target = fixture.get("target_match") or {}
    errors = validate_target(target)
    if errors:
        raise SystemExit("GOOGLE IT fixture check failed: " + "; ".join(errors))
    print("GOOGLE IT fixture verified: men's T20-family, exact teams/date/time/venue present.")


if __name__ == "__main__":
    main()
