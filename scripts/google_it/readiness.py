"""GOOGLE IT isolated Google provenance readiness checks."""
from urllib.parse import urlparse

def validate_google_venue_discovery(data):
    """Audit Google provenance only when Google actually contributed venue rows.

    Google is a gap-filling discovery route, not a prerequisite for research
    readiness. The primary and alternative collectors run first; the ordinary
    venue-panel validator independently enforces the complete ten-match sample.
    Any rows credited to Google must still have canonical, matching provenance.
    """
    credited = [row for row in (data.get("venue_last_10_matches") or [])
                if isinstance(row, dict) and row.get("google_discovered") is True]
    if not credited:
        return True, ""

    status = str(data.get("google_discovered_venue_status") or "")
    if status != "success":
        return False, "Google-contributed venue rows have discovery status " + (status or "missing") + ", not success."
    urls = data.get("google_discovered_venue_source_urls")
    if not isinstance(urls, list) or not urls:
        return False, "Google-contributed venue rows have no canonical source URLs."
    canonical = set()
    for value in urls:
        parsed = urlparse(str(value or ""))
        if parsed.scheme != "https" or not parsed.netloc or parsed.fragment:
            return False, "Google venue discovery contains a non-canonical or invalid source URL."
        canonical.add(str(value))
    for row in credited:
        row_urls = {str(row.get("source") or ""), str(row.get("source_url") or "")}
        if not row_urls.issubset(canonical):
            return False, "A Google-credited venue row references a URL absent from the canonical discovery list."
    return True, ""
