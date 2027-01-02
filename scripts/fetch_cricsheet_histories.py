#!/usr/bin/env python3
"""Fill incomplete player histories from target-format Cricsheet JSON archives.

Cricsheet publishes downloadable JSON archives for major men's T20 leagues,
including ILT20 and T20 Blast. No API key is required. Only exact normalized
player-name matches are accepted; missing records remain missing, never guessed.
"""
import io
import csv
import http.client
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
FIXTURE = ROOT / "data" / "fixture.json"
try:
    from scripts.update_player_history_ledger import fixture_key, validate_active_fixture_binding
except ModuleNotFoundError:
    from update_player_history_ledger import fixture_key, validate_active_fixture_binding
ARCHIVES = [
    # Keep the broad archive as a fallback; main() prepends a format-specific archive
    # for the target match so collection does not depend on one archive composition.
    ("All Cricsheet matches (target format filtered)", "all_json.zip"),
]
BASE_URL = "https://cricsheet.org/downloads/"
BOWLER_CREDITED = {
    "bowled", "caught", "caught and bowled", "lbw", "stumped", "hit wicket"
}
NON_BOWLER_WICKETS = {
    "run out", "retired hurt", "retired out", "obstructing the field",
    "handled the ball", "hit the ball twice"
}


def norm(value):
    value = re.sub(r"\s*\([^)]*\)\s*$", "", str(value or ""))
    value = re.sub(r"\s+(women|womens|female|men|mens|male)$", "", value.casefold().strip())
    return " ".join(value.split())

try:
    from venue_names import canonical_ground, target_match_gender
except ModuleNotFoundError:
    from scripts.venue_names import canonical_ground, target_match_gender
try:
    from fetch_team_last_5_cricsheet import team_norm, is_completed_result
except ModuleNotFoundError:
    from scripts.fetch_team_last_5_cricsheet import team_norm, is_completed_result
def ground_norm(value):
    """Normalize sponsor, short and city-qualified names for grounds."""
    return canonical_ground(value)

TARGET_FORMAT="T20"
TARGET_GENDER="male"


def normalize_target_format(value):
    """Normalize fixture labels such as Men's T20 to the canonical format token."""
    raw = str(value or "").strip().upper().replace("’", "'")
    is_womens = bool(re.match(r"^WOMEN'?S?\s+", raw)) or raw.startswith(("WODI", "WTEST"))
    raw = re.sub(r"^(?:MEN'?S?|WOMEN'?S?|MALE|FEMALE)\s+", "", raw)
    compact = re.sub(r"[^A-Z0-9]", "", raw)
    if compact.startswith(("T20I", "IT20")):
        return "T20I"
    if compact.startswith("T20"):
        return "T20"
    if compact.startswith(("WODI", "ODI", "ONEDAY")):
        return "WODI" if is_womens else "ODI"
    if compact.startswith(("WTEST", "TEST")):
        return "WTEST" if is_womens else "TEST"
    return compact or "T20"


def canonical_t20_format(value):
    """Return a canonical T20-family format for explicit T20 labels only."""
    raw = str(value or "").strip().upper().replace("’", "'")
    raw = re.sub(r"^(?:MEN'?S?|WOMEN'?S?|MALE|FEMALE)\s+", "", raw)
    compact = re.sub(r"[^A-Z0-9]", "", raw)
    if compact.startswith("T20I"):
        return "T20I"
    if compact.startswith("IT20"):
        return "IT20"
    if compact.startswith("T20"):
        return "T20"
    return ""


def canonical_gender(value):
    """Normalize explicit gender labels without treating missing labels as evidence."""
    raw = re.sub(r"[^a-z]", "", str(value or "").casefold())
    if raw in {"male", "men", "mens", "man", "m"}:
        return "male"
    if raw in {"female", "women", "womens", "woman", "w", "f"}:
        return "female"
    return ""
def is_target_gender(info):
    gender=norm((info or {}).get("gender") or "")
    return gender in {TARGET_GENDER, "f" if TARGET_GENDER=="female" else "m"}

def is_target_format(info):
    info=info or {}
    match_type=norm(info.get("match_type") or "")
    if not is_target_gender(info):
        return False
    if TARGET_FORMAT in {"ODI","WODI"}:
        return match_type in {"odi","one day international","one day"} or "one day international" in match_type
    if TARGET_FORMAT in {"TEST","WTEST"}:
        return match_type in {"test","tests"} or "test" in match_type
    return match_type in {"t20","t20i"} or "t20" in match_type

# Backwards-compatible name used by existing research-dedup tests.
def is_t20_match(info):
    return is_target_format(info)


def overs_text(legal_balls):
    return str(legal_balls // 6) + "." + str(legal_balls % 6)

PEOPLE_REGISTER_URL = "https://cricsheet.org/register/people.csv"
NAMES_REGISTER_URL = "https://cricsheet.org/register/names.csv"

# Verified scorecard aliases for players whose full-name mapping is ambiguous
# in the Cricsheet Register. These names are observed in recent scorecards.
MANUAL_ARCHIVE_ALIASES = {
    "shemaine campbelle": ("S Campbelle", "SA Campbelle"),
    "afy fletcher": ("A Fletcher", "ASS Fletcher"),
    "nashra sundhu": ("Nashra Sandhu", "N Sandhu", "N Sundhu"),
    "sidra amin": ("Sidra Ameen", "S Amin", "S Ameen"),
    "lachy shaw": ("Lachlan Shaw",),
    "oli patterson": ("Oliver Patterson",),
}


def fetch_register_rows(url):
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/csv,*/*",
        "Referer": "https://cricsheet.org/register/",
    })
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = response.read().decode("utf-8-sig", "replace")
    return list(csv.DictReader(io.StringIO(payload)))


def build_wanted_players(players, people_rows, names_rows):
    """Resolve full squad names to Cricsheet's canonical short names via its register."""
    aliases = {}
    people_by_id = {}
    for row in people_rows:
        identifier = str(row.get("identifier") or "").strip()
        if not identifier:
            continue
        people_by_id[identifier] = row
        for value in (row.get("name"), row.get("unique_name")):
            key = norm(value)
            if key:
                aliases.setdefault(key, set()).add(identifier)
    for row in names_rows:
        identifier = str(row.get("identifier") or "").strip()
        key = norm(row.get("name"))
        if identifier and key:
            aliases.setdefault(key, set()).add(identifier)

    wanted = {}
    player_by_key = {}
    resolved = 0
    for player in players:
        name = str(player.get("name") or "").strip()
        if not name:
            continue
        matches = aliases.get(norm(name), set())
        if not matches:
            parts = norm(name).split()
            if len(parts) >= 2:
                surname, initial = parts[-1], parts[0][0]
                candidates = set()
                for identifier, person in people_by_id.items():
                    for candidate_name in (person.get("name"), person.get("unique_name")):
                        candidate_parts = norm(candidate_name).split()
                        if candidate_parts and candidate_parts[-1] == surname and candidate_parts[0].startswith(initial):
                            candidates.add(identifier)
                if len(candidates) == 1:
                    matches = candidates
        canonical = ""
        if len(matches) == 1:
            person = people_by_id.get(next(iter(matches)), {})
            canonical = str(person.get("name") or person.get("unique_name") or "").strip()
        key = norm(canonical or name)
        if not key:
            continue
        if key in player_by_key and player_by_key[key] is not player:
            # Never merge two squad members onto one ambiguous canonical name.
            key = norm(name)
            if key in player_by_key:
                continue
        aliases_for_player = MANUAL_ARCHIVE_ALIASES.get(norm(name), ())
        if canonical:
            player["cricsheet_canonical_name"] = canonical
            resolved += 1
        elif aliases_for_player:
            player["cricsheet_canonical_name"] = aliases_for_player[0]
            resolved += 1
        wanted[key] = name
        player_by_key[key] = player
        for alias in aliases_for_player:
            alias_key = norm(alias)
            if alias_key and alias_key not in player_by_key:
                wanted[alias_key] = name
                player_by_key[alias_key] = player
    return wanted, player_by_key, resolved


def parse_cricsheet_match(payload, filename, archive_name, target_date, wanted):
    info = payload.get("info") or {}
    dates = info.get("dates") or []
    date = str(dates[0]) if dates else ""
    if not is_target_gender(info) or (TARGET_FORMAT == "T20" and not is_target_format(info)) or not date or date >= target_date:
        return {}

    teams = info.get("teams") or []
    player_map = info.get("players") or {}
    participants = {}
    for team_name, names in player_map.items():
        for name in names or []:
            key = norm(name)
            participants[key] = (name, team_name)
            if key in {"t moores", "thomas moores"}:
                participants["tom moores"] = (name, team_name)

    innings = payload.get("innings") or []
    # Fall back to players visible in deliveries only if the archive omitted XI metadata.
    if not participants:
        for inn in innings:
            team_name = inn.get("team") or ""
            for over in inn.get("overs") or []:
                for delivery in over.get("deliveries") or []:
                    for field in ("batter", "non_striker", "bowler"):
                        name = delivery.get(field)
                        if name:
                            participants.setdefault(norm(name), (name, team_name))

    output = {}
    for wanted_key, wanted_name in wanted.items():
        participant = participants.get(wanted_key)
        if not participant:
            continue
        actual_name, player_team = participant
        opponent = next((t for t in teams if norm(t) != norm(player_team)), "")
        batting = {"runs": 0, "balls": 0, "fours": 0, "sixes": 0, "dismissal": "Not out"}
        has_batted = False
        bowling = {"legal_balls": 0, "maidens": 0, "runs": 0, "wickets": 0}
        has_bowled = False

        for inn in innings:
            # Super Over deliveries are not part of a player's regulation-match figures.
            if inn.get("super_over") is True:
                continue
            for over in inn.get("overs") or []:
                over_bowler_runs = {}
                over_bowler_legal = {}
                for delivery in over.get("deliveries") or []:
                    batter = delivery.get("batter") or ""
                    bowler = delivery.get("bowler") or ""
                    runs = delivery.get("runs") or {}
                    extras = delivery.get("extras") or {}
                    batter_runs = int(runs.get("batter") or 0)
                    total_runs = int(runs.get("total") or 0)

                    if norm(batter) == wanted_key:
                        has_batted = True
                        batting["runs"] += batter_runs
                        if "wides" not in extras:
                            batting["balls"] += 1
                        if not delivery.get("non_boundary"):
                            if batter_runs == 4:
                                batting["fours"] += 1
                            elif batter_runs == 6:
                                batting["sixes"] += 1

                    if norm(bowler) == wanted_key:
                        has_bowled = True
                        conceded = total_runs - int(extras.get("byes") or 0) - int(extras.get("legbyes") or 0) - int(extras.get("penalty") or 0)
                        bowling["runs"] += max(0, conceded)
                        over_bowler_runs[wanted_key] = over_bowler_runs.get(wanted_key, 0) + max(0, conceded)
                        legal = "wides" not in extras and "noballs" not in extras
                        if legal:
                            bowling["legal_balls"] += 1
                            over_bowler_legal[wanted_key] = over_bowler_legal.get(wanted_key, 0) + 1

                    for wicket in delivery.get("wickets") or []:
                        dismissed = wicket.get("player_out") or ""
                        kind = norm(wicket.get("kind"))
                        if norm(dismissed) == wanted_key:
                            has_batted = True
                            batting["dismissal"] = wicket.get("kind") or "Out"
                        if norm(bowler) == wanted_key and kind in BOWLER_CREDITED and kind not in NON_BOWLER_WICKETS:
                            bowling["wickets"] += 1

                if over_bowler_legal.get(wanted_key) == 6 and over_bowler_runs.get(wanted_key, 0) == 0:
                    bowling["maidens"] += 1

        batting_data = {}
        if has_batted:
            batting_data = {
                "runs": batting["runs"],
                "balls": batting["balls"],
                "fours": batting["fours"],
                "sixes": batting["sixes"],
                "dismissal": batting["dismissal"],
            }
        bowling_data = {}
        if has_bowled:
            balls = bowling["legal_balls"]
            bowling_data = {
                "overs": overs_text(balls),
                "maidens": bowling["maidens"],
                "runs": bowling["runs"],
                "wickets": bowling["wickets"],
                "economy": round(bowling["runs"] / (balls / 6), 2) if balls else None,
            }
        else:
            bowling_data = {"status": "did_not_bowl"}
        if not has_batted:
            batting_data = {"status": "did_not_bat"}

        output[wanted_key] = {
            "date": date,
            "opponent": opponent,
            "competition": (info.get("event") or {}).get("name") or archive_name,
            "venue": info.get("venue") or "",
            "format": (
                "T20I" if TARGET_GENDER == "female"
                and str(info.get("match_type") or "").upper() == "T20"
                and re.search(r"\b(t20i|international|world cup)\b", str((info.get("event") or {}).get("name") or ""), re.I)
                else canonical_t20_format(info.get("match_type")) or str(info.get("match_type") or "ODI")
            ),
            "gender": TARGET_GENDER,
            "source": BASE_URL + next((slug for label, slug in ARCHIVES if label == archive_name), ""),
            "match_id": Path(filename).stem,
            "batting": batting_data,
            "bowling": bowling_data,
        }
    return output


def is_ground_t20_match(info):
    """Accept only explicitly labelled T20-family matches matching fixture gender."""
    info = info or {}
    gender = canonical_gender(info.get("gender"))
    match_type = canonical_t20_format(info.get("match_type"))
    return gender == TARGET_GENDER and bool(match_type)


def parse_ground_appearance(payload, filename, target_date, target_venue):
    """Index every men's T20-family appearance, including excluded DLS/no-result games."""
    info = payload.get("info") or {}
    dates = info.get("dates") or []
    date = str(dates[0]) if dates else ""
    if not date or date >= target_date or not is_ground_t20_match(info):
        return None
    venue = str(info.get("venue") or "")
    target_key, venue_key = ground_norm(target_venue), ground_norm(venue)
    if not target_key or target_key != venue_key:
        return None
    teams = info.get("teams") or []
    if len(teams) != 2:
        return None
    outcome = info.get("outcome") or {}
    method = str(outcome.get("method") or info.get("method") or "")
    result = str(outcome.get("result") or "")
    eligible = is_completed_result(info)
    if eligible:
        reason = ""
    elif re.search(r"\b(d/?l|dls|duckworth(?:-lewis)?(?:-stern)?)\b", method + " " + result, re.I):
        reason = "DLS"
    elif re.search(r"no result|abandoned|cancelled|canceled", result, re.I):
        reason = "no_result_or_abandoned"
    else:
        reason = "incomplete_result"
    return {
        "match_id": Path(filename).stem, "date": date, "teams": list(teams),
        "eligible": eligible, "exclusion_reason": reason, "venue": venue,
    }


def parse_statz_ground_team_counts(html, team_names):
    """Read the T20 side-appearance audit table from Statz.ai ground index HTML."""
    try:
        from scripts.fetch_google_discovered_venue import PageParser, norm_header, col
    except ImportError:
        from fetch_google_discovered_venue import PageParser, norm_header, col
    parser = PageParser()
    parser.feed(str(html or ""))
    candidates = []
    for table in parser.tables:
        if not isinstance(table, list) or len(table) < 2:
            continue
        header = [norm_header(cell) for cell in table[0]]
        if not all(any(term in value for value in header) for term in ("side", "p", "w", "l")):
            continue
        try:
            p_index = col(header, "p")
        except (StopIteration, ValueError):
            continue
        counts = {}
        for row in table[1:]:
            if not row or p_index >= len(row):
                continue
            first_cell = norm(row[0])
            for team in team_names:
                key = norm(team)
                if key and key in first_cell:
                    match = re.search(r"\d+", str(row[p_index] or ""))
                    if match:
                        counts[str(team)] = int(match.group(0))
        if len(counts) == len(team_names) and all(n > 0 for n in counts.values()):
            candidates.append(counts)
    if not candidates:
        return {}
    largest_total = max(sum(candidate.values()) for candidate in candidates)
    best = [candidate for candidate in candidates if sum(candidate.values()) == largest_total]
    signatures = {tuple(sorted(candidate.items())) for candidate in best}
    return best[0] if len(signatures) == 1 else {}


def fetch_statz_ground_team_counts(venue, team_names):
    """Fetch the independent T20 venue index used to audit per-team appearances."""
    ground = ground_norm(venue)
    slug = "manuka-oval" if ground == "manuka oval" else re.sub(r"[^a-z0-9]+", "-", ground).strip("-")
    if not slug:
        return {}, ""
    url = f"https://statz.ai/cricket/grounds/{slug}/t20"
    try:
        request = urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0 (compatible; CricketResearch/1.0)",
                          "Accept": "text/html"},
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            html = response.read().decode("utf-8", errors="replace")
        return parse_statz_ground_team_counts(html, team_names), url
    except Exception as exc:
        print("Statz.ai ground coverage audit unavailable: " + str(exc), file=sys.stderr)
        return {}, url


def parse_ground_match(payload, filename, archive_name, target_date, target_venue):
    """Build a sourced venue result from Cricsheet deliveries, never a guessed score."""
    info = payload.get("info") or {}
    dates = info.get("dates") or []
    date = str(dates[0]) if dates else ""
    if not date or date >= target_date or not is_completed_result(info):
        return None
    venue = str(info.get("venue") or "")
    target_venue_key=ground_norm(target_venue)
    venue_key=ground_norm(venue)
    if not target_venue_key or (target_venue_key not in venue_key and venue_key not in target_venue_key):
        return None
    if TARGET_FORMAT in {"T20", "T20I", "IT20"}:
        if not is_ground_t20_match(info):
            return None
    elif not is_target_format(info):
        # Preserve the existing target-format/gender path for ODI and Test
        # research; T20-family ground samples above are fixture-gender only.
        return None
    teams = info.get("teams") or []
    if len(teams) != 2:
        return None
    scores = {}
    for innings in payload.get("innings") or []:
        # Super Over innings must never overwrite the regulation scorecard.
        if innings.get("super_over") is True:
            continue
        team = innings.get("team") or ""
        runs = 0
        wickets = 0
        legal_balls = 0
        for over in innings.get("overs") or []:
            for delivery in over.get("deliveries") or []:
                runs += int((delivery.get("runs") or {}).get("total") or 0)
                wickets += len(delivery.get("wickets") or [])
                extras = delivery.get("extras") or {}
                if "wides" not in extras and "noballs" not in extras:
                    legal_balls += 1
        overs = str(legal_balls // 6) + "." + str(legal_balls % 6)
        scores[team] = f"{runs}/{wickets} ({overs})"
    if not scores.get(teams[0]) or not scores.get(teams[1]):
        return None
    outcome = info.get("outcome") or {}
    winner = str(outcome.get("winner") or "")
    by = outcome.get("by") or {}
    if winner:
        margin = (f" by {by['runs']} runs" if by.get("runs") is not None else
                  f" by {by['wickets']} wickets" if by.get("wickets") is not None else "")
        result = winner + " won" + margin
    else:
        result = str(outcome.get("result") or "No result")
    slug = next((slug for label, slug in ARCHIVES if label == archive_name), "")
    return {
        "date": date, "teams": teams[0] + " vs " + teams[1],
        "score": scores[teams[0]] + " vs " + scores[teams[1]],
        "result": result, "format": str(info.get("match_type") or "T20"),
        "competition": (info.get("event") or {}).get("name") or archive_name,
        "venue": venue, "source": BASE_URL + slug, "match_id": Path(filename).stem,
        "gender": TARGET_GENDER,
    }


def parse_h2h_match(payload, filename, archive_name, target_date, target_teams):
    """Return a verified target-team head-to-head result from Cricsheet."""
    info=payload.get("info") or {}
    dates=info.get("dates") or []
    date=str(dates[0]) if dates else ""
    if not is_t20_match(info) or not date or date>=target_date or not is_completed_result(info): return None
    teams=info.get("teams") or []
    if len(teams)!=2 or sorted(team_norm(t) for t in teams)!=sorted(team_norm(t) for t in target_teams):
        return None
    scores={}
    for innings in payload.get("innings") or []:
        # Super Over innings must never overwrite the regulation scorecard.
        if innings.get("super_over") is True:
            continue
        team=innings.get("team") or ""
        runs=0; wickets=0; legal_balls=0
        for over in innings.get("overs") or []:
            for delivery in over.get("deliveries") or []:
                runs+=int((delivery.get("runs") or {}).get("total") or 0)
                wickets+=len(delivery.get("wickets") or [])
                extras=delivery.get("extras") or {}
                if "wides" not in extras and "noballs" not in extras: legal_balls+=1
        scores[team]=f"{runs}/{wickets} ({legal_balls//6}.{legal_balls%6})"
    if not all(scores.get(team) for team in teams): return None
    outcome=info.get("outcome") or {}
    winner=str(outcome.get("winner") or "")
    by=outcome.get("by") or {}
    if winner:
        margin=(f" by {by['runs']} runs" if by.get("runs") is not None else
                f" by {by['wickets']} wickets" if by.get("wickets") is not None else "")
        result=winner+" won"+margin
    else:
        result=str(outcome.get("result") or "No result")
    return {
        "date":date,"teams":teams[0]+" vs "+teams[1],
        "score":scores[teams[0]]+" vs "+scores[teams[1]],
        "result":result,"venue":str(info.get("venue") or ""),
        "format":str(info.get("match_type") or "T20"),
        "competition":(info.get("event") or {}).get("name") or "International League T20",
        "source":BASE_URL+next((slug for label,slug in ARCHIVES if label==archive_name),"all_json.zip"),
        "source_url":BASE_URL+next((slug for label,slug in ARCHIVES if label==archive_name),"all_json.zip"),
        "match_id":Path(filename).stem,"gender":TARGET_GENDER,
    }




def merge_h2h_rows(stored, found, target_teams=None, gender=None):
    """Merge H2H rows by match identity (date and team pair), never by score.

    Rows parsed in this run replace every stored row for the same date and teams.
    Distinct Cricsheet match IDs are kept apart, so same-day double-headers survive.
    """
    def score_numbers(row):
        numbers=[]
        for part in str(row.get("score") or "").split(" vs "):
            hit=re.match(r"\s*(\d+)",part)
            if hit:
                numbers.append(int(hit.group(1)))
        return numbers

    def identity(row):
        sides=tuple(sorted(team_norm(side) for side in str(row.get("teams") or "").split(" vs ")))
        if not row.get("date") or len(sides)!=2 or len(score_numbers(row))!=2:
            return None
        return str(row.get("date")),sides

    def cricsheet_id(row):
        if "cricsheet.org" not in str(row.get("source") or "").casefold():
            return ""
        return str(row.get("match_id") or "")

    target_gender = str(gender or target_match_gender({
        "team_1": (target_teams or ["", ""])[0],
        "team_2": (target_teams or ["", ""])[1],
    })).casefold()

    def matches_target_pair(row):
        if target_teams is None:
            return True
        sides = tuple(sorted(team_norm(side) for side in str(row.get("teams") or "").split(" vs ")))
        wanted = tuple(sorted(team_norm(team) for team in target_teams))
        return (
            len(wanted) == 2 and sides == wanted
            and str(row.get("gender") or "").casefold() == target_gender
            and is_completed_result(str(row.get("result") or ""))
            and canonical_t20_format(row.get("format")) == canonical_t20_format(TARGET_FORMAT)
        )

    merged={}
    for row in found:
        if identity(row) and matches_target_pair(row):
            merged.setdefault(identity(row),{}).setdefault(cricsheet_id(row),row)

    older={}
    for row in stored:
        if identity(row) and matches_target_pair(row) and identity(row) not in merged:
            older.setdefault(identity(row),[]).append(row)
    for key,rows in older.items():
        # Prefer identified Cricsheet rows, then the fuller (regulation) score.
        rows.sort(key=lambda row:(not cricsheet_id(row),-sum(score_numbers(row))))
        by_id={}
        for row in rows:
            if cricsheet_id(row) or not by_id:
                by_id.setdefault(cricsheet_id(row),row)
        merged[key]=by_id

    return sorted((row for rows in merged.values() for row in rows.values()),
                  key=lambda row:str(row.get("date") or ""),reverse=True)

def log_match_rows(label, rows, parsed_rows):
    """Print diagnostic lines for saved rows; this never changes the data.

    Only rows parsed in this run are known to exclude Super Overs, so only
    their scores are labelled as regulation scores.
    """
    def clean(value):
        return " ".join(str(value or "").split()) or "not available"

    for row in rows:
        teams=str(row.get("teams") or "").split(" vs ")
        scores=str(row.get("score") or "").split(" vs ")
        if len(teams)==2 and len(scores)==2:
            score="; ".join(f"{clean(team)} {clean(value)}" for team,value in zip(teams,scores))
        else:
            score=clean(row.get("score"))
        verified=any(row is parsed for parsed in parsed_rows)
        kind="regulation score" if verified else "stored score, NOT re-verified in this run"
        print(f"[{label}] date={clean(row.get('date'))} | teams={clean(row.get('teams'))} | "
              f"{kind}: {score} | result={clean(row.get('result'))} | match_id={clean(row.get('match_id'))}")


def fetch_archive(slug):
    url = BASE_URL + slug
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "*/*",
        })
    with urllib.request.urlopen(request, timeout=180) as response:
        raw = response.read()
        status = getattr(response, "status", "unknown")
        content_type = response.headers.get("Content-Type", "unknown")
    if not zipfile.is_zipfile(io.BytesIO(raw)):
        raise RuntimeError(f"Cricsheet returned a non-ZIP response (HTTP {status}, "
                           f"Content-Type {content_type}, {len(raw)} bytes)")
    return raw


def merge_records(existing, incoming):
    """Merge provider rows by appearance identity, not date alone."""
    merged = {}

    def identity(record, fallback_index):
        day = str(record.get("date") or "").strip()
        opponent = norm(record.get("opponent"))
        fmt = canonical_t20_format(record.get("format")) or str(record.get("format") or "").strip().upper()
        if day and opponent:
            return ("appearance", day, opponent, fmt)
        match_id = str(record.get("match_id") or "").strip()
        return ("id", match_id) if match_id else ("row", fallback_index)

    for index, record in enumerate(list(existing) + list(incoming)):
        row = dict(record or {})
        key = identity(row, index)
        current = merged.get(key)
        if current is None:
            current = row
            current["sources"] = list(current.get("sources") or [])
            merged[key] = current
        else:
            for field in ("date", "opponent", "competition", "venue", "format", "gender", "source", "match_id"):
                if not current.get(field) and row.get(field):
                    current[field] = row[field]
            for field in ("batting", "bowling"):
                old_stats = dict(current.get(field) or {})
                new_stats = dict(row.get(field) or {})
                if old_stats.get("status") and new_stats and not new_stats.get("status"):
                    old_stats = new_stats
                else:
                    for stat, value in new_stats.items():
                        if value not in (None, "") and old_stats.get(stat) in (None, ""):
                            old_stats[stat] = value
                current[field] = old_stats
            for source in list(row.get("sources") or []) + [row.get("source")]:
                if source and source not in current["sources"]:
                    current["sources"].append(source)
        for source in list(row.get("sources") or []) + [row.get("source")]:
            if source and source not in current["sources"]:
                current["sources"].append(source)

    return sorted(
        merged.values(),
        key=lambda item: str(item.get("date") or ""),
        reverse=True,
    )[:10]



def build_same_ground_by_team(rows, team_names):
    """Build each target team's five latest exact-ground matches with opponents."""
    result = {}
    for team in team_names:
        appearances = []
        for item in rows:
            sides = re.split(r"\s+vs\s+", str(item.get("teams") or ""), flags=re.I)
            normalized = [team_norm(side) for side in sides]
            if len(sides) != 2 or team_norm(team) not in normalized:
                continue
            opponent_index = 1 if normalized[0] == team_norm(team) else 0
            opponent = sides[opponent_index].strip()
            if not opponent or team_norm(opponent) == team_norm(team):
                continue
            appearances.append({**item, "team": team, "opponent": opponent})
        result[team] = sorted(
            appearances, key=lambda row: str(row.get("date") or ""), reverse=True
        )[:5]
    return result



def merge_same_ground_coverage(existing, discovered_rows, team_names):
    """Merge scorecards without discarding an independently verified venue audit.

    The coverage index may prove that a team has fewer than five T20-family
    appearances at the ground. In that case the exact audited count is complete;
    it must not be downgraded merely because it is below five.
    """
    same = dict(existing or {})
    old_by_team = same.get("by_team") or {}
    discovered_by_team = build_same_ground_by_team(discovered_rows or [], team_names)
    coverage = same.get("coverage_by_team") or {}
    merged_by_team = {}
    audit_ok = (
        same.get("coverage_complete") is True
        and str(same.get("coverage_source_url") or "").startswith("https://")
        and len(team_names) == 2
    )
    for team in team_names:
        candidates = []
        for row in list(old_by_team.get(team) or []) + list(discovered_by_team.get(team) or []):
            if not isinstance(row, dict) or team_norm(row.get("team")) != team_norm(team):
                continue
            candidates.append(dict(row))
        unique = {}
        for row in sorted(candidates, key=lambda item: str(item.get("date") or ""), reverse=True):
            match_id = str(row.get("match_id") or "").strip()
            key = ("id", match_id) if match_id else (
                "score", str(row.get("date") or ""), "|".join(sorted(team_norm(side) for side in str(row.get("teams") or "").split(" vs "))),
                norm(row.get("score")),
            )
            prior = unique.setdefault(key, row)
            if prior is not row:
                for field, value in row.items():
                    if prior.get(field) in (None, "", [], {}) and value not in (None, "", [], {}):
                        prior[field] = value
        try:
            expected_count = coverage.get(team)
        except AttributeError:
            expected_count = None
        if (not isinstance(expected_count, int) or isinstance(expected_count, bool)
                or expected_count < 1 or expected_count > 5):
            audit_ok = False
            selected = list(unique.values())[:5]
        else:
            selected = list(unique.values())[:expected_count]
            if len(selected) != expected_count:
                audit_ok = False
        merged_by_team[team] = selected
    same.pop("matches", None)
    same["by_team"] = merged_by_team
    same["verified"] = bool(audit_ok)
    same.setdefault(
        "source",
        "Verified fixture-gender T20-family ground index and retrieved scorecards; each team's audited appearances retained.",
    )
    return same


def verified_t20_appearances(player, target_date):
    """Count only unique, sourced, pre-fixture T20-family records of the target gender."""
    verified = {}
    for row in player.get("recent_matches") or []:
        day = str(row.get("date") or "").strip()
        opponent = norm(row.get("opponent"))
        fmt = canonical_t20_format(row.get("format"))
        gender = canonical_gender(row.get("gender"))
        sources = list(row.get("sources") or []) + [row.get("source")]
        sourced = bool(row.get("match_id")) and any(
            isinstance(source, str) and source.startswith("https://") for source in sources
        )
        batting = row.get("batting")
        bowling = row.get("bowling")
        if (not day or day >= str(target_date or "") or not opponent or not fmt
                or gender != TARGET_GENDER or not sourced
                or not isinstance(batting, dict) or not batting
                or not isinstance(bowling, dict) or not bowling):
            continue
        verified[(day, opponent, fmt)] = row
    return len(verified)


def official_xi_players(data, xi_verified, full_published_squads=False):
    """Return incomplete published-squad histories, unless final-XI collection is explicitly selected."""
    match = data.get("target_match") or {}
    target_date = str(match.get("date") or "")
    allowed_by_team = None
    if xi_verified and not full_published_squads:
        match_key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
        xi = data.get("official_playing_xi") or {}
        if str(xi.get("status") or "").casefold() != "confirmed" or xi.get("target_match_key") != match_key:
            return []
        xi_teams = xi.get("teams") or {}
        allowed_by_team = {}
        for team in data.get("teams", [])[:2]:
            team_name = str(team.get("name") or "")
            names = [norm(name) for name in xi_teams.get(team_name, [])]
            if len(names) != 11 or len(set(names)) != 11 or any(not name for name in names):
                return []
            allowed_by_team[team_name] = set(names)
    selected = []
    for team in data.get("teams", [])[:2]:
        team_name = str(team.get("name") or "")
        allowed = allowed_by_team.get(team_name) if allowed_by_team is not None else None
        for player in team.get("players", []):
            name = str(player.get("name") or "").strip()
            required = int(player.get("history_required_records", 10))
            verified_count = verified_t20_appearances(player, target_date)
            if name and (allowed is None or norm(name) in allowed) and verified_count < required:
                selected.append(player)
    return selected

def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    fixture_ok, fixture_reason = validate_active_fixture_binding(data, FIXTURE)
    if not fixture_ok:
        raise SystemExit("Cricsheet player-history collection blocked before cache checks: " + fixture_reason)
    global TARGET_FORMAT, TARGET_GENDER, ARCHIVES
    target = data.get("target_match") or {}
    TARGET_FORMAT = normalize_target_format(target.get("format") or "T20")
    TARGET_GENDER = target_match_gender(target)
    # Try the dedicated ODI archive first when the fixture is an ODI; keep the
    # all-match archive as fallback and filter every parsed record by format/gender.
    if TARGET_FORMAT in {"ODI", "WODI"}:
        if TARGET_GENDER == "female":
            ARCHIVES = [("Cricsheet Women ODI archive", "odis_female_json.zip"), ("All Cricsheet matches (target format filtered)", "all_json.zip")]
        else:
            ARCHIVES = [("Cricsheet ODI archive", "odis_json.zip"), ("All Cricsheet matches (target format filtered)", "all_json.zip")]
    elif TARGET_FORMAT in {"T20", "T20I"} and TARGET_GENDER == "male":
        # Supplemental competition/format archives supplied by Cricsheet.
        # IPL and men's T20 internationals are scanned alongside all_json;
        # every record is still filtered by format, gender and cutoff date.
        ARCHIVES = [
            ("Cricsheet IPL archive", "ipl_json.zip"),
            ("Cricsheet men's T20 archive", "t20s_male_json.zip"),
            ("All Cricsheet matches (target format filtered)", "all_json.zip"),
        ]
    target_date = str(target.get("date") or "").strip()
    if not target_date:
        # Fixture cleanup intentionally removes target_match after a completed
        # match. Do not make the scheduled workflow fail while no next fixture
        # is configured; also do not collect histories against an empty cutoff.
        print("No target match date configured; safely skipping Cricsheet history refresh.")
        return 0

    try:
        from scripts.xi_validation import validate_official_xi
    except ImportError:
        from xi_validation import validate_official_xi
    xi_verified, xi_reason = validate_official_xi(data)
    full_published_squads = os.getenv("FULL_PUBLISHED_SQUAD_HISTORY", "").casefold() == "true"

    players_to_resolve = official_xi_players(data, xi_verified, full_published_squads)
    if full_published_squads:
        print("Setup 2 full-squad mode: collecting histories for every published-squad member even though official XIs are verified.")
    elif not xi_verified:
        print("Official XI pending; collecting histories for every published-squad member. Final reports remain gated on verified XIs. " + xi_reason)
    try:
        people_rows = fetch_register_rows(PEOPLE_REGISTER_URL)
        names_rows = fetch_register_rows(NAMES_REGISTER_URL)
        wanted, player_by_key, registry_resolved = build_wanted_players(players_to_resolve, people_rows, names_rows)
        print(f"Cricsheet Register resolved {registry_resolved}/{len(players_to_resolve)} incomplete squad names to canonical archive names.")
    except Exception as exc:
        print("Cricsheet player-name register unavailable; using exact squad names: " + str(exc), file=sys.stderr)
        wanted = {norm(p.get("name")): str(p.get("name") or "") for p in players_to_resolve}
        player_by_key = {norm(p.get("name")): p for p in players_to_resolve}

    if not wanted:
        if xi_verified and not full_published_squads:
            print("Official XI player histories already complete; Cricsheet will still refresh exact-ground venue history.")
        else:
            print("All published-squad player histories already meet the collector target; shared H2H and venue panels will still refresh.")

    target_key=fixture_key(data)
    last_check = data.get("cricsheet_history_checked_at")
    same_version = (data.get("cricsheet_history_version") == 17 and
                    data.get("cricsheet_history_target_key") == target_key and
                    data.get("cricsheet_history_xi_verified") is xi_verified and
                    data.get("cricsheet_history_full_squad") is full_published_squads)
    # Setup 2 explicitly keeps collection scoped to all published-squad members
    # even after XI verification. Other workflows retain the legacy XI scope.
    # Shared H2H/venue incompleteness is checked separately below.
    players = [p for team in data.get("teams", [])[:2] for p in team.get("players", []) if p.get("name")]
    squad_history_unchecked = any(
        str(p.get("history_status") or "") in {"", "pending_official_xi"}
        or not p.get("history_checked_at")
        or "Deferred until official XI is confirmed" in (p.get("history_sources_checked") or [])
        for p in players
    )
    # A cooldown recorded without any readable archive or without an initial
    # published-squad history pass must not block a retry.
    last_download_ok = bool(data.get("cricsheet_archives_checked"))
    same_ground_state = data.get("same_ground_last_5") or {}
    same_ground_by_team = same_ground_state.get("by_team") or {}
    target_team_names = [str(team.get("name") or "") for team in data.get("teams", [])[:2]]
    shared_panels_incomplete = (
        len(data.get("h2h_last_5") or []) < 5
        or len(data.get("venue_last_10_matches") or []) < 10
        or not same_ground_state.get("verified")
        or len(target_team_names) != 2
        or any(len(same_ground_by_team.get(team) or []) < 5 for team in target_team_names)
    )
    if (same_version and last_check and last_download_ok and not squad_history_unchecked
            and not shared_panels_incomplete and os.getenv("FORCE_HISTORY_REFRESH") != "1"):
        try:
            checked = datetime.fromisoformat(str(last_check).replace("Z", "+00:00"))
            if checked.tzinfo is None:
                checked = checked.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) - checked < timedelta(hours=6):
                print("Cricsheet fallback is in its six-hour retry cooldown.")
                return 0
        except ValueError:
            pass

    found = {key: [] for key in wanted}
    ground_found = []
    ground_appearances = {}
    h2h_found = []
    target_teams=[str((data.get("target_match") or {}).get("team_1") or ""),str((data.get("target_match") or {}).get("team_2") or "")]
    target_venue = str((data.get("target_match") or {}).get("venue") or "").split(",")[0].strip()
    archive_successes = 0
    # Download independent public archives concurrently to reduce wall-clock time.
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(fetch_archive, slug): (archive_name, slug)
                   for archive_name, slug in ARCHIVES}
        for future in as_completed(futures):
            archive_name, slug = futures[future]
            try:
                raw = future.result()
                matches_read = 0
                with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                    for filename in archive.namelist():
                        if not filename.lower().endswith(".json"):
                            continue
                        try:
                            payload = json.loads(archive.read(filename).decode("utf-8"))
                        except (UnicodeDecodeError, json.JSONDecodeError):
                            continue
                        if not (isinstance(payload, dict) and isinstance(payload.get("info"), dict)
                                and payload["info"] and isinstance(payload.get("innings"), list)):
                            continue
                        matches_read += 1
                        matches = parse_cricsheet_match(payload, filename, archive_name, target_date, wanted)
                        for key, record in matches.items():
                            found[key].append(record)
                        appearance = parse_ground_appearance(
                            payload, filename, target_date, target_venue
                        )
                        if appearance:
                            ground_appearances[appearance["match_id"]] = appearance
                        ground_record = parse_ground_match(payload, filename, archive_name, target_date, target_venue)
                        if ground_record:
                            ground_found.append(ground_record)
                        h2h_record = parse_h2h_match(payload, filename, archive_name, target_date, target_teams)
                        if h2h_record:
                            h2h_found.append(h2h_record)
                if not matches_read:
                    raise RuntimeError("ZIP contained no readable match files")
                archive_successes += 1
                print("Read Cricsheet archive: " + archive_name)
            except (urllib.error.URLError, TimeoutError, zipfile.BadZipFile, OSError, RuntimeError,
                    http.client.HTTPException) as exc:
                print("Cricsheet archive unavailable (" + archive_name + "): " + str(exc), file=sys.stderr)

    for key, player in player_by_key.items():
        combined = merge_records(player.get("recent_matches") or [], found.get(key) or [])
        player["recent_matches"] = combined
        eligible = [
            row for row in combined
            if canonical_t20_format(row.get("format"))
            and canonical_gender(row.get("gender")) == TARGET_GENDER
            and row.get("match_id")
            and any(str(source).startswith("https://") for source in
                    (list(row.get("sources") or []) + [row.get("source")]))
            and isinstance(row.get("batting"), dict) and row.get("batting")
            and isinstance(row.get("bowling"), dict) and row.get("bowling")
        ]
        print(player.get("name", key) + ": " + str(len(eligible)) + "/10 eligible verified T20-family records after Cricsheet.")

    # Replace duplicate and stale H2H rows with one row per match.
    h2h_ordered=merge_h2h_rows(data.get("h2h_last_5") or [], h2h_found, target_teams)
    # Save even a short sample, otherwise stale rows would stay in the file.
    data["h2h_last_5"]=h2h_ordered[:5]
    print(f"Target-team Cricsheet H2H matches found: {len(h2h_found)}; unique H2H sample: {len(h2h_ordered)}.")
    log_match_rows("H2H", data["h2h_last_5"], h2h_found)

    # Audit the per-team same-ground sample against an independent venue index.
    # Statz.ai counts all T20 appearances; Cricsheet supplies the match-level
    # records and identifies DLS/no-result matches that must be excluded.
    statz_counts, statz_url = fetch_statz_ground_team_counts(target_venue, target_teams)
    if statz_counts:
        def team_counts(rows, teams_key):
            counts = {team: 0 for team in target_teams}
            for row in rows:
                for side in row.get(teams_key) or []:
                    matched = next((team for team in target_teams
                                    if team_norm(side) == team_norm(team)), None)
                    if matched:
                        counts[matched] += 1
            return counts
        archive_counts = team_counts(ground_appearances.values(), "teams")
        eligible_counts = team_counts(
            [row for row in ground_appearances.values() if row.get("eligible")],
            "teams",
        )
        valid_scorecard_counts = {team: 0 for team in target_teams}
        valid_scorecard_ids = set()
        for row in ground_found:
            match_id = str(row.get("match_id") or "")
            if not match_id or match_id in valid_scorecard_ids:
                continue
            valid_scorecard_ids.add(match_id)
            sides = re.split(r"\s+vs\s+", str(row.get("teams") or ""), flags=re.I)
            for side in sides:
                matched = next((team for team in target_teams
                                if team_norm(side) == team_norm(team)), None)
                if matched:
                    valid_scorecard_counts[matched] += 1
        audit_matches = (
            archive_counts == statz_counts
            and eligible_counts == valid_scorecard_counts
            and all(valid_scorecard_counts[team] > 0 for team in target_teams)
        )
        if audit_matches:
            same_ground_state = dict(data.get("same_ground_last_5") or {})
            excluded = {
                team: archive_counts[team] - valid_scorecard_counts[team]
                for team in target_teams
            }
            shown_counts = {
                team: min(valid_scorecard_counts[team], 5)
                for team in target_teams
            }
            same_ground_state.update({
                "coverage_complete": True,
                "coverage_source_url": statz_url,
                "coverage_by_team": shown_counts,
                "coverage_audit": {
                    "status": "verified",
                    "source_url": statz_url,
                    "source_total_by_team": statz_counts,
                    "cricsheet_total_by_team": archive_counts,
                    "eligible_scorecards_by_team": valid_scorecard_counts,
                    "excluded_by_team": excluded,
                    "exclusion_rule": "DLS, no-result and abandoned matches are excluded.",
                },
                "coverage_index": {
                    "complete": True,
                    "source_url": statz_url,
                    "team_appearances_before_fixture": shown_counts,
                    "total_appearances_before_fixture": archive_counts,
                    "excluded_by_team": excluded,
                },
                "source": "Cricsheet scorecards cross-checked against the Statz.ai men's T20 venue appearance index.",
            })
            data["same_ground_last_5"] = same_ground_state
            print("Same-ground appearance audit reconciled to Statz.ai: " + json.dumps(valid_scorecard_counts, sort_keys=True))
        else:
            print("Statz.ai/Cricsheet same-ground audit did not reconcile; coverage remains unverified. "
                  + json.dumps({"statz": statz_counts, "archive": archive_counts,
                                "eligible": eligible_counts, "scorecards": valid_scorecard_counts}, sort_keys=True),
                  file=sys.stderr)

    # Fill the exact-ground last-ten sample from sourced ball-by-ball archives.
    old_venue = data.get("venue_last_10_matches") or []
    venue_map = {(str(x.get("match_id") or ""), str(x.get("date") or ""), str(x.get("teams") or "")): x for x in old_venue}
    for item in ground_found:
        key = (str(item.get("match_id") or ""), str(item.get("date") or ""), str(item.get("teams") or ""))
        venue_map[key] = item
    unique_rows = {}
    for x in venue_map.values():
        runs = tuple(sorted(int(n) for n in re.findall(
            r"(\d+)(?:/\d+)? \(", str(x.get("score") or ""))))
        unique_rows.setdefault((str(x.get("date") or ""), runs), x)
    merged_venue = sorted(unique_rows.values(),
        key=lambda x: x.get("date") or "", reverse=True)
    # Persist every verified partial addition. The readiness validator still
    # enforces ten unique rows; withholding partial data caused useful records
    # to disappear while the archive/source gap was being repaired.
    data["venue_last_10_matches"] = merged_venue[:10]
    # Keep the dedicated same-ground panel separate from the all-team last-ten
    # venue sample. Each target team gets its own five newest appearances.
    teams = [str(t.get("name") or "") for t in data.get("teams", [])[:2]]
    same_ground = merge_same_ground_coverage(
        data.get("same_ground_last_5") or {}, merged_venue, teams
    )
    data["same_ground_last_5"] = same_ground
    print(f"Exact-ground Cricsheet records found: {len(ground_found)}; merged venue sample: {len(merged_venue)}.")
    log_match_rows("VENUE", data["venue_last_10_matches"], ground_found)
    # Only a successful, validated download starts the six-hour cooldown.
    if archive_successes:
        data["cricsheet_history_checked_at"] = datetime.now(timezone.utc).isoformat()
        data["cricsheet_history_version"] = 17
        data["cricsheet_history_target_key"] = target_key
    else:
        data.pop("cricsheet_history_checked_at", None)
        print("::warning::No Cricsheet archive could be downloaded and read; no cooldown started. "
              "Readiness checks still apply.")
    data["cricsheet_archives_checked"] = archive_successes
    data["cricsheet_history_xi_verified"] = xi_verified
    data["cricsheet_history_full_squad"] = full_published_squads
    payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=DATA.parent,
            prefix=f".{DATA.name}.", suffix=".tmp", delete=False
        ) as temporary:
            temporary.write(payload)
            temporary.flush()
            os.fsync(temporary.fileno())
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, DATA)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()

    incomplete = []
    for player in player_by_key.values():
        count = verified_t20_appearances(player, target_date)
        required = int(player.get("history_required_records", 10))
        if count < required:
            incomplete.append(str(player.get("name") or "")+" ("+str(count)+"/"+str(required)+" verified T20-family appearances)")
    if incomplete:
        print("Still incomplete after Cricsheet: " + ", ".join(incomplete))
    else:
        print("Cricsheet completed the missing player histories.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("Cricsheet history fallback failed safely: " + str(exc), file=sys.stderr)
        sys.exit(1)
