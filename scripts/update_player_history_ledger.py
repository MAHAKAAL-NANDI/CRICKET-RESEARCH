#!/usr/bin/env python3
"""Persist an auditable recovery state for every published-squad player history."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

DATA = Path("data/research.json")
try:
    from scripts.history_provenance import is_complete_history_provenance
except ModuleNotFoundError:
    from history_provenance import is_complete_history_provenance

try:
    from scripts.history_verification import verify_record, verified_records
except ModuleNotFoundError:
    from history_verification import verify_record, verified_records


def fixture_key(data):
    match = data.get("target_match") or {}
    return "|".join(str(match.get(key) or "") for key in ("team_1", "team_2", "date"))


def _record_is_verified(record, player_name=None):
    if not verify_record(record, player_name)[0]:
        return False
    if not is_complete_history_provenance(record):
        return False
    if not str(record.get("opponent") or "").strip():
        return False
    return (isinstance(record.get("batting"), dict) and bool(record.get("batting"))
            and isinstance(record.get("bowling"), dict) and bool(record.get("bowling")))


def _player_failures(data, player):
    name = str(player.get("name") or "")
    failures = {}
    for field, provider in (
        ("google_player_history_failures", "Google discovery"),
        ("espncricinfo_direct_failures", "ESPNcricinfo"),
    ):
        value = data.get(field) or {}
        if isinstance(value, dict) and value.get(name):
            failures[provider] = str(value[name])
    recovery = player.get("opencricket_history_recovery") or {}
    if recovery.get("last_error"):
        failures["OpenCricket"] = str(recovery["last_error"])
    for field, provider in (
        ("cricbuzz_player_history_failures", "Cricbuzz"),
        ("cricket_australia_player_history_failures", "Cricket Australia"),
        ("northern_territory_cricket_history_failures", "Northern Territory Cricket"),
        ("advancecricket_short_career_failures", "AdvanceCricket career audit"),
        ("nzc_archive_player_history_failures", "New Zealand Cricket official archive"),
    ):
        value = data.get(field) or {}
        if isinstance(value, dict) and value.get(name):
            failures[provider] = str(value[name])
    return failures


def _is_identity_discovery_failure(message):
    """Recognize identity-resolution failures without matching substrings such as 'unambiguous'."""
    normalized = re.sub(r"[^a-z0-9]+", " ", str(message or "").casefold()).strip()
    patterns = (
        r"\bidentity\b",
        r"\bambiguous\b",
        r"\bexact name\b",
        r"\bprofile link\b",
        r"\bno unique\b",
        r"\bno unambiguous\b",
        r"\bnot\s+(?:identify|identified|find|found|resolve|resolved)\b.*\bunambiguous\b",
    )
    return any(re.search(pattern, normalized) for pattern in patterns)


def _classify(status, failures):
    if status == "COMPLETE" or status == "AUDITED_SHORT_CAREER":
        return status
    messages = " ".join(failures.values()).casefold()
    if any(term in messages for term in ("http 403", "error 403", "search_blocked_403", "http 429", "error 429", "search_blocked_429", "http 5", "error 5", "timeout", "timed out", "temporarily", "connection", "rate limit", "search_challenge")):
        return "RETRY_REQUIRED"
    if any(_is_identity_discovery_failure(message) for message in failures.values()):
        return "IDENTITY_UNVERIFIED"
    return "INCOMPLETE"


def refresh_player_history_ledger(data, checked_at=None):
    """Update status without ever promoting an unverified/partial history."""
    try:
        from scripts.validate_research_ready import fixture_gender, validate_player_history_coverage
    except ImportError:
        from validate_research_ready import fixture_gender, validate_player_history_coverage

    checked_at = checked_at or datetime.now(timezone.utc).isoformat()
    key = fixture_key(data)
    target_gender = fixture_gender(data.get("target_match") or {})
    squad_total = 0
    counts = {name: 0 for name in ("COMPLETE", "AUDITED_SHORT_CAREER", "INCOMPLETE", "RETRY_REQUIRED", "IDENTITY_UNVERIFIED")}
    for team in data.get("teams") or []:
        for player in team.get("players") or []:
            if not isinstance(player, dict) or not str(player.get("name") or "").strip():
                continue
            squad_total += 1
            records = player.get("recent_matches") or []
            verified = verified_records(records, player.get("name"), target_gender=target_gender)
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
                audited_ok, _ = validate_player_history_coverage(player, target_gender)
                if not audited_ok:
                    player["history_status"] = provisional_status
            coverage_ok, _ = validate_player_history_coverage(player, target_gender)
            prior = player.get("history_recovery") or {}
            failures = _player_failures(data, player)
            # A verified official NZC profile resolves player identity. Ignore
            # stale Google/ESPN profile-discovery failures, but preserve all
            # collection/transport failures and keep history coverage strict.
            if player.get("nzc_archive_profile_verified") is True:
                for provider in ("Google discovery", "ESPNcricinfo"):
                    message = failures.get(provider, "").casefold()
                    if _is_identity_discovery_failure(message):
                        failures.pop(provider, None)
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
        "complete": squad_total > 0 and counts["INCOMPLETE"] == 0 and counts["RETRY_REQUIRED"] == 0 and counts["IDENTITY_UNVERIFIED"] == 0,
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
    try:
        from scripts.validate_research_ready import fixture_gender
    except ImportError:
        from validate_research_ready import fixture_gender
    target_gender = fixture_gender(match)
    for player in players:
        recovery = player.get("history_recovery") or {}
        state = recovery.get("status")
        records = player.get("recent_matches") or []
        if recovery.get("target_match_key") != expected_key:
            return False, str(player["name"]) + " has a missing or stale player-history recovery record."
        actual_verified = len(verified_records(records, player.get("name"), target_gender=target_gender))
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
