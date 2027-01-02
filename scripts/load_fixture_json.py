#!/usr/bin/env python3
"""Apply data/fixture.json while preserving research for the same active fixture."""
import json, os, re, tempfile
from pathlib import Path
from datetime import datetime, timezone
ROOT=Path(__file__).resolve().parents[1]
try:
    from scripts.update_player_history_ledger import fixture_key
except ModuleNotFoundError:
    from update_player_history_ledger import fixture_key
FIXTURE=ROOT/"data"/"fixture.json"
DATA=ROOT/"data"/"research.json"
def norm(value): return re.sub(r"[^a-z0-9]+","",str(value or "").casefold())
def player_record(name,prior=None,role_info=None):
    row=dict(prior or {}); row["name"]=name
    role_info=role_info or {"role":"Unverified","verified":False}
    row["role"]=role_info["role"]; row["role_verified"]=role_info["verified"]
    row["role_category"]=role_info.get("role_category")
    row["role_source_url"]=role_info.get("role_source_url")
    row["role_source_name"]=role_info.get("role_source_name")
    row["role_verified_at"]=role_info.get("role_verified_at")
    row.setdefault("batting",{}); row.setdefault("bowling",{})
    row.setdefault("recent_matches",[]); row.setdefault("history_required_records",10)
    return row
def main():
    fixture=json.loads(FIXTURE.read_text(encoding="utf-8")); target=fixture.get("target_match") or {}
    names=[str(target.get("team_1") or "").strip(),str(target.get("team_2") or "").strip()]
    date=str(target.get("date") or "").strip(); time=str(target.get("time") or "").strip(); venue=str(target.get("venue") or "").strip()
    squads=fixture.get("squads") or {}; source=str(fixture.get("squad_source") or "").strip(); squad_sources=fixture.get("squad_sources") or {}
    if not all(names) or names[0]==names[1] or not date or not time or not venue: raise SystemExit("Fixture loader: target_match is missing team/date/time/venue fields.")
    if not source.startswith("https://"): raise SystemExit("Fixture loader: squad_source must be an HTTPS source URL.")
    nzc_match_id=str(target.get("nzc_match_id") or "").strip()
    nzc_live_source=(source.startswith("https://scoring.nzc.nz/match/") and bool(nzc_match_id)
                     and source.rstrip("/").endswith(nzc_match_id)
                     and fixture.get("squad_source_status")=="pending_exact_fixture_published_squad")
    team_sources={team:str(squad_sources.get(team) or source).strip() for team in names}
    if any(not value.startswith("https://") for value in team_sources.values()): raise SystemExit("Fixture loader: each team squad source must be HTTPS.")
    key="|".join([names[0],names[1],date]); squad_names={}
    data=json.loads(DATA.read_text(encoding="utf-8"))
    for name in names:
        roster=[str(x).strip() for x in squads.get(name,[]) if str(x).strip()]
        if len(roster)<11 or len(roster)!=len(set(x.casefold() for x in roster)):
            if not (nzc_live_source and not roster):
                raise SystemExit(f"Fixture loader: {name} needs at least 11 unique published squad names.")
        squad_names[name]=roster
    try:
        from fetch_match_squads import build_role_info
    except ModuleNotFoundError:
        from scripts.fetch_match_squads import build_role_info
    role_config=fixture.get("player_roles") or {}; role_maps={}
    for team in names:
        role_maps[team]={}
        for role,players in (role_config.get(team) or {}).items():
            if isinstance(players,dict):
                entries=[{"name":player_name,**(metadata if isinstance(metadata,dict) else {})}
                         for player_name,metadata in players.items()]
            elif isinstance(players,list):
                entries=players
            else:
                entries=[]
            for entry in entries:
                metadata=entry if isinstance(entry,dict) else {}
                player_name=str(metadata.get("name") or entry or "").strip()
                if not player_name: continue
                role_maps[team][norm(player_name)]=build_role_info(role,metadata)
    old_match=data.get("target_match") or {}
    old_key="|".join(str(old_match.get(k) or "") for k in ("team_1","team_2","date"))
    # Teams and date alone are not a unique fixture identity (double-headers,
    # neutral venues and rescheduled matches can share them). Preserve research
    # only when the venue and, when both are known, provider fixture ID also match.
    old_identity=fixture_key({"target_match":old_match})
    new_identity=fixture_key({"target_match":target})
    same_fixture=(old_identity==new_identity and all(old_identity.split("|")))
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
            "icc_match_url":str(target.get("icc_match_url") or ""), "nzc_match_id":nzc_match_id, "nzc_match_url":source if nzc_live_source else "",
            "sources":list(dict.fromkeys([source]+list(team_sources.values())+list(target.get("sources") or [])+([str(target.get("icc_match_url")).strip()] if str(target.get("icc_match_url") or "").strip() else [])))}
        # Import a fixture XI only if the payload itself passes the strict
        # official-XI validator. A pending placeholder must never erase an
        # already verified XI persisted in research.json on a staging rerun.
        saved_research_xi=data.get("official_playing_xi")
        data["official_playing_xi"]=fixture_xi
        try:
            from xi_validation import validate_official_xi
            fixture_xi_confirmed=validate_official_xi(data)[0]
        except Exception:
            fixture_xi_confirmed=False
        if not fixture_xi_confirmed:
            data["official_playing_xi"]=saved_research_xi
    prior_teams={str(team.get("name") or ""):team for team in (data.get("teams") or [])}; prior_xi=data.get("official_playing_xi") or {}
    # Apply the selected fixture identity before validating any persisted XI.
    # A stored "confirmed" label is not proof: source, timestamp, fixture key
    # and both exact 11-player lists must still validate for this fixture.
    data["target_match"]={"team_1":names[0],"team_2":names[1],"date":date,"time":time,"venue":venue,
        "format":str(target.get("format") or "T20"),"competition":str(target.get("competition") or ""),
        "cricbuzz_match_id":str(target.get("cricbuzz_match_id") or ""),"cricbuzz_match_url":str(target.get("cricbuzz_match_url") or ""),
        "bcci_match_id":str(target.get("bcci_match_id") or ""),"bcci_match_url":str(target.get("bcci_match_url") or ""),
        "icc_match_url":str(target.get("icc_match_url") or ""),
        "nzc_match_id":nzc_match_id, "nzc_match_url":source if nzc_live_source else "",
        "sources":list(dict.fromkeys([source]+list(team_sources.values())+list(target.get("sources") or [])+([str(target.get("icc_match_url")).strip()] if str(target.get("icc_match_url") or "").strip() else [])))}
    try:
        from xi_validation import validate_official_xi
        xi_confirmed=(same_fixture or fixture_identity_matches) and bool(validate_official_xi(data)[0])
    except Exception:
        xi_confirmed=False
    if not xi_confirmed and str((data.get("official_playing_xi") or {}).get("status") or "").casefold()=="confirmed":
        data["official_playing_xi"]={"status":"unconfirmed","target_match_key":key,"source":None,"announced_at":None,"teams":{},
            "retrieval_provider":"Stored XI failed revalidation for the selected fixture; awaiting independently verified official XI"}
    # Candidate XIs are discovery-only and must never survive a fixture load.
    data.pop("official_playing_xi_candidate",None)
    if same_fixture:
        prior_squad=data.get("squad_source") or {}
        data["squad_source"]={**prior_squad,"status":"official_playing_xi" if xi_confirmed else "published_match_squads","fixture_key":key,"source":source,
            "checked_at":prior_squad.get("checked_at") or datetime.now(timezone.utc).isoformat(),"sources":team_sources,
            "note":"Verified XI for this exact fixture; squad extras removed." if xi_confirmed else "Published match squads for this exact fixture; preview only, not the official playing XI."}
        team_records=[]
        for name in names:
            prior_players={norm(p.get("name")):p for p in (prior_teams.get(name) or {}).get("players",[]) if p.get("name")}
            roster=[str(n).strip() for n in (prior_xi.get("teams") or {}).get(name,[])] if xi_confirmed else squad_names[name]
            if xi_confirmed and (len(roster)!=11 or len({norm(n) for n in roster})!=11): raise SystemExit(f"Fixture loader: confirmed XI for {name} is not exactly 11 unique names.")
            merged=[player_record(n,prior_players.get(norm(n)),role_maps[name].get(norm(n))) for n in roster]
            # Keep exactly the currently configured published squad. Never append
            # players from an older snapshot: that silently reintroduces omitted,
            # injured or replaced players into the current fixture.
            team_records.append({"name":name,"players":merged,"squad_source":team_sources[name]})
        data["teams"]=team_records
    else:
        data["teams"]=[]
        for name in names:
            roster=[str(n).strip() for n in (prior_xi.get("teams") or {}).get(name,[])] if xi_confirmed else squad_names[name]
            if xi_confirmed and (len(roster)!=11 or len({norm(n) for n in roster})!=11):
                raise SystemExit(f"Fixture loader: confirmed XI for {name} is not exactly 11 unique names.")
            data["teams"].append({"name":name,"players":[player_record(player,None,role_maps[name].get(norm(player))) for player in roster]})
        data["squad_source"]={"status":"official_playing_xi" if xi_confirmed else ("pending_published_squad_fetch" if nzc_live_source else "published_match_squads"),"fixture_key":key,"source":source,"checked_at":datetime.now(timezone.utc).isoformat(),"sources":team_sources,
            "note":"Verified XI for this exact fixture; squad extras removed." if xi_confirmed else ("Official NZC match-centre refresh will populate the published player pools next; no player names are assumed." if nzc_live_source else "Published match squads for this exact fixture; preview only, not the official playing XI.")}
        for field in ("h2h_last_5","venue_last_10_matches","team_last_5","same_ground_last_5","ground_stats"):
            data[field]=[] if field in ("h2h_last_5","venue_last_10_matches") else ({} if field in ("team_last_5","ground_stats") else {"verified":False,"matches":[]})
        if not xi_confirmed:
            data["official_playing_xi"]={"status":"unconfirmed","target_match_key":key,"source":None,"announced_at":None,"teams":{},"retrieval_provider":"Awaiting independently verified official XI"}
        data["live_state"]={"dismissed_players":[],"last_updated":None,"source":"","match_id":""}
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
            "player_history_ledger","google_player_history_checked_at","google_player_history_updated_count","google_player_history_failures",
            "ground_data_note","h2h_last_5_source","h2h_source","team_last_5_source","cricket_australia_venue_source","cricket_australia_h2h_source"):
            data.pop(field,None)
        for field in ("image_delivery","image_preview_delivery","prematch_alert","report_delivery"): data.pop(field,None)
        data["selected_fixture"]={"fixture_key":key,"fixture_id":key.replace("|","-"),"source":source,"source_urls":[source],"checked_at":datetime.now(timezone.utc).isoformat()}
    payload=json.dumps(data,indent=2,ensure_ascii=False)+"\n"
    temporary_path=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=DATA.parent,
                prefix=f".{DATA.name}.",suffix=".tmp",delete=False) as temporary:
            temporary.write(payload)
            temporary.flush()
            os.fsync(temporary.fileno())
            temporary_path=Path(temporary.name)
        os.replace(temporary_path,DATA)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()
    counts=[len(team["players"]) for team in data.get("teams",[])]
    msg="Verified XI retained and squad extras trimmed." if xi_confirmed else ("Research and XI preserved for unchanged fixture; XI remains subject to verification." if same_fixture else "New fixture initialized; old fixture caches cleared.")
    print(f"Fixture loaded: {names[0]} vs {names[1]} | {venue} | {date} {time}; {counts[0]}/{counts[1]} player rows. "+msg)
if __name__=="__main__": main()
