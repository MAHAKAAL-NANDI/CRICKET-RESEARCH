#!/usr/bin/env python3
"""Persist research.json with a recursive three-way merge against origin/main."""
import json, os, subprocess, sys, tempfile, time
from datetime import datetime, timezone
from pathlib import Path

DATA=Path("data/research.json")

def git(*args, capture=False):
    return subprocess.run(["git",*args],check=True,text=True,capture_output=capture)

def merge(base,local,remote):
    if local==base: return remote
    if remote==base: return local
    if isinstance(local,dict) and isinstance(remote,dict):
        base=base if isinstance(base,dict) else {}
        result={}
        for key in set(base)|set(local)|set(remote):
            if key not in local:
                # A key present in base but deleted locally is an intentional
                # deletion. Preserve a remote-only addition, but do not resurrect
                # stale fixture data when remote still equals the base value.
                if key in remote and key not in base: result[key]=remote[key]
                elif key in remote and key in base and remote[key] != base[key]:
                    result[key]=remote[key]
            elif key not in remote:
                result[key]=local[key]
            else:
                result[key]=merge(base.get(key),local[key],remote[key])
        return result
    return local

def main():
    if os.getenv("REFRESH_NEEDED","").casefold()=="true":
        data=json.loads(DATA.read_text(encoding="utf-8"))
        match=data.get("target_match") or {}
        key="|".join(str(match.get(k) or "") for k in ("team_1","team_2","date","venue","format","cricbuzz_match_id","cricbuzz_match_url"))
        data["research_refresh"]={"target_match_key":key,"refreshed_at":datetime.now(timezone.utc).isoformat()}
        DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")

    base_text=git("show","HEAD:data/research.json",capture=True).stdout
    local_text=DATA.read_text(encoding="utf-8")
    if local_text==base_text:
        print("No research-data changes to persist.")
        return
    base=json.loads(base_text)
    local=json.loads(local_text)
    # GitHub-hosted runners can briefly lose outbound connectivity to
    # github.com; retry the remote refresh before abandoning sourced data.
    for attempt in range(1,5):
        try:
            git("fetch","origin","main")
            break
        except subprocess.CalledProcessError:
            if attempt==4: raise
            delay=attempt*8
            print(f"Git fetch failed (attempt {attempt}/4); retrying in {delay}s.")
            time.sleep(delay)
    # Read the latest main data without moving or resetting the checked-out
    # code branch. Persist research refreshes only to the branch that ran this
    # workflow; never push automatically to main.
    current_branch=os.getenv("GITHUB_HEAD_REF") or os.getenv("GITHUB_REF_NAME") or ""
    if not current_branch or current_branch == "main":
        raise RuntimeError("Refusing automatic research-data push to main; run from an approved non-main branch.")
    remote_text=git("show","origin/main:data/research.json",capture=True).stdout
    remote=json.loads(remote_text)
    merged=merge(base,local,remote)

    # Final fixture-scoped integrity pass AFTER the three-way merge. A remote
    # copy must never reintroduce squads or team-form rows from another match.
    target=merged.get("target_match") or {}
    expected=[str(target.get("team_1") or ""),str(target.get("team_2") or "")]
    fixture_key="|".join(expected+[str(target.get("date") or "")])
    actual=[str(team.get("name") or "") for team in (merged.get("teams") or [])]
    squad=merged.get("squad_source") or {}
    if len(expected)!=2 or not all(expected) or actual!=expected or squad.get("fixture_key")!=fixture_key:
        merged["teams"]=[]
        merged["squad_source"]={
            "status":"unavailable_for_target_fixture",
            "fixture_key":fixture_key,
            "note":"No verified published squad dataset is stored for the current target fixture."
        }
        xi=merged.get("official_playing_xi") or {}
        if xi.get("target_match_key")!=fixture_key:
            merged.pop("official_playing_xi",None)
    form=merged.get("team_last_5")
    if isinstance(form,dict):
        merged["team_last_5"]={name:form[name] for name in expected if name in form}
    same=merged.get("same_ground_last_5")
    if isinstance(same,dict) and isinstance(same.get("by_team"),dict):
        same["by_team"]={name:same["by_team"][name] for name in expected if name in same["by_team"]}
    # Keep only H2H rows that explicitly identify both target sides.
    rows=merged.get("h2h_last_5")
    if isinstance(rows,list):
        wanted={" ".join(name.casefold().split()) for name in expected}
        merged["h2h_last_5"]=[row for row in rows if wanted.issubset({
            " ".join(part.casefold().split())
            for part in str(row.get("teams") or "").split(" vs ")
        })]
    DATA.write_text(json.dumps(merged,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    git("add","data/research.json")
    check=subprocess.run(["git","diff","--cached","--quiet"])
    if check.returncode==0:
        print("No merged research-data changes to commit.")
        return
    if check.returncode not in (0,1):
        raise RuntimeError("Could not inspect staged research-data changes.")
    git("config","user.name","github-actions[bot]")
    git("config","user.email","41898282+github-actions[bot]@users.noreply.github.com")
    git("commit","-m","Persist sourced cricket research refresh [skip ci]")
    git("push","origin",f"HEAD:refs/heads/{current_branch}")
    print(f"Persisted research updates to {current_branch} with conflict-safe merge; main was not modified.")

if __name__=="__main__":
    try: main()
    except Exception as exc:
        print("Research data persistence failed: "+str(exc),file=sys.stderr)
        sys.exit(1)
