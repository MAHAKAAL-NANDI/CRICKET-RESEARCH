#!/usr/bin/env python3
"""Normalize T20/T20I histories only for players in the exact confirmed XI."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
try:
    from scripts.validate_research_ready import validate_player_history_coverage
    from scripts.history_provenance import canonicalize_history_record, is_complete_history_provenance
except ImportError:
    from validate_research_ready import validate_player_history_coverage
    from history_provenance import canonicalize_history_record, is_complete_history_provenance

P = Path("data/research.json")


def target_gender(match):
    """Prefer explicit fixture gender; otherwise infer common women's-team labels."""
    explicit = str(match.get("gender") or "").strip().casefold()
    if explicit in {"female", "women", "woman"}:
        return "female"
    if explicit in {"male", "men", "man"}:
        return "male"
    labels = " ".join(str(match.get(k) or "") for k in ("team_1", "team_2", "competition")).casefold()
    if any(token in labels for token in ("women", "woman", "female")):
        return "female"
    import re
    if any(re.search(r"(?:^|\s)w(?:$|\s)", str(match.get(k) or ""), re.I) for k in ("team_1", "team_2")):
        return "female"
    return "male"


def confirmed_xi_names(data):
    """Return exact XI name sets only for a fixture-bound, complete two-team declaration."""
    match = data.get("target_match") or {}
    key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
    xi = data.get("official_playing_xi") or {}
    if str(xi.get("status") or "").casefold() != "confirmed" or xi.get("target_match_key") != key:
        return None
    xi_teams = xi.get("teams") or {}
    names_by_team = {}
    for team_name in (str(match.get("team_1") or ""), str(match.get("team_2") or "")):
        names = [str(name).strip() for name in xi_teams.get(team_name, [])]
        normalized = [" ".join(name.casefold().split()) for name in names]
        if len(names) != 11 or any(not name for name in normalized) or len(set(normalized)) != 11:
            return None
        names_by_team[team_name] = set(normalized)
    return names_by_team


def clear_history(player):
    """Suppress squad histories until official XI is confirmed, with explicit audit metadata."""
    player["recent_matches"] = []
    player["history_target_records"] = 10
    player["history_required_records"] = 10
    player["history_verified_records"] = 0
    player["history_status"] = "pending_official_xi"
    player["history_checked_at"] = datetime.now(timezone.utc).isoformat()
    player["history_sources_checked"] = ["Deferred until official XI is confirmed"]
    player.pop("history_coverage_note", None)


def canonical_t20_format(value):
    """Normalize explicit T20-family labels, including league-qualified variants."""
    import re
    normalized = " ".join(str(value or "").strip().upper().replace("’", "'").split())
    normalized = re.sub(r"^(?:WOMEN'?S?|MEN'?S?|FEMALE|MALE)\s+", "", normalized)
    compact = re.sub(r"[^A-Z0-9]", "", normalized)
    if compact.startswith("T20I"):
        return "T20I"
    if compact.startswith("IT20"):
        return "IT20"
    if compact.startswith("T20"):
        return "T20"
    if compact.startswith("WT20I"):
        return "WT20I"
    if compact.startswith("WT20"):
        return "WT20"
    if compact.startswith("W-T20I"):
        return "W-T20I"
    if compact.startswith("W-T20"):
        return "W-T20"
    return ""


def canonical_gender(value):
    """Normalize explicit gender labels; blank/unknown values remain unverified."""
    import re
    normalized = re.sub(r"[^a-z]", "", str(value or "").casefold())
    if normalized in {"male", "men", "mens", "man", "m"}:
        return "male"
    if normalized in {"female", "women", "womens", "woman", "w", "f"}:
        return "female"
    return ""


def is_t20_family_format(value):
    """Recognize explicit T20-family labels and common league-qualified variants."""
    return bool(canonical_t20_format(value))


def normalize_histories(data, mark=False, checked=None, full_published_squads=False):
    match = data.get("target_match") or {}
    key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
    is_marked = bool(mark and checked and data.get("cricsheet_history_target_key") == key)
    gender = target_gender(match)
    is_t20 = is_t20_family_format(match.get("format"))
    xi_names = None if full_published_squads else confirmed_xi_names(data)
    for team in data.get("teams", []):
        team_name = str(team.get("name") or "")
        allowed = (xi_names or {}).get(team_name)
        for player in team.get("players", []):
            player_name = " ".join(str(player.get("name") or "").casefold().split())
            # Before toss, apply the same history checks to every published
            # squad member. Once an exact official XI is verified, only those
            # eleven remain in the staged team list and are normalized here.
            if xi_names is not None and (not allowed or player_name not in allowed):
                clear_history(player)
                continue
            if not is_t20:
                continue
            rows = []
            rejected_diagnostics = list(player.get("history_provenance_rejected_diagnostics") or [])
            rejected_seen = {
                str(item.get("match_id") or "") for item in rejected_diagnostics
                if isinstance(item, dict)
            }
            player_checked_at = str(player.get("history_checked_at") or checked or "").strip()
            for source_row in player.get("recent_matches") or []:
                record_format = canonical_t20_format(source_row.get("format"))
                record_gender = canonical_gender(source_row.get("gender"))
                if not record_format or record_gender != gender:
                    continue
                row = canonicalize_history_record(source_row, player_checked_at)
                if not is_complete_history_provenance(row):
                    match_id = str(source_row.get("match_id") or "").strip()
                    if match_id and match_id not in rejected_seen:
                        missing_timestamp = not str(
                            source_row.get("fetched_at") or source_row.get("retrieved_at") or ""
                        ).strip()
                        rejected_diagnostics.append({
                            "match_id": match_id,
                            "source_url": str(source_row.get("source_url") or source_row.get("source") or ""),
                            "reason": (
                                "missing_record_level_retrieval_timestamp"
                                if missing_timestamp else "incomplete_or_invalid_record_provenance"
                            ),
                        })
                        rejected_seen.add(match_id)
                    continue
                if not isinstance(row.get("batting"), dict) or not row.get("batting"):
                    continue
                if not isinstance(row.get("bowling"), dict) or not row.get("bowling"):
                    continue
                if not str(row.get("opponent") or "").strip():
                    continue
                row["format"] = record_format
                row["gender"] = record_gender
                rows.append(row)
                if len(rows) == 10:
                    break
            if rejected_diagnostics:
                player["history_provenance_rejected_diagnostics"] = rejected_diagnostics[-50:]
            player["recent_matches"] = rows
            player["history_target_records"] = 10
            player["history_required_records"] = 10
            sourced = rows
            player["history_verified_records"] = min(10, len(sourced))
            if is_marked:
                player["history_checked_at"] = checked
                # Preserve independently completed provider checks performed
                # after Cricsheet/CA (Cricbuzz, PCB, Pavilion, BigBallsData).
                # Replacing this list here silently erased valid source audit
                # metadata and made the final coverage status misleading.
                sources = [
                    str(source).strip()
                    for source in (player.get("history_sources_checked") or [])
                    if str(source).strip()
                    and str(source).strip() != "Deferred until official XI is confirmed"
                ]
                for source in ("Cricsheet match archives",):
                    if source not in sources:
                        sources.append(source)
                if data.get("cricket_australia_player_history_target_key") == key:
                    source = "Cricket Australia official scorecards"
                    if source not in sources:
                        sources.append(source)
                player["history_sources_checked"] = sources
                # Do not downgrade an independently audited short career or
                # a verified zero-appearance debutant to a generic partial
                # status. Re-run the exact readiness validator after updating
                # the source-check metadata; preserve the exception only when
                # all its evidence and counts still reconcile.
                prior_status = str(player.get("history_status") or "")
                if prior_status in {"complete_career_under_10", "no_prior_appearances_confirmed"}:
                    valid_short, _ = validate_player_history_coverage(player)
                else:
                    valid_short = False
                if not valid_short:
                    player["history_status"] = (
                        "complete_last_10" if len(sourced) >= 10
                        else "partial_verified_history" if sourced
                        else "no_verified_records_in_checked_sources"
                    )
    return data


def main():
    data = json.loads(P.read_text(encoding="utf-8"))
    checked = data.get("cricsheet_history_checked_at")
    mark = "--mark" in sys.argv and checked and data.get("cricsheet_history_target_key") == "|".join(
        str((data.get("target_match") or {}).get(k) or "") for k in ("team_1", "team_2", "date")
    )
    full_published_squads = "--full-published-squads" in sys.argv
    normalize_histories(data, mark=mark, checked=checked, full_published_squads=full_published_squads)
    P.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
