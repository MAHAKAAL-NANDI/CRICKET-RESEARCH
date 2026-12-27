#!/usr/bin/env python3
"""Validate complete GOOGLE IT research across full published squads and every report section."""
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

try:
    from venue_names import canonical_ground
except ModuleNotFoundError:
    from scripts.venue_names import canonical_ground
from zoneinfo import ZoneInfo

try:
    from validate_research_ready import validate_ground_stats, validate_player_history_coverage, fixture_gender
except ModuleNotFoundError:
    from scripts.validate_research_ready import validate_ground_stats, validate_player_history_coverage, fixture_gender

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"
HISTORY_STATUSES = {
    "complete_last_10",
    "complete_career_under_10",
}


def valid_https(url):
    parsed = urlparse(str(url or ""))
    return parsed.scheme == "https" and bool(parsed.netloc)


def require_records(records, count, label, fields):
    if not isinstance(records, list) or len(records) < count:
        raise SystemExit(f"GOOGLE IT incomplete: {label} has {len(records) if isinstance(records, list) else 0}/{count} records.")
    for row in records[:count]:
        if not isinstance(row, dict) or not all(row.get(field) for field in fields):
            raise SystemExit(f"GOOGLE IT incomplete: {label} contains an incomplete or unsourced record.")
        source = row.get("source_url") or row.get("source")
        if not valid_https(source):
            raise SystemExit(f"GOOGLE IT incomplete: {label} contains a record without HTTPS provenance.")


def validate_player_history(player, target_date, target_format, target_gender, allow_pending_xi=False):
    name = str(player.get("name") or "Unknown player")
    try:
        required = int(player.get("history_required_records", 10))
    except (TypeError, ValueError):
        raise SystemExit(f"GOOGLE IT incomplete: {name} has invalid history_required_records.")
    if required != 10:
        raise SystemExit(f"GOOGLE IT incomplete: {name} must retain the ten-match history target.")

    records = player.get("recent_matches") or []
    if not isinstance(records, list) or len(records) > 10:
        raise SystemExit(f"GOOGLE IT incomplete: {name} has an invalid or oversized recent history.")
    status = str(player.get("history_status") or "")
    if status not in HISTORY_STATUSES:
        raise SystemExit(
            f"GOOGLE IT incomplete: {name} has incomplete player history "
            f"(status={status or 'missing'}); only ten verified matches or a fully audited shorter career is accepted."
        )
    coverage_ok, coverage_reason = validate_player_history_coverage(player)
    if not coverage_ok:
        raise SystemExit(f"GOOGLE IT incomplete: {name} history coverage is incomplete: {coverage_reason}")
    checked_at = str(player.get("history_checked_at") or "").strip()
    try:
        datetime.fromisoformat(checked_at.replace("Z", "+00:00"))
    except ValueError:
        raise SystemExit(f"GOOGLE IT incomplete: {name} has no valid history_checked_at timestamp.")
    checked_sources = player.get("history_sources_checked")
    if not isinstance(checked_sources, list) or not checked_sources or not all(str(s).strip() for s in checked_sources):
        raise SystemExit(f"GOOGLE IT incomplete: {name} has no recorded history sources checked.")

    # Previews are held to the same player-history completeness standard as
    # final reports. A shorter career is accepted only when the shared
    # validator independently proves that the complete career is represented.
    verified_count = player.get("history_verified_records")
    if verified_count is not None and verified_count != len(records):
        raise SystemExit(f"GOOGLE IT incomplete: {name} history_verified_records does not match retained records.")

    if target_format in {"T20", "T20I", "IT20"} and target_gender == "male":
        accepted_formats = {"T20", "T20I", "IT20"}
        target_aliases = {"T20", "T20I", "IT20"}
    elif target_gender == "female":
        accepted_formats = {"WT20", "WT20I", "W-T20", "W-T20I"}
        target_aliases = accepted_formats
    else:
        accepted_formats = {target_format}
        target_aliases = {target_format}
    seen = set()
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise SystemExit(f"GOOGLE IT incomplete: {name} history[{index}] is not a record.")
        match_id = str(record.get("match_id") or "").strip()
        record_date = str(record.get("date") or "")
        record_format = str(record.get("format") or "").upper()
        source = record.get("source_url") or record.get("source")
        if not match_id or not record_date or record_date >= target_date or not valid_https(source):
            raise SystemExit(f"GOOGLE IT incomplete: {name} history[{index}] lacks a unique match ID, pre-match date, or HTTPS source.")
        if record_format not in accepted_formats:
            raise SystemExit(f"GOOGLE IT incomplete: {name} history[{index}] has an unsupported format.")
        record_gender = str(record.get("gender") or "").casefold()
        if record_gender and record_gender != target_gender:
            raise SystemExit(f"GOOGLE IT incomplete: {name} history[{index}] has the wrong gender.")
        if record_format not in target_aliases and record_gender != target_gender:
            raise SystemExit(f"GOOGLE IT incomplete: {name} history[{index}] has no verified {target_gender} gender tag.")
        if match_id in seen:
            raise SystemExit(f"GOOGLE IT incomplete: {name} has duplicate history match ID {match_id}.")
        seen.add(match_id)
        if record.get("is_estimated") or record.get("placeholder"):
            raise SystemExit(f"GOOGLE IT incomplete: {name} history[{index}] contains estimated or placeholder data.")
        if not (isinstance(record.get("batting"), dict) and record["batting"]
                and isinstance(record.get("bowling"), dict) and record["bowling"]):
            raise SystemExit(f"GOOGLE IT incomplete: {name} history[{index}] lacks batting or bowling figures/status.")


def norm(value):
    return " ".join(str(value or "").casefold().split())


def venue_key(row):
    import re
    parts = re.split(r"\s+vs\s+", str(row.get("score") or ""), maxsplit=1, flags=re.I)
    if len(parts) != 2:
        return None
    totals = []
    for part in parts:
        match = re.match(r"\s*(\d+)", part)
        if not match:
            return None
        totals.append(int(match.group(1)))
    if not row.get("date"):
        return None
    return str(row["date"]), tuple(sorted(totals))


def validate_sections(data, expected, target_date, target_venue, target_format):
    expected_sides = {norm(team) for team in expected}
    h2h = data.get("h2h_last_5") or []
    require_records(h2h, 5, "head-to-head last five", ("date", "teams", "score", "result", "source"))
    h2h_keys = []
    for row in h2h[:5]:
        sides = tuple(sorted(norm(side) for side in str(row["teams"]).split(" vs ")))
        if len(sides) != 2 or set(sides) != expected_sides:
            raise SystemExit("GOOGLE IT incomplete: head-to-head includes a matchup other than the exact two target teams.")
        h2h_keys.append((str(row["date"]), sides, str(row["score"])))
    if len(set(h2h_keys)) != 5 or any(str(r["date"]) >= target_date for r in h2h[:5]):
        raise SystemExit("GOOGLE IT incomplete: head-to-head sample must contain five unique pre-match records.")

    venue = data.get("venue_last_10_matches") or []
    require_records(venue, 10, "exact-ground last ten", ("date", "teams", "score", "result", "venue", "source", "format"))
    keys = [venue_key(row) for row in venue[:10]]
    venue_name = canonical_ground(target_venue)
    # Venue panels are restricted to men's T20-family scorecards only.
    # ODI, Test, women's and unlabelled venue rows must never enter this sample.
    format_aliases = {"T20", "T20I", "IT20"}
    if any(key is None for key in keys) or len(set(keys)) != 10 or any(str(r["date"]) >= target_date for r in venue[:10]):
        raise SystemExit("GOOGLE IT incomplete: exact-ground last ten must contain ten unique, pre-match scorecards.")
    if any(canonical_ground(row["venue"]) != venue_name
           or str(row["format"]).upper() not in format_aliases
           or str(row.get("gender") or "").casefold() != "male"
           or any(tag in str(row.get("result") or "").casefold()
                  for tag in ("dls", "revised target", "no result", "abandoned", "match abandoned"))
           for row in venue[:10]):
        raise SystemExit("GOOGLE IT incomplete: venue sample contains a different ground or match format.")
    completed_venue_rows = [
        row for row in venue[:10]
        if not any(tag in str(row.get("result") or "").casefold()
                   for tag in ("no result", "abandoned", "match abandoned"))
    ]
    if not completed_venue_rows:
        raise SystemExit("GOOGLE IT incomplete: the venue sample has no completed innings for second-innings and score metrics.")
    ground_ok, ground_reason = validate_ground_stats(venue[:10], data.get("ground_stats") or {})
    if not ground_ok:
        raise SystemExit("GOOGLE IT incomplete: " + ground_reason)

    forms = data.get("team_last_5") or {}
    same = data.get("same_ground_last_5") or {}
    same_by_team = same.get("by_team") or {}
    if (same.get("verified") is not True or same.get("coverage_complete") is not True
            or not valid_https(same.get("coverage_source_url"))):
        raise SystemExit("GOOGLE IT incomplete: per-team same-ground history lacks an exhaustive source audit.")
    coverage_by_team = same.get("coverage_by_team") or {}
    for team in expected:
        same_matches = same_by_team.get(team) or []
        expected_count = coverage_by_team.get(team)
        if (not isinstance(expected_count, int) or isinstance(expected_count, bool)
                or expected_count < 1 or expected_count > 5 or len(same_matches) != expected_count):
            raise SystemExit(f"GOOGLE IT incomplete: {team} same-ground coverage count does not reconcile with the audited venue index.")
        require_records(same_matches, expected_count, f"{team} same-ground matches", ("date", "teams", "score", "result", "venue", "source", "format", "opponent"))
        same_keys = [venue_key(row) for row in same_matches]
        if any(key is None for key in same_keys) or len(set(same_keys)) != expected_count or any(str(r["date"]) >= target_date for r in same_matches):
            raise SystemExit(f"GOOGLE IT incomplete: {team} needs {expected_count} unique pre-match same-ground scorecards.")
        if any(canonical_ground(row["venue"]) != venue_name
               or str(row["format"]).upper() not in format_aliases
               or str(row.get("gender") or "").casefold() != "male"
               or norm(str(row.get("team") or "")) != norm(team)
               or any(tag in str(row.get("result") or "").casefold()
                      for tag in ("dls", "revised target", "no result", "abandoned", "match abandoned"))
               for row in same_matches):
            raise SystemExit(f"GOOGLE IT incomplete: {team} same-ground sample has the wrong team, ground, or format.")
    for team in expected:
        rows = forms.get(team) or []
        require_records(rows, 5, f"{team} overall form", ("date", "opponent", "score", "opponent_score", "result", "source"))
        if any(str(r["date"]) >= target_date for r in rows[:5]):
            raise SystemExit(f"GOOGLE IT incomplete: {team} overall form contains a non-pre-match record.")


def validate_correction_audit(data, expected, target_date):
    """Cross-check identity, duplicate keys and conflicting scorecard facts across panels."""
    panels = []
    h2h = data.get("h2h_last_5") or []
    venue = data.get("venue_last_10_matches") or []
    forms = data.get("team_last_5") or {}
    same = (data.get("same_ground_last_5") or {}).get("by_team") or {}
    panels.append(("head-to-head", h2h))
    panels.append(("exact-ground", venue))
    for team in expected:
        panels.append((f"{team} form", forms.get(team) or []))
        panels.append((f"{team} same-ground", same.get(team) or []))

    seen_by_panel = {}
    cross_source = {}
    allowed_formats = {"T20", "T20I", "IT20"}

    def score_pair(row):
        import re
        score = str(row.get("score") or "")
        if row.get("opponent_score") not in (None, ""):
            parts = (score, str(row.get("opponent_score")))
        else:
            parts = re.split(r"\s+vs\s+", score, maxsplit=1, flags=re.I)
        if len(parts) != 2:
            return None
        totals = []
        for part in parts:
            found = re.match(r"\s*(\d+)", part)
            if not found:
                return None
            totals.append(int(found.group(1)))
        return tuple(sorted(totals))
    rejected_results = ("dls", "revised target", "no result", "abandoned", "match abandoned")
    for label, rows in panels:
        if not isinstance(rows, list):
            raise SystemExit(f"GOOGLE IT correction audit failed: {label} is not a record list.")
        seen = set()
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                raise SystemExit(f"GOOGLE IT correction audit failed: {label}[{index}] is not a record.")
            match_id = str(row.get("match_id") or row.get("provider_match_id") or "").strip()
            date = str(row.get("date") or "")
            score = norm(row.get("score") or "")
            teams_text = norm(row.get("teams") or "")
            opponent = norm(row.get("opponent") or "")
            row_team = norm(row.get("team") or "")
            fallback = (date, teams_text or row_team, opponent, score)
            identity = ("id", match_id) if match_id else ("row", fallback)
            if identity in seen:
                raise SystemExit(f"GOOGLE IT correction audit failed: duplicate match record in {label}: {match_id or fallback}.")
            seen.add(identity)

            result = str(row.get("result") or "").casefold()
            if any(token in result for token in rejected_results):
                raise SystemExit(f"GOOGLE IT correction audit failed: excluded result type appears in {label}.")
            row_format = str(row.get("format") or "").upper()
            if row_format and row_format not in allowed_formats:
                raise SystemExit(f"GOOGLE IT correction audit failed: non-men's-T20 format appears in {label}.")
            row_gender = str(row.get("gender") or "").casefold()
            if row_gender and row_gender != "male":
                raise SystemExit(f"GOOGLE IT correction audit failed: non-men's record appears in {label}.")
            # The exact-ground last-10 panel intentionally includes matches
            # played by any teams. Only target-team-specific panels constrain
            # the row's team field to the two fixture sides.
            if label != "exact-ground" and row_team and row_team not in {norm(team) for team in expected}:
                raise SystemExit(f"GOOGLE IT correction audit failed: unexpected target-team identity in {label}.")
            if date and date >= target_date:
                raise SystemExit(f"GOOGLE IT correction audit failed: post-fixture or same-day record appears in {label}.")

            if match_id:
                facts = {
                    "date": date or None,
                    "score_pair": score_pair(row),
                    "venue": canonical_ground(row.get("venue")) if row.get("venue") else None,
                }
                previous = cross_source.get(match_id, {})
                for field, value in facts.items():
                    if value not in (None, "") and previous.get(field) not in (None, "") and previous[field] != value:
                        raise SystemExit(
                            f"GOOGLE IT correction audit failed: conflicting {field} for match ID {match_id}."
                        )
                    if value not in (None, ""):
                        previous[field] = value
                cross_source[match_id] = previous
        seen_by_panel[label] = len(seen)
    return {"panels_checked": len(panels), "match_ids_cross_checked": len(cross_source)}


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    expected = [str(match.get("team_1") or ""), str(match.get("team_2") or "")]
    target_date = str(match.get("date") or "")
    key = "|".join(expected + [target_date])
    try:
        # Parse the fixture's full local time, including AM/PM. Truncating
        # "1:45 PM IST" to "1:45" silently shifts kickoff to 01:45.
        time_text = str(match.get("time") or "").strip().upper()
        time_text = time_text.replace(" IST", "").replace(" UTC", "").strip()
        if time_text.endswith((" AM", " PM")):
            kickoff = datetime.strptime(target_date + " " + time_text, "%Y-%m-%d %I:%M %p")
        else:
            kickoff = datetime.strptime(target_date + " " + time_text, "%Y-%m-%d %H:%M")
        kickoff = kickoff.replace(tzinfo=ZoneInfo("Asia/Kolkata"))
    except (ValueError, IndexError):
        raise SystemExit("GOOGLE IT incomplete: fixture date/time cannot be verified.")
    if not all(expected) or expected[0].casefold() == expected[1].casefold() or not target_date:
        raise SystemExit("GOOGLE IT incomplete: target fixture identity is incomplete.")


    squad = data.get("squad_source") or {}
    status = str(squad.get("status") or "")
    source = str(squad.get("source") or "")
    match_squad = status == "published_match_squads"
    roster_preview = (
        status == "published_squad"
        and squad.get("fixture_key") == key
        and "roster" in str(squad.get("note") or "").casefold()
        and "not" in str(squad.get("note") or "").casefold()
        and len(match.get("ilt20_roster_urls") or []) == 2
        and all(valid_https(u) and urlparse(u).netloc.casefold().endswith("ilt20.ae")
                for u in (match.get("ilt20_roster_urls") or []))
    )
    if squad.get("fixture_key") != key or not valid_https(source) or not (match_squad or roster_preview):
        raise SystemExit("GOOGLE IT incomplete: no fixture-bound published squad or verified official roster sources.")

    teams = data.get("teams") or []
    if len(teams) != 2 or [str(t.get("name") or "") for t in teams] != expected:
        raise SystemExit("GOOGLE IT incomplete: team records do not match the target fixture.")
    for team in teams:
        players = [p for p in (team.get("players") or []) if isinstance(p, dict) and str(p.get("name") or "").strip()]
        names = [str(p["name"]).strip().casefold() for p in players]
        if not 11 <= len(players) <= 30 or len(set(names)) != len(names):
            raise SystemExit(f"GOOGLE IT incomplete: {team.get('name')} must have 11–30 distinct roster names; found {len(players)}.")
        # Every published-squad member remains in scope regardless of toss/XI
        # status and must have complete, sourced T20-family batting/bowling history.
        for player in players:
            validate_player_history(
                player, target_date, str(match.get("format") or "T20").upper(),
                fixture_gender(match)
            )

    validate_sections(data, expected, target_date, match.get("venue") or "", str(match.get("format") or "T20").upper())
    audit = validate_correction_audit(data, expected, target_date)
    print("GOOGLE IT correction audit passed: " + str(audit))
    print("GOOGLE IT complete: every published-squad member has complete sourced T20-family history and every required research panel is verified.")


if __name__ == "__main__":
    main()
