#!/usr/bin/env python3
"""Validate a clearly labelled squad preview and every shared research panel."""
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

try:
    from venue_names import canonical_ground
except ModuleNotFoundError:
    from scripts.venue_names import canonical_ground
from zoneinfo import ZoneInfo

try:
    from validate_research_ready import validate_ground_stats, validate_player_history_coverage, validate_player_display_fields, fixture_gender
    from history_provenance import is_complete_history_provenance
except ModuleNotFoundError:
    from scripts.validate_research_ready import validate_ground_stats, validate_player_history_coverage, validate_player_display_fields, fixture_gender
    from scripts.history_provenance import is_complete_history_provenance

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
FIXTURE = ROOT / "data" / "fixture.json"
HISTORY_STATUSES = {
    "complete_last_10",
    "complete_career_under_10",
    "no_prior_appearances_confirmed",
}


def validate_fixture_match_binding(data, fixture_path=None):
    """Prevent a stale research/player ledger from being used for another fixture.

    Resolve the default path at call time so tests and callers can inject their
    own fixture without the function retaining the import-time repository path.
    """
    fixture_path = Path(fixture_path) if fixture_path is not None else FIXTURE
    fixture_data = json.loads(fixture_path.read_text(encoding="utf-8"))
    expected = fixture_data.get("target_match") or {}
    actual = data.get("target_match") or {}
    required_fields = ("team_1", "team_2", "date", "time", "venue", "format")
    for field in required_fields:
        expected_value = " ".join(str(expected.get(field) or "").casefold().split())
        actual_value = " ".join(str(actual.get(field) or "").casefold().split())
        if not expected_value or not actual_value or expected_value != actual_value:
            return False, f"player histories are bound to a stale or different fixture ({field} mismatch)."
    return True, ""


def valid_https(url):
    parsed = urlparse(str(url or ""))
    return parsed.scheme == "https" and bool(parsed.netloc)

def venue_gender_matches(record, target_gender):
    """Require explicit venue-record gender to match the active fixture."""
    return str((record or {}).get("gender") or "").casefold() == str(target_gender or "").casefold()


def normalize_fixture_format(value):
    """Normalize explicit men's/women's fixture labels before format validation."""
    raw = str(value or "").strip().upper().replace("’", "'")
    raw = re.sub(r"^(?:MEN'?S?|WOMEN'?S?|MALE|FEMALE)\s+", "", raw)
    compact = re.sub(r"[^A-Z0-9]", "", raw)
    if compact.startswith("T20I"):
        return "T20I"
    if compact.startswith("IT20"):
        return "IT20"
    if compact.startswith("T20"):
        return "T20"
    return raw




def require_records(records, count, label, fields):
    if not isinstance(records, list) or len(records) < count:
        raise SystemExit(f"Squad preview blocked: {label} has {len(records) if isinstance(records, list) else 0}/{count} records.")
    for row in records[:count]:
        if not isinstance(row, dict) or not all(row.get(field) for field in fields):
            raise SystemExit(f"Squad preview blocked: {label} contains an incomplete or unsourced record.")
        source = row.get("source_url") or row.get("source")
        if not valid_https(source):
            raise SystemExit(f"Squad preview blocked: {label} contains a record without HTTPS provenance.")


def player_history_format_error(record_format, record_gender, target_gender, accepted_formats, target_format_aliases):
    """Return a validation error for a history format/gender mismatch, or None."""
    if record_format not in accepted_formats:
        return "unsupported format"
    if record_gender and record_gender != target_gender:
        return "wrong gender"
    if record_format not in target_format_aliases and record_gender != target_gender:
        return f"missing verified {target_gender} gender tag for cross-format history"
    return None


def validate_player_history(player, target_date, target_format, target_gender, allow_pending_xi=False):
    target_format = normalize_fixture_format(target_format)
    name = str(player.get("name") or "Unknown player")
    try:
        required = int(player.get("history_required_records", 10))
    except (TypeError, ValueError):
        raise SystemExit(f"Squad preview blocked: {name} has invalid history_required_records.")
    if required != 10:
        raise SystemExit(f"Squad preview blocked: {name} must retain the ten-match history target.")

    records = player.get("recent_matches") or []
    if not isinstance(records, list) or len(records) > 10:
        raise SystemExit(f"Squad preview blocked: {name} has an invalid or oversized recent history.")
    status = str(player.get("history_status") or "")
    if status not in HISTORY_STATUSES:
        raise SystemExit(
            f"Squad preview blocked: {name} has incomplete player history "
            f"(status={status or 'missing'}); only ten verified matches or a fully audited shorter career is accepted."
        )
    coverage_ok, coverage_reason = validate_player_history_coverage(player)
    if not coverage_ok:
        raise SystemExit(f"Squad preview blocked: {name} history coverage is incomplete: {coverage_reason}")
    checked_at = str(player.get("history_checked_at") or "").strip()
    try:
        datetime.fromisoformat(checked_at.replace("Z", "+00:00"))
    except ValueError:
        raise SystemExit(f"Squad preview blocked: {name} has no valid history_checked_at timestamp.")
    checked_sources = player.get("history_sources_checked")
    if not isinstance(checked_sources, list) or not checked_sources or not all(str(s).strip() for s in checked_sources):
        raise SystemExit(f"Squad preview blocked: {name} has no recorded history sources checked.")

    # Previews are held to the same player-history completeness standard as
    # final reports. A shorter career is accepted only when the shared
    # validator independently proves that the complete career is represented.
    verified_count = player.get("history_verified_records")
    if verified_count is not None and verified_count != len(records):
        raise SystemExit(f"Squad preview blocked: {name} history_verified_records does not match retained records.")

    if target_gender == "male":
        # Histories are the latest ten actual senior matches across formats,
        # not just T20 appearances; every row must still carry explicit male provenance.
        accepted_formats = {"FC", "LIST A", "TEST", "ODI", "T10", "T20", "T20I", "IT20"}
        target_aliases = {"T20", "T20I", "IT20"}
    elif target_gender == "female":
        accepted_formats = {"FC", "LIST A", "TEST", "ODI", "T10", "T20", "T20I", "IT20", "WT20", "WT20I", "W-T20", "W-T20I", "WODI", "WTEST"}
        # Only women's-prefixed formats carry gender inherently; generic T20I
        # or cross-format Test/ODI history needs an explicit matching tag.
        target_aliases = {"WT20", "WT20I", "W-T20", "W-T20I", "WODI", "WTEST"}
    else:
        accepted_formats = {target_format}
        target_aliases = {target_format}
    seen = set()
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise SystemExit(f"Squad preview blocked: {name} history[{index}] is not a record.")
        match_id = str(record.get("match_id") or "").strip()
        record_date = str(record.get("date") or "")
        record_format = str(record.get("format") or "").upper()
        source = record.get("source_url") or record.get("source")
        if not match_id or not record_date or record_date >= target_date or not valid_https(source):
            raise SystemExit(f"Squad preview blocked: {name} history[{index}] lacks a unique match ID, pre-match date, or HTTPS source.")
        if not is_complete_history_provenance(record):
            raise SystemExit(
                f"Squad preview blocked: {name} history[{index}] lacks accurate source name, canonical match date, or timezone-aware fetched_at provenance."
            )
        if not str(record.get("opponent") or "").strip():
            raise SystemExit(f"Squad preview blocked: {name} history[{index}] has a blank opponent field.")
        record_gender = str(record.get("gender") or "").casefold()
        format_error = player_history_format_error(record_format, record_gender, target_gender, accepted_formats, target_aliases)
        if format_error:
            raise SystemExit(f"Squad preview blocked: {name} history[{index}] has {format_error}.")
        if match_id in seen:
            raise SystemExit(f"Squad preview blocked: {name} has duplicate history match ID {match_id}.")
        seen.add(match_id)
        if record.get("is_estimated") or record.get("placeholder"):
            raise SystemExit(f"Squad preview blocked: {name} history[{index}] contains estimated or placeholder data.")
        display_ok, display_reason = validate_player_display_fields(record, name)
        if not display_ok:
            raise SystemExit(f"Squad preview blocked: {name} history[{index}]: {display_reason}")


def norm(value):
    value = " ".join(str(value or "").casefold().split())
    return re.sub(r"\s+(?:women|womens|men|mens)$", "", value)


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
    target_gender = fixture_gender(data.get("target_match") or {})
    expected_sides = {norm(team) for team in expected}
    h2h = data.get("h2h_last_5") or []
    require_records(h2h, 5, "head-to-head last five", ("date", "teams", "score", "result", "source"))
    h2h_keys = []
    for row in h2h[:5]:
        sides = tuple(sorted(norm(side) for side in str(row["teams"]).split(" vs ")))
        if len(sides) != 2 or set(sides) != expected_sides:
            raise SystemExit("Squad preview blocked: head-to-head includes a matchup other than the exact two target teams.")
        h2h_keys.append((str(row["date"]), sides, str(row["score"])))
    if len(set(h2h_keys)) != 5 or any(str(r["date"]) >= target_date for r in h2h[:5]):
        raise SystemExit("Squad preview blocked: head-to-head sample must contain five unique pre-match records.")

    venue = data.get("venue_last_10_matches") or []
    require_records(venue, 10, "exact-ground last ten", ("date", "teams", "score", "result", "venue", "source", "format"))
    keys = [venue_key(row) for row in venue[:10]]
    venue_name = canonical_ground(target_venue)
    # Venue panels use the target fixture's gender and T20-family formats only.
    format_aliases = {"T20", "T20I", "IT20"}
    if any(key is None for key in keys) or len(set(keys)) != 10 or any(str(r["date"]) >= target_date for r in venue[:10]):
        raise SystemExit("Squad preview blocked: exact-ground last ten must contain ten unique, pre-match scorecards.")
    if any(canonical_ground(row["venue"]) != venue_name
           or str(row["format"]).upper() not in format_aliases
           or not venue_gender_matches(row, target_gender)
           or any(tag in str(row.get("result") or "").casefold()
                  for tag in ("dls", "revised target", "no result", "abandoned", "match abandoned"))
           for row in venue[:10]):
        raise SystemExit("Squad preview blocked: venue sample contains a different ground or match format.")
    completed_venue_rows = [
        row for row in venue[:10]
        if not any(tag in str(row.get("result") or "").casefold()
                   for tag in ("no result", "abandoned", "match abandoned"))
    ]
    if not completed_venue_rows:
        raise SystemExit("Squad preview blocked: the venue sample has no completed innings for second-innings and score metrics.")
    ground_ok, ground_reason = validate_ground_stats(venue[:10], data.get("ground_stats") or {})
    if not ground_ok:
        raise SystemExit("Squad preview blocked: " + ground_reason)

    forms = data.get("team_last_5") or {}
    same = data.get("same_ground_last_5") or {}
    same_by_team = same.get("by_team") or {}
    if (same.get("verified") is not True or same.get("coverage_complete") is not True
            or not valid_https(same.get("coverage_source_url"))):
        raise SystemExit("Squad preview blocked: per-team same-ground history lacks an exhaustive source audit.")
    coverage_by_team = same.get("coverage_by_team") or {}
    for team in expected:
        same_matches = same_by_team.get(team) or []
        expected_count = coverage_by_team.get(team)
        index = same.get("coverage_index") or {}
        audited_appearances = (index.get("team_appearances_before_fixture") or {}).get(team)
        exhaustive_shortfall = (
            index.get("complete") is True
            and isinstance(audited_appearances, int) and not isinstance(audited_appearances, bool)
            and 1 <= audited_appearances < 5
            and expected_count == audited_appearances
        )
        required_count = expected_count if exhaustive_shortfall else 5
        if (not isinstance(expected_count, int) or isinstance(expected_count, bool)
                or expected_count != required_count or len(same_matches) != required_count):
            raise SystemExit(f"Squad preview blocked: {team} same-ground coverage count does not reconcile with the audited venue index.")
        require_records(same_matches, required_count, f"{team} same-ground matches", ("date", "teams", "score", "result", "venue", "source", "format", "opponent"))
        same_keys = [venue_key(row) for row in same_matches]
        if any(key is None for key in same_keys) or len(set(same_keys)) != expected_count or any(str(r["date"]) >= target_date for r in same_matches):
            raise SystemExit(f"Squad preview blocked: {team} needs {expected_count} unique pre-match same-ground scorecards.")
        if any(canonical_ground(row["venue"]) != venue_name
               or str(row["format"]).upper() not in format_aliases
               or not venue_gender_matches(row, target_gender)
               or norm(str(row.get("team") or "")) != norm(team)
               or any(tag in str(row.get("result") or "").casefold()
                      for tag in ("dls", "revised target", "no result", "abandoned", "match abandoned"))
               for row in same_matches):
            raise SystemExit(f"Squad preview blocked: {team} same-ground sample has the wrong team, ground, or format.")
    for team in expected:
        rows = forms.get(team) or []
        require_records(rows, 5, f"{team} overall form", ("date", "opponent", "score", "opponent_score", "result", "source"))
        if any(str(r["date"]) >= target_date for r in rows[:5]):
            raise SystemExit(f"Squad preview blocked: {team} overall form contains a non-pre-match record.")


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    fixture_ok, fixture_reason = validate_fixture_match_binding(data, FIXTURE)
    if not fixture_ok:
        raise SystemExit("Squad preview blocked: " + fixture_reason)
    try:
        # Direct workflow invocation: python scripts/validate_squad_preview.py
        from update_player_history_ledger import validate_player_history_ledger
    except ModuleNotFoundError:
        # Package invocation: python -m scripts.validate_squad_preview
        from scripts.update_player_history_ledger import validate_player_history_ledger
    ledger_ok, ledger_reason = validate_player_history_ledger(data)
    if not ledger_ok:
        raise SystemExit("Squad preview blocked: " + ledger_reason)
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
        raise SystemExit("Squad preview blocked: fixture date/time cannot be verified.")
    if datetime.now(ZoneInfo("Asia/Kolkata")) >= kickoff:
        raise SystemExit("Squad preview blocked: pre-toss squad reports are allowed only before scheduled match start; use the verified-XI/live refresh path.")
    if not all(expected) or expected[0].casefold() == expected[1].casefold() or not target_date:
        raise SystemExit("Squad preview blocked: target fixture identity is incomplete.")

    xi = data.get("official_playing_xi") or {}
    if str(xi.get("status") or "").casefold() == "confirmed":
        raise SystemExit("Squad preview blocked: official XI is confirmed; use the final-XI report path instead.")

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
        raise SystemExit("Squad preview blocked: no fixture-bound published squad or verified official roster sources.")

    teams = data.get("teams") or []
    if len(teams) != 2 or [str(t.get("name") or "") for t in teams] != expected:
        raise SystemExit("Squad preview blocked: team records do not match the target fixture.")
    for team in teams:
        players = [p for p in (team.get("players") or []) if isinstance(p, dict) and str(p.get("name") or "").strip()]
        names = [str(p["name"]).strip().casefold() for p in players]
        if not 11 <= len(players) <= 30 or len(set(names)) != len(names):
            raise SystemExit(f"Squad preview blocked: {team.get('name')} must have 11–30 distinct roster names; found {len(players)}.")
        # Every published-squad member must have a complete, sourced
        # T20-family history before the pre-toss report can be considered ready.
        # Once the official XI is verified, the report is narrowed to those 11.
        for player in players:
            validate_player_history(
                player, target_date, str(match.get("format") or "T20").upper(),
                fixture_gender(match)
            )

    validate_sections(data, expected, target_date, match.get("venue") or "", str(match.get("format") or "T20").upper())
    print("Pre-toss full-squad report ready: every published squad member has complete sourced T20-family history and every shared research panel is complete.")


if __name__ == "__main__":
    main()
