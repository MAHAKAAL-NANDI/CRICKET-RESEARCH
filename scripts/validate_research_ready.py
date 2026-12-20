#!/usr/bin/env python3
"""Fail closed unless official XIs, player histories and venue panels are verified."""
import json
import re
from pathlib import Path
from xi_validation import validate_official_xi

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
    # Research completeness is independent of delivery timing. A completed
    # scorecard/XI can be validated after kickoff; the Telegram delivery gate
    # separately decides whether to create a new page or edit an existing one.
    xi_verified, xi_reason = validate_official_xi(data)
    if not xi_verified:
        raise SystemExit("Report blocked: official playing XI is not verified for this exact fixture. " + xi_reason)
    target_match=data.get("target_match") or {}
    target_format=str(target_match.get("format") or "T20").upper()
    target_gender="female" if "women" in str(target_match.get("team_1") or "").casefold() else "male"
    accepted_formats={"ODI","T20","T20I","TEST","WODI","WTEST"} if target_gender=="female" else {"ODI","T20","T20I","TEST"}
    target_format_aliases={"ODI","WODI"} if target_format in {"ODI","WODI"} else ({"TEST","WTEST"} if target_format in {"TEST","WTEST"} else {"T20","T20I"})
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
            elif history_status and history_status != "complete_last_10":
                raise SystemExit(f"Report blocked: {player['name']} has 10 records but an inconsistent history status.")
            records=player.get("recent_matches") or []
            if len(records)!=required:
                raise SystemExit(f"Report blocked: {player['name']} has {len(records)} sourced recent records; {required} are required by the player-history target.")
            seen_ids=set()
            for idx,record in enumerate(records):
                match_id=str(record.get("match_id") or "").strip()
                record_format=str(record.get("format") or "").upper()
                source=record.get("source_url") or record.get("source")
                if not match_id or not record.get("date") or not source or not str(source).startswith("https://"):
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
    # Every displayed section must carry a section-level source map; a populated\n    # record list alone is not proof of provenance or cross-source verification.\n    source_map=data.get("research_source_map") or {}\n    required_sections=("h2h_last_5","overall_form_team_1_last_5","overall_form_team_2_last_5","venue_last_10_matches","same_ground_last_5","player_histories","published_squads","official_playing_xi")\n    if not isinstance(source_map,dict) or not source_map:\n        raise SystemExit("Report blocked: research_source_map is empty; section-level source provenance is required.")\n    for section in required_sections:\n        entry=source_map.get(section)\n        if not entry:\n            raise SystemExit(f"Report blocked: {section} has no section-level source mapping.")\n        sources=entry.get("sources") if isinstance(entry,dict) else None\n        if not sources or not isinstance(sources,list) or not any(str(src).startswith("https://") for src in sources):\n            raise SystemExit(f"Report blocked: {section} source mapping lacks HTTPS source URLs.")\n\n    venue=data.get("venue_last_10_matches") or []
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
    # This panel is the five latest matches at this venue overall, not five
    # appearances by each finalist (which may not have five there).
    for record in (same.get("matches") or [])[:5]:
        if not all(record.get(k) for k in ("date","teams","score","result","venue","source")):
            raise SystemExit("Report blocked: incomplete same-ground venue match record.")
    for record in h2h[:5]:
        if not all(record.get(k) for k in ("date","teams","score","result","source")):
            raise SystemExit("Report blocked: incomplete head-to-head record.")
    print("Research readiness confirmed: official XIs, player histories, venue last 10, same-ground last 5 and head-to-head last 5.")
if __name__=="__main__": main()
