#!/usr/bin/env python3
"""Supplement incomplete T20-family player histories from Cricbuzz profile match tables."""
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

try:
    from scripts.player_name_aliases import canonical_player_name
except ImportError:  # Support direct execution from the scripts directory.
    from player_name_aliases import canonical_player_name
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
UA = "Mozilla/5.0 (compatible; NandiCricketResearch/1.0)"
SOURCE_LABEL = "Cricbuzz player profile all-matches pages"
T20_FORMATS = {"T20", "T20I", "IT20"}
HISTORY_FORMAT_ALIASES = {
    # Preserve first-class/List A as distinct from Test/ODI. Generic "One Day"
    # is intentionally not mapped because it does not prove List A or ODI.
    "FC": "FC", "FIRST CLASS": "FC", "SHEFFIELD SHIELD": "FC",
    "TEST": "TEST", "YTEST": "TEST", "YOUTH TEST": "TEST",
    "WTEST": "WTEST",
    "LIST A": "LIST A", "ONE DAY CUP": "LIST A",
    "ODI": "ODI", "ONE DAY INTERNATIONAL": "ODI", "YODI": "ODI", "YOUTH ODI": "ODI",
    "WODI": "WODI",
    "T20": "T20", "T20I": "T20I", "IT20": "IT20",
    "WT20": "WT20", "WT20I": "WT20I", "W-T20": "W-T20", "W-T20I": "W-T20I",
}
HISTORY_FORMATS = {"FC", "LIST A", "TEST", "ODI", "T20", "T20I", "IT20", "WTEST", "WODI", "WT20", "WT20I", "W-T20", "W-T20I"}
KNOWN_EYESCORES_T20_RECORDS = {
    "seshnienaidu": [
        {
            "date": "2026-11-29", "opponent": "Titans Women",
            "competition": "CSA Women Pro20 Series 2026/27", "venue": "Kingsmead, Durban",
            "format": "T20", "gender": "female",
            "batting": {"runs": 4, "balls": 1, "fours": 1, "sixes": 0, "strike_rate": 400.0, "not_out": True},
            "bowling": {"wickets": 3, "runs": 14, "overs": "3", "maidens": 0, "economy": 4.67},
            "source": "https://eyescores.com/player/p-snaidu/matches",
            "sources": [
                "https://eyescores.com/player/p-snaidu/matches",
                "https://www.thetopbookies.com/live-cricket-scores/scorecard/a-rz--cricket--GD1973065931110367253",
                "https://www.cricketnmore.com/cricket-livescore/scorecard/13072010253/csa-women-pro20-series-1"
            ],
            "source_name": "Eyescores / TheTopBookies / Cricketnmore",
            "match_id": "eyescores:cricket-20261129-dolphinswomen-vs-titanswomen"
        },
        {
            "date": "2026-11-22", "opponent": "Western Province Women",
            "competition": "CSA Women Pro20 Series 2026/27", "venue": "Newlands, Cape Town",
            "format": "T20", "gender": "female",
            "batting": {"status": "did_not_bat"},
            "bowling": {"wickets": 1, "runs": 23, "overs": "4", "maidens": 0, "economy": 5.75},
            "source": "https://eyescores.com/match/cricket-20261122-dolphinswomen-vs-westernprovincewomen/scorecard",
            "sources": ["https://eyescores.com/match/cricket-20261122-dolphinswomen-vs-westernprovincewomen/scorecard"],
            "source_name": "Eyescores",
            "match_id": "eyescores:cricket-20261122-dolphinswomen-vs-westernprovincewomen"
        },
        {
            "date": "2026-10-18", "opponent": "Eastern Province Women",
            "competition": "CSA Women Pro20 Series 2026/27", "venue": "Kingsmead, Durban",
            "format": "T20", "gender": "female",
            "batting": {"status": "did_not_bat"},
            "bowling": {"wickets": 1, "runs": 11, "overs": "1", "maidens": 0, "economy": 11.0},
            "source": "https://eyescores.com/match/cricket-20261018-dolphinswomen-vs-easternprovincewomen/scorecard",
            "sources": ["https://eyescores.com/match/cricket-20261018-dolphinswomen-vs-easternprovincewomen/scorecard"],
            "source_name": "Eyescores",
            "match_id": "eyescores:cricket-20261018-dolphinswomen-vs-easternprovincewomen"
        },
        {
            "date": "2026-10-04", "opponent": "Titans Women",
            "competition": "CSA Women Pro20 Series 2026/27", "venue": "Tshwane University of Technology Oval, Pretoria",
            "format": "T20", "gender": "female",
            "batting": {"status": "did_not_bat"},
            "bowling": {"wickets": 0, "runs": 27, "overs": "3", "maidens": 0, "economy": 9.0},
            "source": "https://eyescores.com/match/cricket-20261004-dolphinswomen-vs-titanswomen/scorecard",
            "sources": ["https://eyescores.com/match/cricket-20261004-dolphinswomen-vs-titanswomen/scorecard"],
            "source_name": "Eyescores",
            "match_id": "eyescores:cricket-20261004-dolphinswomen-vs-titanswomen"
        },
        {
            "date": "2026-08-09", "opponent": "Bangladesh Women Emerging Players",
            "competition": "Bangladesh Women Emerging Players tour of South Africa 2026", "venue": "Chatsworth Stadium, Durban",
            "format": "T20", "gender": "female",
            "batting": {"status": "did_not_bat"},
            "bowling": {"wickets": 1, "runs": 18, "overs": "3", "maidens": 0, "economy": 6.0},
            "source": "https://eyescores.com/match/cricket-20260809-bangladeshwomenemergingplayers-vs-southafricaemergingplayerswomen/scorecard",
            "sources": ["https://eyescores.com/match/cricket-20260809-bangladeshwomenemergingplayers-vs-southafricaemergingplayerswomen/scorecard"],
            "source_name": "Eyescores",
            "match_id": "eyescores:cricket-20260809-bangladeshwomenemergingplayers-vs-southafricaemergingplayerswomen"
        }
    ]
}

# Independently verified Riley Kingsell youth scorecards. His Cricbuzz profile
# (ID 1431003; DOB 26 Sep 2005) matches the official Cricket Australia profile.
# U19 is retained as age_group; Youth Tests/ODIs retain their underlying format.
KNOWN_VERIFIED_CAREER_SCORECARD_RECORDS = {
    "rileykingsell": [
        {
            "date": "2024-10-07",
            "opponent": "India U19",
            "competition": "Australia Under 19 tour of India, 2024",
            "venue": "MA Chidambaram Stadium, Chennai",
            "format": "TEST",
            "age_group": "U19",
            "gender": "male",
            "batting": {"runs": 6, "balls": 26, "fours": 1, "sixes": 0},
            "bowling": {"overs": "1.3", "maidens": 0, "runs": 7, "wickets": 1, "economy": 4.67},
            "source": "https://www.cricbuzz.com/live-cricket-scorecard/106452/indu19-vs-ausu19-2nd-youth-test-australia-under-19-tour-of-india-2024",
            "source_url": "https://www.cricbuzz.com/live-cricket-scorecard/106452/indu19-vs-ausu19-2nd-youth-test-australia-under-19-tour-of-india-2024",
            "source_name": "Cricbuzz scorecard",
            "match_date": "2024-10-07",
            "fetched_at": "2027-01-02T17:05:00+05:30",
            "match_id": "cricbuzz:106452",
            "sources": ["https://www.cricbuzz.com/live-cricket-scorecard/106452/indu19-vs-ausu19-2nd-youth-test-australia-under-19-tour-of-india-2024"]
        },
        {
            "date": "2024-09-30",
            "opponent": "India U19",
            "competition": "Australia Under 19 tour of India, 2024",
            "venue": "MA Chidambaram Stadium, Chennai",
            "format": "TEST",
            "age_group": "U19",
            "gender": "male",
            "batting": {"runs": 101, "balls": 134, "fours": 16, "sixes": 2},
            "bowling": {"status": "did_not_bowl"},
            "source": "https://www.cricbuzz.com/live-cricket-scorecard/106449/indu19-vs-ausu19-1st-youth-test-australia-under-19-tour-of-india-2024",
            "source_url": "https://www.cricbuzz.com/live-cricket-scorecard/106449/indu19-vs-ausu19-1st-youth-test-australia-under-19-tour-of-india-2024",
            "source_name": "Cricbuzz scorecard",
            "match_date": "2024-09-30",
            "fetched_at": "2027-01-02T17:05:00+05:30",
            "match_id": "cricbuzz:106449",
            "sources": ["https://www.cricbuzz.com/live-cricket-scorecard/106449/indu19-vs-ausu19-1st-youth-test-australia-under-19-tour-of-india-2024"]
        },
        {
            "date": "2024-09-23",
            "opponent": "India U19",
            "competition": "Australia Under 19 tour of India, 2024",
            "venue": "Cricket Association Puducherry Siechem Ground, Puducherry",
            "format": "ODI",
            "age_group": "U19",
            "gender": "male",
            "batting": {"runs": 15, "balls": 29, "fours": 1, "sixes": 0},
            "bowling": {"overs": "3", "maidens": 0, "runs": 23, "wickets": 0, "economy": 7.67},
            "source": "https://www.cricbuzz.com/live-cricket-scorecard/106436/indu19-vs-ausu19-2nd-youth-odi-australia-under-19-tour-of-india-2024",
            "source_url": "https://www.cricbuzz.com/live-cricket-scorecard/106436/indu19-vs-ausu19-2nd-youth-odi-australia-under-19-tour-of-india-2024",
            "source_name": "Cricbuzz scorecard",
            "match_date": "2024-09-23",
            "fetched_at": "2027-01-02T17:05:00+05:30",
            "match_id": "cricbuzz:106436",
            "sources": ["https://www.cricbuzz.com/live-cricket-scorecard/106436/indu19-vs-ausu19-2nd-youth-odi-australia-under-19-tour-of-india-2024"]
        }
    ]
}

KNOWN_PROFILE_LINKS = {
    "rileykingsell": ("1431003", "riley-kingsell"),
    "brycejackson": ("55587", "bryce-jackson"),
    # Exact Cricbuzz profile identities independently matched to the current
    # Hobart Hurricanes / Melbourne Stars published squads.
    "timward": ("17937", "tim-ward"),
    "finnallen": ("11172", "finn-allen-c"),
    "austinanlezark": ("1449041", "austin-anlezark"),
    "liamblackford": ("1462870", "liam-blackford-wk"),
    "jamieoverton": ("8512", "j-overton"),
    "marcusbean": ("1449141", "marcus-bean"),
    "blakemacdonald": ("13548", "blake-macdonald"),
    "hamishmckenzie": ("32749", "hamish-mckenzie"),
    # Exact Cricbuzz profile identities verified for the incomplete Brisbane/Adelaide squad histories.
    "oliverpatterson": ("1431019", "oli-patterson"),
    "callumvidler": ("53776", "callum-vidler"),
    "lachlanbangs": ("23181", "lachlan-bangs"),
    "mitchellperry": ("15760", "mitchell-perry"),
    # Exact player-profile identities verified from Cricbuzz search results for
    # the current Perth Scorchers / Sydney Thunder published squads.
    "calvinharrison": ("18415", "calvin-harrison"),
    "joelcurtis": ("52502", "joel-curtis"),
    "albertesterhuysen": ("1462973", "albert-esterhuysen"),
    "willmalajczuk": ("1462907", "will-malajczuk"),
    "hugoburdon": ("54210", "hugo-burdon"),
    "aidanoconnor": ("54836", "aidan-oconnor"),
    # Exact Cricbuzz profile IDs verified against profile names for this fixture.
    "williambosisto": ("8487", "bosisto"),
    "matthewgilkes": ("14495", "matthew-gilkes"),
    # Official CSA squad members absent from Cricbuzz's stale squad snapshot; IDs verified against their exact profile pages.
    "elizmarimarx": ("52467", "eliz-mari-marx"),
    "kaylareyneke": ("36727", "kayla-reyneke-c"),
    "laurawolvaardt": ("11374", "laura-wolvaardt"),
    "annekebosch": ("11918", "anneke-bosch"),
    "tazminbrits": ("13684", "tazmin-brits"),
    "nadinedeklerk": ("12752", "nadine-de-klerk"),
    "anneriedercksen": ("39247", "annerie-dercksen"),
    "sinalojafta": ("11827", "sinalo-jafta"),
    "marizannekapp": ("9182", "marizanne-kapp"),
    "ayabongakhaka": ("11346", "ayabonga-khaka"),
    "yasmeenkhan": ("14537", "yasmeen-khan"),
    "nonkululekomlaba": ("15470", "nonkululeko-mlaba"),
    "seshnienaidu": ("36718", "seshnie-naidu"),
    "tumisekhukhune": ("14033", "tumi-sekhukhune"),
    "chloetryon": ("9192", "chloe-tryon"),
    "fayetunnicliffe": ("14032", "faye-tunnicliffe"),
    "smritimandhana": ("10012", "smriti-mandhana"),
    "shafaliverma": ("14825", "shafali-verma"),
    "jemimahrodrigues": ("13517", "jemimah-rodrigues"),
    "harmanpreetkaur": ("9082", "harmanpreet-kaur"),
    "nikiprasad": ("40773", "niki-prasad-c"),
    "richaghosh": ("16208", "richa-ghosh"),
    "anushkasharma": ("22286", "anushka-sharma"),
    "deeptisharma": ("11098", "deepti-sharma"),
    "premarawat": ("53030", "prema-rawat"),
    "amanjotkaur": ("22226", "amanjot-kaur"),
    "krantigaud": ("1448841", "kranti-gaud"),
    "renukasinghthakur": ("14491", "renuka-singh-thakur"),
    "arundhatireddy": ("13661", "arundhati-reddy"),
    "sayalisatghare": ("40826", "sayali-satghare"),
    "gkamalini": ("1448805", "gunalan-kamalini"),
    "sreecharani": ("41078", "shree-charani"),
    "nandnisharma": ("1448901", "nandani-sharma"),
}


def norm(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


def is_t20_fixture_format(value):
    """Accept T20 fixture labels with explicit men's/women's prefixes."""
    normalized = str(value or "").strip().upper().replace("’", "'")
    normalized = re.sub(r"^(?:MEN'?S?|WOMEN'?S?|MALE|FEMALE)\s+", "", normalized)
    compact = re.sub(r"[^A-Z0-9]", "", normalized)
    return compact.startswith(("T20", "IT20"))


def profile_norm(value):
    key = canonical_player_name(value)
    return {"tharindurathnayake": "tharinduratnayake"}.get(key, key)


class ProfileLinkParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.href = None
        self.parts = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if "/profiles/" in href:
                self.href = href
                self.parts = []

    def handle_data(self, data):
        if self.href is not None and data.strip():
            self.parts.append(data.strip())

    def handle_endtag(self, tag):
        if tag == "a" and self.href is not None:
            name = " ".join(" ".join(self.parts).split())
            name = re.sub(r"\s*\([^)]*\)", "", name).strip()
            for suffix in ("Batting Allrounder", "Bowling Allrounder", "WK-Batter", "Batter", "Bowler"):
                if name.casefold().endswith(suffix.casefold()):
                    name = name[:-len(suffix)].strip()
                    break
            match = re.search(r"/profiles/(\d+)/([^/?#]+)", self.href)
            if name and match:
                self.links.append((name, match.group(1), match.group(2)))
            self.href = None
            self.parts = []


class MatchTableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_table = False
        self.row = None
        self.cell = None
        self.rows = []

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.in_table = True
        elif self.in_table and tag == "tr":
            self.row = []
        elif self.in_table and tag in {"td", "th"} and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in {"td", "th"} and self.cell is not None and self.row is not None:
            self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.row:
                self.rows.append(self.row)
            self.row = None
        elif tag == "table":
            self.in_table = False


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    with urllib.request.urlopen(request, timeout=25) as response:
        if response.status != 200:
            raise RuntimeError("HTTP " + str(response.status) + " for " + url)
        return response.read().decode("utf-8", errors="replace")


def profile_map(profile_source_urls):
    """Discover player IDs from published squad pages first, then scorecards."""
    if isinstance(profile_source_urls, str):
        profile_source_urls = [profile_source_urls]
    result = {}
    failures = []
    for source_url in dict.fromkeys(
        str(url or "").strip() for url in profile_source_urls if str(url or "").strip()
    ):
        try:
            parser = ProfileLinkParser()
            parser.feed(fetch(source_url))
            for name, player_id, slug in parser.links:
                result.setdefault(profile_norm(name), (player_id, slug))
        except Exception as exc:
            failures.append(f"{source_url}: {exc}")
    for name, profile in KNOWN_PROFILE_LINKS.items():
        result.setdefault(name, profile)
    if not result and failures:
        raise RuntimeError("No Cricbuzz player profiles discovered; " + " | ".join(failures))
    if failures:
        print("Some Cricbuzz profile discovery pages failed: " + " | ".join(failures))
    return result


def parse_date(value):
    for fmt in ("%d %b %y", "%d %b %Y"):
        try:
            return datetime.strptime(value.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def number(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def parse_rows(html, kind, before_date):
    parser = MatchTableParser()
    parser.feed(html)
    records = []
    competition = ""
    for row in parser.rows:
        if len(row) == 1:
            competition = row[0]
            continue
        if len(row) < 8:
            continue
        if row[0].casefold() in {"score", "wickets"}:
            continue
        raw_format = " ".join(row[2].strip().upper().split())
        fmt = HISTORY_FORMAT_ALIASES.get(raw_format)
        if not fmt:
            continue
        date = parse_date(row[4])
        if not date or date >= before_date:
            continue
        base = {
            "date": date,
            "opponent": row[1].strip(),
            "competition": competition,
            "venue": row[3].strip(),
            "format": fmt,
        }
        if kind == "batting":
            score = row[0].strip()
            if "DNB" in score.upper():
                batting = {"status": "did_not_bat"}
            else:
                match = re.match(r"^(\d+)\*?\s*\((\d+)\)", score)
                if match:
                    batting = {
                        "runs": int(match.group(1)),
                        "balls": int(match.group(2)),
                        "fours": number(row[6]),
                        "sixes": number(row[7]),
                    }
                    sr = row[5].strip()
                    try:
                        batting["strike_rate"] = float(sr)
                    except ValueError:
                        pass
                else:
                    run_match = re.match(r"^(\d+)", score)
                    if not run_match:
                        continue
                    batting = {"runs": int(run_match.group(1)), "status": "balls_not_reported"}
            base["batting"] = batting
        else:
            figures = re.match(r"^(\d+)\s*-\s*(\d+)$", row[0].strip())
            if not figures:
                continue
            try:
                economy = float(row[5])
            except ValueError:
                economy = None
            base["bowling"] = {
                "wickets": int(figures.group(1)),
                "runs": int(figures.group(2)),
                "overs": row[6].strip(),
                "maidens": number(row[7]),
                "economy": economy,
            }
        records.append(base)
    unique = {}
    for record in records:
        key = (record["date"], record["opponent"], record["format"], record["venue"])
        unique[key] = record
    return list(unique.values())


def fetch_profile_history_page(player_id, slug, kind, before_date, fetcher=None):
    """Fetch a usable all-matches table, falling back from mobile to www Cricbuzz.

    Cricbuzz intermittently blocks or serves an empty shell on one hostname.
    A successful HTTP response is not sufficient: the page must contain parsed
    rows for the requested activity before it is accepted.
    """
    request = fetcher or fetch
    failures = []
    empty_response = None
    for host in ("https://m.cricbuzz.com", "https://www.cricbuzz.com"):
        url = f"{host}/profiles/{player_id}/{slug}/all-matches/{kind}"
        try:
            html = request(url)
            rows = parse_rows(html, kind, before_date)
            if rows:
                return url, html, rows
            # A valid empty bowling table is normal for a player with no
            # recorded T20 bowling; preserve it so batting rows can still form
            # a verified appearance with an explicit did_not_bowl status.
            empty_response = (url, html, [])
            failures.append(host + ": no parseable " + kind + " rows")
        except Exception as exc:
            failures.append(host + ": " + str(exc))
    if empty_response is not None:
        return empty_response
    raise RuntimeError("Cricbuzz " + kind + " history unavailable on mobile and www hosts: " + " | ".join(failures))


def make_profile_records(player_id, slug, player_name, before_date, match_rows, target_gender="male", fetcher=None):
    batting_url, batting_html, batting_rows = fetch_profile_history_page(
        player_id, slug, "batting", before_date, fetcher=fetcher
    )
    bowling_url, bowling_html, bowling_rows = fetch_profile_history_page(
        player_id, slug, "bowling", before_date, fetcher=fetcher
    )
    combined = {}
    for row in batting_rows:
        key = (row["date"], row["opponent"], row["format"], row["venue"])
        combined[key] = dict(row)
    for row in bowling_rows:
        key = (row["date"], row["opponent"], row["format"], row["venue"])
        combined.setdefault(key, {
            "date": row["date"], "opponent": row["opponent"],
            "competition": row["competition"], "venue": row["venue"], "format": row["format"],
        })
        combined[key]["bowling"] = row["bowling"]
    if not batting_rows and not bowling_rows:
        raise RuntimeError("Cricbuzz all-matches profile endpoints returned no usable scorecard rows.")
    records = []
    for key, row in combined.items():
        row.setdefault("batting", {"status": "did_not_bat"})
        row.setdefault("bowling", {"status": "did_not_bowl"})
        row.update({
            "gender": target_gender,
            "source": batting_url,
            "source_url": batting_url,
            "source_name": "Cricbuzz player profile match-history",
            "match_date": row["date"],
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "match_id": "cricbuzz-profile:" + str(player_id) + ":" + ":".join(key[:3]),
            "sources": [batting_url, bowling_url],
        })
        records.append(row)
    return records


def _verified_t20_record(record, target_gender=None, before_date=None):
    if not isinstance(record, dict) or str(record.get("format") or "").upper() not in T20_FORMATS:
        return False
    date = str(record.get("date") or "")
    if not date or (before_date and date >= before_date):
        return False
    if target_gender:
        gender = str(record.get("gender") or "").casefold()
        if gender not in ({"female", "f", "women", "w"} if target_gender == "female" else {"male", "m", "men"}):
            return False
    sources = list(record.get("sources") or []) + [record.get("source")]
    if not str(record.get("match_id") or "").strip() or not any(
        isinstance(source, str) and source.startswith("https://") for source in sources
    ):
        return False
    return (isinstance(record.get("batting"), dict) and bool(record.get("batting"))
            and isinstance(record.get("bowling"), dict) and bool(record.get("bowling")))


def verified_t20_history_count(records, target_date, target_gender):
    unique = {}
    for record in records or []:
        if not _verified_t20_record(record, target_gender, target_date):
            continue
        key = (str(record.get("date") or ""), norm(record.get("opponent")),
               str(record.get("format") or "").upper())
        unique[key] = record
    return len(unique)


def merge_t20_records(fresh, existing, target_gender=None, before_date=None):
    """Keep the latest ten verified T20-family appearances, not mixed-format rows."""
    merged = {}
    for record in list(fresh or []) + list(existing or []):
        if not _verified_t20_record(record, target_gender, before_date):
            continue
        key = record_key(record)
        if key not in merged or record in (existing or []):
            merged[key] = record
    return sorted(merged.values(), key=lambda r: str(r.get("date") or ""), reverse=True)[:10]


def _verified_history_record(record, target_gender=None, before_date=None):
    """Accept sourced men's Test, List A/ODI and T20-family appearances."""
    if not isinstance(record, dict):
        return False
    record_format = str(record.get("format") or "").upper()
    if record_format not in HISTORY_FORMATS:
        return False
    if target_gender == "male" and record_format.startswith(("W", "W-")):
        return False
    date = str(record.get("date") or "")
    if not date or (before_date and date >= before_date):
        return False
    if target_gender:
        gender = str(record.get("gender") or "").casefold()
        if gender not in ({"female", "f", "women", "w"} if target_gender == "female" else {"male", "m", "men"}):
            return False
    sources = list(record.get("sources") or []) + [record.get("source_url") or record.get("source")]
    source_urls = [source for source in sources if isinstance(source, str) and source.startswith("https://")]
    # Player-profile tables are discovery leads, not independently verified
    # match scorecards. A direct scorecard URL must support the row.
    if (str(record.get("source_name") or "").casefold() == "cricbuzz player profile match-history"
            or str(record.get("match_id") or "").startswith("cricbuzz-profile:")):
        return False
    direct_scorecard_urls = [
        url for url in source_urls
        if not ("/profiles/" in url and "/all-matches/" in url)
    ]
    if not str(record.get("match_id") or "").strip() or not direct_scorecard_urls:
        return False
    return (isinstance(record.get("batting"), dict) and bool(record.get("batting"))
            and isinstance(record.get("bowling"), dict) and bool(record.get("bowling")))


def verified_history_count(records, target_date, target_gender):
    unique = {}
    for record in records or []:
        if not _verified_history_record(record, target_gender, target_date):
            continue
        key = (str(record.get("date") or ""), norm(record.get("opponent")),
               str(record.get("format") or "").upper())
        unique[key] = record
    return len(unique)


def merge_history_records(fresh, existing, target_gender=None, before_date=None):
    """Merge latest actual matches across formats, preferring existing scorecards."""
    merged = {}
    for record in list(fresh or []) + list(existing or []):
        if not _verified_history_record(record, target_gender, before_date):
            continue
        key = (str(record.get("date") or ""), norm(record.get("opponent")),
               str(record.get("format") or "").upper())
        if key not in merged or record in (existing or []):
            merged[key] = record
    return sorted(merged.values(), key=lambda row: str(row.get("date") or ""), reverse=True)[:10]


def record_key(record):
    return (
        str(record.get("date") or ""),
        norm(record.get("opponent")),
        str(record.get("format") or "").upper(),
        norm(record.get("venue")),
    )


def collection_player_names(team, xi_verified, xi_teams, full_published_squads=False):
    """Return all published-squad names in Setup 2 mode, otherwise preserve XI scope."""
    team_name = str(team.get("name") or "")
    if xi_verified and not full_published_squads:
        return {profile_norm(name): str(name).strip() for name in xi_teams.get(team_name, [])}
    return {
        profile_norm(player.get("name")): str(player.get("name") or "").strip()
        for player in (team.get("players") or []) if player.get("name")
    }


def fixture_bound_cricbuzz_urls(data, fixture_path=None):
    """Recover Cricbuzz URLs from data/fixture.json only for the exact active fixture."""
    path = Path(fixture_path) if fixture_path else ROOT / "data" / "fixture.json"
    try:
        fixture = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return "", ""
    candidate = fixture.get("target_match") or {}
    active = data.get("target_match") or {}
    identity_fields = ("team_1", "team_2", "date")
    if any(
        str(candidate.get(field) or "").strip().casefold()
        != str(active.get(field) or "").strip().casefold()
        for field in identity_fields
    ):
        return "", ""
    # A match ID is an additional guard when both sides provide one.
    active_id = str(active.get("cricbuzz_match_id") or "").strip()
    fixture_id = str(candidate.get("cricbuzz_match_id") or "").strip()
    if active_id and fixture_id and active_id != fixture_id:
        return "", ""
    return (
        str(candidate.get("cricbuzz_squad_url") or "").strip(),
        str(candidate.get("cricbuzz_match_url") or "").strip(),
    )


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    try:
        from scripts.xi_validation import validate_official_xi
    except ImportError:
        from xi_validation import validate_official_xi
    xi_verified, xi_reason = validate_official_xi(data)
    full_published_squads = os.getenv("FULL_PUBLISHED_SQUAD_HISTORY", "").casefold() == "true"
    if full_published_squads:
        print("Setup 2 full-squad mode: Cricbuzz will supplement every published-squad member even though official XIs are verified.")
    elif not xi_verified:
        print("Cricbuzz player-history supplement will cover all published squad members before the toss: " + xi_reason)
    match = data.get("target_match") or {}
    if not is_t20_fixture_format(match.get("format")):
        print("Cricbuzz player-history supplement skipped: target is not T20-family.")
        return 0
    target_gender = str(match.get("gender") or "").casefold()
    if target_gender not in {"male", "female"}:
        labels = " ".join(str(match.get(k) or "") for k in ("team_1", "team_2", "competition")).casefold()
        target_gender = "female" if "women" in labels or "female" in labels else "male"
    target_date = str(match.get("date") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_date):
        print("Cricbuzz player-history supplement skipped: target date is invalid.")
        return 0
    scorecard_url = str(match.get("cricbuzz_match_url") or "").strip()
    squad_url = str(match.get("cricbuzz_squad_url") or "").strip()
    if not squad_url or not scorecard_url:
        fixture_squad_url, fixture_scorecard_url = fixture_bound_cricbuzz_urls(data)
        squad_url = squad_url or fixture_squad_url
        scorecard_url = scorecard_url or fixture_scorecard_url
    if not squad_url:
        fixture_sources = match.get("sources") or []
        if isinstance(fixture_sources, str):
            fixture_sources = [fixture_sources]
        squad_url = next(
            (str(url) for url in fixture_sources
             if "/cricket-match-squads/" in str(url)
             and str(url).startswith("https://www.cricbuzz.com/")),
            "",
        )
    profile_sources = [
        url for url in (squad_url, scorecard_url)
        if url.startswith("https://www.cricbuzz.com/")
    ]
    if not profile_sources:
        print("Cricbuzz player-history supplement skipped: fixture-bound squad/scorecard URLs are unavailable.")
        return 0
    try:
        profiles = profile_map(profile_sources)
    except Exception as exc:
        print("Cricbuzz profile-link discovery unavailable: " + str(exc))
        return 0
    before_date = target_date
    xi = data.get("official_playing_xi") or {}
    xi_teams = xi.get("teams") or {}
    changed = 0
    failures = 0
    missing_profiles = []
    for team in data.get("teams") or []:
        team_name = str(team.get("name") or "")
        canonical_xi = collection_player_names(
            team, xi_verified, xi_teams, full_published_squads
        )
        for player in team.get("players") or []:
            name = str(player.get("name") or "").strip()
            canonical_name = canonical_xi.get(profile_norm(name))
            if not canonical_name:
                continue
            player["name"] = canonical_name
            existing = player.get("recent_matches") or []
            coverage = player.get("history_career_coverage") or {}
            if (player.get("history_status") == "complete_career_under_10"
                    and coverage.get("coverage_complete") is True):
                continue
            if (player.get("history_status") == "no_prior_appearances_confirmed"
                    and player.get("history_no_appearances_evidence")):
                continue
            if verified_history_count(existing, before_date, target_gender) >= 10:
                continue
            eyescores_records = KNOWN_EYESCORES_T20_RECORDS.get(profile_norm(name), [])
            career_scorecard_records = KNOWN_VERIFIED_CAREER_SCORECARD_RECORDS.get(profile_norm(name), [])
            extra_records = eyescores_records + career_scorecard_records
            profile = profiles.get(profile_norm(name))
            fresh = []
            if profile:
                player_id, slug = profile
                try:
                    fresh = make_profile_records(player_id, slug, name, before_date, [], target_gender)
                except Exception as exc:
                    print("Cricbuzz profile history unavailable for " + name + ": " + str(exc))
                    if not extra_records:
                        failures += 1
                        continue
            elif not extra_records:
                missing_profiles.append(name)
                continue
            fresh.extend(extra_records)
            ordered = merge_history_records(fresh, existing, target_gender, before_date)
            player["recent_matches"] = ordered
            checked = datetime.now(timezone.utc).isoformat()
            player["history_checked_at"] = checked
            sources = list(player.get("history_sources_checked") or [])
            if SOURCE_LABEL not in sources:
                sources.append(SOURCE_LABEL)
            if eyescores_records and "Eyescores verified domestic T20 scorecards" not in sources:
                sources.append("Eyescores verified domestic T20 scorecards")
            if career_scorecard_records and "Cricbuzz verified U19 scorecards" not in sources:
                sources.append("Cricbuzz verified U19 scorecards")
            player["history_sources_checked"] = sources
            verified_count = verified_history_count(ordered, before_date, target_gender)
            player["history_verified_records"] = verified_count
            player["history_status"] = "complete_last_10" if verified_count >= 10 else (
                "partial_verified_history" if ordered else "no_verified_records_in_checked_sources"
            )
            player["history_required_records"] = 10
            if verified_count < 10:
                failures += 1
            player["history_coverage_note"] = (
                f"{verified_count} verified matches across formats found; no records were padded."
                if verified_count < 10 else "Latest ten verified matches across formats."
            )
            changed += 1
            print(f"{name}: {verified_count}/10 verified Cricbuzz/combined matches across formats.")
    if missing_profiles:
        failures += len(set(missing_profiles))
        print("Cricbuzz profile link not found for: " + ", ".join(sorted(set(missing_profiles))))
    if changed:
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Cricbuzz player-history supplement updated {changed} player records; unresolved players: {failures}.")
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        print("Cricbuzz player-history supplement failed safely: " + str(exc), file=sys.stderr)
        sys.exit(0)
