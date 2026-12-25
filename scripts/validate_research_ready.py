#!/usr/bin/env python3
"""Fail closed unless official XIs, player histories and venue panels are verified."""
import json
import re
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
    return " ".join(str(value or "").casefold().split())


def secure_source(record):
    source=record.get("source_url") or record.get("source")
    return isinstance(source,str) and source.startswith("https://")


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
        if winner_idx == 1:
            chases.append(totals[1])
        elif winner_idx == 0:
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


def derive_ground_stats_display(venue_records):
    """Preserve scorecard wickets notation separately from numeric ground metrics."""
    expected, reason = derive_ground_stats(venue_records)
    if expected is None:
        return None, reason

    def score_parts(value):
        match = re.match(r"\s*(\d+)(?:\s*/\s*(\d+))?", str(value or ""))
        if not match:
            return None
        runs = int(match.group(1))
        label = match.group(1) + ("/" + match.group(2) if match.group(2) is not None else "")
        return runs, label

    completed_scores = []
    chases = []
    defences = []
    for row in venue_records:
        scores = re.split(r"\s+vs\s+", str(row.get("score") or ""), maxsplit=1, flags=re.I)
        teams = re.split(r"\s+vs\s+", str(row.get("teams") or ""), maxsplit=1, flags=re.I)
        if len(scores) != 2 or len(teams) != 2:
            return None, "ground display metrics cannot parse both innings and team labels."
        parsed = [score_parts(part) for part in scores]
        if any(item is None for item in parsed):
            return None, "ground display metrics require two numeric innings totals per scorecard."
        result = str(row.get("result") or "")
        if any(tag in result.casefold() for tag in ("no result", "abandoned", "match abandoned")):
            continue
        completed_scores.extend(parsed)
        winner = result.split(" won by ", 1)[0].strip().casefold()
        winner_idx = next((i for i, team in enumerate(teams) if team.strip().casefold() == winner), None)
        if winner_idx == 1:
            chases.append(parsed[1])
        elif winner_idx == 0:
            defences.append(parsed[0])

    if not completed_scores or not chases or not defences:
        return None, "ground display metrics cannot establish all completed, chase and defence scores."
    return {
        "highest_innings": max(completed_scores, key=lambda item: item[0])[1],
        "lowest_completed_innings": min(completed_scores, key=lambda item: item[0])[1],
        "highest_successful_chase": max(chases, key=lambda item: item[0])[1],
        "lowest_successful_defence": min(defences, key=lambda item: item[0])[1],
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
        try:
            actual = float(str(ground_stats.get(key)).replace(",", "").strip())
        except (TypeError, ValueError):
            return False, "ground profile metric " + key + " is not numeric."
        tolerance = 0.01
        if abs(actual - expected_value) > tolerance:
            return False, "ground profile metric " + key + " does not match the verified last-ten scorecards."

    stored_display = ground_stats.get("display")
    if stored_display is not None:
        expected_display, display_reason = derive_ground_stats_display(venue_records)
        if expected_display is None:
            return False, display_reason
        if not isinstance(stored_display, dict):
            return False, "ground profile display fields are not an object."
        for key, expected_value in expected_display.items():
            if stored_display.get(key) != expected_value:
                return False, "ground profile display field " + key + " does not match the verified scorecards."
    return True, ""


def validate_player_history_coverage(player):
    """Require ten verified appearances or a source-audited complete shorter career."""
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

    def valid_audit(items, minimum=2):
        if not isinstance(items,list) or len(items)<minimum:
            return False
        urls=set()
        hosts=set()
        official_hosts={"cricket.com.au","icc-cricket.com"}
        independent_hosts={"espncricinfo.com","cricsheet.org","cricbuzz.com","cricketarchive.com"}
        for item in items:
            if not isinstance(item,dict):
                return False
            url=str(item.get("source_url") or "").strip()
            parsed=urlparse(url)
            host=(parsed.hostname or "").casefold()
            if parsed.scheme!="https" or not host or not str(item.get("source_name") or "").strip() or not str(item.get("finding") or "").strip():
                return False
            urls.add(url)
            hosts.add(host[4:] if host.startswith("www.") else host)
        official=any(host in official_hosts for host in hosts)
        independent=any(host in independent_hosts for host in hosts)
        return len(urls)>=minimum and official and independent

    if len(records)==10:
        if status != "complete_last_10":
            return False, f"{name} has ten records but an inconsistent history status."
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
        if not valid_audit(coverage.get("evidence")):
            return False, f"{name} short-career coverage requires at least two distinct HTTPS source audits."
        if not player.get("history_checked_at") or not player.get("history_sources_checked"):
            return False, f"{name} short-career coverage is missing its source-check timestamp or source list."
        return True, ""

    if status != "no_prior_appearances_confirmed":
        return False, f"{name} has no verified player-history records; the player panel is incomplete."
    evidence=player.get("history_no_appearances_evidence")
    if not valid_audit(evidence):
        return False, f"{name} has no prior appearances without two distinct HTTPS source audits."
    if not player.get("history_checked_at") or not player.get("history_sources_checked"):
        return False, f"{name} has no prior appearances without recorded source checks."
    return True, ""

def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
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
    target_format=str(target_match.get("format") or "T20").upper()
    target_gender=fixture_gender(target_match)
    accepted_formats={"ODI","ODM","T20","T20I","TEST","WODI","WTEST"} if target_gender=="female" else {"ODI","ODM","T20","T20I","TEST"}
    target_format_aliases={"ODI","ODM","WODI"} if target_format in {"ODI","ODM","WODI"} else ({"TEST","WTEST"} if target_format in {"TEST","WTEST"} else {"T20","T20I"})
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
                if record_format not in accepted_formats:
                    raise SystemExit("Report blocked: "+player["name"]+" match "+match_id+" has unsupported format "+(record_format or "unlabelled")+".")
                if record_format not in target_format_aliases and str(record.get("gender") or "").casefold() != target_gender:
                    raise SystemExit("Report blocked: "+player["name"]+" match "+match_id+" has no verified "+target_gender+" gender tag for cross-format history.")
                if match_id in seen_ids:
                    raise SystemExit(f"Report blocked: {player['name']} has duplicate match ID {match_id}.")
                seen_ids.add(match_id)
                if record.get("is_estimated") or record.get("placeholder"):
                    raise SystemExit(f"Report blocked: {player['name']} match {match_id} contains estimated or placeholder data.")
                batting = record.get("batting")
                bowling = record.get("bowling")
                if not (isinstance(batting, dict) and batting and isinstance(bowling, dict) and bowling):
                    raise SystemExit(
                        f"Report blocked: {player['name']} match {match_id} lacks batting/bowling figures or an explicit did-not-bat/did-not-bowl status."
                    )
            # A player may have fewer than 10 verified appearances in the checked
            # sources. Missing slots render as N/R; they are never converted to 0.
    venue=data.get("venue_last_10_matches") or []
    if len(venue)!=10:
        raise SystemExit(f"Report blocked: venue panel has {len(venue)}/10 verified matches.")
    venue_keys=[]
    for record in venue[:10]:
        if not all(record.get(k) for k in ("date","teams","score","result","venue","source")) or str(record.get("date")) >= target_date or not secure_source(record):
            raise SystemExit("Report blocked: venue match record is missing a required sourced field, HTTPS provenance, or predates no target fixture.")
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
    if not same or not same.get("verified") or len(same.get("matches") or [])<5:
        raise SystemExit("Report blocked: same-ground last-five panel is not verified.")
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
    # This panel is the five latest matches at this venue overall, not five
    # appearances by each finalist (which may not have five there). Validate
    # fixture uniqueness and exact-ground identity before accepting the sample.
    same_records=(same.get("matches") or [])[:5]
    same_keys=[]
    target_venue=norm_team(str(target_match.get("venue") or "").split(",")[0])
    for record in same_records:
        if not all(record.get(k) for k in ("date","teams","score","result","venue","source")) or str(record.get("date")) >= target_date or not secure_source(record):
            raise SystemExit("Report blocked: incomplete, unsourced, or non-pre-match same-ground venue record.")
        if norm_team(str(record.get("venue") or "").split(",")[0]) != target_venue:
            raise SystemExit("Report blocked: same-ground last-five sample contains a different ground.")
        key=venue_match_key(record)
        if key is None:
            raise SystemExit("Report blocked: same-ground scoreline cannot be parsed into two innings totals.")
        same_keys.append(key)
    if len(same_keys)!=5 or len(set(same_keys))!=5:
        raise SystemExit("Report blocked: same-ground last-five sample must contain five unique fixtures.")
    for record in h2h[:5]:
        if not all(record.get(k) for k in ("date","teams","score","result","source")) or not secure_source(record):
            raise SystemExit("Report blocked: incomplete head-to-head record or missing HTTPS provenance.")
    print("Research readiness confirmed: official XIs, player histories, venue last 10, same-ground last 5 and head-to-head last 5.")
if __name__=="__main__": main()
