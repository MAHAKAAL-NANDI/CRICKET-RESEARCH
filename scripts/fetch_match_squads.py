#!/usr/bin/env python3
"""Load published SA-W vs IND-W ODI squads for this exact fixture; not an XI claim."""
import json
from datetime import datetime, timezone
from pathlib import Path
DATA=Path(__file__).resolve().parents[1]/"data"/"research.json"
SOURCE="https://www.wisden.com/series/south-africa-vs-india-w-2026/cricket-news/sa-w-vs-ind-w-odis-schedule-squads-venues-match-timings"
SQUADS={
  "South Africa Women": [
    "Laura Wolvaardt",
    "Anneke Bosch",
    "Tazmin Brits",
    "Alexandra Candler",
    "Nadine de Klerk",
    "Annerie Dercksen",
    "Marizanne Kapp",
    "Ayabonga Khaka",
    "Sinalo Jafta",
    "Karabo Meso",
    "Nonkululeko Mlaba",
    "Tumi Sekhukhune",
    "Nondumiso Shangase",
    "Caitlin Wyngaard"
  ],
  "India Women": [
    "Smriti Mandhana",
    "Shafali Verma",
    "Pratika Rawal",
    "Harmanpreet Kaur",
    "Jemimah Rodrigues",
    "Harleen Deol",
    "Richa Ghosh",
    "Yastika Bhatia",
    "Deepti Sharma",
    "Sree Charani",
    "Kranti Gaud",
    "Nandni Sharma",
    "Jintimani Kalita",
    "Sayali Satghare",
    "Prema Rawat"
  ]
}
def main():
 data=json.loads(DATA.read_text(encoding="utf-8")); match=data.get("target_match") or {}
 expected=[str(match.get("team_1") or ""),str(match.get("team_2") or "")]
 fixture_key="|".join(expected+[str(match.get("date") or "")])
 if expected != ["South Africa Women","India Women"] or str(match.get("date") or "")!="2026-12-19" or str(match.get("format") or "").upper() not in {"ODI","WODI"}:
  # Critical fail-safe: the hardcoded squad feed is fixture-scoped. Never leave
  # yesterday's/another fixture's names in research.json where downstream preview
  # renderers could mistake them for this target. Clear stale squad/XI records.
  data["teams"]=[]
  prior_xi=data.get("official_playing_xi") or {}
  if prior_xi.get("target_match_key") != fixture_key:
   data.pop("official_playing_xi",None)
  data["squad_source"]={
   "source":SOURCE,"status":"unavailable_for_target_fixture",
   "fixture_key":fixture_key,"checked_at":datetime.now(timezone.utc).isoformat(),
   "note":"This collector's static squad dataset belongs only to SA-W vs IND-W on 2026-12-19. Stale squad names were cleared; no unsupported roster will be used."
  }
  DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
  print("No sourced squad dataset for target fixture; cleared stale roster and retained fail-closed delivery.")
  return 0
 teams=[]
 for name in expected:
  if name not in SQUADS: raise SystemExit("No sourced squad list for "+name)
  players=[{"name":n,"role":"Unspecified","recent_matches":[],"history_required_records":10,"squad_source":SOURCE} for n in SQUADS[name]]
  teams.append({"name":name,"players":players,"squad_source":SOURCE,"squad_checked_at":datetime.now(timezone.utc).isoformat()})
 key="|".join(expected+[str(match.get("date") or "")])
 data["teams"]=teams
 data["squad_source"]={"source":SOURCE,"status":"published_match_squads","fixture_key":key,"checked_at":datetime.now(timezone.utc).isoformat(),"note":"Published tournament squads; not official playing XI. XI confirmation remains separately gated."}
 DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
 print("Stored published squads, 14 SA-W and 15 IND-W. These are not XI confirmations.")
if __name__=="__main__": main()


# ---------------------------------------------------------------------------
# Fixture-scoped reusable collector API. The production CLI above remains
# deliberately fail-closed until a real provider fetcher is configured.
# ---------------------------------------------------------------------------
import hashlib
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlparse


@dataclass(frozen=True)
class FixtureSpec:
    competition: str
    team_a: str
    team_b: str
    date: str
    fixture_id: str = ""

    def normalized_id(self):
        raw = self.fixture_id or "|".join(
            (self.competition, self.team_a, self.team_b, self.date)
        )
        slug = re.sub(r"[^a-z0-9]+", "-", raw.casefold()).strip("-")[:72]
        if not slug:
            raise ValueError("Fixture identity is empty.")
        # Hash suffix prevents two distinct fixture keys collapsing to one slug.
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
        return f"{slug}-{digest}"


@dataclass
class SquadPayload:
    fixture_id: str
    teams: dict
    status: str
    source_url: str = ""
    source_name: str = ""
    fetched_at_utc: str = ""
    xi_announced_at_utc: str = ""
    toss_time_utc: str = ""
    payload_sha256: str = ""


# Only recognized cricket-board, competition, or team-controlled domains.
_SQUAD_SOURCE_HOSTS = (
    "bcci.tv", "iplt20.com", "cricket.com.au", "icc-cricket.com",
    "ecb.co.uk", "pcb.com.pk", "srilankacricket.lk", "nzcricket.co.nz",
    "cricketireland.ie", "windiescricket.com", "ilt20.ae",
    "perthscorchers.com.au", "hobarthurricanes.com.au",
    "sydneythunder.com.au", "sydneysixers.com.au",
    "melbournerenegades.com.au", "melbournestars.com.au",
    "brisbaneheat.com.au", "adelaidestrikers.com.au",
    "thunder.nsw.cricket.com.au", "cricket.co.za",
    "bcci.tv", "cricbuzz.com",
)


def _trusted_squad_url(value):
    try:
        parsed = urlparse(str(value or "").strip())
        host = (parsed.hostname or "").casefold().rstrip(".")
        return (
            parsed.scheme == "https"
            and not parsed.username and not parsed.password
            and any(host == allowed or host.endswith("." + allowed)
                    for allowed in _SQUAD_SOURCE_HOSTS)
        )
    except ValueError:
        return False


def _dedupe_squad_names(values):
    result, seen = [], set()
    for value in values if isinstance(values, list) else []:
        if isinstance(value, dict):
            value = value.get("name") or value.get("fullName") or ""
        if not isinstance(value, str):
            continue
        name = " ".join(value.split())
        key = re.sub(r"[^a-z0-9]", "", name.casefold())
        if name and key and key not in seen:
            result.append(name)
            seen.add(key)
    return result


class _SquadAdapter:
    def __init__(self, fetcher=None):
        self.fetcher = fetcher

    def fetch(self, fixture):
        if self.fetcher is None:
            return None
        result = self.fetcher(fixture)
        return result if isinstance(result, dict) else None


class CricbuzzSquadAdapter(_SquadAdapter):
    """Cricbuzz can provide a squad preview, but is not an approved XI authority."""
    source_name = "Cricbuzz"

    def collect(self, fixture):
        raw = self.fetch(fixture)
        if not raw:
            return None
        return _normalize_adapter_payload(fixture, raw, self.source_name,
                                          allow_xi=False)


class BoardOrLeagueFallbackAdapter(_SquadAdapter):
    """First-party board/league fallback; never infers XI from squad membership."""
    source_name = "Board/League first-party source"

    def collect(self, fixture):
        raw = self.fetch(fixture)
        if not raw:
            return None
        return _normalize_adapter_payload(fixture, raw, self.source_name,
                                          allow_xi=True)


def _normalize_adapter_payload(fixture, raw, source_name, allow_xi):
    source = str(raw.get("source_url") or "").strip()
    if not _trusted_squad_url(source):
        return None
    team_a = _dedupe_squad_names(raw.get("team_a_players"))
    team_b = _dedupe_squad_names(raw.get("team_b_players"))
    if len(team_a) < 11 or len(team_a) > 30 or len(team_b) < 11 or len(team_b) > 30:
        return None

    status = "FULL_SQUAD"
    announced = ""
    # XI must be an explicit, separately identified list of exactly 11 per team.
    # Never truncate a published squad to manufacture an XI.
    if allow_xi and raw.get("is_official_xi") is True:
        xi_a = _dedupe_squad_names(raw.get("official_xi_team_a_players"))
        xi_b = _dedupe_squad_names(raw.get("official_xi_team_b_players"))
        stamp = str(raw.get("xi_announced_at_utc") or "").strip()
        try:
            parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            valid_stamp = parsed.tzinfo is not None and parsed.utcoffset() is not None
            valid_stamp = valid_stamp and parsed.astimezone(timezone.utc) <= datetime.now(timezone.utc)
        except (TypeError, ValueError, OverflowError):
            valid_stamp = False
        if len(xi_a) == 11 and len(xi_b) == 11 and valid_stamp:
            status = "CONFIRMED_XI"
            team_a, team_b = xi_a, xi_b
            announced = parsed.astimezone(timezone.utc).isoformat()

    payload = {
        "fixture_id": fixture.normalized_id(),
        "competition": fixture.competition,
        "date": fixture.date,
        "teams": {fixture.team_a: team_a, fixture.team_b: team_b},
        "status": status,
        "source_url": source,
        "source_name": source_name,
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "xi_announced_at_utc": announced or None,
        "toss_time_utc": raw.get("toss_time_utc"),
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False,
                   separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return SquadPayload(
        fixture_id=payload["fixture_id"], teams=payload["teams"],
        status=status, source_url=source, source_name=source_name,
        fetched_at_utc=payload["fetched_at_utc"],
        xi_announced_at_utc=announced or None, toss_time_utc=str(raw.get("toss_time_utc") or ""),
        payload_sha256=digest,
    )


def collect_fixture_squads(fixture, adapters, root):
    """Collect only this fixture's data and atomically persist its provenance."""
    fixture_id = fixture.normalized_id()
    selected = None
    for adapter in adapters:
        try:
            candidate = adapter.collect(fixture)
        except Exception:
            candidate = None
        if candidate and candidate.fixture_id == fixture_id:
            # A verified XI takes precedence; otherwise retain the first valid full squad.
            if candidate.status == "CONFIRMED_XI":
                selected = candidate
                break
            if selected is None:
                selected = candidate
    if selected is None:
        selected = SquadPayload(
            fixture_id=fixture_id,
            teams={fixture.team_a: [], fixture.team_b: []},
            status="UNAVAILABLE",
        )
        body = {
            "fixture_id": fixture_id, "teams": selected.teams,
            "status": selected.status, "source_url": None,
            "source_name": None, "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
            "xi_announced_at_utc": None, "toss_time_utc": None,
        }
        selected.payload_sha256 = hashlib.sha256(
            json.dumps(body, sort_keys=True).encode("utf-8")
        ).hexdigest()

    destination = Path(root) / "fixtures" / fixture_id / "squads.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    body = {
        "fixture_id": selected.fixture_id,
        "competition": fixture.competition,
        "date": fixture.date,
        "teams": selected.teams,
        "status": selected.status,
        "source_url": selected.source_url or None,
        "source_name": selected.source_name or None,
        "fetched_at_utc": selected.fetched_at_utc or datetime.now(timezone.utc).isoformat(),
        "xi_announced_at_utc": selected.xi_announced_at_utc or None,
        "toss_time_utc": selected.toss_time_utc or None,
        "payload_sha256": selected.payload_sha256,
    }
    fd, temporary = tempfile.mkstemp(prefix=".squads-", dir=str(destination.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(body, stream, indent=2, ensure_ascii=False, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return selected
