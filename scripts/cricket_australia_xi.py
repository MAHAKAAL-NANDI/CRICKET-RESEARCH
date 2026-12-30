#!/usr/bin/env python3
"""Discover fixture-bound playing XIs from Cricket Australia's official scorecard API.

The adapter fails closed: it accepts only an exact date/team fixture and exactly
11 playing players for each side. It excludes both twelfth men and designated fielders, which Cricket Australia lists separately from the playing XI.
"""
import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone

BASE = "https://apiv2.cricket.com.au/web"
UA = "Mozilla/5.0 (compatible; NandiCricketResearch/1.0)"


def norm_team(value):
    text = re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()
    text = re.sub(r"\s+(men|women|mens|womens)$", "", text)
    return re.sub(r"\s+", " ", text)


def get_json(path, params=None):
    query = dict(params or {})
    query.update({"jsconfig": "eccn:true", "format": "json"})
    url = BASE + path + "?" + urllib.parse.urlencode(query)
    request = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "application/json",
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError("Cricket Australia API HTTP " + str(response.status))
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict) or payload.get("responseError"):
        raise RuntimeError("Cricket Australia returned an invalid/error response.")
    return payload, url


def _team_name(value):
    if isinstance(value, dict):
        return str(value.get("nameOverride") or value.get("displayName") or value.get("name") or "")
    return str(value or "")


def _fixture_matches(card, target, expected_fixture_id=None):
    fixture = card.get("fixture") or {}
    if expected_fixture_id is not None and str(fixture.get("id") or "") != str(expected_fixture_id):
        return False
    if str(fixture.get("startDateTime") or "")[:10] != str(target.get("date") or ""):
        return False
    # The participant roster is accepted only after the official toss/live
    # state is present; a pre-toss squad must never be mistaken for an XI.
    if not (fixture.get("tossResult") or fixture.get("isLive") or
            fixture.get("isInProgress") or fixture.get("isCompleted")):
        return False
    expected = {norm_team(target.get("team_1")), norm_team(target.get("team_2"))}
    actual = {
        norm_team(_team_name(fixture.get("homeTeam"))),
        norm_team(_team_name(fixture.get("awayTeam"))),
    }
    return bool(expected - {""}) and len(expected) == 2 and actual == expected


def extract_official_xi(card, target, source_url, observed_at=None, expected_fixture_id=None):
    """Return a validated XI record, or None when the scorecard is not ready."""
    fixture = card.get("fixture") or {}
    if not _fixture_matches(card, target, expected_fixture_id):
        return None
    home = fixture.get("homeTeam") or {}
    away = fixture.get("awayTeam") or {}
    team_ids = {
        str(home.get("id")): _team_name(home),
        str(away.get("id")): _team_name(away),
    }
    expected_names = [str(target.get("team_1") or ""), str(target.get("team_2") or "")]
    id_for_team = {}
    for expected in expected_names:
        match = next((tid for tid, name in team_ids.items()
                      if norm_team(name) == norm_team(expected)), None)
        if match is None:
            return None
        id_for_team[expected] = match

    players = card.get("players")
    if not isinstance(players, list) or not players:
        return None
    selected = {team: [] for team in expected_names}
    seen_ids = {team: set() for team in expected_names}
    for player in players:
        if (not isinstance(player, dict) or player.get("isTwelthMan") is True
                or player.get("isDesignatedFielder") is True):
            continue
        team_id = str(player.get("teamId") or "")
        team = next((name for name, tid in id_for_team.items() if tid == team_id), None)
        if team is None:
            continue
        name = str(player.get("displayName") or player.get("fullName") or player.get("name") or "").strip()
        player_id = str(player.get("id") or "")
        if not name or not player_id or player_id in seen_ids[team]:
            return None
        seen_ids[team].add(player_id)
        selected[team].append(name)

    if any(len(selected[team]) != 11 for team in expected_names):
        return None
    for team in expected_names:
        if len({re.sub(r"[^a-z0-9]", "", name.casefold()) for name in selected[team]}) != 11:
            return None

    key = "|".join([expected_names[0], expected_names[1], str(target.get("date") or "")])
    return {
        "status": "confirmed",
        "target_match_key": key,
        "source": source_url,
        "source_type": "official_live_scorecard",
        "announced_at": None,
        "observed_at": observed_at or datetime.now(timezone.utc).isoformat(),
        "teams": selected,
        "verification_method": (
            "Cricket Australia official scorecard API; exact fixture date and both team "
            "identities matched; twelfth men and designated fielders excluded; exactly 11 playing players verified per team."
        ),
    }


def _direct_fixture_ids(target):
    """Read CA fixture IDs only from configured first-party Cricket Australia URLs."""
    values = [target.get("cricket_australia_match_url")]
    values.extend(target.get("sources") or [])
    ids = []
    for value in values:
        url = str(value or "").strip()
        try:
            parsed = urllib.parse.urlparse(url)
        except ValueError:
            continue
        host = (parsed.hostname or "").casefold().rstrip(".")
        if parsed.scheme != "https" or not (
            host == "cricket.com.au" or host.endswith(".cricket.com.au")
        ):
            continue
        # Cricket Australia match links commonly percent-encode the colon
        # in CA:40735 as CA%3A40735. Decode before extracting the fixture ID.
        decoded_url = urllib.parse.unquote(url)
        match = re.search(r"(?:^|[/?:])CA:(\d+)(?:$|[/&#?])", decoded_url, re.I)
        if match and match.group(1) not in ids:
            ids.append(match.group(1))
    return ids


def discover_official_xi(target):
    """Verify CA scorecards, preferring the exact fixture URL before feed discovery.

    A broken/unavailable fixture feed or one scorecard must not prevent trying
    another approved first-party candidate. Every scorecard is still checked
    against exact teams, local fixture date, fixture ID, and XI cardinality.
    """
    date = str(target.get("date") or "")
    year = int(date[:4]) if re.match(r"^\d{4}-\d{2}-\d{2}$", date) else 0
    if not year or not target.get("team_1") or not target.get("team_2"):
        return None

    fixture_ids = _direct_fixture_ids(target)
    target_competition = str(target.get("competition") or "").casefold()
    target_is_big_bash = "big bash" in target_competition or "bbl" in target_competition
    target_is_womens = ("women" in target_competition or "wbbl" in target_competition or
                        "women" in str(target.get("team_1") or "").casefold())
    target_format = str(target.get("format") or "T20").upper()
    try:
        feed, _ = get_json("/fixtures", {"year": year, "limit": 500})
    except Exception as exc:
        print("Cricket Australia fixture feed unavailable; trying explicitly configured fixture IDs: " + str(exc))
        feed = {}
    for row in feed.get("fixtures") or []:
        if str(row.get("startDateTime") or "")[:10] != date:
            continue
        if bool(row.get("isWomensMatch")) != target_is_womens:
            continue
        tour_name = str((row.get("tour") or {}).get("name") or "").casefold()
        row_is_big_bash = "big bash" in tour_name or "bbl" in tour_name
        if target_is_big_bash != row_is_big_bash:
            continue
        game = str(row.get("gameType") or "").casefold()
        if target_format in {"T20", "T20I", "WT20", "WT20I"} and "t20" not in game:
            continue
        if target_format in {"ODI", "WODI"} and not ("odi" in game or "one day" in game):
            continue
        if target_format in {"TEST", "WTEST"} and "test" not in game:
            continue
        fixture_id = str(row.get("id") or "")
        if fixture_id and fixture_id not in fixture_ids:
            fixture_ids.append(fixture_id)

    for fixture_id in fixture_ids:
        try:
            card, source_url = get_json("/views/scorecard", {"fixtureId": fixture_id})
            xi = extract_official_xi(
                card, target, source_url, expected_fixture_id=fixture_id
            )
            if xi:
                return xi
        except Exception as exc:
            print("Cricket Australia scorecard candidate " + fixture_id + " unavailable; trying next source: " + str(exc))
    return None
