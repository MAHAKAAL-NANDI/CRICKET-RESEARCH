#!/usr/bin/env python3
"""Audit complete sub-ten T20 careers against AdvanceCricket and official scorecards.

This collector never infers a short career from missing search results. It only
marks a career complete when an independent player profile's T20-family total
exactly reconciles with every verified official scorecard already collected.
"""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
SNAPSHOT_PATH = ROOT / "data" / "evidence" / "perth-scorchers-sydney-thunder-2026-12-30-player-history-snapshots.json"
PROFILE_URLS = {
    "willmalajczuk": "https://advancecricket.com/player/will-malajczuk/23592928",
    "hugoburdon": "https://advancecricket.com/player/hugo-burdon/89721753",
    "aidanoconnor": "https://advancecricket.com/player/aidan-oconnor/79944001",
    "albertesterhuysen": "https://advancecricket.com/player/albert-esterhuysen/64278686",
    "matthennig": "https://cricombo.com/player/matt-hennig-1001446921",
    "michaelarcher": "https://advancecricket.com/player/michael-archer/32103753",
    "oliverpeake": "https://advancecricket.com/player/ollie-peake/78096088",
    "coreyrocchiccioli": "https://advancecricket.com/player/corey-rocchiccioli/91469137",
    "jakescott": "https://statz.ai/cricket/players/jake-scott/t20",
    "brycejackson": "https://mrcricketuae.com/players/bryce-jackson/stats",
}
T20_FORMATS = {
    "BBL", "T20L", "BLAST", "T20I", "T20", "IPL", "SA20", "PSL",
    "CPL", "BPL", "LPL", "ILT20", "MLC", "SMASH", "T20B",
}


def norm(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


class VisibleTextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        value = " ".join(str(data or "").split())
        if value:
            self.parts.append(value)


def fetch(url):
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-AU,en;q=0.9",
    })
    with urllib.request.urlopen(request, timeout=25) as response:
        if response.status != 200:
            raise RuntimeError("HTTP " + str(response.status) + " for " + url)
        return response.read()


def profile_t20_total(html, player_name):
    parser = VisibleTextParser()
    parser.feed(html.decode("utf-8", "replace") if isinstance(html, bytes) else str(html))
    visible = " ".join(parser.parts)
    if norm(player_name) not in norm(visible):
        raise ValueError("AdvanceCricket profile does not identify the exact player")
    formats = "|".join(sorted(T20_FORMATS, key=len, reverse=True))
    pattern = re.compile(
        r"\bIn\s+(" + formats + r")\s*,\s*(.*?)\s+has\s+played\s+(\d+)\s+match(?:es)?\b",
        re.I,
    )
    counts = {}
    for match in pattern.finditer(visible):
        if norm(match.group(2)) != norm(player_name):
            continue
        label = match.group(1).upper()
        counts[label] = max(counts.get(label, 0), int(match.group(3)))
    if not counts:
        cricombo = re.search(r"\bT20\s+since\s+20\d{2}\s*[|:]?\s*(\d+)\b", visible, re.I)
        if cricombo:
            counts["T20"] = int(cricombo.group(1))
    if not counts:
        statz = re.search(r"\b(\d+)\s+T20\s+matches?\s+on\s+record\b", visible, re.I)
        if statz:
            counts["T20"] = int(statz.group(1))
    if not counts:
        # Mr Cricket UAE exposes tournament-level rows as format + match count.
        series_t20 = [int(value) for value in re.findall(r"\bt20\s+(\d+)\b", visible, re.I)]
        if series_t20:
            counts["T20"] = sum(series_t20)
    if not counts:
        raise ValueError("Profile has no parseable T20-family career totals")
    return sum(counts.values()), counts


def official_source_url(record):
    candidates = list(record.get("sources") or []) + [record.get("source")]
    for value in candidates:
        url = str(value or "").strip()
        parsed = urlsplit(url)
        host = (parsed.hostname or "").casefold()
        if (host.endswith(".cricket.com.au") or host == "cricket.com.au"
                or host == "pcb.com.pk" or host.endswith(".pcb.com.pk")):
            return url
        if host == "cricclubs.com" and parsed.path.startswith("/NTD/"):
            return url
        if host == "cricmetric.com" and parsed.path.startswith("/match/"):
            return url
    return None


def record_is_verified(record):
    return (
        isinstance(record, dict)
        and bool(str(record.get("match_id") or "").strip())
        and bool(str(record.get("date") or "").strip())
        and bool(str(record.get("opponent") or "").strip())
        and str(record.get("gender") or "").casefold() == "male"
        and str(record.get("format") or "").upper() in {"T20", "T20I", "IT20"}
        and isinstance(record.get("batting"), dict) and bool(record.get("batting"))
        and isinstance(record.get("bowling"), dict) and bool(record.get("bowling"))
    )


def verify_snapshot_excerpt(item):
    excerpt = str(item.get("content_excerpt") or "")
    expected = str(item.get("content_sha256") or "")
    return bool(excerpt and re.fullmatch(r"[0-9a-f]{64}", expected)
                and hashlib.sha256(excerpt.encode("utf-8")).hexdigest() == expected)


def load_fixture_snapshot(data):
    if not SNAPSHOT_PATH.exists():
        return None
    snapshot = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    target_key = "|".join(str(match.get(key) or "") for key in ("team_1", "team_2", "date"))
    if snapshot.get("target_match_key") != target_key or snapshot.get("target_date") != str(match.get("date") or ""):
        return None
    try:
        retrieved = datetime.fromisoformat(str(snapshot["retrieved_at"]).replace("Z", "+00:00"))
        expires = datetime.fromisoformat(str(snapshot["expires_at"]).replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError):
        return None
    now = datetime.now(timezone.utc)
    if retrieved > now + timedelta(minutes=5) or expires <= now or now - retrieved > timedelta(hours=48):
        return None
    for pages in (snapshot.get("player_all_pages") or {}).values():
        for item in pages.values():
            if not verify_snapshot_excerpt(item):
                return None
    for collection in ("scorecards", "ca_scorecards"):
        for item in (snapshot.get(collection) or {}).values():
            if not verify_snapshot_excerpt(item):
                return None
    for item in (snapshot.get("career_profiles") or {}).values():
        snippet = str(item.get("snippet") or "")
        if (not snippet or hashlib.sha256(snippet.encode("utf-8")).hexdigest() != item.get("content_sha256")
                or not re.fullmatch(r"[0-9a-f]{64}", str(item.get("content_sha256") or ""))):
            return None
    return snapshot


def career_profile_snapshot(snapshot, player_name):
    profiles = snapshot.get("career_profiles") or {}
    item = next((value for key, value in profiles.items() if norm(key) == norm(player_name)), None)
    if not item:
        return None
    snippet = str(item.get("snippet") or "")
    if (hashlib.sha256(snippet.encode("utf-8")).hexdigest() != item.get("content_sha256")
            or norm(player_name) not in norm(snippet)):
        return None
    count = int(item.get("career_t20_appearances") or 0)
    counts = item.get("format_counts") or {}
    if count < 1 or sum(int(value or 0) for value in counts.values()) != count:
        return None
    if "T20L" in counts:
        parsed = re.search(r"In T20L[^.]*has played\s+(\d+)\s+matches", snippet, re.I)
    else:
        parsed = re.search(r"\|\s*T20s\s*\|\s*(\d+)\s*\|", snippet, re.I)
    if not parsed or int(parsed.group(1)) != count:
        return None
    url = str(item.get("source_url") or "")
    host = (urlsplit(url).hostname or "").casefold().removeprefix("www.")
    if host != item.get("source_host") or urlsplit(url).scheme != "https":
        return None
    return item


def snapshot_scorecard(snapshot, player_name, record):
    match_id = str(record.get("match_id") or "")
    if match_id.startswith("cricclubs_ntd:"):
        raw_id = match_id.split(":", 1)[1]
        item = (snapshot.get("scorecards") or {}).get(raw_id)
        cross_ref = "player-record table cross-reference" in str((item or {}).get("verification_method") or "")
        if cross_ref:
            page = (snapshot.get("player_all_pages") or {}).get(player_name, {}).get("batting", {})
            if f"matchId={raw_id}" not in str(page.get("content_excerpt") or ""):
                return None
    elif match_id.startswith("ca_fixture_"):
        raw_id = match_id.removeprefix("ca_fixture_")
        item = (snapshot.get("ca_scorecards") or {}).get(raw_id)
        cross_ref = False
    else:
        return None
    if not item or not verify_snapshot_excerpt(item):
        return None
    excerpt = str(item.get("content_excerpt") or "")
    if cross_ref:
        if "Top End T20 Series" not in excerpt or not re.search(r"won by|tied", excerpt, re.I):
            return None
    elif norm(player_name) not in norm(excerpt) or player_name not in (item.get("players_present") or []):
        return None
    if re.search(r"no result|abandoned|cancelled|\bdls\b|duckworth|revised target|rain rule", excerpt, re.I):
        return None
    parsed = urlsplit(str(item.get("source_url") or ""))
    host = (parsed.hostname or "").casefold().removeprefix("www.")
    if parsed.scheme != "https":
        return None
    if match_id.startswith("cricclubs_ntd:") and not (host == "cricclubs.com" and parsed.path.startswith("/NTD/")):
        return None
    if match_id.startswith("ca_fixture_") and host != "cricket.com.au":
        return None
    return item




class IdentityPageParser(HTMLParser):
    """Capture player identity headings from legacy and current Cricbuzz layouts."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.headings = []
        self.in_identity_heading = False

    def handle_data(self, data):
        value = " ".join(str(data or "").split())
        if value:
            self.parts.append(value)
            if self.in_identity_heading:
                self.headings.append(value)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set(str(attrs.get("class") or "").split())
        if tag == "h1" or (tag == "span" and {"text-xl", "font-bold"}.issubset(classes)):
            self.in_identity_heading = True
        if tag == "meta" and attrs.get("property") in {"og:title", "twitter:title"}:
            value = " ".join(str(attrs.get("content") or "").split())
            if value:
                self.headings.append(value)
                self.parts.append(value)
        if tag == "img" and attrs.get("alt"):
            value = " ".join(str(attrs["alt"]).split())
            if value:
                self.parts.append(value)

    def handle_endtag(self, tag):
        if tag in {"h1", "span"} and self.in_identity_heading:
            self.in_identity_heading = False

def normalized_date(value):
    raw=str(value or "").strip()
    for fmt in ("%Y-%m-%d","%Y-%m-%dT%H:%M:%S","%B %d, %Y","%b %d, %Y",
                "%d %B %Y","%d %b %Y","%d/%m/%Y","%m/%d/%Y"):
        try:
            return datetime.strptime(raw[:19],fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def date_is_in_body(body, iso_date):
    if not iso_date:
        return False
    try:
        day=datetime.strptime(iso_date,"%Y-%m-%d").date()
    except ValueError:
        return False
    candidates={
        day.isoformat(),
        day.strftime("%B %d, %Y"),
        day.strftime("%b %d, %Y"),
        day.strftime("%d %B %Y"),
        day.strftime("%d %b %Y"),
        day.strftime("%d/%m/%Y"),
    }
    text=" ".join(str(body or "").casefold().split())
    return any(value.casefold() in text for value in candidates)


def capture_identity_page_evidence(player, team_name, fetcher=None):
    """Join an official CA profile to the exact independent Cricbuzz profile.

    The two providers have different player IDs. The official CA ID is verified
    against the CA profile payload; the Cricbuzz ID is verified against the
    canonical profile URL. Shared name and DOB plus Cricbuzz country/team fields
    are used for the cross-provider identity check.
    """
    ca=player.get("cricket_australia_identity_profile") or {}
    ca_id=str(ca.get("player_id") or player.get("cricket_australia_player_id") or "").strip()
    ca_url=str(ca.get("source_url") or "").strip()
    ca_body=ca.get("response_body")
    ca_retrieved=str(ca.get("retrieved_at") or "").strip()
    cricbuzz_url=str(player.get("cricbuzz_profile_url") or "").strip()
    if not ca_id or not ca_url or not isinstance(ca_body,str) or not cricbuzz_url:
        return False, "missing official Cricket Australia profile or exact Cricbuzz profile mapping"

    try:
        ca_parsed=urlsplit(ca_url)
        ca_host=(ca_parsed.hostname or "").casefold().removeprefix("www.").rstrip(".")
        ca_payload=json.loads(ca_body)
        ca_rows=ca_payload.get("players") or []
        ca_row=next((row for row in ca_rows if isinstance(row,dict)
                     and str(row.get("id") or "")==ca_id),None)
        if ca_host!="apiv2.cricket.com.au" or not ca_row:
            return False, "official Cricket Australia profile ID not present in retained API response"
        ca_name=str(ca_row.get("displayName") or "").strip()
        ca_dob=normalized_date(ca_row.get("dob"))
        if norm(ca_name)!=norm(player.get("name")) or not ca_dob:
            return False, "official Cricket Australia profile name/date-of-birth mismatch"
        datetime.fromisoformat(ca_retrieved.replace("Z","+00:00"))
    except Exception:
        return False, "official Cricket Australia profile evidence is malformed"

    try:
        parsed=urlsplit(cricbuzz_url)
        _=parsed.port
        host=(parsed.hostname or "").casefold().removeprefix("www.").rstrip(".")
        match=re.fullmatch(r"/profiles/(\d+)/[a-z0-9-]+/?",parsed.path, re.I)
        if parsed.scheme!="https" or host!="cricbuzz.com" or not match or parsed.username or parsed.password:
            return False, "Cricbuzz profile URL is not canonical or approved"
        cricbuzz_id=match.group(1)
        fetcher=fetcher or fetch
        raw=fetcher(cricbuzz_url)
        body=raw.decode("utf-8","replace") if isinstance(raw,bytes) else str(raw)
        if not body or len(body.encode("utf-8"))>2_000_000:
            return False, "Cricbuzz profile response is empty or exceeds size limit"
        parser=IdentityPageParser()
        parser.feed(body)
        parts=parser.parts
        visible=" ".join(parts)
        heading=" ".join(parser.headings)
        if norm(heading)!=norm(player.get("name")):
            return False, "Cricbuzz profile heading does not exactly identify the requested player"
        born=re.search(r"\bBorn\s+([A-Za-z]+\s+\d{1,2},\s+\d{4})",visible,re.I)
        cricbuzz_dob=normalized_date(born.group(1)) if born else ""
        if not cricbuzz_dob or cricbuzz_dob!=ca_dob:
            return False, "Cricbuzz and Cricket Australia dates of birth do not match"
        # Current Cricbuzz pages render team membership as adjacent text nodes
        # and no longer expose the old ICC-RANKINGS/RECENT-FORM delimiter.
        # Require the exact team token sequence after exact name/DOB checks.
        team_tokens = re.sub(r"[^a-z0-9]+", " ", str(team_name).casefold()).split()
        visible_tokens = re.sub(r"[^a-z0-9]+", " ", visible.casefold()).split()
        team_present = bool(team_tokens) and any(
            visible_tokens[index:index + len(team_tokens)] == team_tokens
            for index in range(len(visible_tokens) - len(team_tokens) + 1)
        )
        if not team_present:
            return False, "Cricbuzz profile does not list the player's current squad team"
        country=""
        personal_index=next((index for index,value in enumerate(parts)
                             if norm(value)=="personalinformation"),None)
        if personal_index is not None:
            before_personal=parts[max(0,personal_index-6):personal_index]
            country=next((candidate for candidate in reversed(before_personal)
                          if norm(candidate) not in {norm(player.get("name")),"born","menu"}), "")
        if not country or norm(country)==norm(player.get("name")):
            return False, "Cricbuzz profile country label could not be verified"
        retrieved=datetime.now(timezone.utc).isoformat()
    except Exception as exc:
        return False, "Cricbuzz profile capture failed: "+str(exc)[:160]

    identity={
        "stable_player_id":ca_id,
        "player_name":str(player.get("name") or "").strip(),
        "date_of_birth":ca_dob,
        "team":str(team_name).strip(),
        "country":str(country).strip(),
        "source_evidence":[
            {"source_url":ca_url,"source_player_id":ca_id,"response_body":ca_body,
             "content_sha256":hashlib.sha256(ca_body.encode("utf-8")).hexdigest(),
             "retrieved_at":ca_retrieved,"source_role":"official"},
            {"source_url":cricbuzz_url,"source_player_id":cricbuzz_id,"response_body":body,
             "content_sha256":hashlib.sha256(body.encode("utf-8")).hexdigest(),
             "retrieved_at":retrieved,"source_role":"independent"},
        ],
    }
    player["history_identity_corroboration"]=identity
    return True, "captured matching Cricket Australia and Cricbuzz profile identity evidence"

NO_T20_PROFILE_URLS = {
    "rileykingsell": "https://statz.ai/cricket/players/riley-kingsell/t20",
}


def profile_confirms_no_t20(html, player_name):
    parser = VisibleTextParser()
    parser.feed(html.decode("utf-8", "replace") if isinstance(html, bytes) else str(html))
    visible = " ".join(parser.parts).casefold()
    if norm(player_name) not in norm(visible):
        return False
    if re.search(r"\b\d+\s+T20\s+matches?\s+on\s+record\b", visible, re.I):
        return False
    # Statz.ai describes this table as its complete format index. A listed
    # career-format table with no T20/T20I/IT20 row is explicit zero coverage.
    has_complete_index = (
        "every format on our scorecards" in visible
        and re.search(r"\bformat\s+match(?:es)?\b", visible, re.I)
    )
    if not has_complete_index:
        return False
    format_rows = re.findall(
        r"\b(first[- ]class|list a|t10|t20i|it20|t20l|t20|bbl|ipl|psl|sa20)\s+(\d+)\b",
        visible,
        re.I,
    )
    if not format_rows:
        return False
    t20_formats = {"t20i", "it20", "t20l", "t20", "bbl", "ipl", "psl", "sa20"}
    return not any(fmt.casefold() in t20_formats and int(count) > 0 for fmt, count in format_rows)


def audit_no_prior_player(player):
    name = str(player.get("name") or "").strip()
    profile_url = NO_T20_PROFILE_URLS.get(norm(name))
    if not profile_url or player.get("recent_matches"):
        return False, "no zero-appearance profile configured or scorecards already exist"
    identity = player.get("history_identity_corroboration") or {}
    identity_sources = identity.get("source_evidence") or []
    if not (
        identity.get("stable_player_id")
        and identity.get("date_of_birth")
        and norm(identity.get("team")) 
        and norm(identity.get("country"))
        and len(identity_sources) >= 2
    ):
        return False, "exact cross-provider player identity has not been corroborated"
    official = list(player.get("history_no_appearances_evidence") or [])
    if len(official) != 1:
        return False, "complete official Cricket Australia zero-match scan is not available"
    official_item = official[0]
    if (
        official_item.get("source_role") != "official"
        or int(official_item.get("career_t20_appearances", -1)) != 0
        or official_item.get("match_ids") != []
        or not official_item.get("content_sha256")
        or not official_item.get("source_url", "").startswith("https://apiv2.cricket.com.au/")
    ):
        return False, "official zero-match evidence is incomplete or invalid"
    try:
        body = fetch(profile_url)
        if not profile_confirms_no_t20(body, name):
            return False, "independent profile does not explicitly show a complete format index with zero T20 appearances"
    except Exception as exc:
        return False, "independent zero-T20 profile fetch failed: " + str(exc)[:160]
    retrieved = datetime.now(timezone.utc).isoformat()
    body_text = body.decode("utf-8", "replace") if isinstance(body, bytes) else str(body)
    independent = {
        "source_url": profile_url,
        "source_name": "Statz.ai complete player-format index",
        "source_role": "independent",
        "content_sha256": hashlib.sha256(body_text.encode("utf-8")).hexdigest(),
        "retrieved_at": retrieved,
        "player_name": name,
        "career_t20_appearances": 0,
        "match_ids": [],
        "finding": "no senior men's T20 appearances listed in the independent complete player-format scorecard index",
    }
    player["history_no_appearances_evidence"] = [official_item, independent]
    player["history_status"] = "no_prior_appearances_confirmed"
    player["history_required_records"] = 10
    player["history_verified_records"] = 0
    player["history_checked_at"] = retrieved
    sources = list(player.get("history_sources_checked") or [])
    for label in ("Cricket Australia complete men's T20 fixture index", "Statz.ai complete player-format index"):
        if label not in sources:
            sources.append(label)
    player["history_sources_checked"] = sources
    player["history_coverage_note"] = (
        "No prior senior men's T20 appearances confirmed by a complete official Cricket Australia "
        "fixture scan and an independent complete-format player index."
    )
    return True, "no prior senior men's T20 appearances independently confirmed"


def audit_player(player, target_date, snapshot=None):
    name = str(player.get("name") or "").strip()
    profile_url = PROFILE_URLS.get(norm(name))
    if not profile_url:
        return False, "no independent short-career profile configured"
    records = [row for row in (player.get("recent_matches") or []) if record_is_verified(row)]
    if not records or any(str(row.get("date") or "") >= target_date for row in records):
        return False, "scorecard set is empty or contains a non-pre-match record"

    profile_total = None
    format_counts = {}
    profile_digest = ""
    profile_retrieved_at = datetime.now(timezone.utc).isoformat()
    profile_snapshot = career_profile_snapshot(snapshot, name) if snapshot else None
    if profile_snapshot:
        profile_url = str(profile_snapshot["source_url"])
        profile_total = int(profile_snapshot["career_t20_appearances"])
        format_counts = dict(profile_snapshot.get("format_counts") or {})
        profile_digest = str(profile_snapshot["content_sha256"])
        profile_retrieved_at = str(snapshot["retrieved_at"])
    else:
        try:
            html = fetch(profile_url)
            profile_total, format_counts = profile_t20_total(html, name)
            if profile_total is not None:
                profile_digest = hashlib.sha256(html).hexdigest()
        except Exception:
            profile_total = None
    if profile_total is None:
        return False, "independent profile did not expose verifiable T20-family career totals"
    if profile_total >= 10:
        return False, f"profile reports {profile_total} T20-family appearances; ten-record history required"
    if profile_total != len(records):
        return False, f"profile reports {profile_total} T20-family appearances but only {len(records)} verified scorecards are retained"

    official_urls = []
    official_bodies = []
    match_ids = []
    used_snapshot = False
    for record in records:
        url = official_source_url(record)
        if not url:
            return False, f"{record.get('match_id')} lacks an official scorecard source"
        body = None
        try:
            live_body = fetch(url)
            live_text = live_body.decode("utf-8", "replace")
            scorecard_labels = [name, str(record.get("player_name_on_scorecard") or "")]
            if any(label and norm(label) in norm(live_text) for label in scorecard_labels):
                body = live_body
        except Exception:
            body = None
        snapshot_item = snapshot_scorecard(snapshot, name, record) if snapshot else None
        if body is None and snapshot_item:
            body = str(snapshot_item["content_excerpt"]).encode("utf-8")
            url = str(snapshot_item["source_url"])
            used_snapshot = True
        if body is None:
            return False, f"official scorecard does not verify exact player identity: {url}"
        official_urls.append(url)
        official_bodies.append(body)
        match_ids.append(str(record["match_id"]))
    if len(set(match_ids)) != len(records) or len(set(official_urls)) != len(records):
        return False, "official scorecard IDs or URLs are not unique"

    checked_at = datetime.now(timezone.utc).isoformat()
    official_digest = hashlib.sha256(b"\n".join(official_bodies)).hexdigest()
    official_retrieved_at = str(snapshot["retrieved_at"]) if used_snapshot and snapshot else checked_at
    evidence = [
        {
            "source_url": official_urls[0],
            "source_urls": official_urls,
            "content_sha256": official_digest,
            "retrieved_at": official_retrieved_at,
            "player_name": name,
            "career_t20_appearances": profile_total,
            "match_ids": match_ids,
            "finding": "All approved scorecard pages for this player's retained T20-family career were fetched or validated from fresh, fixture-scoped source snapshots.",
        },
        {
            "source_url": profile_url,
            "content_sha256": profile_digest,
            "retrieved_at": profile_retrieved_at,
            "player_name": name,
            "career_t20_appearances": profile_total,
            "match_ids": match_ids,
            "finding": "Independent player profile reports the same complete T20-family appearance total: "
                       + json.dumps(format_counts, sort_keys=True),
        },
    ]
    player["history_career_coverage"] = {
        "career_t20_appearances": profile_total,
        "verified_match_records": len(records),
        "coverage_complete": True,
        "evidence": evidence,
    }
    player["history_required_records"] = 10
    player["history_verified_records"] = len(records)
    player["history_status"] = "complete_career_under_10"
    player["history_checked_at"] = checked_at
    sources = list(player.get("history_sources_checked") or [])
    label = "Independent T20 career profile and official scorecard audit"
    if label not in sources:
        sources.append(label)
    player["history_sources_checked"] = sources
    player["history_coverage_note"] = (
        f"Complete men's T20-family career audited: {profile_total} appearances; "
        "approved scorecards reconcile with an independent player-profile source."
    )
    return True, f"audited complete short career: {profile_total} appearances"


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    snapshot = load_fixture_snapshot(data)
    target_date = str((data.get("target_match") or {}).get("date") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_date):
        print("AdvanceCricket short-career audit skipped: invalid target date.")
        return 0
    failures = {}
    audited = 0
    capture_jobs = {}
    squad_players = [
        (team, player)
        for team in data.get("teams") or []
        for player in team.get("players") or []
    ]
    # Fetch independent profile pages concurrently but persist each player's
    # evidence only after that player's own exact-name/ID/DOB checks succeed.
    with ThreadPoolExecutor(max_workers=4) as pool:
        for team, player in squad_players:
            future=pool.submit(capture_identity_page_evidence,player,team.get("name") or "")
            capture_jobs[future]=(team,player)
        for future in as_completed(capture_jobs):
            team,player=capture_jobs[future]
            name=str(player.get("name") or "Unknown player")
            try:
                captured,capture_message=future.result()
            except Exception as exc:
                captured,capture_message=False,"identity capture failed: "+str(exc)[:160]
            player["history_identity_capture_status"]="verified" if captured else "not_verified"
            player["history_identity_capture_note"]=capture_message
            print(f"{name}: identity evidence: {capture_message}")

    for team,player in squad_players:
        name=str(player.get("name") or "Unknown player")
        try:
            if norm(name) in NO_T20_PROFILE_URLS:
                changed,message=audit_no_prior_player(player)
            elif norm(name) in PROFILE_URLS:
                changed,message=audit_player(player,target_date,snapshot=snapshot)
            else:
                continue
            audited+=int(changed)
            print(f"{name}: {message}; identity evidence: {player.get('history_identity_capture_note','not verified')}")
        except Exception as exc:
            failures[name]=str(exc)[:240]
            print(f"Player-history career audit unavailable for {name}: {str(exc)[:240]}")
    data["advancecricket_short_career_checked_at"] = datetime.now(timezone.utc).isoformat()
    data["advancecricket_short_career_target_key"] = "|".join(
        str((data.get("target_match") or {}).get(key) or "")
        for key in ("team_1", "team_2", "date")
    )
    data["advancecricket_short_career_failures"] = failures
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"AdvanceCricket short-career audit completed: {audited} players; failures: {len(failures)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
