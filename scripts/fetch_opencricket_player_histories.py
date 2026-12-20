#!/usr/bin/env python3
"""Supplement missing squad-player T20 histories from the OpenCricket Starter API.

Searches only players with no verified match rows in the Cricsheet archive.
Uses exact player-name matches, explicit T20 match detail and scorecards, and
never invents figures. The Starter plan exposes player career splits for the
full archive and match/scorecard data from the last 12 months.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
BASE = "https://opencricketapi.com/v1"
USER_AGENT = "Nandi-Cricket-Research/1.0"
MIN_INTERVAL = 6.15
MAX_PROFILE_CANDIDATES = 5
MAX_T20_MATCHES_PER_PLAYER = 3


def norm(value):
    return re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())


def iso_date(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def career_t20_payload(profile, profile_meta, player_id):
    career = profile.get("career") or {}
    split = career.get("T20") or {}
    batting = split.get("batting") or {}
    bowling = split.get("bowling") or {}
    if not split:
        return None
    api_url = BASE + "/players/" + urllib.parse.quote(str(player_id), safe="")
    return {
        "format": "T20",
        "matches": int(batting.get("matches") or 0),
        "batting": {
            "matches": int(batting.get("matches") or 0),
            "innings": int(batting.get("innings") or 0),
            "not_outs": int(batting.get("not_outs") or 0),
            "runs": int(batting.get("runs") or 0),
            "balls": int(batting.get("balls") or 0),
            "fours": int(batting.get("fours") or 0),
            "sixes": int(batting.get("sixes") or 0),
            "average": batting.get("average"),
            "strike_rate": batting.get("strike_rate"),
            "highest": batting.get("highest"),
        },
        "bowling": {
            "innings": int(bowling.get("innings") or 0),
            "overs": str(bowling.get("overs") or "0"),
            "balls": int(bowling.get("balls") or 0),
            "runs": int(bowling.get("runs") or 0),
            "wickets": int(bowling.get("wickets") or 0),
            "maidens": int(bowling.get("maidens") or 0),
            "average": bowling.get("average"),
            "economy": bowling.get("economy"),
            "strike_rate": bowling.get("strike_rate"),
            "best": bowling.get("best"),
        },
        "source_name": "OpenCricket API player career profile",
        "source_url": str(profile_meta.get("source_url") or api_url),
        "api_url": api_url,
        "licence": profile_meta.get("licence"),
        "licence_url": profile_meta.get("licence_url"),
        "plan": profile_meta.get("plan"),
    }


class OpenCricketClient:
    def __init__(self, api_key, min_interval=MIN_INTERVAL):
        self.api_key = api_key
        self.min_interval = min_interval
        self.last_request = 0.0
        self.requests = 0
        self.quota_remaining = None
        self.quota_limit = None
        self.plan = None

    def get(self, path, params=None):
        query = urllib.parse.urlencode(params or {})
        url = BASE + path + (("?" + query) if query else "")
        for attempt in range(3):
            elapsed = time.monotonic() - self.last_request
            if self.last_request and elapsed < self.min_interval:
                time.sleep(self.min_interval - elapsed)
            request = urllib.request.Request(
                url,
                headers={
                    "Authorization": "Bearer " + self.api_key,
                    "Accept": "application/json",
                    "User-Agent": USER_AGENT,
                },
            )
            self.last_request = time.monotonic()
            self.requests += 1
            try:
                with urllib.request.urlopen(request, timeout=35) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                    self.plan = response.headers.get("X-Plan", self.plan)
                    self.quota_remaining = response.headers.get("X-Quota-Remaining", self.quota_remaining)
                    self.quota_limit = response.headers.get("X-Quota-Limit", self.quota_limit)
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", "replace")[:500]
                if exc.code == 429 and attempt < 2:
                    retry = int(exc.headers.get("Retry-After") or 7)
                    time.sleep(max(retry, 7))
                    continue
                if exc.code in (403, 404):
                    return None, {}, url
                raise RuntimeError("OpenCricket API HTTP " + str(exc.code) + ": " + body) from exc
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                if attempt < 2:
                    time.sleep(7)
                    continue
                raise RuntimeError("OpenCricket API request failed: " + str(exc)) from exc
            if not isinstance(payload, dict) or not isinstance(payload.get("data"), (dict, list)) or not isinstance(payload.get("meta"), dict):
                raise RuntimeError("OpenCricket API returned an invalid data/meta envelope.")
            return payload["data"], payload["meta"], url
        raise RuntimeError("OpenCricket API retry limit reached.")


def exact_player_id(search_rows, player_name):
    hits = [
        row for row in (search_rows or [])
        if row.get("type") == "player" and norm(row.get("name")) == norm(player_name) and row.get("id")
    ]
    return str(hits[0]["id"]) if len(hits) == 1 else None


def _player_team_id(player_id, match, innings_rows):
    for team_id, members in (match.get("squads") or {}).items():
        if any(str(member.get("id") or "") == player_id for member in (members or [])):
            return str(team_id)
    for inning in innings_rows:
        if any(str(row.get("player_id") or "") == player_id for row in (inning.get("batting") or [])):
            return str(inning.get("team_id") or "")
        if any(str(row.get("player_id") or "") == player_id for row in (inning.get("did_not_bat") or [])):
            return str(inning.get("team_id") or "")
    for inning in innings_rows:
        if any(str(row.get("player_id") or "") == player_id for row in (inning.get("bowling") or [])):
            batting_team = str(inning.get("team_id") or "")
            other = [str(team.get("id") or "") for team in (match.get("teams") or []) if str(team.get("id") or "") != batting_team]
            return other[0] if len(other) == 1 else ""
    return ""


def build_scorecard_record(player_id, match, scorecard_rows, scorecard_meta, scorecard_api_url):
    innings_rows = scorecard_rows or []
    batting_rows = []
    bowling_rows = []
    did_not_bat = False
    for inning in innings_rows:
        batting_rows.extend(
            row for row in (inning.get("batting") or [])
            if str(row.get("player_id") or "") == player_id
        )
        bowling_rows.extend(
            row for row in (inning.get("bowling") or [])
            if str(row.get("player_id") or "") == player_id
        )
        if any(str(row.get("player_id") or "") == player_id for row in (inning.get("did_not_bat") or [])):
            did_not_bat = True
    if not batting_rows and not bowling_rows and not did_not_bat:
        return None

    team_id = _player_team_id(player_id, match, innings_rows)
    teams = match.get("teams") or []
    own = next((str(team.get("name") or "") for team in teams if str(team.get("id") or "") == team_id), "")
    opponent = next((str(team.get("name") or "") for team in teams if str(team.get("id") or "") != team_id), "")
    if not own and batting_rows:
        own = next((str(inning.get("team") or "") for inning in innings_rows
                    if any(str(row.get("player_id") or "") == player_id for row in (inning.get("batting") or []))), "")
        opponent = next((str(team.get("name") or "") for team in teams if str(team.get("name") or "") != own), "")
    if not own or not opponent:
        return None

    if batting_rows:
        dismissal = next((str(row.get("dismissal", {}).get("text") or "")
                          for row in batting_rows if isinstance(row.get("dismissal"), dict)), "")
        batting = {
            "runs": sum(int(row.get("runs") or 0) for row in batting_rows),
            "balls": sum(int(row.get("balls") or 0) for row in batting_rows),
            "fours": sum(int(row.get("fours") or 0) for row in batting_rows),
            "sixes": sum(int(row.get("sixes") or 0) for row in batting_rows),
            "dismissal": dismissal,
            "not_out": any(bool(row.get("not_out")) for row in batting_rows),
        }
    else:
        batting = {"status": "did_not_bat", "runs": None, "balls": None}

    if bowling_rows:
        balls = sum(int(row.get("balls") or 0) for row in bowling_rows)
        runs = sum(int(row.get("runs") or 0) for row in bowling_rows)
        wickets = sum(int(row.get("wickets") or 0) for row in bowling_rows)
        bowling = {
            "overs": str(balls // 6) + "." + str(balls % 6),
            "maidens": sum(int(row.get("maidens") or 0) for row in bowling_rows),
            "runs": runs,
            "wickets": wickets,
            "economy": round(runs * 6 / balls, 2) if balls else None,
        }
    else:
        bowling = {"status": "did_not_bowl", "overs": None, "runs": None, "wickets": None}

    api_url = scorecard_api_url
    source_url = str(scorecard_meta.get("source_url") or api_url)
    match_id = str(match.get("id") or scorecard_meta.get("match_id") or "")
    if not match_id:
        return None
    venue = match.get("venue") or {}
    competition = match.get("competition") or {}
    return {
        "match_id": match_id,
        "date": str(match.get("date") or ""),
        "opponent": opponent,
        "team": own,
        "competition": str(competition.get("name") or ""),
        "venue": str(venue.get("name") or ""),
        "format": str(match.get("format") or ""),
        "batting": batting,
        "bowling": bowling,
        "source": api_url,
        "source_url": api_url,
        "source_name": "OpenCricket API scorecard (" + str(scorecard_meta.get("source") or "Cricsheet/ESPN") + ")",
        "sources": [api_url] + ([source_url] if source_url != api_url else []),
    }


def append_unique(items, value):
    if value and value not in items:
        items.append(value)


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    key = os.environ.get("OPENCRICKET_API_KEY", "").strip()
    if not key:
        data["opencricket_player_history_status"] = "not_configured"
        print("OPENCRICKET_API_KEY is not configured; player-history supplement skipped.")
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return 0

    target = data.get("target_match") or {}
    target_key = "|".join(str(target.get(k) or "") for k in ("team_1", "team_2", "date", "format"))
    last_check = str(data.get("opencricket_player_history_checked_at") or "")
    if data.get("opencricket_player_history_target_key") == target_key and last_check:
        try:
            checked = datetime.fromisoformat(last_check.replace("Z", "+00:00"))
            if (datetime.now(timezone.utc) - checked).total_seconds() < 6 * 3600:
                print("OpenCricket player-history supplement is fresh for this exact fixture; skipped.")
                return 0
        except ValueError:
            pass

    players = [p for team in data.get("teams", [])[:2] for p in team.get("players", [])]
    missing = [p for p in players if not (p.get("recent_matches") or [])]
    if not missing:
        data["opencricket_player_history_status"] = "not_needed"
        data["opencricket_player_history_checked_at"] = datetime.now(timezone.utc).isoformat()
        data["opencricket_player_history_target_key"] = target_key
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("OpenCricket supplement not needed; all squad players already have sourced match rows.")
        return 0

    client = OpenCricketClient(key)
    target_date = iso_date(target.get("date")) or datetime.now(timezone.utc).date()
    cutoff = target_date - timedelta(days=365)
    profiles = {}
    match_cache = {}
    scorecard_cache = {}
    unresolved = []
    for player in missing:
        name = str(player.get("name") or "").strip()
        player_id = str(player.get("opencricket_player_id") or "")
        profile_meta = {}
        profile = None
        if not player_id:
            search_rows, _, _ = client.get("/search", {"q": name, "type": "player", "limit": 10})
            player_id = exact_player_id(search_rows, name)
        if not player_id:
            player["opencricket_search_status"] = "no_exact_player_match"
            unresolved.append(name)
            continue
        profile, profile_meta, profile_url = client.get("/players/" + urllib.parse.quote(player_id, safe=""))
        if not isinstance(profile, dict) or norm(profile.get("name")) != norm(name):
            player["opencricket_search_status"] = "profile_identity_mismatch"
            unresolved.append(name)
            continue
        player["opencricket_player_id"] = player_id
        player["opencricket_search_status"] = "exact_profile_match"
        career = career_t20_payload(profile, profile_meta, player_id)
        if career:
            player["career_t20"] = career
        profiles[name] = (player, profile, profile_meta, profile_url)

    for name, (player, profile, profile_meta, profile_url) in profiles.items():
        recent = []
        candidates = []
        for item in (profile.get("recent_matches") or []):
            match_id = str(item.get("id") or "")
            match_date = iso_date(item.get("date"))
            if match_id and match_date and cutoff <= match_date < target_date and match_id not in candidates:
                candidates.append(match_id)
            if len(candidates) >= MAX_PROFILE_CANDIDATES:
                break
        for match_id in candidates:
            if match_id not in match_cache:
                match_cache[match_id] = client.get("/matches/" + urllib.parse.quote(match_id, safe=""))
            match_result = match_cache[match_id]
            if not match_result or not isinstance(match_result[0], dict):
                continue
            match, match_meta, match_api_url = match_result
            if str(match.get("format") or "").upper() != "T20":
                continue
            if match_id not in scorecard_cache:
                scorecard_cache[match_id] = client.get("/matches/" + urllib.parse.quote(match_id, safe="") + "/scorecard")
            scorecard_result = scorecard_cache[match_id]
            if not scorecard_result or not isinstance(scorecard_result[0], list):
                continue
            record = build_scorecard_record(
                str(profile.get("id") or player.get("opencricket_player_id") or ""),
                match, scorecard_result[0], scorecard_result[1],
                scorecard_result[2],
            )
            if record:
                recent.append(record)
            if len(recent) >= MAX_T20_MATCHES_PER_PLAYER:
                break

        existing = list(player.get("recent_matches") or [])
        by_id = {str(row.get("match_id") or ""): row for row in existing if row.get("match_id")}
        for record in recent:
            by_id.setdefault(str(record["match_id"]), record)
        merged = sorted(by_id.values(), key=lambda row: str(row.get("date") or ""), reverse=True)[:10]
        player["recent_matches"] = merged
        player["history_verified_records"] = len(merged)
        player["history_required_records"] = len(merged) if merged else 0
        player["history_checked_at"] = datetime.now(timezone.utc).isoformat()
        sources = list(player.get("history_sources_checked") or [])
        append_unique(sources, "OpenCricket API player profile and T20 scorecards")
        player["history_sources_checked"] = sources
        old_scope = str(player.get("history_search_scope") or "")
        add_scope = "OpenCricket Starter API: up to 3 recent T20 scorecards from the last 12 months plus full-archive T20 career totals"
        player["history_search_scope"] = (old_scope + "; " + add_scope).strip("; ")
        player["history_search_complete"] = True
        if merged:
            player["history_status"] = "partial_verified_history" if len(merged) < 10 else "complete_last_10"
        elif player.get("career_t20") and (
            int((player["career_t20"].get("batting") or {}).get("matches") or 0) > 0
            or int((player["career_t20"].get("bowling") or {}).get("innings") or 0) > 0
        ):
            player["history_status"] = "career_summary_only"
        else:
            player["history_status"] = "no_verified_records_in_checked_sources"
        player["opencricket_profile_source"] = str(profile_meta.get("source_url") or profile_url)

    data["opencricket_player_history_status"] = "complete" if not unresolved else "partial"
    data["opencricket_player_history_checked_at"] = datetime.now(timezone.utc).isoformat()
    data["opencricket_player_history_target_key"] = target_key
    data["opencricket_player_history_players_checked"] = len(profiles)
    data["opencricket_player_history_players_unresolved"] = unresolved
    data["opencricket_player_history_requests"] = client.requests
    data["opencricket_player_history_plan"] = client.plan
    data["opencricket_player_history_quota_remaining"] = client.quota_remaining
    data["opencricket_player_history_quota_limit"] = client.quota_limit
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        "OpenCricket player supplement: " + str(len(profiles)) + "/" + str(len(missing)) +
        " exact profiles; requests=" + str(client.requests) +
        "; unresolved=" + str(len(unresolved)) + "."
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print("OpenCricket player-history supplement failed safely: " + str(exc), file=sys.stderr)
        raise SystemExit(1)
