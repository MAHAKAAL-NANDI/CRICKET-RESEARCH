#!/usr/bin/env python3
"""Persist research.json to the dedicated data-state branch, never to a code branch."""
import json, os, shutil, subprocess, sys, tempfile, time
from datetime import datetime, timezone
from pathlib import Path

DATA=Path("data/research.json")

def git(*args, capture=False, cwd=None):
    return subprocess.run(["git",*args],cwd=cwd,check=True,text=True,capture_output=capture)

def merge(base,local,remote):
    if local==base: return remote
    if remote==base: return local
    if isinstance(local,dict) and isinstance(remote,dict):
        base=base if isinstance(base,dict) else {}
        result={}
        for key in set(base)|set(local)|set(remote):
            if key not in local:
                if key in remote and key not in base: result[key]=remote[key]
                elif key in remote and key in base and remote[key] != base[key]:
                    result[key]=remote[key]
            elif key not in remote:
                result[key]=local[key]
            else:
                result[key]=merge(base.get(key),local[key],remote[key])
        return result
    return local

def fetch_state():
    for attempt in range(1,5):
        try:
            git("fetch","origin","data-state")
            return
        except subprocess.CalledProcessError:
            if attempt==4: raise
            delay=attempt*8
            print(f"data-state fetch failed (attempt {attempt}/4); retrying in {delay}s.")
            time.sleep(delay)

def main():
    if os.getenv("REFRESH_NEEDED","").casefold()=="true":
        data=json.loads(DATA.read_text(encoding="utf-8"))
        match=data.get("target_match") or {}
        key="|".join(str(match.get(k) or "") for k in ("team_1","team_2","date","venue","format","cricbuzz_match_id","cricbuzz_match_url"))
        data["research_refresh"]={"target_match_key":key,"refreshed_at":datetime.now(timezone.utc).isoformat()}
        DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\\n",encoding="utf-8")

    base_path=Path(os.getenv("RESEARCH_BASE_FILE") or (Path(os.getenv("RUNNER_TEMP","/tmp"))/"research-base.json"))
    if not base_path.is_file():
        raise RuntimeError(f"Persistent-state baseline is missing: {base_path}")
    base=json.loads(base_path.read_text(encoding="utf-8"))
    local=json.loads(DATA.read_text(encoding="utf-8"))
    fetch_state()
    remote=json.loads(git("show","origin/data-state:data/research.json",capture=True).stdout)
    merged=merge(base,local,remote)

    # Final fixture-scoped integrity pass after the three-way merge.
    target=merged.get("target_match") or {}
    expected=[str(target.get("team_1") or ""),str(target.get("team_2") or "")]
    fixture_key="|".join(expected+[str(target.get("date") or "")])
    actual=[str(team.get("name") or "") for team in (merged.get("teams") or [])]
    squad=merged.get("squad_source") or {}
    if len(expected)!=2 or not all(expected) or actual!=expected or squad.get("fixture_key")!=fixture_key:
        merged["teams"]=[]
        merged["squad_source"]={"status":"unavailable_for_target_fixture","fixture_key":fixture_key,
            "note":"No verified published squad dataset is stored for the current target fixture."}
        xi=merged.get("official_playing_xi") or {}
        if xi.get("target_match_key")!=fixture_key:
            merged.pop("official_playing_xi",None)
    form=merged.get("team_last_5")
    if isinstance(form,dict):
        merged["team_last_5"]={name:form[name] for name in expected if name in form}
    same=merged.get("same_ground_last_5")
    if isinstance(same,dict) and isinstance(same.get("by_team"),dict):
        same["by_team"]={name:same["by_team"][name] for name in expected if name in same["by_team"]}
    rows=merged.get("h2h_last_5")
    if isinstance(rows,list):
        wanted={" ".join(name.casefold().split()) for name in expected}
        merged["h2h_last_5"]=[row for row in rows if wanted.issubset({
            " ".join(part.casefold().split()) for part in str(row.get("teams") or "").split(" vs ")
        })]
    serialized=json.dumps(merged,indent=2,ensure_ascii=False)+"\\n"
    if serialized==json.dumps(remote,indent=2,ensure_ascii=False)+"\\n":
        print("No research-data changes to persist.")
        return
    DATA.write_text(serialized,encoding="utf-8")

    # Commit the data file in an isolated worktree based on data-state. This
    # prevents code-branch commits from entering the runtime-data history.
    worktree=Path(tempfile.mkdtemp(prefix="cricket-data-state-"))
    try:
        git("worktree","add","--detach",str(worktree),"origin/data-state")
        destination=worktree/"data"/"research.json"
        destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(DATA,destination)
        git("add","data/research.json",cwd=worktree)
        check=subprocess.run(["git","diff","--cached","--quiet"],cwd=worktree)
        if check.returncode==0:
            print("No merged research-data changes to commit.")
            return
        if check.returncode!=1:
            raise RuntimeError("Could not inspect staged data-state changes.")
        git("config","user.name","github-actions[bot]",cwd=worktree)
        git("config","user.email","41898282+github-actions[bot]@users.noreply.github.com",cwd=worktree)
        git("commit","-m","Persist sourced cricket research refresh [skip ci]",cwd=worktree)
        git("push","origin","HEAD:refs/heads/data-state",cwd=worktree)
        print("Persisted research updates to data-state; main and code branches were not modified.")
    finally:
        subprocess.run(["git","worktree","remove","--force",str(worktree)],check=False)
        shutil.rmtree(worktree,ignore_errors=True)

if __name__=="__main__":
    try: main()
    except Exception as exc:
        print("Research data persistence failed: "+str(exc),file=sys.stderr)
        sys.exit(1)
