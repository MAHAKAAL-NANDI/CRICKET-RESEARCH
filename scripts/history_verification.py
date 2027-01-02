"""Shared verification and cross-provider reconciliation for player scorecards."""
from datetime import datetime, timezone
import base64
import binascii
import hashlib
import re
from urllib.parse import parse_qs, urlsplit

PROVIDER_HOSTS = {
    "cricket_australia": {"apiv2.cricket.com.au", "cricket.com.au", "www.cricket.com.au"},
    "cricclubs": {"cricclubs.com"},
    "cricsheet": {"cricsheet.org", "www.cricsheet.org"},
    "cricbuzz": {"cricbuzz.com", "www.cricbuzz.com", "m.cricbuzz.com"},
    "pcb": {"pcb.com.pk", "www.pcb.com.pk"},
    "espncricinfo": {"espncricinfo.com", "www.espncricinfo.com", "cricinfo.com", "www.cricinfo.com"},
}

PROVIDER_PRIORITY = {
    "cricsheet": 1,
    "espncricinfo": 2,
    "cricbuzz": 2,
    "cricclubs": 3,
    "pcb": 3,
    "cricket_australia": 3,
}


def evidence_provider(record):
    return str((record.get("verification") or {}).get("provider") or "").strip().casefold()


def evidence_priority(record):
    return PROVIDER_PRIORITY.get(evidence_provider(record), 0)


def _host(url):
    try:
        parsed = urlsplit(str(url or ""))
        _ = parsed.port
        if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None or parsed.password is not None:
            return ""
        return parsed.hostname.casefold()
    except (TypeError, ValueError):
        return ""

def _aware_timestamp(value):
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
        return parsed.tzinfo is not None and parsed.utcoffset() is not None and parsed <= datetime.now(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return False

def normalize_opponent(value):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).split()).removesuffix(" men").removesuffix(" women").strip()

def normalize_format(value):
    """Canonicalize explicit T20-family labels for row/evidence comparisons."""
    raw = re.sub(r"^(?:MEN\'?S?|WOMEN\'?S?|MALE|FEMALE)\s+", "", str(value or "").strip().upper())
    compact = re.sub(r"[^A-Z0-9]", "", raw)
    if compact.startswith("T20I"):
        return "T20I"
    if compact.startswith("IT20"):
        return "IT20"
    if compact.startswith("T20"):
        return "T20"
    return compact

def history_key(record):
    return (
        str(record.get("date") or record.get("match_date") or "")[:10],
        normalize_opponent(record.get("opponent")),
        str(record.get("format") or "").upper().strip(),
    )

def build_verification(provider, source_url, content_bytes, retrieved_at, record, player_name):
    """Build evidence from the exact response bytes consumed by a scorecard parser."""
    if not isinstance(content_bytes, (bytes, bytearray)) or not content_bytes:
        raise ValueError("raw fetched scorecard bytes are required")
    return {
        "provider": str(provider or "").casefold(),
        "source_url": str(source_url or "").strip(),
        "content_sha256": hashlib.sha256(bytes(content_bytes)).hexdigest(),
        "content_base64": base64.b64encode(bytes(content_bytes)).decode("ascii"),
        "retrieved_at": str(retrieved_at or ""),
        "match_id": str(record.get("match_id") or "").strip(),
        "player_name": str(player_name or "").strip(),
        "opponent": str(record.get("opponent") or "").strip(),
        "date": str(record.get("date") or record.get("match_date") or "")[:10],
        "format": str(record.get("format") or "").upper().strip(),
    }

def verify_record(record, player_name=None):
    """Validate a record's retrieval evidence and exact row/evidence bindings."""
    if not isinstance(record, dict):
        return False, "record is not an object"
    evidence = record.get("verification")
    if not isinstance(evidence, dict):
        return False, "missing scorecard verification object"
    provider = str(evidence.get("provider") or "").casefold()
    if provider not in PROVIDER_HOSTS:
        return False, "unknown verification provider"
    source_url = str(evidence.get("source_url") or "").strip()
    host = _host(source_url)
    if host not in PROVIDER_HOSTS[provider]:
        return False, "source URL host does not match provider"
    match_id = str(record.get("match_id") or "").strip()
    parsed_source = urlsplit(source_url)
    if provider == "cricket_australia":
        fixture_id = (parse_qs(parsed_source.query).get("fixtureId") or [""])[0]
        if not fixture_id or match_id != "ca_fixture_" + fixture_id:
            return False, "Cricket Australia match ID does not match scorecard URL"
    if provider == "cricclubs":
        fixture_id = (parse_qs(parsed_source.query).get("matchId") or [""])[0]
        if not parsed_source.path.startswith("/NTD/") or not fixture_id or match_id != "cricclubs_ntd:" + fixture_id:
            return False, "Northern Territory Cricket match ID does not match official scorecard URL"
    digest = str(evidence.get("content_sha256") or "").casefold()
    if not re.fullmatch(r"[a-f0-9]{64}", digest):
        return False, "missing valid fetched-content SHA-256"
    encoded = evidence.get("content_base64")
    if not isinstance(encoded, str) or not encoded:
        return False, "missing retained fetched scorecard bytes"
    try:
        raw_bytes = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        return False, "retained fetched scorecard bytes are not valid base64"
    if not raw_bytes or hashlib.sha256(raw_bytes).hexdigest() != digest:
        return False, "fetched-content SHA-256 does not match retained scorecard bytes"
    if not _aware_timestamp(evidence.get("retrieved_at")):
        return False, "missing valid retrieval timestamp"
    expected = {
        "match_id": str(record.get("match_id") or "").strip(),
        "player_name": str(player_name or record.get("player_name") or evidence.get("player_name") or "").strip(),
        "opponent": str(record.get("opponent") or "").strip(),
        "date": str(record.get("date") or record.get("match_date") or "")[:10],
        "format": str(record.get("format") or "").upper().strip(),
    }
    for field, value in expected.items():
        evidence_value = str(evidence.get(field) or "").strip()
        if field == "format":
            matches = normalize_format(evidence_value) == normalize_format(value)
        else:
            matches = evidence_value.casefold() == value.casefold()
        if not value or not matches:
            return False, "verification evidence does not match " + field
    if record.get("source") and str(record["source"]).strip() != source_url:
        return False, "record source URL differs from fetched scorecard URL"
    return True, ""

def verified_records(records, player_name=None, before_date=None, target_gender=None):
    """Return verified T20-family records, deduplicated across provider IDs."""
    accepted = {}
    for row in records or []:
        ok, _ = verify_record(row, player_name)
        if not ok:
            continue
        day = str(row.get("date") or row.get("match_date") or "")[:10]
        if before_date and (not day or day >= str(before_date)):
            continue
        if str(row.get("format") or "").upper() not in {"T20", "T20I", "IT20"}:
            continue
        if target_gender:
            gender = str(row.get("gender") or "").casefold()
            wanted = "female" if str(target_gender).casefold() in {"female", "women", "woman"} else "male"
            if gender not in ({ "female", "women", "w" } if wanted == "female" else { "male", "men", "m" }):
                continue
        key = history_key(row)
        if not all(key):
            continue
        current = accepted.get(key)
        if current is None:
            accepted[key] = row
        elif current.get("verification", {}).get("provider") == row.get("verification", {}).get("provider"):
            # Same provider/date/opponent/format is one appearance, regardless of ID.
            continue
        # Different providers reporting the same appearance are also one appearance.
    return list(accepted.values())

def reconcile_records(records, player_name=None):
    """Deduplicate provider rows by real-world appearance while retaining evidence."""
    result = {}
    for row in records or []:
        ok, _ = verify_record(row, player_name)
        if not ok:
            continue
        key = history_key(row)
        if all(key):
            result.setdefault(key, row)
    return sorted(result.values(), key=lambda row: str(row.get("date") or ""), reverse=True)
