"""Shared strict validation for saved official playing-XI provenance."""
from datetime import datetime, timezone
from urllib.parse import urlparse
import re

try:
    from scripts.player_name_aliases import canonical_player_name
except ImportError:  # Support direct execution from the scripts directory.
    from player_name_aliases import canonical_player_name

ALLOWED_HOSTS = (
    "windiescricket.com",
    "pcb.com.pk",
    "icc-cricket.com",
    "ilt20.ae",
    "gulfgiants.com",
    "dubaicapitals.com",
    "tigercricket.com.bd",
    "cricket.af",
    "hkcricket.org",
    "cricketnepal.org.np",
    "cricketmalaysia.com",
    "cricketnamibia.com",
    "cricketscotland.com",
    "emiratescricket.com",
    "usacricket.org",
    "ugandacricket.com",
    "kncb.nl",
    "bcb.bd",
    "cricket.com.au",
    "perthscorchers.com.au",
    "hobarthurricanes.com.au",
    "bcci.tv", "scores-bcci.epicon.in", "bccitv-widget.epicon.in",
    "ecb.co.uk",
    "cricket.co.za",
    "srilankacricket.lk",
    "bcb.com.bd",
    "nzcricket.co.nz",
    "cricketireland.ie",
    "afghanistancricket.net",
    "zimcricket.org",
    "cricket.com.au",
    "bigbash.com.au",
    "perthscorchers.com.au",
    "hobarthurricanes.com.au",
    "bplt20.com.bd",
    "sa20.co.za",
    "gulfgiants.com",
    "dubaicapitals.com",
    "ilt20.ae",
)

def normalized_name(value):
    return canonical_player_name(value)

def valid_source_url(value):
    try:
        parsed = urlparse(str(value or "").strip())
        host = (parsed.hostname or "").casefold().rstrip(".")
        return (
            parsed.scheme == "https"
            and not parsed.username
            and not parsed.password
            and any(host == allowed or host.endswith("." + allowed) for allowed in ALLOWED_HOSTS)
        )
    except ValueError:
        return False

def valid_announcement_timestamp(value, now=None):
    try:
        stamp = datetime.fromisoformat(str(value or "").strip().replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            return False
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None or current.utcoffset() is None:
            current = current.replace(tzinfo=timezone.utc)
        return stamp.astimezone(timezone.utc) <= current.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return False

def validate_official_xi(data, now=None):
    match = data.get("target_match") or {}
    xi = data.get("official_playing_xi") or {}
    expected_key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
    if str(xi.get("status", "")).casefold() != "confirmed":
        return False, "XI status is not confirmed."
    # Role metadata is optional for XI identity verification; missing roles remain
    # unverified in report grouping. But an explicitly supplied empty/invalid map
    # is malformed and must fail closed (regression guard for player_roles: {}).
    if "player_roles" in xi:
        player_roles = xi.get("player_roles")
        if not isinstance(player_roles, dict) or not player_roles:
            return False, "Confirmed XI has an empty or invalid player_roles mapping."
    if xi.get("target_match_key") != expected_key or not all(match.get(k) for k in ("team_1", "team_2", "date")):
        return False, "XI target fixture key does not match."
    if not valid_source_url(xi.get("source")):
        return False, "XI source must be an HTTPS URL on an approved cricket or official-team domain."
    # An explicit announcement timestamp is preferred. Some official live
    # scorecards expose the confirmed toss/playing-XI panel but no announcement
    # timestamp. For those pages only, record when the verified official
    # scorecard was observed; do not label that value as announced_at.
    timestamp = xi.get("announced_at")
    if timestamp:
        if not valid_announcement_timestamp(timestamp, now=now):
            return False, "XI announcement time must be a valid timezone-aware timestamp and not be in the future."
    else:
        source_type = str(xi.get("source_type") or "").casefold()
        method = str(xi.get("verification_method") or "").casefold()
        observed_at = xi.get("observed_at") or xi.get("verified_at")
        scorecard_proof = (
            source_type == "official_live_scorecard"
            and ("exact fixture" in method or "fixture-bound" in method)
            and "scorecard" in method
            and "11" in method
            and valid_announcement_timestamp(observed_at, now=now)
        )
        if not scorecard_proof:
            return False, "XI requires an explicit announcement time or a verified official live-scorecard observation timestamp with exact-fixture XI evidence."
    teams = xi.get("teams") or {}
    for team in (match.get("team_1"), match.get("team_2")):
        names = [normalized_name(name) for name in teams.get(team, [])]
        if len(names) != 11 or any(not name for name in names) or len(set(names)) != 11:
            return False, f"{team} must have exactly 11 distinct named XI players."
    return True, "Official XI provenance and both 11-player lists verified."
