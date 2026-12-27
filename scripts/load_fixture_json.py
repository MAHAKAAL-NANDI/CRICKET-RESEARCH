#!/usr/bin/env python3
"""Apply data/fixture.json while preserving research for the same active fixture."""
import json, re
from pathlib import Path
from datetime import datetime, timezone
ROOT=Path(__file__).resolve().parents[1]
FIXTURE=ROOT/"data"/"fixture.json"
DATA=ROOT/"data"/"research.json"
def norm(value): return re.sub(r"[^a-z0-9]+","",str(value or "").casefold())
def player_record(name,prior=None,role_info=None):
    row=dict(prior or {}); row["name"]=name
    role_info=role_info or {"role":"Unverified","verified":False}
    row["role"]=role_info["role"]; row["role_verified"]=role_info["verified"]
    row.setdefault("batting",{}); row.setdefault("bowling",{})
    row.setdefault("recent_matches",[]); row.setdefault("history_required_records",10)
    return row
def main():
    fixture=json.loads(FIXTURE.read_text(encoding="utf-8")); target=fixture.get("target_match") or {}
    names=[str(target.get("team_1") or "").strip(),str(target.get("team_2") or "").strip()]
    date=str(target.get("date") or "").strip(); time=str(target.get("time") or "").strip(); venue=str(target.get("venue") or "").strip()
    squads=fixture.get("squads") or {}; source=str(fixture.get("squad_source") or target.get("cricbuzz_squad_url") or "").strip(); squad_sources=fixture.get("squad_sources") or {}
    if not all(names) or names[0]==names[1] or not date or not time or not venue: raise SystemExit("Fixture loader: target_match is missing team/date/time/venue fields.")
    if source and not source.startswith("https://"): raise SystemExit("Fixture loader: squad_source must be an HTTPS source URL when supplied.")
    team_sources={team:str(squad_sources.get(team) or source).strip() for team in names}
    if any(value and not value.startswith("https://") for value in team_sources.values()): raise SystemExit("Fixture loader: each supplied team squad source must be HTTPS.")
    key="|".join([names[0],names[1],date]); squad_names={}
    data=json.loads(DATA.read_text(encoding="utf-8"))
    for name in names:
        roster=[str(x).strip() for x in squads.get(name,[]) if str(x).strip()]
        valid_roster=(len(roster)>=11 and len(roster)==len(set(x.casefold() for x in roster)) and bool(team_sources[name]))
        squad_names[name]=roster if valid_roster else []
    squad_complete=all(squad_names[name] for name in names)
    target_format=str(target.get("format") or "T20").upper()
    target_gender=str(target.get("gender") or target.get("match_gender") or "").casefold()
    labels=" ".join(names+[str(target.get("competition") or "")]).casefold()
    if not target_gender:
        target_gender="female" if any(token in labels for token in ("women","woman","female","girls")) else "male"
    full_squad_research=("T20" in target_format and target_gender in {"male","men","mens","men's"})
    role_config=fixture.get("player_roles") or {}; role_maps={}
    for team in names:
        role_maps[team]={}
        for role,players in (role_config.get(team) or {}).items():
            for player in players:
                role_maps[team][norm(player)]={"role":role,"verified":role!="Unverified"}
    old_match=data.get("target_match") or {}
    old_key="|".join(str(old_match.get(k) or "") for k in ("team_1","team_2","date"))
    # Teams and date alone are not a unique fixture identity (double-headers,
    # neutral venues and rescheduled matches can share them). Preserve research
    # only when the venue and, when both are known, provider fixture ID also match.
    same_fixture=(old_key==key and norm(old_match.get("venue"))==norm(venue))
    old_match_id=str(old_match.get("cricbuzz_match_id") or "").strip()
    new_match_id=str(target.get("cricbuzz_match_id") or "").strip()
    if old_match_id and new_match_id and old_match_id != new_match_id:
        same_fixture=False
    fixture_xi=fixture.get("official_playing_xi") or {}
    # A team/date key is not sufficient to import a saved XI. Accept it only
    # when it is already bound to the unchanged research fixture, or when the
    # XI payload explicitly carries the selected venue and provider match ID.
    fixture_xi_venue=norm(fixture_xi.get("target_match_venue"))
    fixture_xi_match_id=str(fixture_xi.get("target_match_id") or "").strip()
    fixture_identity_matches=(
        fixture_xi.get("target_match_key")==key
        and (
            same_fixture
            or (
                fixture_xi_venue==norm(venue)
                and bool(new_match_id)
                and fixture_xi_match_id==new_match_id
            )
        )
    )
    if fixture_identity_matches:
        data["target_match"]={"team_1":names[0],"team_2":names[1],"date":date,"time":time,"venue":venue,
            "format":str(target.get("format") or "T20"),"competition":str(target.get("competition") or ""),
            "cricbuzz_match_id":new_match_id,"cricbuzz_match_url":str(target.get("cricbuzz_match_url") or ""),
            "bcci_match_id":str(target.get("bcci_match_id") or ""), "bcci_match_url":str(target.get("bcci_match_url") or ""),
            "icc_match_url":str(target.get("icc_match_url") or ""),
            "sources":list(dict.fromkeys([value for value in [source]+list(team_sources.values())+list(target.get("sources") or [])+([str(target.get("icc_match_url")).strip()] if str(target.get("icc_match_url") or "").strip() else []) if value]))}
        data["official_playing_xi"]=fixture_xi
    prior_teams={str(team.get("name") or ""):team for team in (data.get("teams") or [])}; prior_xi=data.get("official_playing_xi") or {}
    try:
        from xi_validation import validate_official_xi
        xi_confirmed=(same_fixture or fixture_identity_matches) and validate_official_xi(data)[0]
    except Exception:
        xi_confirmed=False
    data["target_match"]={"team_1":names[0],"team_2":names[1],"date":date,"time":time,"venue":venue,
        "format":str(target.get("format") or "T20"),"competition":str(target.get("competition") or ""),
        "cricbuzz_match_id":str(target.get("cricbuzz_match_id") or ""),"cricbuzz_match_url":str(target.get("cricbuzz_match_url") or ""),
        "bcci_match_id":str(target.get("bcci_match_id") or ""),"bcci_match_url":str(target.get("bcci_match_url") or ""),
        "icc_match_url":str(target.get("icc_match_url") or ""),
        "sources":list(dict.fromkeys([value for value in [source]+list(team_sources.values())+list(target.get("sources") or [])+([str(target.get("icc_match_url")).strip()] if str(target.get("icc_match_url") or "").strip() else []) if value]))}
    if same_fixture:
        prior_squad=data.get("squad_source") or {}
        same_squad_status=("official_playing_xi" if xi_confirmed and not full_squad_research else ("published_match_squads" if squad_complete else "pending"))
        data["squad_source"]={**prior_squad,"status":same_squad_status,"fixture_key":key,"source":source,
            "checked_at":prior_squad.get("checked_at") or datetime.now(timezone.utc).isoformat(),"sources":team_sources,
            "note":("Verified XI for this exact fixture." if xi_confirmed and not full_squad_research else ("Published match squads for this exact fixture." if squad_complete else "Published squad source is incomplete; other research sections continue independently."))}
        team_records=[]
        for name in names:
            prior_players={norm(p.get("name")):p for p in (prior_teams.get(name) or {}).get("players",[]) if p.get("name")}
            if xi_confirmed and not full_squad_research:
                roster=[str(n).strip() for n in (prior_xi.get("teams") or {}).get(name,[])]
            elif squad_names[name]:
                roster=squad_names[name]
            else:
                roster=[str(p.get("name") or "").strip() for p in (prior_teams.get(name) or {}).get("players",[]) if p.get("name")]
            if xi_confirmed and not full_squad_research and (len(roster)!=11 or len({norm(n) for n in roster})!=11): raise SystemExit(f"Fixture loader: confirmed XI for {name} is not exactly 11 unique names.")
            merged=[player_record(n,prior_players.get(norm(n)),role_maps[name].get(norm(n))) for n in roster]
            if not xi_confirmed:
                existing={norm(p.get("name")) for p in merged}
                merged.extend(player_record(str(p.get("name") or "").strip(),p,role_maps[name].get(norm(p.get("name")))) for p in (prior_teams.get(name) or {}).get("players",[]) if p.get("name") and norm(p.get("name")) not in existing)
            team_records.append({"name":name,"players":merged,"squad_source":team_sources[name]})
        data["teams"]=team_records
    else:
        data["teams"]=[]
        for name in names:
            if xi_confirmed and not full_squad_research:
                roster=[str(n).strip() for n in (prior_xi.get("teams") or {}).get(name,[])]
            else:
                roster=squad_names[name]
            if xi_confirmed and not full_squad_research and (len(roster)!=11 or len({norm(n) for n in roster})!=11):
                raise SystemExit(f"Fixture loader: confirmed XI for {name} is not exactly 11 unique names.")
            data["teams"].append({"name":name,"players":[player_record(player,None,role_maps[name].get(norm(player))) for player in roster]})
        squad_status=("official_playing_xi" if xi_confirmed and not full_squad_research else ("published_match_squads" if squad_complete else "pending"))
        data["squad_source"]={"status":squad_status,"fixture_key":key,"source":source,"checked_at":datetime.now(timezone.utc).isoformat(),"sources":team_sources,
            "note":("Verified XI for this exact fixture." if xi_confirmed and not full_squad_research else ("Published match squads for this exact fixture." if squad_complete else "Published squad source is incomplete; other research sections continue independently."))}
        for field in ("h2h_last_5","venue_last_10_matches","team_last_5","same_ground_last_5","ground_stats"):
            data[field]=[] if field in ("h2h_last_5","venue_last_10_matches") else ({} if field in ("team_last_5","ground_stats") else {"verified":False,"matches":[]})
        if not xi_confirmed:
            data["official_playing_xi"]={"status":"unconfirmed","target_match_key":key,"source":None,"announced_at":None,"teams":{},"retrieval_provider":"Awaiting independently verified official XI"}
        data.pop("official_playing_xi_candidate",None); data["live_state"]={"dismissed_players":[],"last_updated":None,"source":"","match_id":""}
        data["research_refresh"]={"target_match_key":"","refreshed_at":""}
        for field in ("espncricinfo_direct_checked_at","espncricinfo_direct_version","tigzig_odi_checked_at","tigzig_odi_version","cricsheet_archives_checked",
            "cricsheet_history_checked_at","cricsheet_history_version","cricsheet_history_target_key","cricket_australia_player_history_checked_at",
            "cricket_australia_player_history_version","cricket_australia_player_history_target_key","cricket_australia_player_history_fixtures_checked",
            "cricket_australia_venue_checked_at","cricket_australia_h2h_checked_at","cricket_australia_team_form_checked_at","fenstats_venue_checked_at",
            "fenstats_venue_version","team_last_5_checked_at","h2h_last_5_checked_at","same_ground_last_5_checked_at","sections_refreshed_at","sections_refresh_source","player_history_sources",
            "cricket_australia_team_form_errors","cricket_australia_player_history_any_records","cricket_australia_player_history_scope","cricket_australia_player_history_status",
            "cricket_australia_venue_records_found","cricket_australia_h2h_records_found","cricket_australia_h2h_candidates","cricket_australia_h2h_scorecards_found",
            "cricket_australia_h2h_failures","fenstats_venue_status","espncricinfo_direct_failures","espncricinfo_direct_success_count","tigzig_odi_records_added",
            "same_ground_last_5_status","same_ground_last_5_source","same_ground_last_5_note","venue_last_10_source","venue_last_10_dedup_note",
            "ground_data_note","h2h_last_5_source","h2h_source","team_last_5_source","cricket_australia_venue_source","cricket_australia_h2h_source"):
            data.pop(field,None)
        for field in ("image_delivery","image_preview_delivery","prematch_alert","report_delivery"): data.pop(field,None)
        data["selected_fixture"]={"fixture_key":key,"fixture_id":key.replace("|","-"),"source":source,"source_urls":[value for value in [source]+list(target.get("sources") or []) if value],"checked_at":datetime.now(timezone.utc).isoformat()}
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    counts=[len(team["players"]) for team in data.get("teams",[])]
    msg="Verified XI retained and squad extras trimmed." if xi_confirmed else ("Research and XI preserved for unchanged fixture; XI remains subject to verification." if same_fixture else "New fixture initialized; old fixture caches cleared.")
    print(f"Fixture loaded: {names[0]} vs {names[1]} | {venue} | {date} {time}; {counts[0]}/{counts[1]} player rows. "+msg)
if __name__=="__main__": main()
