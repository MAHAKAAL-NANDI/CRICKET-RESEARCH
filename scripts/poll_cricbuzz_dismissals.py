#!/usr/bin/env python3
"""Poll Cricbuzz's public, unofficial match-centre endpoints for confirmed dismissals.

This is an experimental personal-use adapter. Cricbuzz does not publish this API;
the endpoint and payload may change or become unavailable without notice.
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Direct `python scripts/<name>.py` execution puts scripts/, not the repo root,
# on sys.path. Add the root so shared `scripts.*` imports resolve in Actions.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
RESEARCH = ROOT / "data" / "research.json"
BASE = "https://www.cricbuzz.com/api/mcenter"


def fetch_json(url):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; NandiCricketResearch/1.0)",
            "Accept": "application/json,text/plain,*/*",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            if response.status == 204:
                return {}
            if response.status != 200:
                raise RuntimeError(f"HTTP {response.status} from Cricbuzz")
            body = response.read()
            return json.loads(body.decode("utf-8")) if body.strip() else {}
    except urllib.error.HTTPError as exc:
        # Cricbuzz sometimes answers an upcoming/non-live fixture with HTTP 204
        # through urllib's HTTPError path. That means "no live payload", not a
        # failed dismissal monitor; let the next provider run.
        if exc.code == 204:
            return {}
        raise


def dig(obj, *path):
    for key in path:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(key)
    return obj


def extract_status(live_payload):
    candidates = [
        dig(live_payload, "matchHeader", "state"),
        dig(live_payload, "matchHeader", "status"),
        live_payload.get("status") if isinstance(live_payload, dict) else None,
    ]
    for value in candidates:
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""

def normalize_team(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()



def validate_registered_official_xi(research):
    """Require verified XI provenance and an exact registered 11-player list."""
    from scripts.xi_validation import validate_official_xi, normalized_name

    confirmed, reason = validate_official_xi(research)
    if not confirmed:
        return False, reason
    match = research.get("target_match") or {}
    xi = research.get("official_playing_xi") or {}
    expected = {
        normalize_team(team): {normalized_name(name) for name in (xi.get("teams") or {}).get(team, [])}
        for team in (match.get("team_1"), match.get("team_2"))
    }
    actual = {}
    for team in research.get("teams") or []:
        team_key = normalize_team(team.get("name"))
        players = team.get("players") or []
        if not team_key or team_key in actual:
            return False, "Registered team list is missing or duplicates a fixture team."
        names = [normalized_name(player.get("name")) for player in players if isinstance(player, dict)]
        if len(names) != 11 or any(not name for name in names) or len(set(names)) != 11:
            return False, "Registered team list must contain exactly 11 unique named players."
        actual[team_key] = set(names)
    if set(actual) != set(expected):
        return False, "Registered teams do not exactly match the verified fixture XI teams."
    for team_key, names in expected.items():
        if len(names) != 11 or actual.get(team_key) != names:
            return False, "Registered players are not exactly the 11 verified official XI names."
    return True, "Registered player lists match the verified official XIs."


def extract_team_names(live_payload):
    header = live_payload.get("matchHeader") if isinstance(live_payload, dict) else {}
    if not isinstance(header, dict):
        return set()
    names = set()
    for side in ("team1", "team2"):
        team = header.get(side)
        if isinstance(team, dict):
            name = team.get("name") or team.get("teamName") or team.get("shortName")
        else:
            name = team if isinstance(team, str) else None
        if name:
            names.add(normalize_team(name))
    return names


def fixture_matches_payload(match, live_payload):
    expected = {normalize_team(match.get("team_1")), normalize_team(match.get("team_2"))}
    expected.discard("")
    return len(expected) == 2 and extract_team_names(live_payload) == expected


def is_terminal_status(status):
    """Accept only explicit terminal provider states, never substring matches."""
    value = re.sub(r"[^a-z0-9]+", " ", str(status or "").casefold()).strip()
    return value in {
        "complete", "completed", "result", "match tied", "tied",
        "drawn", "abandoned", "no result", "cancelled", "canceled",
    }


def write_skipped_outputs(output_path=None):
    """Write valid empty outputs when official XI is not yet verified."""
    output_path = output_path or os.getenv("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as output:
            output.write("newly_out=[]\n")
            output.write("snapshot_changed=false\n")


def bind_live_snapshot(research, match_id):
    """Bind the confirmed live dismissal snapshot to this exact Cricbuzz fixture."""
    state = research.setdefault("live_state", {})
    state["match_id"] = str(match_id)
    state["match_status"] = "live"
    return state


def is_live_status(status):
    value = re.sub(r"[^a-z0-9]+", " ", str(status or "").casefold()).strip()
    if is_terminal_status(value):
        return False
    return value in {"live", "innings break", "in progress", "stumps", "innings", "day 1", "day 2", "day 3", "day 4", "day 5"} or value.startswith(("live ", "need ", "opt "))


def scorecard_teams(payload):
    """Convert Cricbuzz scoreCard innings data to normalized team/player entries."""
    result = {}
    scorecards = payload.get("scoreCard") or payload.get("scorecard") or []
    if isinstance(scorecards, dict):
        scorecards = scorecards.get("scoreCard") or scorecards.get("inningsScoreList") or []
    if not isinstance(scorecards, list):
        raise RuntimeError("Unexpected Cricbuzz scorecard shape: scoreCard is not a list")

    for innings in scorecards:
        batting = innings.get("batTeamDetails") or {}
        team_name = batting.get("batTeamName") or batting.get("batTeamShortName") or ""
        batsmen = batting.get("batsmenData") or {}
        if isinstance(batsmen, list):
            entries = batsmen
        elif isinstance(batsmen, dict):
            entries = list(batsmen.values())
        else:
            entries = []
        if not team_name:
            team_name = innings.get("batTeamName") or ""
        if not team_name:
            continue
        bucket = result.setdefault(team_name, {})
        dismissed_in_innings = set()
        for batter in entries:
            if not isinstance(batter, dict):
                continue
            name = batter.get("batName") or batter.get("name") or batter.get("playerName")
            out_desc = batter.get("outDesc") or batter.get("dismissal") or ""
            description = str(out_desc).strip().casefold()
            confirmed = bool(description) and description not in {
                "not out", "batting", "did not bat", "dnb", "yet to bat"
            } and "retired hurt" not in description
            if name and confirmed:
                bucket[name] = {"name": name, "status": "out"}
                dismissed_in_innings.add(name)

        # Cricbuzz scorecards expose the innings wicket total separately from
        # batter rows. Reject contradictory snapshots instead of removing too
        # many players from the active list.
        score_details = innings.get("scoreDetails") or {}
        wicket_value = score_details.get("wickets", score_details.get("wkts"))
        if wicket_value is not None:
            try:
                wicket_total = int(wicket_value)
            except (TypeError, ValueError):
                raise RuntimeError("Cricbuzz scorecard has an invalid innings wicket total")
            if wicket_total < len(dismissed_in_innings):
                raise RuntimeError(
                    f"Cricbuzz dismissal rows ({len(dismissed_in_innings)}) exceed innings wickets ({wicket_total}) "
                    f"for {team_name}; refusing this snapshot"
                )
    return [{"name": team, "players": list(players.values())}
            for team, players in result.items()]



def cricket_australia_scorecard_teams(match, research, cricbuzz_match_id):
    """Use the fixture-bound Cricket Australia scorecard if Cricbuzz is contradictory."""
    fixture_id = ""
    source_url = ""
    for source in match.get("sources") or []:
        try:
            parsed = urllib.parse.urlparse(str(source))
            query = urllib.parse.parse_qs(parsed.query)
            candidate = (query.get("fixtureId") or [""])[0]
            if parsed.hostname == "apiv2.cricket.com.au" and parsed.path.endswith("/views/scorecard") and candidate.isdigit():
                fixture_id, source_url = candidate, str(source)
                break
        except (TypeError, ValueError):
            continue
    if not fixture_id:
        raise RuntimeError("No fixture-bound Cricket Australia scorecard URL is recorded for this match.")

    url = (
        "https://apiv2.cricket.com.au/web/views/scorecard?"
        + urllib.parse.urlencode({"fixtureId": fixture_id, "jsconfig": "eccn:true", "format": "json"})
    )
    card = fetch_json(url)
    fixture = card.get("fixture") or {}
    returned_id = str(fixture.get("id") or fixture_id)
    if returned_id != fixture_id:
        raise RuntimeError("Cricket Australia returned a different fixture ID.")

    def team_name(side):
        value = fixture.get(side + "Team")
        if isinstance(value, dict):
            value = value.get("displayName") or value.get("name") or value.get("fullName")
        return str(value or fixture.get(side + "TeamName") or fixture.get(side + "TeamShortName") or "").strip()

    team_ids = {
        str(fixture.get("homeTeamId") or ""): team_name("home"),
        str(fixture.get("awayTeamId") or ""): team_name("away"),
    }
    team_ids = {key: value for key, value in team_ids.items() if key and value}
    target_match = research.get("target_match", {})
    # Preserve the repository's team_1/team_2 order in the normalized output.
    # A set is still used for exact fixture validation, but never for output
    # ordering because Python set iteration is intentionally nondeterministic.
    ordered_expected = [
        normalize_team(target_match.get("team_1")),
        normalize_team(target_match.get("team_2")),
    ]
    expected = set(ordered_expected)
    if len(expected) != 2 or len(team_ids) != 2 or {normalize_team(value) for value in team_ids.values()} != expected:
        raise RuntimeError("Cricket Australia scorecard teams do not exactly match the active fixture.")

    player_names = {
        str(player.get("id")): str(player.get("displayName") or player.get("name") or player.get("fullName") or "").strip()
        for player in (card.get("players") or [])
        if isinstance(player, dict) and player.get("id") is not None
    }
    innings = fixture.get("innings") or []
    if not isinstance(innings, list) or not innings:
        raise RuntimeError("Cricket Australia scorecard has no innings; refusing dismissal update.")

    dismissed_by_team = {normalize_team(value): set() for value in team_ids.values()}
    batting_rows = 0
    for inning in innings:
        if not isinstance(inning, dict):
            continue
        batting_team = team_ids.get(str(inning.get("battingTeamId") or ""))
        rows = inning.get("batsmen") or inning.get("batting") or []
        if not batting_team or not isinstance(rows, list):
            raise RuntimeError("Cricket Australia scorecard has an unrecognized innings structure.")
        for row in rows:
            if not isinstance(row, dict):
                continue
            batting_rows += 1
            player = player_names.get(str(row.get("playerId") or ""), "")
            description = str(row.get("dismissalText") or row.get("dismissal") or row.get("howOut") or "").strip()
            normalized_description = re.sub(r"[^a-z0-9]+", " ", description.casefold()).strip()
            if not player or not normalized_description:
                continue
            if normalized_description in {"not out", "did not bat", "dnb", "yet to bat", "retired hurt"} or "retired hurt" in normalized_description:
                continue
            dismissed_by_team[normalize_team(batting_team)].add(re.sub(r"[^a-z0-9]+", " ", player.casefold()).strip())

    if batting_rows == 0:
        raise RuntimeError("Cricket Australia scorecard contains no batter rows; refusing dismissal update.")

    from update_dismissals import canonical
    registered_by_team = {}
    for team in research.get("teams", [])[:2]:
        key = normalize_team(team.get("name"))
        registered_by_team[key] = {
            canonical(player.get("name")): str(player.get("name"))
            for player in team.get("players", [])
            if player.get("name")
        }

    normalized_teams = []
    for team_key in ordered_expected:
        registered = registered_by_team.get(team_key) or {}
        if not registered:
            raise RuntimeError("Registered playing-XI players are missing for a Cricket Australia team.")
        unknown = dismissed_by_team.get(team_key, set()) - set(registered)
        if unknown:
            raise RuntimeError("Cricket Australia dismissed names are not in the registered XI: " + ", ".join(sorted(unknown)))
        normalized_teams.append({
            "name": next(name for name in team_ids.values() if normalize_team(name) == team_key),
            "players": [
                {"name": registered_name, "status": "out" if canonical_name in dismissed_by_team.get(team_key, set()) else "not_out"}
                for canonical_name, registered_name in registered.items()
            ],
        })

    source = (
        "Cricket Australia official scorecard fixtureId=" + fixture_id
        + "; Cricbuzz match " + str(cricbuzz_match_id)
        + "; " + source_url
    )
    return normalized_teams, source

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--match-id", default=os.getenv("CRICBUZZ_MATCH_ID", "").strip())
    args = parser.parse_args()
    if not args.match_id or not re.fullmatch(r"\d{4,}", args.match_id):
        raise SystemExit("Set CRICBUZZ_MATCH_ID repository variable or pass --match-id.")
    if not RESEARCH.exists():
        raise SystemExit("data/research.json not found")

    live = fetch_json(f"{BASE}/comm/{args.match_id}")
    status = extract_status(live)
    research = json.loads(RESEARCH.read_text(encoding="utf-8"))
    match = research.get("target_match") or {}
    configured_id = str(match.get("cricbuzz_match_id") or "").strip()
    # A repository variable/manual input may supply the active match ID, but it
    # is bound to this fixture only after Cricbuzz's own team names match exactly.
    if configured_id and configured_id != args.match_id:
        print("Configured Cricbuzz ID differs from the active fixture; no changes made.")
        return 0
    if not fixture_matches_payload(match, live):
        print("Cricbuzz team names do not exactly match the active fixture; no changes made.")
        return 0
    if not configured_id:
        match["cricbuzz_match_id"] = args.match_id
    terminal = is_terminal_status(status)
    if terminal:
        from datetime import datetime, timezone
        research["target_match"] = match
        research["live_state"] = {
            **(research.get("live_state") or {}),
            "match_status": "completed",
            "provider_status": status,
            "cricbuzz_match_id": args.match_id,
            "status_source": f"{BASE}/comm/{args.match_id}",
            "status_checked_at": datetime.now(timezone.utc).isoformat(),
        }
        RESEARCH.write_text(json.dumps(research, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("Authoritative terminal status recorded for the exact team-matched active fixture.")
        return 0
    if not is_live_status(status):
        print(json.dumps({"status": "not_live_or_unrecognized", "provider_status": status}))
        return 0

    # Never apply a live dismissal against the published squad list. Require
    # first-party XI provenance and registered rows matching exactly those 11.
    xi_ready, xi_reason = validate_registered_official_xi(research)
    if not xi_ready:
        write_skipped_outputs()
        print("Cricbuzz live dismissal update skipped: " + xi_reason)
        return 0

    try:
        scorecard = fetch_json(f"{BASE}/scorecard/{args.match_id}")
        teams = scorecard_teams(scorecard)
        if not teams:
            raise RuntimeError("Cricbuzz scorecard contained no recognizable batting innings.")
        score_source = f"Cricbuzz public match-centre scorecard {args.match_id}"
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, RuntimeError, ValueError) as cricbuzz_error:
        print("Cricbuzz scorecard unavailable or contradictory (" + str(cricbuzz_error) + "); trying the fixture-bound official Cricket Australia scorecard.")
        teams, score_source = cricket_australia_scorecard_teams(match, research, args.match_id)

    normalized = {
        "match_status": "live",
        "source": score_source,
        "teams": teams,
    }
    # The script directory is on sys.path when this file is executed directly.
    from update_dismissals import apply_dismissals
    from scripts.live_match_display import extract_live_display
    from datetime import datetime, timezone, timedelta

    research["target_match"] = match
    live_state = research.get("live_state") or {}
    previous_dismissals = sorted(
        str(name).casefold() for name in live_state.get("dismissed_players", [])
    )
    previous_display = dict(live_state.get("live_display") or {})
    newly_out = apply_dismissals(research, normalized, preserve_existing=True)
    bind_live_snapshot(research, args.match_id)
    live_state = research.setdefault("live_state", {})
    # Only Cricbuzz's explicit scorecard flags can populate current players.
    # Never infer a striker, incoming batter, or bowler from the XI or role order.
    display = extract_live_display(scorecard, research, score_source, live) if "scorecard" in locals() and score_source.startswith("Cricbuzz public") else {}
    comparable_keys = (
        "status", "batting_team", "bowling_team", "current_batters",
        "next_expected_batter", "current_bowler", "next_expected_bowler", "source",
    )
    display_changed = any(previous_display.get(key) != display.get(key) for key in comparable_keys)
    if display:
        display["checked_at"] = datetime.now(timezone.utc).isoformat()
    live_state["live_display"] = display
    current_dismissals = sorted(
        str(name).casefold() for name in live_state.get("dismissed_players", [])
    )
    snapshot_changed = previous_dismissals != current_dismissals or display_changed
    previous_checked = str(previous_display.get("checked_at") or "")
    heartbeat_due = True
    try:
        checked = datetime.fromisoformat(previous_checked.replace("Z", "+00:00"))
        heartbeat_due = datetime.now(timezone.utc) - checked.astimezone(timezone.utc) >= timedelta(minutes=10)
    except (TypeError, ValueError):
        heartbeat_due = True
    # Persist changes immediately; refresh the timestamp every ten minutes even
    # when the scorecard is unchanged so the live display does not go stale.
    if snapshot_changed or heartbeat_due:
        RESEARCH.write_text(json.dumps(research, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    output_path = os.getenv("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as output:
            output.write("newly_out=" + json.dumps(newly_out, ensure_ascii=False) + "\n")
            output.write("snapshot_changed=" + ("true" if snapshot_changed else "false") + "\n")
    print(json.dumps({
        "provider": "Cricbuzz unofficial public endpoints",
        "match_id": args.match_id,
        "provider_status": status,
        "newly_confirmed_dismissals": newly_out,
        "all_removed_players": research.get("live_state", {}).get("dismissed_players", []),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, RuntimeError, ValueError) as exc:
        print(f"Cricbuzz dismissal poll failed safely: {exc}", file=sys.stderr)
        sys.exit(1)
