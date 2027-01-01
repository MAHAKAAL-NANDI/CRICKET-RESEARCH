"""Canonical scorecard-row provenance shared by collectors and report gates."""
from datetime import date, datetime, timedelta, timezone
import re
from urllib.parse import urlsplit

SOURCE_NAMES_BY_HOST = {
    "cricsheet.org": "Cricsheet T20 archive",
    "apiv2.cricket.com.au": "Cricket Australia official scorecard",
    "cricket.com.au": "Cricket Australia official scorecard",
    "cricbuzz.com": "Cricbuzz scorecard",
    "espncricinfo.com": "ESPNcricinfo scorecard",
    "cricinfo.com": "ESPNcricinfo scorecard",
    "cricketarchive.com": "CricketArchive scorecard",
    "bigballsdata.com": "BigBallsData scorecard",
    "opencricket.org": "OpenCricket scorecard",
    "cricmetric.com": "Cricmetric scorecard",
    "pcb.com.pk": "Pakistan Cricket Board official scorecard",
}


def _normalize_hostname(host):
    """Normalize DNS hostnames, including trailing dots and IDNA labels."""
    try:
        return str(host or "").rstrip(".").encode("idna").decode("ascii").casefold()
    except (UnicodeError, ValueError):
        return ""


def _host_matches_domain(host, domain):
    """Match normalized provider domains and subdomains without suffix ambiguity."""
    host = _normalize_hostname(host)
    domain = _normalize_hostname(domain)
    return bool(host and domain and (host == domain or host.endswith("." + domain)))


def source_name_for_url(source_url):
    """Return the canonical provider label for known hosts and their subdomains."""
    try:
        host = _normalize_hostname(urlsplit(str(source_url or "")).hostname)
    except ValueError:
        return None
    parsed = urlsplit(str(source_url or ""))
    if (host == "huggingface.co"
            and parsed.path.casefold().startswith(
                "/datasets/jeyasuryaur/cricket-data-by-cricsheet/resolve/"
            )):
        return "Cricsheet data mirror (Hugging Face; original dataset attributed to Cricsheet)"
    if host == "cricclubs.com" and parsed.path.casefold().startswith("/ntd/"):
        return "Northern Territory Cricket official scorecard"
    if host == "apiv2.cricket.com.au":
        return SOURCE_NAMES_BY_HOST["apiv2.cricket.com.au"]
    for domain, label in SOURCE_NAMES_BY_HOST.items():
        if _host_matches_domain(host, domain):
            return label
    return None


def canonicalize_history_record(record, verified_at=None):
    """Fill canonical aliases using only timestamps attached to the individual record."""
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
    # A player-level verification time is not a retrieval time for this record.
    fetched_at = str(row.get("fetched_at") or row.get("retrieved_at") or "").strip()
    if fetched_at:
        row["fetched_at"] = fetched_at
    return row


def is_unverified_espn_profile_summary(record):
    """Fail closed on ESPN-hosted rows until fetched scorecard bytes are verifiably hashed.

    A 64-character value alone cannot prove that a hash was computed from fetched
    scorecard bytes. No current ESPN collector supplies a persisted, independently
    checkable scorecard artifact, so all ESPN/cricinfo-hosted rows remain ineligible
    for readiness, regardless of a caller-supplied content_sha256 field.
    """
    if not isinstance(record, dict):
        return False
    source_url = str(record.get("source_url") or record.get("source") or "").strip()
    try:
        host = _normalize_hostname(urlsplit(source_url).hostname)
    except ValueError:
        return False
    return any(_host_matches_domain(host, domain)
               for domain in ("espncricinfo.com", "cricinfo.com"))


def is_complete_history_provenance(record):
    """Validate scorecard metadata from trusted collector writers.

For non-ESPN providers this is a provenance-metadata trust boundary: the gate
checks collector-supplied source identity and record-level retrieval time, but
does not independently refetch or hash the remote body. Callers must therefore
only pass records created from successful provider responses. ESPN is stricter
and remains blocked until a persisted byte-verifiable scorecard artifact exists.
    """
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
        # ESPN-hosted rows remain diagnostic-only until raw scorecard bytes
        # can be independently tied to a persisted content artifact.
        if is_unverified_espn_profile_summary(record):
            return False
        date.fromisoformat(match_date[:10])
        snapshot_latest = str(record.get("source_snapshot_latest_match_date") or "").strip()
        if snapshot_latest:
            target_match_date = str(record.get("target_match_date") or "").strip()
            if not target_match_date:
                return False
            target_day = date.fromisoformat(target_match_date[:10])
            snapshot_day = date.fromisoformat(snapshot_latest[:10])
            # Historical mirror/archive rows remain useful research evidence,
            # but cannot certify the latest ten appearances when the archive
            # snapshot is more than 45 days behind the target fixture.
            if (target_day - snapshot_day).days > 45:
                return False
        timestamp = datetime.fromisoformat(fetched_at.replace("Z", "+00:00"))
        if timestamp.tzinfo is None or timestamp > datetime.now(timezone.utc) + timedelta(minutes=5):
            return False
    except (TypeError, ValueError):
        return False
    return True
