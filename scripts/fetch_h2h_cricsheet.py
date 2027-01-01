#!/usr/bin/env python3
"""Collect the five most recent exact-fixture head-to-head scorecards from Cricsheet."""
import io
import json
import re
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

try:
    from fetch_team_last_5_cricsheet import norm, team_norm, parse_match, is_completed_result
except ModuleNotFoundError:
    from scripts.fetch_team_last_5_cricsheet import norm, team_norm, parse_match, is_completed_result
try:
    from venue_names import target_match_gender
except ModuleNotFoundError:
    from scripts.venue_names import target_match_gender

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
ARCHIVE_URL = "https://cricsheet.org/downloads/all_json.zip"


def has_complete_h2h(data):
    """Trust an existing five-match panel only when it is exact, unique and sourced."""
    match = data.get("target_match") or {}
    team_a = str(match.get("team_1") or "").strip()
    team_b = str(match.get("team_2") or "").strip()
    target_date = str(match.get("date") or "")
    if not team_a or not team_b or not target_date:
        return False
    expected = {team_norm(team_a), team_norm(team_b)}
    target_gender = target_match_gender(match)
    target_format = str(match.get("format") or "T20").strip().upper()
    if len(expected) != 2:
        return False
    expected_key = "|".join((team_a, team_b, target_date))
    stored_key = str(data.get("h2h_target_match_key") or "")
    if stored_key and stored_key != expected_key:
        return False

    rows = data.get("h2h_last_5") or []
    if len(rows) < 5:
        return False
    seen = set()
    for row in rows[:5]:
        sides = [team_norm(side) for side in re.split(r"\s+vs\s+", str(row.get("teams") or ""), flags=re.I)]
        scores = re.split(r"\s+vs\s+", str(row.get("score") or ""), maxsplit=1, flags=re.I)
        match_id = str(row.get("match_id") or "").strip()
        source = str(row.get("source_url") or row.get("source") or "")
        if (
            len(sides) != 2 or set(sides) != expected
            or str(row.get("gender") or "").casefold() != target_gender
            or str(row.get("format") or "").strip().upper() != target_format
            or not is_completed_result(str(row.get("result") or ""))
            or not row.get("date") or str(row.get("date")) >= target_date
            or len(scores) != 2 or not all(re.match(r"^\s*\d+", part) for part in scores)
            or not row.get("result") or not source.startswith("https://")
            or not match_id or match_id in seen
        ):
            return False
        seen.add(match_id)
    return len(seen) == 5


def collect_h2h(data, archive_bytes):
    match = data.get("target_match") or {}
    team_a = str(match.get("team_1") or "").strip()
    team_b = str(match.get("team_2") or "").strip()
    target_date = str(match.get("date") or "")
    if not team_a or not team_b or norm(team_a) == norm(team_b) or not target_date:
        raise ValueError("Target fixture teams/date are incomplete or invalid.")

    fmt = str(match.get("format") or "T20").upper()
    try:
        from venue_names import target_match_gender
    except ModuleNotFoundError:
        from scripts.venue_names import target_match_gender
    gender = target_match_gender(match)
    # Reuse the strict Cricsheet format/gender parser used by the team-form collector.
    import fetch_team_last_5_cricsheet as team_form
    team_form.TARGET_FORMAT = fmt
    team_form.TARGET_GENDER = gender

    matches = []
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        for filename in archive.namelist():
            if not filename.lower().endswith(".json"):
                continue
            try:
                payload = json.loads(archive.read(filename).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            parsed = parse_match(payload)
            if (not parsed or parsed["date"] >= target_date
                    or not is_completed_result(payload.get("info") or {})):
                continue
            sides = parsed["teams"]
            actual_a = next((s for s in sides if team_norm(s) == team_norm(team_a)), None)
            actual_b = next((s for s in sides if team_norm(s) == team_norm(team_b)), None)
            if not actual_a or not actual_b:
                continue
            score_a, score_b = parsed["scores"][actual_a], parsed["scores"][actual_b]
            score = (
                f'{score_a["runs"]}/{score_a["wickets"]} ({score_a["overs"]})'
                f' vs {score_b["runs"]}/{score_b["wickets"]} ({score_b["overs"]})'
            )
            matches.append({
                "date": parsed["date"],
                "teams": f"{team_a} vs {team_b}",
                "score": score,
                "result": parsed["result"],
                "venue": parsed.get("venue") or "",
                "competition": parsed.get("competition") or "",
                "format": fmt,
                "gender": gender,
                "match_id": Path(filename).stem,
                "source": ARCHIVE_URL,
            })

    unique = {}
    for row in sorted(matches, key=lambda item: item["date"], reverse=True):
        unique.setdefault((row["date"], row["match_id"]), row)
    data["h2h_last_5"] = list(unique.values())[:5]
    data["h2h_source"] = ARCHIVE_URL
    data["h2h_target_match_key"] = "|".join((team_a, team_b, target_date))
    data["h2h_checked_at"] = datetime.now(timezone.utc).isoformat()
    return len(data["h2h_last_5"])


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    if has_complete_h2h(data):
        print("Existing exact-fixture H2H panel already has five unique, pre-match, HTTPS-sourced scorecards; skipping redundant full-archive download.")
        return 0
    req = urllib.request.Request(ARCHIVE_URL, headers={
        "User-Agent": "Mozilla/5.0 (compatible; CricketResearchBot/1.0)",
        "Accept": "*/*",
    })
    with urllib.request.urlopen(req, timeout=90) as response:
        raw = response.read()
    if not raw.startswith(b"PK\x03\x04"):
        raise SystemExit("Cricsheet H2H response was not a ZIP archive.")
    count = collect_h2h(data, raw)
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Exact H2H: {count}/5 sourced scorecards.")
    if count < 5:
        print("H2H sample incomplete; strict report readiness remains blocked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
