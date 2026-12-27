"""Consistent parsing of fixture kickoff timestamps across report builders."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo


def parse_fixture_kickoff(match):
    date_text = str(match.get("date") or "").strip()
    time_text = str(match.get("time") or "00:00").strip().upper()
    tz = ZoneInfo("Asia/Kolkata")
    if time_text.endswith(" UTC"):
        time_text = time_text[:-4].strip()
        tz = timezone.utc
    elif time_text.endswith(" IST"):
        time_text = time_text[:-4].strip()
    if time_text.endswith((" AM", " PM")):
        parsed = datetime.strptime(date_text + " " + time_text, "%Y-%m-%d %I:%M %p")
    else:
        parsed = datetime.strptime(date_text + " " + time_text, "%Y-%m-%d %H:%M")
    return parsed.replace(tzinfo=tz)
