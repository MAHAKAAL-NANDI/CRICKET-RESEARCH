"""Canonical scorecard-row provenance shared by collectors and report gates."""
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit

SOURCE_NAMES_BY_HOST = {
    "cricsheet.org": "Cricsheet T20 archive",
    "apiv2.cricket.com.au": "Cricket Australia official scorecard",
    "cricket.com.au": "Cricket Australia official scorecard",
    "cricbuzz.com": "Cricbuzz scorecard",
    "espncricinfo.com": "ESPNcricinfo scorecard",
    "cricketarchive.com": "CricketArchive scorecard",
    "bigballsdata.com": "BigBallsData scorecard",
    "opencricket.org": "OpenCricket scorecard",
    "cricketworld.com": "CricketWorld scorecard",
}


def source_name_for_url(source_url):
    """Return the canonical provider label for known hosts; otherwise None."""
    try:
        host = (urlsplit(str(source_url or "")).hostname or "").casefold()
    except ValueError:
        return None
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("m."):
        host = host[2:]
    if host == "apiv2.cricket.com.au":
        return SOURCE_NAMES_BY_HOST["apiv2.cricket.com.au"]
    path = urlsplit(str(source_url or "")).path
    if host == "cricbuzz.com" and "/profiles/" in path and "/all-matches/" in path:
        return "Cricbuzz player profile match-history"
    return SOURCE_NAMES_BY_HOST.get(host)


def canonicalize_history_record(record, verified_at=None):
    """Fill canonical aliases from row evidence and its player-level verification time."""
    if not isinstance(record, dict):
        return None
    row = dict(record)
    source_url = str(row.get("source_url") or row.get("source") or "").strip()
    if not source_url:
        for candidate in row.get("sources") or []:
            candidate = str(candidate or "").strip()
            if candidate.startswith("https://"):
                source_url = candidate
                break
    if source_url:
        row["source_url"] = source_url
    canonical_name = source_name_for_url(source_url)
    source_name = canonical_name or str(row.get("source_name") or "").strip()
    if source_name:
        row["source_name"] = source_name
    match_date = str(row.get("match_date") or row.get("date") or "").strip()
    if match_date:
        row["match_date"] = match_date
    fetched_at = str(row.get("fetched_at") or row.get("retrieved_at") or verified_at or "").strip()
    if fetched_at:
        row["fetched_at"] = fetched_at
    return row


def is_complete_history_provenance(record):
    """Require match ID, source URL/name, match date and aware non-future retrieval timestamp."""
    if not isinstance(record, dict):
        return False
    match_id = str(record.get("match_id") or "").strip()
    source_url = str(record.get("source_url") or record.get("source") or "").strip()
    source_name = str(record.get("source_name") or "").strip()
    match_date = str(record.get("match_date") or record.get("date") or "").strip()
    fetched_at = str(record.get("fetched_at") or record.get("retrieved_at") or "").strip()
    if not all((match_id, source_url, source_name, match_date, fetched_at)):
        return False
    if any(ch.isspace() for ch in source_url):
        return False
    try:
        parsed_url = urlsplit(source_url)
        _ = parsed_url.port
        if (parsed_url.scheme != "https" or not parsed_url.hostname
                or parsed_url.username is not None or parsed_url.password is not None):
            return False
        canonical_name = source_name_for_url(source_url)
        if canonical_name and source_name != canonical_name:
            return False
        date.fromisoformat(match_date[:10])
        timestamp = datetime.fromisoformat(fetched_at.replace("Z", "+00:00"))
        if timestamp.tzinfo is None or timestamp > datetime.now(timezone.utc) + timedelta(minutes=5):
            return False
    except (TypeError, ValueError):
        return False
    return True
