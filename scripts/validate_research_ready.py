#!/usr/bin/env python3
"""Fail closed unless official XIs, player histories and venue panels are verified."""
import json
import re
from pathlib import Path

DATA=Path("data/research.json")

def venue_match_key(record):
    """Stable fixture key across provider labels, IDs, and innings order."""
    date=str(record.get("date") or "")
    scores=[]
    for part in str(record.get("score") or "").split(" vs "):
        match=re.match(r"\s*(\d+)",part)
        if match: scores.append(int(match.group(1)))
    if not date or len(scores)!=2: return None
    return date,tuple(sorted(scores))


def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    xi=data.get("official_playing_xi") or {}
    match=data.get("target_match") or {}
    expected_key="|".join(str(match.get(k) or "") for k in ("team_1","team_2","date"))
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    try:
        now = datetime.now(ZoneInfo("Asia/Kolkata"))
        kickoff_text = str(match.get("time") or "").strip().split()[0]
        kickoff = datetime.strptime(str(match.get("date") or "") + " " + kickoff_text, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("Asia/Kolkata"))
        cutoff_reached = now >= kickoff - timedelta(minutes=10)
    except (ValueError, IndexError):
        raise SystemExit("Report blocked: fixture date/time cannot be verified.")
    xi_verified = (str(xi.get("status","")).casefold()=="confirmed" and bool(xi.get("source"))
                   and bool(xi.get("announced_at")) and xi.get("target_match_key")==expected_key)
    partial_squad_report = cutoff_reached and not xi_verified and now >= kickoff
    if cutoff_reached and not xi_verified and not partial_squad_report:
        raise SystemExit("Report blocked: at the ten-minute cutoff, official XI for this exact fixture with source and announcement time is required.")
    if not cutoff_reached:
        squad_meta = data.get("squad_source") or {}
        if squad_meta.get("status") != "published_squad" or squad_meta.get("fixture_key") != expected_key:
            raise SystemExit("Report blocked: sourced full squads for this exact fixture are required before the ten-minute cutoff.")
    teams=data.get("teams",[])
    if len(teams)!=2: raise SystemExit("Report blocked: exactly two teams are required.")
    if partial_squad_report:
        squad_meta = data.get("squad_source") or {}
        if squad_meta.get("status") != "published_squad" or squad_meta.get("fixture_key") != expected_key or not squad_meta.get("source"):
            raise SystemExit("Partial report blocked: exact-fixture published squad provenance is missing.")
        for team in teams:
            players=[p for p in team.get("players",[]) if str(p.get("name","")).strip()]
            if len(players)<11 or len({str(p["name"]).strip().casefold() for p in players})<11:
                raise SystemExit("Partial report blocked: fewer than 11 distinct squad names.")
        print("PARTIAL REPORT MODE: post-kickoff published squads only; not an official XI.")
        return
    xi_teams=xi.get("teams") or {}
    for team in teams:
        name=team.get("name","")
        players=[p for p in team.get("players",[]) if str(p.get("name","")).strip()]
        if (cutoff_reached and len(players)!=11) or (not cutoff_reached and len(players)<11):
            expectation = "exactly 11" if cutoff_reached else "at least 11 squad members"
            raise SystemExit(f"Report blocked: {name} has {len(players)} named players; {expectation} required.")
        names=[str(p["name"]).strip().casefold() for p in players]
        distinct_count=len(set(names))
        expected_distinct=11 if cutoff_reached else len(players)
        if distinct_count!=expected_distinct: raise SystemExit(f"Report blocked: {name} has duplicate player names ({distinct_count} distinct of {len(players)} named entries).")
        if cutoff_reached:
            declared=[str(n).strip().casefold() for n in xi_teams.get(name,[])]
            if len(declared)!=11 or set(declared)!=set(names):
                raise SystemExit(f"Report blocked: {name} does not match the confirmed official XI.")
        for player in players:
            records=player.get("recent_matches") or []
            # Preserve a verified zero; do not coerce it to the default of ten.
            required=player.get("history_required_records",10)
            try: required=int(required)
            except (TypeError,ValueError): raise SystemExit(f"Report blocked: invalid history requirement for {player['name']}.")
            if not 0<=required<=10: raise SystemExit(f"Report blocked: invalid history requirement for {player['name']}.")
            if len(records)<required:
                raise SystemExit(f"Report blocked: {player['name']} has {len(records)} sourced records; {required} are required.")
            for record in records[:10]:
                if not record.get("date") or not record.get("opponent") or not record.get("source"):
                    raise SystemExit(f"Report blocked: incomplete match metadata for {player['name']}.")
            history_keys={
                (str(record.get("date") or ""), " ".join(str(record.get("opponent") or "").casefold().split()))
                for record in records[:10]
            }
            history_keys.discard(("", ""))
            if len(history_keys)<required:
                raise SystemExit(f"Report blocked: {player['name']} has only {len(history_keys)} unique date/opponent appearances; {required} are required.")
    venue=data.get("venue_last_10_matches") or []
    if len(venue)!=10:
        raise SystemExit(f"Report blocked: venue panel has {len(venue)}/10 verified matches.")
    venue_keys=[]
    for record in venue[:10]:
        if not all(record.get(k) for k in ("date","teams","score","result","venue","source")):
            raise SystemExit("Report blocked: venue match record is missing a required sourced field.")
        key=venue_match_key(record)
        if key is None:
            raise SystemExit("Report blocked: venue scoreline cannot be parsed into two innings totals.")
        venue_keys.append(key)
    if len(set(venue_keys))!=10:
        raise SystemExit("Report blocked: venue last-ten sample contains duplicate fixtures; deduplicate source scorecards before rendering.")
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
        if len(score_nums)!=2 or len(sides)!=2 or not record.get("date"):
            raise SystemExit("Report blocked: H2H record score or team labels are unparseable.")
        h2h_keys.append((str(record.get("date")),sides,tuple(sorted(score_nums))))
    if len(set(h2h_keys))<5:
        raise SystemExit("Report blocked: H2H last-five panel contains duplicate fixtures; five unique sourced meetings are required.")

    # Every left-column section must have its full sample before rendering.
    for team in teams:
        records=(data.get("team_last_5") or {}).get(team.get("name"),[]) or []
        if len(records)<5:
            raise SystemExit(f"Report blocked: {team.get('name')} overall-form panel has {len(records)}/5 matches.")
        for record in records[:5]:
            if not all(record.get(k) for k in ("date","opponent","score","opponent_score","result","source")):
                raise SystemExit(f"Report blocked: incomplete overall-form record for {team.get('name')}.")
    same_by_team=same.get("by_team") or {}
    for team in teams:
        records=same_by_team.get(team.get("name"),[]) or []
        if len(records)<5:
            raise SystemExit(f"Report blocked: {team.get('name')} same-ground panel has {len(records)}/5 matches.")
        for record in records[:5]:
            if not all(record.get(k) for k in ("date","opponent","score","opponent_score","result","source")):
                raise SystemExit(f"Report blocked: incomplete same-ground record for {team.get('name')}.")
    for record in h2h[:5]:
        if not all(record.get(k) for k in ("date","teams","score","result","source")):
            raise SystemExit("Report blocked: incomplete head-to-head record.")
    print("Research readiness confirmed: official XIs, player histories, venue last 10, same-ground last 5 and head-to-head last 5.")
if __name__=="__main__": main()
