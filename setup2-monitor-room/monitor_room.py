#!/usr/bin/env python3
"""Isolated MONITOR ROOM state machine. Standard-library only; no GOOGLE IT writes."""
from __future__ import annotations
import argparse
import json
import re
import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ROOT = Path(__file__).resolve().parent
from scripts.validate_research_ready import validate_player_history_coverage, validate_player_display_fields
INBOX = ROOT / "inbox"
STATE = ROOT / "state"
EVENTS = ROOT / "events"
CACHE = ROOT / "cache"
OUTPUT = ROOT / "output"
REQUIRED_SECTIONS = (
    "head_to_head", "team_form", "venue_last_10",
    "same_ground_last_5", "ground_stats", "team_1_players", "team_2_players",
)


def parse_time(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("A timestamp is required.")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Timestamps must include a timezone.")
    return parsed.astimezone(timezone.utc)


def match_key(match):
    teams_date = [str(match.get(k) or "").strip() for k in ("team_1", "team_2", "date")]
    venue = str(match.get("venue") or "").strip()
    fixture_ref = str(match.get("cricbuzz_match_id") or match.get("icc_match_url")
                       or match.get("bcci_match_url") or "").strip()
    if any(not x for x in teams_date) or teams_date[0].casefold() == teams_date[1].casefold() or not venue:
        raise ValueError("Fixture identity requires two different teams, date and venue.")
    return "|".join(teams_date + [venue, fixture_ref])


def safe_key(key):
    prefix = re.sub(r"[^A-Za-z0-9_.-]+", "_", key)[:80].strip("._-") or "match"
    return prefix + "-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def validate_report(report):
    if not isinstance(report, dict) or report.get("schema_version") != "1.0":
        raise ValueError("Unsupported or missing report schema_version.")
    if report.get("report_status") != "complete":
        raise ValueError("MONITOR ROOM rejects reports not marked complete.")
    match = report.get("match")
    if not isinstance(match, dict):
        raise ValueError("Report match object is missing.")
    key = match_key(match)
    parse_time(match.get("scheduled_start_utc"))
    if not str(match.get("venue") or "").strip():
        raise ValueError("Fixture venue is required.")
    sections = report.get("sections")
    if not isinstance(sections, dict):
        raise ValueError("Report sections are missing.")
    missing = [name for name in REQUIRED_SECTIONS
               if not isinstance(sections.get(name), dict)
               or sections[name].get("complete") is not True
               or not isinstance(sections[name].get("verified_records"), list)
               or not sections[name]["verified_records"]]
    if missing:
        raise ValueError("Incomplete or unverified report sections: " + ", ".join(missing))
    minimum_counts = {
        "head_to_head": 5, "team_form": 10, "venue_last_10": 10,
        "same_ground_last_5": 2, "ground_stats": 1,
    }
    short = [f"{name}={len(sections[name]['verified_records'])}/{count}"
             for name, count in minimum_counts.items()
             if len(sections[name]["verified_records"]) < count]
    if short:
        raise ValueError("Report sections do not meet required sample sizes: " + ", ".join(short))
    if report.get("report_stage") not in {"squad_preview", "final_xi"}:
        raise ValueError("Report stage must be a validated squad_preview or final_xi.")
    squads = report.get("published_squads")
    if not isinstance(squads, dict):
        raise ValueError("Published squads are missing.")
    for team in (match["team_1"], match["team_2"]):
        players = squads.get(team)
        if not isinstance(players, list) or not players or any(not str(p).strip() for p in players):
            raise ValueError(f"Published squad is missing or invalid for {team}.")
        if len({str(p).strip().casefold() for p in players}) != len(players):
            raise ValueError(f"Duplicate published-squad player for {team}.")
    stage = report["report_stage"]
    if len(sections["ground_stats"]["verified_records"]) != 1:
        raise ValueError("Ground metrics section must contain exactly one verified metric record.")
    expected_players = {}
    if stage == "squad_preview" and report.get("official_playing_xi"):
        raise ValueError("A verified-XI report must use the final_xi stage.")
    if stage == "final_xi":
        xi = report.get("official_playing_xi") or {}
        if not official_source_url(xi.get("source")):
            raise ValueError("Final-XI handoff requires an approved official XI source.")
        observed = parse_time(xi.get("observed_at") or xi.get("verified_at"))
        announced = parse_time(xi["announced_at"]) if xi.get("announced_at") else None
        if announced and announced > observed:
            raise ValueError("Final-XI announcement timestamp is later than its observation.")
        teams = xi.get("teams") or {}
        for team in (match["team_1"], match["team_2"]):
            names = [str(n).strip() for n in teams.get(team, [])]
            if len(names) != 11 or any(not n for n in names) or len({n.casefold() for n in names}) != 11:
                raise ValueError(f"Final-XI handoff requires exactly 11 unique players for {team}.")
            if not {n.casefold() for n in names}.issubset({n.casefold() for n in squads[team]}):
                raise ValueError(f"Final XI includes a player outside the published squad for {team}.")
            expected_players[team] = {n.casefold() for n in names}
    else:
        expected_players = {team: {str(n).strip().casefold() for n in squads[team]}
                            for team in (match["team_1"], match["team_2"])}
    for team, section_name in ((match["team_1"], "team_1_players"),
                               (match["team_2"], "team_2_players")):
        records = sections[section_name]["verified_records"]
        names = [str(row.get("name") or "").strip().casefold() for row in records if isinstance(row, dict)]
        if len(names) != len(records) or len(names) != len(set(names)) or set(names) != expected_players[team]:
            raise ValueError(f"{section_name} player records do not exactly match the required player list.")
        # Names alone are not a completed player panel. Validate retained history,
        # explicit no-appearance audits, timestamps, source checks and display cells.
        for row in records:
            name = str(row.get("name") or "").strip()
            status = str(row.get("history_status") or "")
            if status not in {"complete_last_10", "complete_career_under_10", "no_prior_appearances_confirmed"}:
                raise ValueError(f"{section_name} has incomplete history status for {name}.")
            checked_at = row.get("history_checked_at")
            try:
                checked = parse_time(checked_at)
            except (TypeError, ValueError):
                raise ValueError(f"{section_name} has no valid history check timestamp for {name}.")
            sources = row.get("history_sources_checked")
            if not isinstance(sources, list) or not sources or not all(str(source).startswith("https://") for source in sources):
                raise ValueError(f"{section_name} has no valid HTTPS history source audit for {name}.")
            recent = row.get("recent_matches")
            if not isinstance(recent, list) or len(recent) > 10:
                raise ValueError(f"{section_name} has invalid recent-match history for {name}.")
            if row.get("history_required_records", 10) != 10:
                raise ValueError(f"{section_name} changed the ten-match history target for {name}.")
            if row.get("history_verified_records", len(recent)) != len(recent):
                raise ValueError(f"{section_name} history record count does not reconcile for {name}.")
            coverage_ok, coverage_reason = validate_player_history_coverage(row)
            if not coverage_ok:
                raise ValueError(f"{section_name} history coverage is incomplete for {name}: {coverage_reason}")
            for history_record in recent:
                display_ok, display_reason = validate_player_display_fields(history_record, name)
                if not display_ok:
                    raise ValueError(f"{section_name} has a blank history display cell for {name}: {display_reason}")
    return key


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def ingest_report(path):
    report = read_json(path)
    key = validate_report(report)
    match = report["match"]
    source_path = Path(path)
    if source_path.parent.resolve() == INBOX.resolve():
        canonical_inbox = INBOX / (safe_key(key) + ".json")
        if source_path.resolve() != canonical_inbox.resolve():
            source_path.rename(canonical_inbox)
        path = canonical_inbox
    state_path = STATE / (safe_key(key) + ".json")
    squads = report["published_squads"]
    report_digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if state_path.exists():
        state = read_json(state_path)
        if state.get("match_key") != key:
            raise ValueError("State key collision; refusing to overwrite.")
        state["report_path"] = str(Path(path).as_posix())
        state["published_squads"] = {team: list(squads[team]) for team in (match["team_1"], match["team_2"])}
        if state.get("match_status") == "pre_match" and (state.get("official_xi") or {}).get("status") != "verified":
            state["active_players"] = {team: list(squads[team]) for team in (match["team_1"], match["team_2"])}
        if report.get("official_playing_xi"):
            xi = dict(report["official_playing_xi"])
            event = {
                "match_key": key, "source_url": xi.get("source"),
                "source_type": "official" if xi.get("announced_at") else xi.get("source_type"),
                "observed_at": xi.get("observed_at") or xi.get("verified_at") or xi.get("announced_at"),
                "announced_at": xi.get("announced_at"), "verification_method": xi.get("verification_method"),
                "teams": xi.get("teams"),
            }
            record_official_xi(state, event)
            trim_at_start(state, parse_time(event["observed_at"]))
        state["report_sha256"] = report_digest
        write_json(state_path, state)
        write_live_output(state)
        return state_path, state
    state = {
        "schema_version": "1.0", "match_key": key, "match": match, "report_sha256": report_digest,
        "report_path": str(Path(path).as_posix()),
        "activated": False, "watchdog_started": False,
        "toss": {"status": "pending", "outcome": None, "source": None, "observed_at": None},
        "official_xi": {"status": "pending", "source": None, "observed_at": None, "announced_at": None, "teams": {}},
        "published_squads": {team: list(squads[team]) for team in (match["team_1"], match["team_2"])},
        "active_players": {team: list(squads[team]) for team in (match["team_1"], match["team_2"])},
        "dismissed_players": {match["team_1"]: [], match["team_2"]: []},
        "match_status": "pre_match", "last_checked_at": None,
    }
    if report.get("official_playing_xi"):
        xi = dict(report["official_playing_xi"])
        event = {
            "match_key": key, "source_url": xi.get("source"),
            "source_type": "official" if xi.get("announced_at") else "official_live_scorecard",
            "observed_at": xi.get("observed_at") or xi.get("verified_at") or xi.get("announced_at"),
            "announced_at": xi.get("announced_at"), "verification_method": xi.get("verification_method"),
            "teams": xi.get("teams"),
        }
        record_official_xi(state, event)
        trim_at_start(state, parse_time(event["observed_at"]))
    write_json(state_path, state)
    write_live_output(state)
    return state_path, state


def write_live_output(state):
    """Write a monitor-owned report view; never mutate the GOOGLE IT source."""
    source = Path(state["report_path"])
    report = read_json(source)
    sections = report.setdefault("sections", {})
    report["monitor_room"] = {
        "toss": state.get("toss"),
        "official_xi": state.get("official_xi"),
        "match_status": state.get("match_status"),
        "dismissed_players": state.get("dismissed_players"),
    }
    for team, section_name in ((state["match"]["team_1"], "team_1_players"),
                               (state["match"]["team_2"], "team_2_players")):
        section = sections.setdefault(section_name, {})
        active = {name.casefold() for name in state["active_players"][team]}
        section["verified_records"] = [row for row in (section.get("verified_records") or [])
                                       if str(row.get("name") or "").casefold() in active]
        section["active_players"] = list(state["active_players"][team])
        section["dismissed_players"] = list(state["dismissed_players"][team])
    token = safe_key(state["match_key"])
    write_json(OUTPUT / token / "live_report.json", report)


def verify_event_identity(event, state):
    if event.get("match_key") != state["match_key"]:
        raise ValueError("Event fixture identity does not match this report.")
    source = str(event.get("source_url") or "")
    if urlparse(source).scheme != "https" or not urlparse(source).netloc:
        raise ValueError("Event requires an HTTPS source URL.")
    observed = parse_time(event.get("observed_at"))
    if observed > datetime.now(timezone.utc) + timedelta(minutes=1):
        raise ValueError("Event observation timestamp is in the future.")
    return observed


def official_source_url(value):
    from urllib.parse import urlparse
    host = (urlparse(str(value or "")).hostname or "").casefold().rstrip(".")
    allowed = ("icc-cricket.com","bcci.tv","scores-bcci.epicon.in","bccitv-widget.epicon.in",
        "ecb.co.uk","pcb.com.pk","cricket.co.za","nzc.nz","windiescricket.com",
        "tigercricket.com.bd","bcb.bd","srilankacricket.lk","cricket.af","cricketireland.ie",
        "afghanistancricket.net","zimcricket.org","kncb.nl","hkcricket.org",
        "cricketnepal.org.np","cricketmalaysia.com","cricketnamibia.com",
        "cricketscotland.com","emiratescricket.com","usacricket.org","ugandacricket.com",
        "cricket.com.au","cricket-australia.pulselive.com","nzcricket.co.nz","bcb.com.bd","bigbash.com.au","bplt20.com.bd","sa20.co.za",
        "perthscorchers.com.au","hobarthurricanes.com.au","gulfgiants.com",
        "dubaicapitals.com","ilt20.ae")
    return any(host == item or host.endswith("." + item) for item in allowed)


def record_toss(state, event):
    observed = verify_event_identity(event, state)
    if event.get("source_type") != "official" or not official_source_url(event.get("source_url")):
        raise ValueError("Toss must be sourced from an approved official cricket source.")
    if not str(event.get("outcome") or "").strip():
        raise ValueError("Toss outcome is empty.")
    current = state.get("toss") or {}
    if current.get("status") == "verified" and current.get("outcome") == event["outcome"] and current.get("source") == event["source_url"]:
        return
    state["toss"] = {"status": "verified", "outcome": event["outcome"],
                     "source": event["source_url"], "observed_at": observed.isoformat()}


def record_official_xi(state, event):
    observed = verify_event_identity(event, state)
    if event.get("source_type") not in {"official", "official_live_scorecard"} or not official_source_url(event.get("source_url")):
        raise ValueError("Playing XI must come from an approved official cricket source.")
    announced = parse_time(event["announced_at"]) if event.get("announced_at") else None
    if announced and announced > observed:
        raise ValueError("XI announcement timestamp cannot be later than its observation timestamp.")
    if not announced and not (event.get("source_type") == "official_live_scorecard"
            and "exact fixture" in str(event.get("verification_method") or "").casefold()
            and "scorecard" in str(event.get("verification_method") or "").casefold()
            and "11" in str(event.get("verification_method") or "")):
        raise ValueError("Official XI needs an announcement timestamp or verified official scorecard evidence.")
    teams = event.get("teams")
    expected = (state["match"]["team_1"], state["match"]["team_2"])
    if not isinstance(teams, dict):
        raise ValueError("Official XI teams are missing.")
    normalized = {}
    for team in expected:
        players = teams.get(team)
        if not isinstance(players, list) or len(players) != 11:
            raise ValueError(f"Official XI must contain exactly 11 players for {team}.")
        names = [str(p).strip() for p in players]
        if any(not p for p in names) or len({p.casefold() for p in names}) != 11:
            raise ValueError(f"Official XI has blank or duplicate players for {team}.")
        normalized[team] = names
    if set(teams) != set(expected):
        raise ValueError("Official XI contains unexpected or missing teams.")
    current_xi = state.get("official_xi") or {}
    if (current_xi.get("status") == "verified"
            and state.get("match_status") == "live"
            and current_xi.get("teams") != normalized):
        raise ValueError("Official XI cannot be changed after match start.")
    if current_xi.get("status") == "verified" and current_xi.get("source") == event["source_url"] and current_xi.get("teams") == normalized:
        return
    state["official_xi"] = {"status": "verified", "source": event["source_url"],
                            "observed_at": observed.isoformat(),
                            "announced_at": announced.isoformat() if announced else None,
                            "verification_method": event.get("verification_method"),
                            "teams": normalized}


def trim_at_start(state, now):
    """Apply a verified XI immediately without re-adding dismissed players later."""
    start = parse_time(state["match"]["scheduled_start_utc"])
    xi = state["official_xi"]
    if xi.get("status") != "verified" or state.get("match_status") == "completed":
        return False
    changed = False
    teams = (state["match"]["team_1"], state["match"]["team_2"])
    xi_teams = {team: list(xi["teams"][team]) for team in teams}
    applied = state.get("xi_applied_teams")

    if not state.get("xi_trimmed"):
        if state.get("match_status") == "live":
            # Migrate older live state without restoring players already dismissed.
            state["xi_trimmed"] = True
            state["xi_applied_teams"] = xi_teams
        else:
            state["active_players"] = {team: list(xi_teams[team]) for team in teams}
            state["xi_trimmed"] = True
            state["xi_applied_teams"] = xi_teams
            state["xi_trimmed_at"] = now.isoformat()
        changed = True
    elif not isinstance(applied, dict):
        # Backfill the XI snapshot for old state while preserving the live list.
        state["xi_applied_teams"] = xi_teams
        changed = True
    elif applied != xi_teams:
        if state.get("match_status") == "live":
            raise ValueError("Official XI cannot be changed after match start.")
        state["active_players"] = {team: list(xi_teams[team]) for team in teams}
        state["xi_applied_teams"] = xi_teams
        state["xi_trimmed_at"] = now.isoformat()
        changed = True

    if now >= start and state.get("match_status") == "pre_match":
        state["match_status"] = "live"
        state["match_started_at"] = now.isoformat()
        changed = True
    return changed


def approved_scorecard_url(value):
    from urllib.parse import urlparse
    host = (urlparse(str(value or "")).hostname or "").casefold().rstrip(".")
    return official_source_url(value) or any(host == h or host.endswith("." + h)
        for h in ("cricbuzz.com", "sportmonks.com"))


def apply_live_scorecard(state, event):
    observed = verify_event_identity(event, state)
    if state.get("match_status") != "live":
        raise ValueError("Dismissal updates are accepted only after match start and XI trimming.")
    prior = state.get("last_scorecard_observed_at")
    if prior and observed <= parse_time(prior):
        raise ValueError("Stale or duplicate scorecard snapshot rejected.")
    if event.get("source_type") not in {"official", "approved_live_scorecard"} or not approved_scorecard_url(event.get("source_url")):
        raise ValueError("Scorecard source is not approved.")
    teams = event.get("teams")
    expected = (state["match"]["team_1"], state["match"]["team_2"])
    if not isinstance(teams, dict) or set(teams) != set(expected):
        raise ValueError("Scorecard must contain exactly both fixture teams.")
    changes = []
    for team in expected:
        rows = teams[team]
        if not isinstance(rows, list) or not rows:
            raise ValueError(f"Scorecard rows missing for {team}.")
        registered = {p.casefold(): p for p in state["official_xi"]["teams"][team]}
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("Malformed scorecard player row.")
            status = str(row.get("status") or "").casefold()
            if status != "out":
                continue
            name = str(row.get("name") or "").strip()
            canonical = name.casefold()
            if canonical not in registered:
                raise ValueError(f"Dismissed player is not in verified XI: {name}")
            actual = registered[canonical]
            if actual not in state["dismissed_players"][team]:
                state["dismissed_players"][team].append(actual)
                changes.append(actual)
    for team in expected:
        dismissed = {p.casefold() for p in state["dismissed_players"][team]}
        state["active_players"][team] = [p for p in state["active_players"][team]
                                         if p.casefold() not in dismissed]
    state["last_scorecard_observed_at"] = observed.isoformat()
    state["last_scorecard_source"] = event["source_url"]
    return changes


def tick(state, now, toss_event=None, xi_event=None, scorecard_event=None):
    start = parse_time(state["match"]["scheduled_start_utc"])
    now = now.astimezone(timezone.utc)
    if now < start - timedelta(hours=1):
        state["last_checked_at"] = now.isoformat()
        return "waiting_for_watchdog_window"
    state["activated"] = True
    state["watchdog_started"] = True
    if toss_event:
        record_toss(state, toss_event)
    if xi_event:
        record_official_xi(state, xi_event)
    trimmed = trim_at_start(state, now)
    if scorecard_event and state["match_status"] == "live":
        apply_live_scorecard(state, scorecard_event)
    state["last_checked_at"] = now.isoformat()
    return "xi_trimmed_at_match_start" if trimmed else "watchdog_active"


def cleanup_match(key):
    """Delete only MONITOR ROOM-owned paths for this exact match key."""
    token = safe_key(key)
    targets = [STATE / (token + ".json"), EVENTS / token, CACHE / token, OUTPUT / token,
               INBOX / (token + ".json")]
    for target in targets:
        if target.is_dir():
            import shutil
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
    remaining = [str(p) for p in targets if p.exists()]
    if remaining:
        raise RuntimeError("MONITOR ROOM cleanup verification failed: " + ", ".join(remaining))
    return True


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    ingest = sub.add_parser("ingest"); ingest.add_argument("report")
    watch = sub.add_parser("tick"); watch.add_argument("match_key"); watch.add_argument("--now")
    clean = sub.add_parser("cleanup"); clean.add_argument("match_key")
    args = parser.parse_args()
    if args.command == "ingest":
        path, state = ingest_report(args.report)
        print(json.dumps({"accepted": True, "match_key": state["match_key"], "state_path": str(path)}))
    elif args.command == "tick":
        path = STATE / (safe_key(args.match_key) + ".json")
        state = read_json(path)
        now = parse_time(args.now) if args.now else datetime.now(timezone.utc)
        result = tick(state, now)
        write_json(path, state)
        write_live_output(state)
        print(json.dumps({"status": result, "match_key": state["match_key"]}))
    else:
        cleanup_match(args.match_key)
        print(json.dumps({"cleaned": True, "match_key": args.match_key}))


if __name__ == "__main__":
    main()
