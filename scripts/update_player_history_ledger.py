#!/usr/bin/env python3
"""Persist an auditable recovery state for every published-squad player history."""
import json
from datetime import datetime, timezone
from pathlib import Path

DATA = Path("data/research.json")
try:
    from scripts.history_provenance import canonicalize_history_record, is_complete_history_provenance, is_unverified_espn_profile_summary
except ModuleNotFoundError:
    from history_provenance import canonicalize_history_record, is_complete_history_provenance, is_unverified_espn_profile_summary


def fixture_key(data):
    match = data.get("target_match") or {}
    return "|".join(str(match.get(key) or "") for key in ("team_1", "team_2", "date"))


def _record_is_verified(record):
    normalized = canonicalize_history_record(record)
    if not is_complete_history_provenance(normalized):
        return False
    if not str(normalized.get("opponent") or "").strip():
        return False
    return (isinstance(normalized.get("batting"), dict) and bool(normalized.get("batting"))
            and isinstance(normalized.get("bowling"), dict) and bool(normalized.get("bowling")))


def _player_failures(data, player):
    name = str(player.get("name") or "")
    failures = {}
    owned_espn_failures_found = False
    for field, provider in (
        ("google_player_history_failures", "Google discovery"),
        ("espncricinfo_profile_failures", "ESPNcricinfo profile collector"),
        ("espncricinfo_statsguru_failures", "ESPNcricinfo Statsguru"),
    ):
        value = data.get(field) or {}
        if isinstance(value, dict) and value.get(name):
            failures[provider] = str(value[name])
            if field in {"espncricinfo_profile_failures", "espncricinfo_statsguru_failures"}:
                owned_espn_failures_found = True
    # Backward compatibility for research snapshots written before collector-owned
    # maps existed. The legacy aggregate is only consulted when neither owned map
    # carries this player's failure; it never hides a current collector's details.
    if not owned_espn_failures_found:
        legacy = data.get("espncricinfo_direct_failures") or {}
        if isinstance(legacy, dict) and legacy.get(name):
            failures["ESPNcricinfo"] = str(legacy[name])
    recovery = player.get("opencricket_history_recovery") or {}
    if recovery.get("last_error"):
        failures["OpenCricket"] = str(recovery["last_error"])
    for field, provider in (
        ("cricbuzz_player_history_failures", "Cricbuzz"),
        ("cricket_australia_player_history_failures", "Cricket Australia"),
        ("northern_territory_cricket_history_failures", "Northern Territory Cricket"),
        ("advancecricket_short_career_failures", "AdvanceCricket career audit"),
    ):
        value = data.get(field) or {}
        if isinstance(value, dict) and value.get(name):
            failures[provider] = str(value[name])
    return failures


def _classify(status, failures):
    if status == "COMPLETE" or status == "AUDITED_SHORT_CAREER":
        return status
    messages = " ".join(failures.values()).casefold()
    if any(term in messages for term in (
        "provider access blocked", "provider denied access", "access forbidden",
        "http error 403", "http 403", "error 403", "403: forbidden", "search_blocked_403",
        "forbidden", "unauthorized", "http error 401", "http 401", "error 401",
        "401: unauthorized", "search_blocked_401", "search_challenge",
        "captcha", "recaptcha", "unusual traffic",
    )):
        return "BLOCKED_PROVIDER"
    if any(term in messages for term in ("http 429", "error 429", "http 5", "error 5", "timeout", "timed out", "temporarily", "connection", "rate limit")):
        return "RETRY_REQUIRED"
    if any(term in messages for term in ("ambiguous", "exact-name", "identity", "profile link not found", "no unique")):
        return "IDENTITY_UNVERIFIED"
    return "INCOMPLETE"


def refresh_player_history_ledger(data, checked_at=None):
    """Update status without ever promoting an unverified/partial history."""
    try:
        from scripts.validate_research_ready import validate_player_history_coverage
    except ImportError:
        from validate_research_ready import validate_player_history_coverage

    checked_at = checked_at or datetime.now(timezone.utc).isoformat()
    key = fixture_key(data)
    squad_total = 0
    counts = {name: 0 for name in ("COMPLETE", "AUDITED_SHORT_CAREER", "INCOMPLETE", "RETRY_REQUIRED", "IDENTITY_UNVERIFIED", "BLOCKED_PROVIDER")}
    for team in data.get("teams") or []:
        for player in team.get("players") or []:
            if not isinstance(player, dict) or not str(player.get("name") or "").strip():
                continue
            squad_total += 1
            records = player.get("recent_matches") or []
            # Canonicalize provider labels from each record's own source URL,
            # then retain only full, provenance-complete scorecard records.
            # This repairs Cricsheet rows whose writer omitted source_name or
            # inherited a conflicting label from a merged Cricket Australia row.
            retained_records = []
            for row in records:
                if is_unverified_espn_profile_summary(row):
                    continue
                normalized = canonicalize_history_record(row)
                if _record_is_verified(normalized):
                    retained_records.append(normalized)
            rows_reconciled = len(retained_records) != len(records) or retained_records != records
            if rows_reconciled:
                player["recent_matches"] = retained_records
            records = retained_records
            verified = records
            if rows_reconciled:
                # Recompute counts from retained scorecard evidence and never
                # preserve a stale complete status after invalid rows are purged.
                player["history_verified_records"] = len(verified)
                if len(verified) < 10 and player.get("history_status") == "complete_last_10":
                    player["history_status"] = (
                        "partial_verified_history" if verified
                        else "no_verified_records_in_checked_sources"
                    )
                if player.get("history_status") in {
                    "complete_career_under_10", "no_prior_appearances_confirmed",
                }:
                    player["history_status"] = (
                        "partial_verified_history" if verified
                        else "no_verified_records_in_checked_sources"
                    )
                    career = player.get("history_career_coverage")
                    if isinstance(career, dict):
                        career["coverage_complete"] = False
                if len(verified) < 10:
                    player.pop("history_checked_at", None)
                    player["history_sources_checked"] = []
                    player["history_coverage_note"] = (
                        f"{len(verified)}/10 fully sourced scorecard records remain after "
                        "provenance reconciliation; missing records must be recovered."
                    )
            # A fully reconciled short T20 career can arrive from the independent
            # career-audit collector with a provisional partial status. Let the
            # strict coverage validator decide whether the evidence is sufficient;
            # only promote the status when every official/independent check passes.
            if (
                1 <= len(records) < 10
                and player.get("history_status") == "partial_verified_history"
                and (player.get("history_career_coverage") or {}).get("coverage_complete") is True
            ):
                provisional_status = player.get("history_status")
                player["history_status"] = "complete_career_under_10"
                audited_ok, _ = validate_player_history_coverage(player)
                if not audited_ok:
                    player["history_status"] = provisional_status
            coverage_ok, _ = validate_player_history_coverage(player)
            prior = player.get("history_recovery") or {}
            failures = _player_failures(data, player)
            if coverage_ok and player.get("history_status") == "complete_last_10" and len(verified) == 10:
                state = "COMPLETE"
            elif coverage_ok and player.get("history_status") in {"complete_career_under_10", "no_prior_appearances_confirmed"}:
                state = "AUDITED_SHORT_CAREER"
            else:
                state = _classify("", failures)
            if state == "COMPLETE":
                next_action = "none"
            elif state == "AUDITED_SHORT_CAREER":
                next_action = "retain_audited_career_evidence"
            elif state == "RETRY_REQUIRED":
                next_action = "retry_failed_provider_or_use_another_source"
            elif state == "IDENTITY_UNVERIFIED":
                next_action = "resolve_exact_player_identity_before_importing_records"
            elif state == "BLOCKED_PROVIDER":
                next_action = "use_an_alternative_source_or_request_provider_access"
            else:
                next_action = "discover_and_verify_additional_scorecards"
            sources = list(dict.fromkeys(
                [str(value).strip() for value in (player.get("history_sources_checked") or []) if str(value).strip()]
                + [str(row.get("source_name") or "").strip() for row in verified if str(row.get("source_name") or "").strip()]
            ))
            player["history_recovery"] = {
                "target_match_key": key,
                "status": state,
                "verified_records": len(verified),
                "required_records": 10,
                "sources_checked": sources,
                "provider_failures": failures,
                "attempt_count": int(prior.get("attempt_count") or 0) + 1,
                "last_checked_at": checked_at,
                "next_action": next_action,
            }
            counts[state] += 1
    data["player_history_ledger"] = {
        "target_match_key": key,
        "published_squad_player_count": squad_total,
        "status_counts": counts,
        "complete": squad_total > 0 and counts["INCOMPLETE"] == 0 and counts["RETRY_REQUIRED"] == 0 and counts["IDENTITY_UNVERIFIED"] == 0 and counts["BLOCKED_PROVIDER"] == 0,
        "checked_at": checked_at,
    }
    return data


def validate_player_history_ledger(data):
    """Require a complete, fixture-bound recovery ledger for every current squad player."""
    match = data.get("target_match") or {}
    expected_key = "|".join(str(match.get(key) or "") for key in ("team_1", "team_2", "date"))
    ledger = data.get("player_history_ledger") or {}
    players = [
        player
        for team in (data.get("teams") or [])
        for player in (team.get("players") or [])
        if isinstance(player, dict) and str(player.get("name") or "").strip()
    ]
    if len(data.get("teams") or []) != 2 or not players:
        return False, "player-history ledger cannot validate an empty or incomplete squad."
    if ledger.get("target_match_key") != expected_key:
        return False, "player-history ledger belongs to a different fixture or is missing."
    if ledger.get("published_squad_player_count") != len(players):
        return False, "player-history ledger player count does not match the current report squad."
    counts = ledger.get("status_counts") or {}
    if sum(int(value or 0) for value in counts.values()) != len(players):
        return False, "player-history ledger status totals do not reconcile with the current report squad."
    if ledger.get("complete") is not True:
        return False, "player-history ledger is incomplete; at least one squad member needs recovery."
    for player in players:
        recovery = player.get("history_recovery") or {}
        state = recovery.get("status")
        records = player.get("recent_matches") or []
        if recovery.get("target_match_key") != expected_key:
            return False, str(player["name"]) + " has a missing or stale player-history recovery record."
        actual_verified = sum(1 for record in records if _record_is_verified(record))
        if recovery.get("required_records") != 10 or recovery.get("verified_records") != len(records) or actual_verified != len(records):
            return False, str(player["name"]) + " recovery counts do not reconcile with fully sourced retained history."
        if state == "COMPLETE":
            if len(records) != 10 or player.get("history_status") != "complete_last_10":
                return False, str(player["name"]) + " is incorrectly marked complete in the recovery ledger."
        elif state == "AUDITED_SHORT_CAREER":
            if len(records) >= 10 or player.get("history_status") not in {
                "complete_career_under_10", "no_prior_appearances_confirmed"
            }:
                return False, str(player["name"]) + " has an invalid audited-short-career ledger state."
        else:
            return False, str(player["name"]) + " is not complete in the player-history recovery ledger."
    return True, ""


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    refresh_player_history_ledger(data)
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    ledger = data["player_history_ledger"]
    print("Player-history recovery ledger: " + json.dumps(ledger["status_counts"], sort_keys=True))
    if not ledger["complete"]:
        print("Player-history ledger remains incomplete; report readiness gates stay blocked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
