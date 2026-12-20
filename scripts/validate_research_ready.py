#!/usr/bin/env python3
"""Fail closed unless official XIs, player histories and venue panels are verified."""
import json
import os
import re
from pathlib import Path

DATA=Path("data/research.json")

def norm_team(value):
    value=str(value or "").strip()
    if re.search(r"\s+women$",""+value,flags=re.I):
        return " ".join(value.casefold().split())
    value=re.sub(r"\s+men$","",value,flags=re.I)
    return " ".join(value.casefold().split())

def venue_match_key(record):
    """Stable fixture key across provider labels, IDs, and innings order."""
    date=str(record.get("date") or "")
    scores=[]
    for part in str(record.get("score") or "").split(" vs "):
        match=re.match(r"\s*(\d+)",part)
        if match: scores.append(int(match.group(1)))
    if not date or len(scores)!=2: return None
    return date,tuple(sorted(scores))


def validate(require_official_xi=True):
    data=json.loads(DATA.read_text(encoding="utf-8"))
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from xi_validation import validate_official_xi
    match=data.get("target_match") or {}
    try:
        now = datetime.now(ZoneInfo("Asia/Kolkata"))
        kickoff_text = str(match.get("time") or "").strip().split()[0]
        kickoff = datetime.strptime(str(match.get("date") or "") + " " + kickoff_text, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("Asia/Kolkata"))
    except (ValueError, IndexError):
        raise SystemExit("Report blocked: fixture date/time cannot be verified.")
    if now >= kickoff:
        live_refresh = os.getenv("ALLOW_LIVE_REFRESH", "").casefold() == "true"
        key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
        receipts = [data.get("image_delivery") or {}, data.get("image_preview_delivery") or {}]
        existing_page = any(
            receipt.get("target_match_key") == key
            and bool(receipt.get("sent_at"))
            and isinstance(receipt.get("telegram_message_id"), int)
            and not isinstance(receipt.get("telegram_message_id"), bool)
            and receipt.get("telegram_message_id") > 0
            for receipt in receipts
        )
        if not live_refresh or not existing_page:
            raise SystemExit("Report blocked: kickoff has passed; live refresh requires an existing Telegram page for this exact fixture.")
    xi_verified, xi_reason = validate_official_xi(data)
    xi=data.get("official_playing_xi") or {}
    xi_teams=xi.get("teams") or {}
    teams=data.get("teams",[])
    if len(teams)!=2: raise SystemExit("Report blocked: exactly two teams are required.")
    if require_official_xi:
        if not xi_verified:
            raise SystemExit("Report blocked: official playing XI is not verified for this exact fixture. " + xi_reason)
    else:
        squad=data.get("squad_source") or {}
        fixture_key="|".join(str(match.get(k) or "") for k in ("team_1","team_2","date"))
        source=str(squad.get("source") or "")
        roster_urls=match.get("ilt20_roster_urls") or []
        roster_map=match.get("ilt20_rosters") or {}
        valid_ilt20_roster=(
            "ilt20" in str(match.get("competition") or "").casefold()
            and source=="https://www.ilt20.ae/"
            and "season roster" in str(squad.get("source_name") or "").casefold()
            and len(roster_urls)==2
            and all(str(url).startswith("https://www.ilt20.ae/team/") for url in roster_urls)
            and str(match.get("roster_checked_at_utc") or "").strip()
            and all(11 <= len(roster_map.get(team) or []) <= 30 for team in (match.get("team_1"),match.get("team_2")))
        )
        valid_source=source.startswith("https://www.cricket.com.au/") or valid_ilt20_roster
        if squad.get("fixture_key")!=fixture_key or squad.get("status") not in ("published_squad","published_match_squads") or not valid_source:
            raise SystemExit("Squad preview blocked: an exact-fixture first-party published squad source is required.")
    for team in teams:
        name=team.get("name","")
        players=[p for p in team.get("players",[]) if str(p.get("name","")).strip()]
        names=[str(p["name"]).strip().casefold() for p in players]
        if len(set(names))!=len(names):
            raise SystemExit(f"Report blocked: {name} has duplicate player names.")
        if not require_official_xi and valid_ilt20_roster:
            expected_roster={str(x).strip().casefold() for x in (roster_map.get(name) or [])}
            if expected_roster != set(names):
                raise SystemExit(f"Squad preview blocked: {name} does not exactly match the retrieved official season roster.")
        if require_official_xi:
            if len(players)!=11:
                raise SystemExit(f"Report blocked: {name} has {len(players)} named players; exactly 11 official XI members are required.")
            declared=[str(n).strip().casefold() for n in xi_teams.get(name,[])]
            if len(declared)!=11 or set(declared)!=set(names):
                raise SystemExit(f"Report blocked: {name} does not match the confirmed official XI.")
        elif not 11<=len(players)<=30:
            raise SystemExit(f"Squad preview blocked: {name} has {len(players)} names; 11–30 published squad members are required.")
        for player in players:
            # Use the collector's explicit per-player target rather than demanding
            # fabricated career totals. The source collector may lower the 10-match
            # target only after recording which sources were checked and the
            # player's verified coverage status.
            required_raw=player.get("history_required_records",10)
            try:
                required=int(required_raw)
            except (TypeError,ValueError):
                raise SystemExit(f"Report blocked: invalid history_required_records for {player['name']}.")
            if required<0 or required>10:
                raise SystemExit(f"Report blocked: history_required_records for {player['name']} must be between 0 and 10.")
            history_status=str(player.get("history_status") or "")
            if required < 10:
                if history_status not in ("partial_verified_history","no_verified_records_in_checked_sources"):
                    raise SystemExit(f"Report blocked: {player['name']} has a reduced history target without an explicit coverage status.")
                if not player.get("history_checked_at") or not player.get("history_sources_checked"):
                    raise SystemExit(f"Report blocked: {player['name']} has a reduced history target without recorded source checks.")
                if required == 0 and (
                    player.get("history_search_complete") is not True
                    or not player.get("history_search_scope")
                    or data.get("cricket_australia_player_history_any_records") is not True
                ):
                    raise SystemExit(f"Report blocked: {player['name']} has no appearances but the source search was not demonstrably complete.")
            elif history_status and history_status != "complete_last_10":
                raise SystemExit(f"Report blocked: {player['name']} has 10 records but an inconsistent history status.")
            records=player.get("recent_matches") or []
            if len(records)!=required:
                raise SystemExit(f"Report blocked: {player['name']} has {len(records)} sourced T20 records; {required} are required by the player-history target.")
            seen_ids=set()
            for idx,record in enumerate(records):
                match_id=str(record.get("match_id") or "").strip()
                record_format=str(record.get("format") or "").upper()
                source=record.get("source_url") or record.get("source")
                if not match_id or not record.get("date") or not source or not (str(source).startswith("https://apiv2.cricket.com.au/") or str(source).startswith("https://cricsheet.org/")):
                    raise SystemExit(f"Report blocked: {player['name']} match[{idx}] is missing approved publisher provenance, match ID or date.")
                if record_format not in ("T20","T20I"):
                    raise SystemExit(f"Report blocked: {player['name']} match {match_id} is not explicitly identified as T20/T20I.")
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
    if match.get("cricket_australia_fixture_id") and data.get("venue_last_10_source") != "Cricket Australia official venue fixtures and scorecards":
        raise SystemExit("Report blocked: current venue panel has not been refreshed from official Cricket Australia scorecards.")
    if len(venue)!=10:
        raise SystemExit(f"Report blocked: venue panel has {len(venue)}/10 verified matches.")
    venue_keys=[]
    for record in venue[:10]:
        if not all(record.get(k) for k in ("date","teams","score","result","venue","source","match_id")):
            raise SystemExit("Report blocked: venue match record is missing a required sourced field.")
        if norm_team(str(record.get("venue")).split(",")[0]) != norm_team(str(match.get("venue") or "").split(",")[0]):
            raise SystemExit("Report blocked: venue last-ten sample includes a different ground.")
        if not str(record.get("source") or "").startswith("https://"):
            raise SystemExit("Report blocked: venue match record is missing HTTPS provenance.")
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
        winner_idx=next((i for i,t in enumerate(team_parts) if norm_team(t)==norm_team(winner)),None)
        if winner_idx is not None and "wicket" in result.casefold():
            chase_values.append(totals[winner_idx])
        elif winner_idx is not None and "run" in result.casefold():
            defence_values.append(totals[winner_idx])
    if not chase_values:
        raise SystemExit("Report blocked: venue last-ten sample cannot calculate highest successful chase.")
    if not defence_values:
        raise SystemExit("Report blocked: venue last-ten sample cannot calculate lowest successful defence.")
    venue_stats=((data.get("ground_stats") or {}).get("venue_last_10") or {})
    if venue_stats.get("sample_count")!=10:
        raise SystemExit("Report blocked: six ground metrics are not calculated from exactly ten verified venue matches.")
    for field in ("average_first_innings","average_second_innings","highest_innings_score","lowest_innings_score","highest_successful_chase","lowest_successful_defence"):
        if venue_stats.get(field) is None:
            raise SystemExit("Report blocked: ground metric is missing: "+field+".")
    same=data.get("same_ground_last_5") or {}
    if match.get("cricket_australia_fixture_id") and same.get("source") != "Cricket Australia official match-centre scorecards":
        raise SystemExit("Report blocked: same-ground panel has not been refreshed from official Cricket Australia scorecards.")
    if not same or not same.get("verified") or len(same.get("matches") or [])<5:
        raise SystemExit("Report blocked: same-ground last-five panel is not verified.")
    for record in (same.get("matches") or [])[:5]:
        if not all(record.get(k) for k in ("date","teams","score","result","venue","source","match_id")) or not str(record.get("source") or "").startswith("https://"):
            raise SystemExit("Report blocked: same-ground match record is missing required sourced fields.")
        if norm_team(str(record.get("venue")).split(",")[0]) != norm_team(str(match.get("venue") or "").split(",")[0]):
            raise SystemExit("Report blocked: same-ground last-five panel includes a different venue.")
    for team in teams:
        team_name=str(team.get("name") or "")
        target_women=bool(re.search(r"\s+women$",team_name,flags=re.I))
        team_ground_rows=(same.get("by_team") or {}).get(team_name,[]) or []
        coverage_counts=same.get("by_team_match_counts") or {}
        if same.get("by_team_checked") is not True or team_name not in coverage_counts:
            raise SystemExit("Report blocked: official same-ground appearance coverage is not verified for "+team_name+".")
        if int(coverage_counts.get(team_name,-1)) != len(team_ground_rows) or len(team_ground_rows)>5:
            raise SystemExit("Report blocked: same-ground appearance count does not match sourced rows for "+team_name+".")
        for record in team_ground_rows[:5]:
            if not all(record.get(k) for k in ("date","opponent","score","opponent_score","result","source")):
                raise SystemExit("Report blocked: same-ground team record is missing required sourced fields.")
            if not str(record.get("source") or "").startswith(("https://apiv2.cricket.com.au/","https://cricsheet.org/","https://fenstats.in/")):
                raise SystemExit("Report blocked: same-ground team record is not from an approved scorecard publisher.")
            opponent=str(record.get("opponent") or "")
            opponent_women=bool(re.search(r"\s+women$",opponent,flags=re.I))
            if re.search(r"\s+(?:men|women)$",opponent,flags=re.I) and target_women!=opponent_women:
                raise SystemExit("Report blocked: same-ground panel mixes men's and women's competitions.")
    h2h=data.get("h2h_last_5") or []
    if match.get("cricket_australia_fixture_id") and data.get("h2h_last_5_source") != "Cricket Australia official team fixture feeds and scorecards":
        raise SystemExit("Report blocked: exact-team H2H has not been refreshed from official Cricket Australia scorecards.")
    if len(h2h)<5:
        raise SystemExit("Report blocked: head-to-head last-five panel is incomplete.")
    h2h_keys=[]
    for record in h2h[:5]:
        score_nums=[]
        for part in str(record.get("score") or "").split(" vs "):
            score_match=re.match(r"\s*(\d+)",part)
            if score_match: score_nums.append(int(score_match.group(1)))
        sides=tuple(sorted(norm_team(side) for side in str(record.get("teams") or "").split(" vs ")))
        expected_sides=tuple(sorted(norm_team(match.get(k)) for k in ("team_1","team_2")))
        if len(score_nums)!=2 or len(sides)!=2 or not record.get("date"):
            raise SystemExit("Report blocked: H2H record score or team labels are unparseable.")
        if str(record.get("date")) >= str(match.get("date") or ""):
            raise SystemExit("Report blocked: H2H sample contains a match on or after the target fixture date.")
        if not str(record.get("source") or "").startswith(("https://apiv2.cricket.com.au/","https://cricsheet.org/","https://www.ilt20.ae/match-center/season5/","https://www.cricbuzz.com/live-cricket-scorecard/")):
            raise SystemExit("Report blocked: H2H source is not an approved scorecard/archive publisher.")
        if sides!=expected_sides:
            raise SystemExit("Report blocked: H2H sample contains a fixture not involving the exact target teams.")
        if not str(record.get("source") or "").startswith("https://"):
            raise SystemExit("Report blocked: H2H record is missing HTTPS provenance.")
        h2h_keys.append((str(record.get("date")),sides,tuple(sorted(score_nums))))
    if len(set(h2h_keys))<5:
        raise SystemExit("Report blocked: H2H last-five panel contains duplicate fixtures; five unique sourced meetings are required.")

    # Every left-column section must have its full sample before rendering.
    if match.get("cricket_australia_fixture_id"):
        if data.get("team_last_5_source") != "Cricket Australia official team fixture feeds and scorecards":
            raise SystemExit("Report blocked: current fixture's overall-form data has not been refreshed from official team scorecards.")
        counts=data.get("cricket_australia_team_form_counts") or {}
        if any(int(counts.get(str(team.get("name") or ""),0))<5 for team in teams):
            raise SystemExit("Report blocked: official team-form collector did not verify five matches for each target team.")
    for team in teams:
        records=(data.get("team_last_5") or {}).get(team.get("name"),[]) or []
        if len(records)<5:
            raise SystemExit(f"Report blocked: {team.get('name')} overall-form panel has {len(records)}/5 matches.")
        for record in records[:5]:
            if not all(record.get(k) for k in ("date","opponent","score","opponent_score","result","source","match_id")):
                raise SystemExit(f"Report blocked: incomplete overall-form record for {team.get('name')}.")
            if str(record.get("date")) >= str(match.get("date") or ""):
                raise SystemExit(f"Report blocked: overall-form for {team.get('name')} contains a match on or after the target fixture date.")
            if match.get("cricket_australia_fixture_id") and not str(record.get("source") or "").startswith("https://apiv2.cricket.com.au/"):
                raise SystemExit(f"Report blocked: overall-form for {team.get('name')} is not from official Cricket Australia scorecards.")
    for record in h2h[:5]:
        if not all(record.get(k) for k in ("date","teams","score","result","source","match_id")):
            raise SystemExit("Report blocked: incomplete head-to-head record.")
    if require_official_xi:
        print("Research readiness confirmed: official XIs, player histories, venue last 10, same-ground last 5 and head-to-head last 5.")
    else:
        print("Squad-preview research readiness confirmed: exact published squads, player histories, venue last 10, same-ground last 5 and head-to-head last 5.")
def main():
    validate(require_official_xi=True)
if __name__=="__main__": main()
