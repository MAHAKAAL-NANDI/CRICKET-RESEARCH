#!/usr/bin/env python3
"""Fail closed unless official XIs, player histories and venue panels are verified."""
import hashlib
import html
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlparse
from pathlib import Path
try:
    from xi_validation import validate_official_xi
except ModuleNotFoundError:
    # Also support importing this validator as scripts.validate_research_ready
    # from workflow inline Python, where sys.path[0] is the repository root.
    from scripts.xi_validation import validate_official_xi

DATA=Path("data/research.json")

def norm_team(value):
    value = " ".join(str(value or "").casefold().split())
    return re.sub(r"\s+(?:women|womens|men|mens)$", "", value)


def normalize_fixture_format(value):
    """Normalize explicit men's/women's fixture labels before format validation."""
    raw = str(value or "").strip().upper().replace("’", "'")
    raw = re.sub(r"^(?:MEN'?S?|WOMEN'?S?|MALE|FEMALE)\s+", "", raw)
    compact = re.sub(r"[^A-Z0-9]", "", raw)
    if compact.startswith("T20I"):
        return "T20I"
    if compact.startswith("IT20"):
        return "IT20"
    if compact.startswith("T20"):
        return "T20"
    return raw




def secure_source(record):
    """Accept well-formed absolute HTTPS source URLs without embedded credentials."""
    from urllib.parse import urlsplit
    source = record.get("source_url") or record.get("source")
    if not isinstance(source, str) or not source or any(ch.isspace() for ch in source):
        return False
    try:
        parsed = urlsplit(source)
        # Accessing .port validates the port syntax and range.
        _ = parsed.port
        return parsed.scheme == "https" and bool(parsed.hostname) and parsed.username is None and parsed.password is None
    except ValueError:
        return False


def validate_player_display_fields(record, player_name="Unknown player"):
    """Reject history records whose batting or bowling display cell would be blank."""
    batting = record.get("batting")
    bowling = record.get("bowling")
    if not isinstance(batting, dict) or not batting:
        return False, f"{player_name} has no batting figures/status."
    if not isinstance(bowling, dict) or not bowling:
        return False, f"{player_name} has no bowling figures/status."
    batting_status = str(batting.get("status") or "").casefold()
    if batting_status != "did_not_bat" and batting.get("runs") in (None, ""):
        return False, f"{player_name} batting cell would render blank; require runs or explicit did_not_bat status."
    bowling_status = str(bowling.get("status") or "").casefold()
    if bowling_status != "did_not_bowl" and bowling.get("wickets") in (None, "") and bowling.get("runs") in (None, ""):
        return False, f"{player_name} bowling cell would render blank; require figures or explicit did_not_bowl status."
    return True, ""

def venue_gender_matches(record, target_gender):
    """Require explicit venue-record gender to match the active fixture."""
    return str((record or {}).get("gender") or "").casefold() == str(target_gender or "").casefold()


def fixture_gender(match):
    explicit=str(match.get("gender") or "").strip().casefold()
    if explicit in {"female","women","woman"}: return "female"
    if explicit in {"male","men","man"}: return "male"
    labels=" ".join(str(match.get(k) or "") for k in ("team_1","team_2","competition")).casefold()
    if any(token in labels for token in ("women","woman","female")): return "female"
    if any(re.search(r"(?:^|\s)w(?:$|\s)",str(match.get(k) or ""),re.I) for k in ("team_1","team_2")): return "female"
    return "male"


def venue_match_key(record):
    """Stable fixture key across provider labels, IDs, and innings order."""
    date=str(record.get("date") or "")
    scores=[]
    for part in str(record.get("score") or "").split(" vs "):
        match=re.match(r"\s*(\d+)",part)
        if match: scores.append(int(match.group(1)))
    if not date or len(scores)!=2: return None
    return date,tuple(sorted(scores))


def derive_ground_stats(venue_records):
    """Calculate the six ground metrics from the exact ten validated venue scorecards."""
    if not isinstance(venue_records, list) or len(venue_records) != 10:
        return None, "ground metrics require exactly ten verified venue scorecards."
    first_scores, second_scores, completed_scores = [], [], []
    chases, defences = [], []
    completed_count = 0
    for row in venue_records:
        score_parts = re.split(r"\s+vs\s+", str(row.get("score") or ""), maxsplit=1, flags=re.I)
        team_parts = re.split(r"\s+vs\s+", str(row.get("teams") or ""), maxsplit=1, flags=re.I)
        if len(score_parts) != 2 or len(team_parts) != 2:
            return None, "ground metrics cannot parse both innings and team labels."
        totals = []
        for part in score_parts:
            match = re.match(r"\s*(\d+)", part)
            if not match:
                return None, "ground metrics require two numeric innings totals per scorecard."
            totals.append(int(match.group(1)))
        first_scores.append(totals[0])
        result = str(row.get("result") or "")
        if any(tag in result.casefold() for tag in ("no result", "abandoned", "match abandoned")):
            continue
        completed_count += 1
        second_scores.append(totals[1])
        completed_scores.extend(totals)
        winner = result.split(" won by ", 1)[0].strip().casefold()
        winner_idx = next((i for i, team in enumerate(team_parts) if team.strip().casefold() == winner), None)
        result_lower = result.casefold()
        # A successful chase is a wicket-based win by the second innings team;
        # a successful defence is a run-based win by the first innings team.
        # Do not infer chase/defence solely from team ordering: that mislabels
        # run wins as chases and wicket wins as defences.
        if winner_idx == 1 and "wicket" in result_lower:
            chases.append(totals[1])
        elif winner_idx == 0 and "run" in result_lower:
            defences.append(totals[0])
    if not completed_count or not second_scores:
        return None, "ten-match sample has no completed innings for ground metrics."
    if not chases or not defences:
        return None, "ten-match sample cannot establish both a successful chase and a successful defence."
    return {
        "sample_size": completed_count,
        "average_first_innings": round(sum(first_scores) / len(first_scores), 1),
        "average_second_innings": round(sum(second_scores) / len(second_scores), 1),
        "highest_innings": max(completed_scores),
        "lowest_completed_innings": min(completed_scores),
        "highest_successful_chase": max(chases),
        "lowest_successful_defence": min(defences),
    }, ""


def validate_ground_stats(venue_records, ground_stats):
    """Validate stored ground metrics when present; otherwise require derivability."""
    expected, reason = derive_ground_stats(venue_records)
    if expected is None:
        return False, reason
    if not isinstance(ground_stats, dict) or not ground_stats:
        return True, ""
    required = tuple(expected)
    missing = [key for key in required if ground_stats.get(key) is None or ground_stats.get(key) == ""]
    if missing:
        return False, "ground profile is missing: " + ", ".join(missing) + "."

    for key, expected_value in expected.items():
        raw_value = str(ground_stats.get(key)).replace(",", "").strip()
        try:
            # Scorecard-style ground records may retain wickets (e.g. 220/3).
            # Compare the innings total, while preserving the original display
            # value in the report. Averages remain strict decimal numbers.
            if key in {"highest_innings", "lowest_completed_innings",
                       "highest_successful_chase", "lowest_successful_defence"}:
                score_match = re.match(r"^\s*(\d+)(?:/\d+)?(?:\s|$)", raw_value)
                if not score_match:
                    raise ValueError("invalid score notation")
                actual = float(score_match.group(1))
            else:
                actual = float(raw_value)
        except (TypeError, ValueError):
            return False, "ground profile metric " + key + " is not numeric or valid score notation."
        tolerance = 0.01
        if abs(actual - expected_value) > tolerance:
            return False, "ground profile metric " + key + " does not match the verified last-ten scorecards."
    return True, ""


def player_history_format_error(record_format, record_gender, target_gender, accepted_formats, target_format_aliases):
    """Return a validation error for a history format/gender mismatch, or None."""
    if record_format not in accepted_formats:
        return "unsupported format"
    if record_gender and record_gender != target_gender:
        return "wrong gender"
    if record_format not in target_format_aliases and record_gender != target_gender:
        return f"missing verified {target_gender} gender tag for cross-format history"
    return None


def _normalized_audit_host(host):
    """Normalize DNS hostnames safely before evidence allowlist checks."""
    try:
        return str(host or "").rstrip(".").encode("idna").decode("ascii").casefold()
    except (UnicodeError, ValueError):
        return ""



def _identity_norm(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


def _identity_date_in_body(body, iso_date):
    try:
        day=datetime.strptime(str(iso_date),"%Y-%m-%d").date()
    except ValueError:
        return False
    variants=(day.isoformat(),day.strftime("%B %d, %Y"),day.strftime("%b %d, %Y"),
              day.strftime("%d %B %Y"),day.strftime("%d %b %Y"),day.strftime("%d/%m/%Y"))
    folded=" ".join(str(body or "").casefold().split())
    return any(value.casefold() in folded for value in variants)


def _has_identity_corroboration(player):
    """Validate official CA identity plus independent Cricbuzz profile evidence.

    Provider IDs are provider-specific: CA's stable player ID must occur in its
    official profile response, while Cricbuzz's distinct ID must be bound to its
    canonical profile URL. Both sources must agree on exact player name and DOB;
    the independent profile must also list the current team and country.
    """
    identity=player.get("history_identity_corroboration")
    if not isinstance(identity,dict):
        return False
    stable_id=str(identity.get("stable_player_id") or "").strip()
    player_name=str(identity.get("player_name") or player.get("name") or "").strip()
    dob=str(identity.get("date_of_birth") or "").strip()
    team=str(identity.get("team") or "").strip()
    country=str(identity.get("country") or "").strip()
    evidence=identity.get("source_evidence")
    if not all((stable_id,player_name,dob,team,country)) or not isinstance(evidence,list) or len(evidence)!=2:
        return False

    official_hosts={"apiv2.cricket.com.au"}
    independent_hosts={"cricbuzz.com"}
    found_official=False
    found_independent=False
    verified_hosts=set()
    for item in evidence:
        if not isinstance(item,dict):
            return False
        source_url=str(item.get("source_url") or "").strip()
        source_id=str(item.get("source_player_id") or "").strip()
        body=item.get("response_body")
        digest=str(item.get("content_sha256") or "").strip().casefold()
        retrieved_at=str(item.get("retrieved_at") or "").strip()
        if not isinstance(body,str) or not body or len(body)>2_000_000:
            return False
        try:
            parsed=urlparse(source_url)
            _=parsed.port
            host=_normalized_audit_host(parsed.hostname).removeprefix("www.")
            timestamp=datetime.fromisoformat(retrieved_at.replace("Z","+00:00"))
        except (TypeError,ValueError):
            return False
        if (parsed.scheme!="https" or not host or parsed.username is not None
                or parsed.password is not None or timestamp.tzinfo is None
                or timestamp>datetime.now(timezone.utc)):
            return False
        if host not in official_hosts | independent_hosts:
            return False
        if not re.fullmatch(r"[0-9a-f]{64}",digest) or hashlib.sha256(body.encode("utf-8")).hexdigest()!=digest:
            return False
        if _identity_norm(player_name) not in _identity_norm(body) or not _identity_date_in_body(body,dob):
            return False
        if host in official_hosts:
            if found_official or source_id!=stable_id or stable_id not in body:
                return False
            try:
                payload=json.loads(body)
                rows=payload.get("players") or []
                row=next((entry for entry in rows if isinstance(entry,dict)
                          and str(entry.get("id") or "")==stable_id),None)
            except (TypeError,ValueError):
                return False
            if not row or _identity_norm(row.get("displayName"))!=_identity_norm(player_name):
                return False
            found_official=True
        else:
            if found_independent:
                return False
            match=re.fullmatch(r"/profiles/(\d+)/[a-z0-9-]+/?",parsed.path,re.I)
            if not match or source_id!=match.group(1):
                return False
            heading_match=re.search(r"<h1\b[^>]*>(.*?)</h1>",body,re.I|re.S)
            if not heading_match:
                return False
            heading=html.unescape(re.sub(r"<[^>]+>"," ",heading_match.group(1)))
            if _identity_norm(heading)!=_identity_norm(player_name):
                return False
            normalized_body=" ".join(body.casefold().split())
            if (" ".join(team.casefold().split()) not in normalized_body
                    or " ".join(country.casefold().split()) not in normalized_body):
                return False
            found_independent=True
        verified_hosts.add(host)
    return found_official and found_independent and len(verified_hosts)==2

def validate_player_history_coverage(player):
    """Require ten verified appearances or structured, reconciled proof of a shorter career."""
    import re
    from datetime import datetime
    name=str(player.get("name") or "Unknown player")
    try:
        required=int(player.get("history_required_records",10))
    except (TypeError,ValueError):
        return False, f"invalid history_required_records for {name}."
    if required != 10:
        return False, f"{name} must retain the ten-match history target."
    records=player.get("recent_matches") or []
    if len(records)>10:
        return False, f"{name} has more than ten retained history records."
    status=str(player.get("history_status") or "")
    if len(records)==10:
        return (True, "") if status == "complete_last_10" else (False, f"{name} has ten records but an inconsistent history status.")
    if len(records) == 0:
        if status != "no_prior_appearances_confirmed":
            return False, f"{name} has no verified player-history records; the player panel is incomplete."
        evidence=player.get("history_no_appearances_evidence")
        if not isinstance(evidence,list) or len(evidence)!=2:
            return False, f"{name} zero-appearance status requires exactly two independent source audits."
        official_hosts={"cricket.com.au","apiv2.cricket.com.au","icc-cricket.com","pcb.com.pk"}
        independent_hosts={"cricbuzz.com","cricsheet.org","cricketarchive.com","statz.ai"}
        seen_hosts=set()
        for item in evidence:
            if not isinstance(item,dict):
                return False, f"{name} zero-appearance evidence has an invalid structure."
            url=str(item.get("source_url") or "").strip()
            parsed=urlparse(url)
            host=_normalized_audit_host(parsed.hostname)
            if host.startswith("www."): host=host[4:]
            digest=str(item.get("content_sha256") or "").casefold()
            retrieved=str(item.get("retrieved_at") or "")
            try:
                datetime.fromisoformat(retrieved.replace("Z","+00:00"))
            except ValueError:
                return False, f"{name} zero-appearance evidence is missing a valid retrieval timestamp."
            if parsed.scheme!="https" or not host or not re.fullmatch(r"[a-f0-9]{64}",digest):
                return False, f"{name} zero-appearance evidence is missing secure URL or fetched-content SHA-256."
            if str(item.get("player_name") or "").strip().casefold()!=name.strip().casefold():
                return False, f"{name} zero-appearance evidence does not identify the exact player."
            try:
                source_total=int(item.get("career_t20_appearances"))
            except (TypeError,ValueError):
                return False, f"{name} zero-appearance evidence has no parsed T20 career total."
            match_ids=item.get("match_ids")
            finding=str(item.get("finding") or "").casefold()
            if source_total!=0 or not isinstance(match_ids,list) or match_ids:
                return False, f"{name} zero-appearance source must explicitly reconcile to zero T20 scorecards."
            if not any(term in finding for term in ("no senior t20", "zero senior t20", "no t20 appearances", "no t20 scorecards")):
                return False, f"{name} zero-appearance evidence lacks an explicit no-T20-appearances finding."
            seen_hosts.add(host)
        if len(seen_hosts)!=2 or not any(host in official_hosts for host in seen_hosts) or not any(host in independent_hosts for host in seen_hosts):
            return False, f"{name} zero-appearance status requires distinct official and independent source hosts."
        if not _has_identity_corroboration(player):
            return False, f"{name} zero-appearance audit lacks stable player ID, DOB, team and country corroboration from two sources."
        if not player.get("history_checked_at") or not player.get("history_sources_checked"):
            return False, f"{name} zero-appearance coverage is missing its source-check timestamp or source list."
        return True, ""
    if 1 <= len(records) < 10:
        if status != "complete_career_under_10":
            return False, f"{name} has only {len(records)}/10 verified history records; partial histories block report readiness."
        coverage=player.get("history_career_coverage") or {}
        try:
            career_total=int(coverage.get("career_t20_appearances"))
            record_total=int(coverage.get("verified_match_records"))
        except (TypeError,ValueError):
            return False, f"{name} has no valid short-career appearance count."
        if coverage.get("coverage_complete") is not True or career_total != len(records) or record_total != len(records):
            return False, f"{name} short-career coverage does not prove every T20 appearance is recorded."
        evidence=coverage.get("evidence")
        if not isinstance(evidence,list) or len(evidence)<2:
            return False, f"{name} short-career coverage requires structured official and independent evidence."
        official_hosts={"cricket.com.au","apiv2.cricket.com.au","icc-cricket.com","cricclubs.com","pcb.com.pk"}
        # Independent career databases supplement official scorecards for audited short careers.
        independent_hosts={
            "cricsheet.org","cricbuzz.com","cricketarchive.com",
            "advancecricket.com","cricombo.com","statz.ai",
        }
        expected_ids={str(row.get("match_id") or "").strip() for row in records if isinstance(row,dict)}
        if len(expected_ids)!=len(records) or "" in expected_ids:
            return False, f"{name} short-career records are missing unique real scorecard identifiers."
        seen_hosts=set()
        for item in evidence:
            if not isinstance(item,dict):
                return False, f"{name} short-career evidence has an invalid structure."
            url=str(item.get("source_url") or "").strip()
            parsed=urlparse(url)
            host=(parsed.hostname or "").casefold()
            if host.startswith("www."): host=host[4:]
            digest=str(item.get("content_sha256") or "").casefold()
            retrieved=str(item.get("retrieved_at") or "")
            try:
                datetime.fromisoformat(retrieved.replace("Z","+00:00"))
            except ValueError:
                return False, f"{name} short-career evidence is missing a valid retrieval timestamp."
            if parsed.scheme!="https" or not host or not re.fullmatch(r"[a-f0-9]{64}",digest):
                return False, f"{name} short-career evidence is missing a secure URL or fetched-content SHA-256."
            is_official = (
                (host in official_hosts and host != "cricclubs.com")
                or host.endswith(".cricket.com.au")
                or (host == "cricclubs.com" and parsed.path.startswith("/NTD/"))
            )
            is_independent = host in independent_hosts
            if not (is_official or is_independent):
                return False, f"{name} short-career evidence uses an unapproved source host."
            source_urls = item.get("source_urls")
            if source_urls is not None:
                if not is_official or not isinstance(source_urls, list) or len(source_urls) != len(expected_ids):
                    return False, f"{name} official scorecard evidence does not list every official scorecard URL."
                if len(set(map(str, source_urls))) != len(source_urls):
                    return False, f"{name} official scorecard evidence contains duplicate URLs."
                for source_value in source_urls:
                    source_parsed = urlparse(str(source_value or ""))
                    source_host = _normalized_audit_host(source_parsed.hostname)
                    if source_host.startswith("www."):
                        source_host = source_host[4:]
                    source_is_official = (
                        source_parsed.scheme == "https"
                        and (
                            (source_host in official_hosts and source_host != "cricclubs.com")
                            or source_host.endswith(".cricket.com.au")
                            or (source_host == "cricclubs.com" and source_parsed.path.startswith("/NTD/"))
                        )
                    )
                    if not source_is_official:
                        return False, f"{name} official evidence contains a non-official scorecard URL."
            if str(item.get("player_name") or "").strip().casefold() != name.strip().casefold():
                return False, f"{name} short-career evidence does not identify the exact player."
            try:
                source_total=int(item.get("career_t20_appearances"))
            except (TypeError,ValueError):
                return False, f"{name} short-career evidence has no parsed career appearance total."
            match_ids=item.get("match_ids")
            if source_total != len(records) or not isinstance(match_ids,list) or set(map(str,match_ids)) != expected_ids or len(match_ids)!=len(expected_ids):
                return False, f"{name} short-career source totals and scorecard IDs do not reconcile."
            seen_hosts.add(host)
        if not any(host in official_hosts for host in seen_hosts) or not any(host in independent_hosts for host in seen_hosts):
            return False, f"{name} short-career coverage requires one official and one independent source."
        if len(seen_hosts)<2:
            return False, f"{name} short-career coverage requires distinct source hosts."
        if not _has_identity_corroboration(player):
            return False, f"{name} short-career audit lacks stable player ID, DOB, team and country corroboration from two sources."
        if not player.get("history_checked_at") or not player.get("history_sources_checked"):
            return False, f"{name} short-career coverage is missing its source-check timestamp or source list."
        return True, ""
    return False, f"{name} has no verified player-history records; the player panel is incomplete."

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


def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    try:
        # Direct workflow invocation: python scripts/validate_research_ready.py
        from update_player_history_ledger import validate_player_history_ledger
    except ModuleNotFoundError:
        # Package invocation: python -m scripts.validate_research_ready
        from scripts.update_player_history_ledger import validate_player_history_ledger
    ledger_ok, ledger_reason = validate_player_history_ledger(data)
    if not ledger_ok:
        raise SystemExit("Report blocked: " + ledger_reason)
    # Google is optional: primary and alternative source collectors run first.
    # If Google contributed rows, their canonical provenance is still audited;
    # full venue completeness is enforced below from the actual ten records.
    google_ok, google_reason = validate_google_venue_discovery(data)
    if not google_ok:
        raise SystemExit("Report blocked: " + google_reason)
    # Research completeness is independent of delivery timing. A completed
    # scorecard/XI can be validated after kickoff; the Telegram delivery gate
    # separately decides whether to create a new page or edit an existing one.
    xi_verified, xi_reason = validate_official_xi(data)
    if not xi_verified:
        raise SystemExit("Report blocked: official playing XI is not verified for this exact fixture. " + xi_reason)
    target_match=data.get("target_match") or {}
    target_date=str(target_match.get("date") or "")
    target_sides={norm_team(target_match.get("team_1")),norm_team(target_match.get("team_2"))}
    if len(target_sides)!=2 or not target_date:
        raise SystemExit("Report blocked: target fixture identity/date is incomplete.")
    target_format=normalize_fixture_format(target_match.get("format") or "T20")
    target_gender=fixture_gender(target_match)
    if target_format in {"T20","T20I","IT20"} and target_gender=="male":
        accepted_formats={"T20","T20I","IT20"}
        target_format_aliases={"T20","T20I","IT20"}
    elif target_gender=="female":
        accepted_formats={"T20","T20I","IT20","WT20","WT20I","W-T20","W-T20I"}
        # Generic T20/T20I labels require an explicit matching gender tag.
        target_format_aliases={"WT20","WT20I","W-T20","W-T20I"}
    else:
        accepted_formats={target_format}
        target_format_aliases={target_format}
    xi=data.get("official_playing_xi") or {}
    xi_teams=xi.get("teams") or {}
    teams=data.get("teams",[])
    if len(teams)!=2: raise SystemExit("Report blocked: exactly two teams are required.")
    xi_teams=xi.get("teams") or {}
    for team in teams:
        name=team.get("name","")
        players=[p for p in team.get("players",[]) if str(p.get("name","")).strip()]
        if len(players)!=11:
            raise SystemExit(f"Report blocked: {name} has {len(players)} named players; exactly 11 official XI members are required.")
        names=[str(p["name"]).strip().casefold() for p in players]
        if len(set(names))!=11:
            raise SystemExit(f"Report blocked: {name} has duplicate player names.")
        declared=[str(n).strip().casefold() for n in xi_teams.get(name,[])]
        if len(declared)!=11 or set(declared)!=set(names):
            raise SystemExit(f"Report blocked: {name} does not match the confirmed official XI.")
        for player in players:
            history_ok, history_reason=validate_player_history_coverage(player)
            if not history_ok:
                raise SystemExit("Report blocked: "+history_reason)
            records=player.get("recent_matches") or []
            seen_ids=set()
            for idx,record in enumerate(records):
                match_id=str(record.get("match_id") or "").strip()
                record_format=str(record.get("format") or "").upper()
                source=record.get("source_url") or record.get("source")
                if not match_id or not record.get("date") or str(record.get("date")) >= target_date or not source or not str(source).startswith("https://"):
                    raise SystemExit(f"Report blocked: {player['name']} match[{idx}] is missing match ID, date, or HTTPS provenance.")
                record_gender=str(record.get("gender") or "").casefold()
                format_error=player_history_format_error(record_format,record_gender,target_gender,accepted_formats,target_format_aliases)
                if format_error:
                    raise SystemExit("Report blocked: "+player["name"]+" match "+match_id+" has "+format_error+".")
                if match_id in seen_ids:
                    raise SystemExit(f"Report blocked: {player['name']} has duplicate match ID {match_id}.")
                seen_ids.add(match_id)
                if record.get("is_estimated") or record.get("placeholder"):
                    raise SystemExit(f"Report blocked: {player['name']} match {match_id} contains estimated or placeholder data.")
                display_ok, display_reason = validate_player_display_fields(record, player["name"])
                if not display_ok:
                    raise SystemExit(
                        f"Report blocked: {player['name']} match {match_id}: {display_reason}"
                    )
            # A player may have fewer than 10 verified appearances in the checked
            # sources. Missing slots render as N/R; they are never converted to 0.
    venue=data.get("venue_last_10_matches") or []
    if len(venue)!=10:
        raise SystemExit(f"Report blocked: venue panel has {len(venue)}/10 verified matches.")
    venue_keys=[]
    for record in venue[:10]:
        if not all(record.get(k) for k in ("date","teams","score","result","venue","source","format","gender")) or str(record.get("date")) >= target_date or not secure_source(record):
            raise SystemExit("Report blocked: venue match record is missing a required sourced field, HTTPS provenance, or predates no target fixture.")
        if str(record.get("format") or "").upper() not in {"T20","T20I","IT20"} or not venue_gender_matches(record, target_gender):
            raise SystemExit("Report blocked: venue sample must contain explicitly fixture-gender T20/T20I/IT20 scorecards only.")
        if any(tag in str(record.get("result") or "").casefold() for tag in ("dls","revised target","no result","abandoned","match abandoned")):
            raise SystemExit("Report blocked: venue sample contains a DLS, no-result or abandoned match.")
        key=venue_match_key(record)
        if key is None:
            raise SystemExit("Report blocked: venue scoreline cannot be parsed into two innings totals.")
        venue_keys.append(key)
    if len(set(venue_keys))!=10:
        raise SystemExit("Report blocked: venue last-ten sample contains duplicate fixtures; deduplicate source scorecards before rendering.")
    # Validate successful chase and defence values used in the six-metric venue panel.
    chase_values=[]
    defence_values=[]
    for record in venue[:10]:
        score_parts=re.split(r"\s+vs\s+",str(record.get("score") or ""),maxsplit=1,flags=re.I)
        team_parts=re.split(r"\s+vs\s+",str(record.get("teams") or ""),maxsplit=1,flags=re.I)
        if len(score_parts)!=2 or len(team_parts)!=2:
            raise SystemExit("Report blocked: venue scoreline/team labels cannot be parsed for venue metrics.")
        totals=[]
        for part in score_parts:
            m=re.match(r"\s*(\d+)",part)
            if m: totals.append(int(m.group(1)))
        if len(totals)!=2:
            raise SystemExit("Report blocked: venue innings totals cannot be parsed for venue metrics.")
        result=str(record.get("result") or "")
        winner=result.split(" won by ",1)[0].strip().casefold()
        winner_idx=next((i for i,t in enumerate(team_parts) if t.strip().casefold()==winner),None)
        if winner_idx is not None and "wicket" in result.casefold():
            chase_values.append(totals[winner_idx])
        elif winner_idx is not None and "run" in result.casefold():
            defence_values.append(totals[winner_idx])
    if not chase_values:
        raise SystemExit("Report blocked: venue last-ten sample cannot calculate highest successful chase.")
    if not defence_values:
        raise SystemExit("Report blocked: venue last-ten sample cannot calculate lowest successful defence.")
    ground_ok, ground_reason = validate_ground_stats(venue, data.get("ground_stats") or {})
    if not ground_ok:
        raise SystemExit("Report blocked: " + ground_reason)
    same=data.get("same_ground_last_5") or {}
    same_by_team=same.get("by_team") or {}
    for team in teams:
        name=str(team.get("name") or "")
        records=same_by_team.get(name) or []
        coverage_count=(same.get("coverage_by_team") or {}).get(name)
        coverage_source=same.get("coverage_source_url")
        index = same.get("coverage_index") or {}
        audited_appearances = (index.get("team_appearances_before_fixture") or {}).get(name)
        exhaustive_shortfall = (
            index.get("complete") is True
            and isinstance(audited_appearances, int) and not isinstance(audited_appearances, bool)
            and 1 <= audited_appearances < 5
            and coverage_count == audited_appearances
        )
        required_count = coverage_count if exhaustive_shortfall else 5
        if (same.get("verified") is not True or same.get("coverage_complete") is not True
                or not secure_source({"source": coverage_source})
                or not isinstance(coverage_count, int) or isinstance(coverage_count, bool)
                or coverage_count != required_count or len(records) != required_count):
            raise SystemExit(f"Report blocked: {name} same-ground history coverage is not independently complete ({len(records)}/{coverage_count or 5}).")
        keys=set()
        for record in records[:5]:
            if not all(record.get(k) for k in ("date","teams","score","result","venue","source","format","opponent")) or str(record.get("date"))>=target_date or not secure_source(record):
                raise SystemExit(f"Report blocked: incomplete or unsourced same-ground record for {name}.")
            if str(record.get("format") or "").upper() not in {"T20","T20I","IT20"} or not venue_gender_matches(record, target_gender):
                raise SystemExit(f"Report blocked: {name} same-ground sample must contain explicitly fixture-gender T20/T20I/IT20 records only.")
            if any(tag in str(record.get("result") or "").casefold() for tag in ("dls","revised target","no result","abandoned","match abandoned")):
                raise SystemExit(f"Report blocked: {name} same-ground sample contains a DLS, no-result or abandoned match.")
            if norm_team(record.get("team"))!=norm_team(name) or not norm_team(record.get("opponent")):
                raise SystemExit(f"Report blocked: same-ground record is not bound to {name} and its opponent.")
            if norm_team(str(record.get("venue")).split(",")[0])!=norm_team(str(target_match.get("venue") or "").split(",")[0]):
                raise SystemExit(f"Report blocked: same-ground record for {name} is from another venue.")
            key=(str(record.get("date")), tuple(sorted(norm_team(x) for x in re.split(r"\s+vs\s+",str(record.get("teams") or ""),flags=re.I))))
            if key in keys: raise SystemExit(f"Report blocked: duplicate same-ground fixture for {name}.")
            keys.add(key)
    h2h=data.get("h2h_last_5") or []
    if len(h2h)<5:
        raise SystemExit("Report blocked: head-to-head last-five panel is incomplete.")
    h2h_keys=[]
    for record in h2h[:5]:
        score_nums=[]
        for part in str(record.get("score") or "").split(" vs "):
            match=re.match(r"\s*(\d+)",part)
            if match: score_nums.append(int(match.group(1)))
        sides=tuple(sorted(" ".join(str(side).casefold().split()) for side in str(record.get("teams") or "").split(" vs ")))
        if len(score_nums)!=2 or len(sides)!=2 or not record.get("date") or str(record.get("date")) >= target_date:
            raise SystemExit("Report blocked: H2H record score/date or team labels are unparseable or not pre-match.")
        if set(sides)!=target_sides:
            raise SystemExit("Report blocked: H2H sample contains a fixture other than the exact target-team matchup.")
        h2h_keys.append((str(record.get("date")),sides,tuple(sorted(score_nums))))
    if len(set(h2h_keys))<5:
        raise SystemExit("Report blocked: H2H last-five panel contains duplicate fixtures; five unique sourced meetings are required.")

    # Every left-column section must have its full sample before rendering.
    for team in teams:
        records=(data.get("team_last_5") or {}).get(team.get("name"),[]) or []
        if len(records)<5:
            raise SystemExit(f"Report blocked: {team.get('name')} overall-form panel has {len(records)}/5 matches.")
        form_keys=set()
        for record in records[:5]:
            if not all(record.get(k) for k in ("date","opponent","score","opponent_score","result","source")) or str(record.get("date")) >= target_date or not secure_source(record):
                raise SystemExit(f"Report blocked: incomplete, unsourced, or non-pre-match overall-form record for {team.get('name')}.")
            key=(str(record.get("date")),norm_team(record.get("opponent")))
            if key in form_keys or not key[1] or key[1]==norm_team(team.get("name")):
                raise SystemExit(f"Report blocked: duplicate or invalid opponent in overall-form records for {team.get('name')}.")
            form_keys.add(key)
    for record in h2h[:5]:
        if not all(record.get(k) for k in ("date","teams","score","result","source")) or not secure_source(record):
            raise SystemExit("Report blocked: incomplete head-to-head record or missing HTTPS provenance.")
    print("Research readiness confirmed: official XIs, player histories, venue last 10, same-ground last 5 and head-to-head last 5.")
if __name__=="__main__": main()
