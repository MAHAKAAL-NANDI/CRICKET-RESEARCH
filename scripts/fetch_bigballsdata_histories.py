#!/usr/bin/env python3
"""Supplement missing player appearance histories from BigBallsData scorecards.

Only exact player-name matches in completed, pre-fixture scorecards are used.
Existing sourced figures are retained; BigBallsData fills missing values only.
This provider is never used to establish a published squad or official XI.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
BASE = "https://api.bigballsdata.com"
USER_AGENT = "Nandi-Cricket-Research/1.0"
SOURCE_NAME = "BigBallsData cricket scorecard"
DEFAULT_MAX_MATCHES = 120


class ProviderError(RuntimeError):
    pass


class ProviderRateLimitError(ProviderError):
    def __init__(self, retry_after=None):
        self.retry_after = str(retry_after or "").strip()
        message = "BigBallsData rate limit reached (429); provider requests stopped for this run."
        if self.retry_after:
            message += " Retry-After=" + self.retry_after
        super().__init__(message)


RATE_LIMIT_STATE = {"active": False, "retry_after": ""}


def norm(value):
    value = re.sub(r"\s+(men|women|mens|womens|male|female)$", "", str(value or "").casefold().strip())
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value).split())


def as_name(value):
    if isinstance(value, dict):
        return str(value.get("name") or value.get("team_name") or value.get("title") or "").strip()
    return str(value or "").strip()


def response_data(payload):
    data = payload.get("data")
    return data if isinstance(data, dict) else {}


def request_json(path, api_key):
    # A 429 is a run-wide circuit breaker: do not spend more requests against
    # the same exhausted provider during this workflow execution.
    if RATE_LIMIT_STATE["active"]:
        raise ProviderRateLimitError(RATE_LIMIT_STATE.get("retry_after"))
    request = urllib.request.Request(
        BASE + path,
        headers={
            "Accept": "application/json",
            "Authorization": "Bearer " + api_key,
            "User-Agent": USER_AGENT,
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=35) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise ProviderError("BigBallsData rejected the configured API key (401).") from None
        if exc.code == 403:
            raise ProviderError("BigBallsData denied a scorecard endpoint for this plan (403).") from None
        if exc.code == 429:
            retry_after = exc.headers.get("Retry-After") if exc.headers else ""
            RATE_LIMIT_STATE["active"] = True
            RATE_LIMIT_STATE["retry_after"] = str(retry_after or "").strip()
            raise ProviderRateLimitError(retry_after) from None
        raise ProviderError("BigBallsData request failed with HTTP " + str(exc.code) + ".") from None
    except (urllib.error.URLError, TimeoutError):
        raise ProviderError("BigBallsData API could not be reached.") from None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ProviderError("BigBallsData returned invalid JSON.") from None
    if not isinstance(payload, dict) or payload.get("error"):
        raise ProviderError("BigBallsData returned an invalid or error response.")
    return payload


def extract_rows(payload, *keys):
    data = payload.get("data")
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in keys:
            rows = data.get(key)
            if isinstance(rows, list):
                return rows
    return []


def competition_series(competition):
    value = str(competition or "").casefold()
    aliases = (
        (("wbbl", "women's big bash", "womens big bash"), "Women's Big Bash League"),
        (("bbl", "big bash"), "Big Bash League"),
        (("vitality blast", "t20 blast"), "Vitality Blast"),
        (("t20 max",), "T20 Max"),
        (("top end t20",), "Top End T20"),
        (("ipl", "indian premier"), "IPL"),
        (("psl", "pakistan super league"), "Pakistan Super League"),
        (("ilt20", "international league t20"), "ILT20"),
        (("sa20",), "SA20"),
        (("cpl", "caribbean premier"), "Caribbean Premier League"),
        (("mlc", "major league cricket"), "Major League Cricket"),
        (("hundred",), "The Hundred"),
    )
    for tokens, label in aliases:
        if any(token in value for token in tokens):
            return label
    # Never pass an unknown competition label through as an API series query.
    # Unknown labels must not be treated as a verified T20 league.
    return ""



def fetch_series_matches(api_key, series_name, max_rows=120, page_size=200):
    """Fetch a bounded series index using the provider's documented offset pagination."""
    collected = []
    offset = 0
    max_rows = max(1, int(max_rows))
    page_size = min(200, max(1, int(page_size)))
    while offset < max_rows:
        limit = min(page_size, max_rows - offset)
        query = urllib.parse.urlencode({
            "series": series_name,
            "limit": limit,
            "offset": offset,
        })
        payload = request_json("/v1/cricket/matches?" + query, api_key)
        page = extract_rows(payload, "matches", "items")
        if not page:
            break
        collected.extend(row for row in page if isinstance(row, dict))
        offset += len(page)
        if len(page) < limit:
            break
    return collected


def build_players_by_name(players):
    """Map exact names and uniquely matching first-initial aliases only.

    Alias rules require an identical trailing token sequence and matching first
    initial. Collisions are removed instead of being guessed.
    """
    grouped = {}
    for player in players:
        key = norm(player.get("name"))
        if key:
            grouped.setdefault(key, []).append(player)
    exact = {key: rows[0] for key, rows in grouped.items() if len(rows) == 1}
    aliases = {}
    collisions = set()
    for key, player in exact.items():
        tokens = key.split()
        if len(tokens) < 2 or len(tokens[0]) < 2:
            continue
        alias = " ".join([tokens[0][0], *tokens[1:]])
        if alias == key:
            continue
        if alias in aliases and aliases[alias] is not player:
            collisions.add(alias)
        else:
            aliases[alias] = player
    for alias in collisions:
        aliases.pop(alias, None)
    # Exact full names take precedence over any generated alias.
    aliases.update(exact)
    return aliases

def resolve_player_name(value, players_by_name):
    """Resolve exact names or a unique surname/first-initial scorecard abbreviation."""
    key = norm(value)
    if key in players_by_name:
        return players_by_name[key]
    tokens = key.split()
    if len(tokens) < 2 or not tokens[0]:
        return None
    surname, initial = tokens[-1], tokens[0][0]
    candidates = {
        id(player): player
        for full_key, player in players_by_name.items()
        if (len(full_key.split()) >= 2
            and full_key.split()[-1] == surname
            and full_key.split()[0][0] == initial)
    }
    # Multi-initial scorecard forms (e.g. N T Ellis) are accepted only when
    # the surname + first initial identifies one unique published-squad player.
    return next(iter(candidates.values())) if len(candidates) == 1 else None


def parse_date(value):
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return text[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", text) else ""


def match_teams(match):
    home = as_name(match.get("home") or match.get("home_team") or match.get("team1"))
    away = as_name(match.get("away") or match.get("away_team") or match.get("team2"))
    return home, away


def match_date(match):
    """Read the provider's documented kickoff_utc field before legacy aliases."""
    for key in ("kickoff_utc", "date", "starting_at", "start_time", "date_time", "game_date", "scheduled_at"):
        value = match.get(key)
        parsed = parse_date(value)
        if parsed:
            return parsed
    return ""


def is_finished(match):
    status = " ".join(str(match.get(key) or "") for key in ("status", "state", "result")).casefold()
    if re.search(r"\b(abandoned|no result|cancelled|canceled|dls|duckworth.?lewis)\b", status):
        return False
    return any(word in status for word in ("finished", "complete", "result"))


def belongs_to_series(match, series_name):
    label = str(match.get("league") or match.get("series") or match.get("competition") or "").strip()
    # A series query is not sufficient provenance: reject unlabeled rows.
    if not label:
        return False
    target_women = "women" in series_name.casefold() or "wbbl" in series_name.casefold()
    match_women = "women" in label.casefold() or "wbbl" in label.casefold()
    if target_women != match_women:
        return False
    wanted = norm(series_name)
    actual = norm(label)
    aliases = {
        "big bash league": ("big bash", "bbl"),
        "vitality blast": ("vitality blast", "t20 blast"),
        "t20 max": ("t20 max",),
        "top end t20": ("top end t20",),
        "top end t20 series": ("top end t20 series", "top end t20"),
        "top end t20 series 2024": ("top end t20 series 2024", "top end t20 2024"),
        "top end t20 series 2025": ("top end t20 series 2025", "top end t20 2025"),
        "top end t20 series 2026": ("top end t20 series 2026", "top end t20 2026"),
        "global super league": ("global super league",),
        "global super league 2026": ("global super league 2026", "global super league"),
        "mackay t20 championship": ("mackay t20 championship",),
        "mackay t20 championship 2025": ("mackay t20 championship 2025", "mackay t20 championship"),
        "ipl": ("ipl", "indian premier league"),
        "pakistan super league": ("pakistan super league", "psl"),
        "sa20": ("sa20",),
        "caribbean premier league": ("caribbean premier league", "cpl"),
        "ilt20": ("ilt20", "international league t20"),
        "major league cricket": ("major league cricket", "mlc"),
        "women s big bash league": ("women s big bash", "wbbl"),
    }
    tokens = aliases.get(wanted, (wanted,))
    return any(token in actual for token in tokens)


def numeric(row, *names):
    for name in names:
        value = row.get(name)
        if value is None or value == "":
            continue
        try:
            return float(value) if "." in str(value) else int(value)
        except (TypeError, ValueError):
            continue
    return None


def batting_stats(row):
    runs = numeric(row, "runs", "score")
    balls = numeric(row, "balls", "balls_faced")
    if runs is None or balls is None:
        return None
    result = {
        "runs": runs,
        "balls": balls,
        "fours": numeric(row, "fours", "4s") or 0,
        "sixes": numeric(row, "sixes", "6s") or 0,
    }
    strike_rate = numeric(row, "strike_rate", "strikeRate")
    if strike_rate is not None:
        result["strike_rate"] = strike_rate
    dismissal = row.get("dismissal") or row.get("how_out") or row.get("wicket")
    if dismissal:
        result["dismissal"] = str(dismissal)
    return result


def bowling_stats(row):
    overs = row.get("overs") or row.get("over")
    maidens = numeric(row, "maidens", "maiden_overs")
    runs = numeric(row, "runs", "conceded", "runs_conceded")
    wickets = numeric(row, "wickets", "wkts")
    if overs is None and runs is None and wickets is None:
        return None
    result = {}
    if overs is not None:
        result["overs"] = str(overs)
    if maidens is not None:
        result["maidens"] = maidens
    if runs is not None:
        result["runs"] = runs
    if wickets is not None:
        result["wickets"] = wickets
    economy = numeric(row, "economy", "econ")
    if economy is not None:
        result["economy"] = economy
    return result


def innings_rows(innings, kind):
    rows = innings.get(kind) or innings.get("bowlers" if kind == "bowling" else "batters") or []
    return rows if isinstance(rows, list) else []


def build_match_records(match, scorecard, players_by_name, target_date, series_name):
    data = response_data(scorecard)
    meta = scorecard.get("meta") or {}
    if meta.get("available") is False:
        return {}, "unavailable"
    innings = data.get("innings")
    # The provider's current reference describes scorecard as a stats envelope;
    # its tutorial shows the innings list directly under data. Accept both
    # documented shapes, but only when the nested innings is a real list.
    if not isinstance(innings, list):
        stats = data.get("stats")
        if isinstance(stats, dict):
            innings = stats.get("innings")
    if not isinstance(innings, list):
        return {}, "invalid"
    home, away = match_teams(match)
    if not home or not away:
        return {}, "invalid"
    date = match_date(match)
    if not date or date >= target_date or not is_finished(match):
        return {}, "not_completed_or_outside_window"
    match_id = str(match.get("id") or match.get("match_id") or "").strip()
    if not match_id:
        return {}, "missing_id"
    source = BASE + "/v1/cricket/matches/" + urllib.parse.quote(match_id, safe="") + "/scorecard"
    found = {}
    gender = "female" if "women" in series_name.casefold() else "male"
    sides = {norm(home): home, norm(away): away}
    for inning in innings:
        batting_team = as_name(inning.get("team") or inning.get("batting_team") or inning.get("team_name"))
        if norm(batting_team) not in sides:
            continue
        batting_team = sides[norm(batting_team)]
        opponent = away if norm(batting_team) == norm(home) else home
        for row in innings_rows(inning, "batting"):
            if not isinstance(row, dict):
                continue
            name = str(row.get("player_name") or row.get("name") or "").strip()
            key = norm(name)
            player = resolve_player_name(name, players_by_name)
            stats = batting_stats(row)
            if not player or not stats:
                continue
            item = found.setdefault(id(player), {"player": player, "date": date, "opponent": opponent,
                "competition": str(match.get("league") or match.get("series") or series_name),
                "venue": str(match.get("venue") or ""), "format": "T20",
                "match_id": "bigballsdata_" + match_id, "source": source,
                "batting": None, "bowling": None})
            item["batting"] = stats
        # Bowling rows are from the fielding side, opposite the batting team.
        for row in innings_rows(inning, "bowling"):
            if not isinstance(row, dict):
                continue
            name = str(row.get("player_name") or row.get("name") or "").strip()
            key = norm(name)
            player = resolve_player_name(name, players_by_name)
            stats = bowling_stats(row)
            if not player or not stats:
                continue
            item = found.setdefault(id(player), {"player": player, "date": date, "opponent": batting_team,
                "competition": str(match.get("league") or match.get("series") or series_name),
                "venue": str(match.get("venue") or ""), "format": "T20",
                "match_id": "bigballsdata_" + match_id, "source": source,
                "batting": None, "bowling": None})
            # If the same player is unexpectedly assigned to both sides, reject
            # this appearance rather than guessing their team/opponent.
            if item["opponent"] != batting_team and item["opponent"] != opponent:
                found.pop(id(player), None)
                continue
            item["bowling"] = stats
    records = {}
    for marker, item in found.items():
        if not item["batting"] and not item["bowling"]:
            continue
        records[marker] = {
            "date": item["date"], "opponent": item["opponent"],
            "competition": item["competition"], "venue": item["venue"],
            "format": item["format"], "gender": gender,
            "source": item["source"], "source_name": SOURCE_NAME,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "match_id": item["match_id"],
            "batting": item["batting"] or {"status": "did_not_bat"},
            "bowling": item["bowling"] or {"status": "did_not_bowl"},
            "sources": [item["source"]],
        }
    return records, "ok"


def cooldown_active(data, target_key, now=None, force=False):
    if force or data.get("bigballsdata_player_history_target_key") != target_key:
        return False
    now = now or datetime.now(timezone.utc)
    checked = str(data.get("bigballsdata_player_history_checked_at") or "")
    attempted = str(data.get("bigballsdata_player_history_attempted_at") or "")
    stamp = checked or attempted
    if not stamp:
        return False
    try:
        previous = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        if previous.tzinfo is None:
            previous = previous.replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    window = 6 * 60 * 60 if checked else 20 * 60
    return (now - previous).total_seconds() < window


def merge_history(existing, incoming, required):
    # One appearance per date/opponent. Keep earlier trusted figures; BigBallsData
    # fills only absent/placeholder stats and adds provenance.
    merged = {}
    for record in existing or []:
        if not isinstance(record, dict):
            continue
        key = (str(record.get("date") or ""), norm(record.get("opponent")))
        if key != ("", ""):
            merged[key] = dict(record)
    for record in incoming:
        key = (str(record.get("date") or ""), norm(record.get("opponent")))
        if key == ("", ""):
            continue
        prior = merged.get(key)
        if prior is None:
            merged[key] = dict(record)
            continue
        for field in ("competition", "venue", "format", "gender", "match_id", "source", "source_name"):
            if not prior.get(field) and record.get(field):
                prior[field] = record[field]
        sources = list(prior.get("sources") or [])
        for source in record.get("sources") or [record.get("source")]:
            if source and source not in sources:
                sources.append(source)
        prior["sources"] = sources
        for field in ("batting", "bowling"):
            current = prior.get(field)
            candidate = record.get(field)
            if not isinstance(current, dict) or not current or current.get("status") in {"did_not_bat", "did_not_bowl"}:
                if isinstance(candidate, dict) and candidate:
                    prior[field] = candidate
            elif isinstance(candidate, dict):
                for stat, value in candidate.items():
                    if value not in (None, "") and current.get(stat) in (None, ""):
                        current[stat] = value
    ordered = sorted(merged.values(), key=lambda row: str(row.get("date") or ""), reverse=True)
    return ordered[:max(required, 10)]


def main():
    RATE_LIMIT_STATE.update({"active": False, "retry_after": ""})
    api_key = os.environ.get("BIGBALLSDATA_API_KEY", "").strip()
    if not api_key:
        print("BIGBALLSDATA_API_KEY is not configured; scorecard collector skipped.")
        return 0
    data = json.loads(DATA.read_text(encoding="utf-8"))
    # Scorecard collection covers every published squad member pre-toss.
    target = data.get("target_match") or {}
    target_date = str(target.get("date") or "").strip()
    if not target_date:
        print("No target fixture date; BigBallsData player-history collection skipped.")
        return 0
    series_name = competition_series(target.get("competition"))
    if not series_name:
        print("Target competition could not be mapped to a BigBallsData series; collector skipped.")
        return 0
    target_key = "|".join(str(target.get(key) or "") for key in ("team_1", "team_2", "date"))
    force = os.environ.get("FORCE_HISTORY_REFRESH", "").casefold() == "true"
    complete_history_statuses = {
        "complete_last_10", "complete_career_under_10", "no_prior_appearances_confirmed",
    }
    history_gaps = any(
        str(player.get("history_status") or "") not in complete_history_statuses
        and sum(
            1 for row in (player.get("recent_matches") or [])[:10]
            if row.get("match_id")
            and any(str(src).startswith("https://") for src in (list(row.get("sources") or []) + [row.get("source")]))
            and isinstance(row.get("batting"), dict) and row.get("batting")
            and isinstance(row.get("bowling"), dict) and row.get("bowling")
        ) < int(player.get("history_required_records", 10) or 10)
        for team in data.get("teams", [])[:2]
        for player in team.get("players", [])
        if player.get("name")
    )
    if data.get("bigballsdata_player_history_version") == 4 and cooldown_active(data, target_key, force=force) and not history_gaps:
        print("BigBallsData scorecard histories are complete; six-hour cooldown applies.")
        return 0
    if history_gaps and cooldown_active(data, target_key, force=force):
        print("Incomplete player histories detected; bypassing BigBallsData cooldown for a repair attempt.")
    data["bigballsdata_player_history_target_key"] = target_key
    # A previous success timestamp must not suppress retries after this attempt fails.
    data.pop("bigballsdata_player_history_checked_at", None)
    data["bigballsdata_player_history_attempted_at"] = datetime.now(timezone.utc).isoformat()
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    players = [player for team in data.get("teams", [])[:2] for player in team.get("players", []) if player.get("name")]
    # Exact full names plus uniquely corroborated first-initial aliases;
    # duplicate or ambiguous names are deliberately not resolved by guesswork.
    players_by_name = build_players_by_name(players)
    if not players_by_name:
        print("No unambiguous squad names are available for BigBallsData matching.")
        return 0

    max_matches = min(max(int(os.environ.get("BIGBALLSDATA_MAX_MATCHES", DEFAULT_MAX_MATCHES)), 1), 1000)
    # Search the target league and other credible men's T20 competitions. A
    # player's history must not be restricted to the target match's league
    # (for example, an English T20 Blast player selected for a BBL squad).
    series_names = list(dict.fromkeys([
        series_name, "Big Bash League", "Vitality Blast", "T20 Max",
        "Top End T20 Series", "Top End T20 Series 2024",
        "Top End T20 Series 2025", "Top End T20 Series 2026",
        "Top End T20", "Global Super League", "Global Super League 2026",
        "Mackay T20 Championship", "Mackay T20 Championship 2025", "IPL",
        "Pakistan Super League", "SA20", "Caribbean Premier League",
        "ILT20", "Major League Cricket",
    ]))
    matches_by_id = {}
    series_failures = []
    series_scanned = 0
    for candidate_series in series_names:
        # Keep the target league deeper while scanning enough of each other
        # men's T20 competition to recover a player's latest cross-league ten.
        series_limit = max_matches if candidate_series in {series_name, "Big Bash League"} else min(max_matches, 60)
        try:
            rows = fetch_series_matches(api_key, candidate_series, max_rows=series_limit)
            series_scanned += 1
            print(f"BigBallsData series {candidate_series}: {len(rows)} match rows indexed (limit {series_limit}).", flush=True)
        except ProviderRateLimitError as exc:
            series_failures.append(candidate_series + ": " + str(exc))
            print("BigBallsData breaker opened during series discovery; remaining series requests skipped.", flush=True)
            break
        except ProviderError as exc:
            series_failures.append(candidate_series + ": " + str(exc))
            continue
        for match in rows:
            if not isinstance(match, dict) or not is_finished(match) or not belongs_to_series(match, candidate_series):
                continue
            date = match_date(match)
            match_id = str(match.get("id") or match.get("match_id") or "").strip()
            if date and date < target_date and match_id:
                candidate = dict(match)
                candidate["_history_series"] = candidate_series
                matches_by_id.setdefault(match_id, candidate)

    eligible = sorted(matches_by_id.values(), key=lambda row: match_date(row), reverse=True)
    if not eligible:
        if RATE_LIMIT_STATE["active"]:
            data["bigballsdata_player_history_rate_limited"] = True
            data["bigballsdata_player_history_retry_after"] = RATE_LIMIT_STATE.get("retry_after") or None
        else:
            data["bigballsdata_player_history_checked_at"] = datetime.now(timezone.utc).isoformat()
            data["bigballsdata_player_history_version"] = 4
            data.pop("bigballsdata_player_history_rate_limited", None)
            data.pop("bigballsdata_player_history_retry_after", None)
        data["bigballsdata_player_history_series"] = series_names
        data["bigballsdata_player_history_matches_checked"] = 0
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        details = " | ".join(series_failures[:4])
        print("BigBallsData returned no completed men's T20 matches across configured series." + ((" " + details) if details else ""))
        return 0

    incoming_by_player = {id(player): [] for player in players_by_name.values()}
    fetched = unavailable = invalid = 0
    scorecards_attempted = 0
    for index, match in enumerate(eligible):
        if index:
            time.sleep(0.66)  # stay below the documented 100 requests/minute ceiling
        match_id = str(match.get("id") or match.get("match_id"))
        candidate_series = str(match.get("_history_series") or series_name)
        path = "/v1/cricket/matches/" + urllib.parse.quote(match_id, safe="") + "/scorecard"
        try:
            scorecard = request_json(path, api_key)
            scorecards_attempted += 1
        except ProviderRateLimitError as exc:
            series_failures.append("scorecard " + match_id + ": " + str(exc))
            print("BigBallsData breaker opened during scorecard retrieval; preserving records already collected.", flush=True)
            break
        records, status = build_match_records(match, scorecard, players_by_name, target_date, candidate_series)
        if status == "unavailable":
            unavailable += 1
        elif status == "invalid":
            invalid += 1
        else:
            fetched += 1
            for marker, record in records.items():
                incoming_by_player[marker].append(record)

    checked_at = datetime.now(timezone.utc).isoformat()
    updated = 0
    for player in players_by_name.values():
        # The research contract is always the ten latest completed appearances.
        # Never inherit a previously reduced target from stale cached metadata.
        required = 10
        player["history_target_records"] = 10
        player["history_required_records"] = 10
        incoming = incoming_by_player.get(id(player), [])
        if not incoming:
            continue
        player["recent_matches"] = merge_history(player.get("recent_matches"), incoming, required)
        verified_keys = {
            (str(row.get("date") or ""), norm(row.get("opponent")))
            for row in player["recent_matches"]
            if isinstance(row.get("batting"), dict) and row.get("batting")
            and isinstance(row.get("bowling"), dict) and row.get("bowling")
        }
        count = len(verified_keys)
        player["history_verified_records"] = min(count, required)
        player["history_target_records"] = required
        player["history_status"] = ("complete_last_10" if required >= 10 else "complete_required_history") if count >= required else "partial_verified_history"
        player["history_checked_at"] = checked_at
        sources_checked = list(player.get("history_sources_checked") or [])
        if SOURCE_NAME not in sources_checked:
            sources_checked.append(SOURCE_NAME)
        player["history_sources_checked"] = sources_checked
        updated += 1

    if RATE_LIMIT_STATE["active"]:
        data["bigballsdata_player_history_rate_limited"] = True
        data["bigballsdata_player_history_retry_after"] = RATE_LIMIT_STATE.get("retry_after") or None
        data.pop("bigballsdata_player_history_checked_at", None)
        data.pop("bigballsdata_player_history_version", None)
    else:
        data["bigballsdata_player_history_checked_at"] = checked_at
        data["bigballsdata_player_history_version"] = 4
        data.pop("bigballsdata_player_history_rate_limited", None)
        data.pop("bigballsdata_player_history_retry_after", None)
    data["bigballsdata_player_history_series"] = series_names
    data["bigballsdata_player_history_matches_checked"] = scorecards_attempted
    data["bigballsdata_player_history_series_scanned"] = series_scanned
    data["bigballsdata_player_history_series_failures"] = series_failures
    data["bigballsdata_player_history_scorecards_fetched"] = fetched
    data["bigballsdata_player_history_unavailable_scorecards"] = unavailable
    data["bigballsdata_player_history_invalid_scorecards"] = invalid
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("BigBallsData T20 series checked=" + str(series_scanned) +
          "; scorecards checked=" + str(scorecards_attempted) + "; eligible=" + str(len(eligible)) + "; fetched=" + str(fetched) +
          "; unavailable=" + str(unavailable) + "; invalid=" + str(invalid) +
          "; player histories supplemented=" + str(updated) + ".")
    if series_failures:
        print("BigBallsData series lookup failures: " + " | ".join(series_failures[:6]))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ProviderError, OSError, ValueError, json.JSONDecodeError) as exc:
        print("BigBallsData player-history supplement unavailable: " + str(exc), file=sys.stderr)
        raise SystemExit(1)
