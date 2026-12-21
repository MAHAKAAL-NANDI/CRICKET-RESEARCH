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
                # Keep only if main added or changed it; otherwise we deleted it.
                if key in remote and (key not in base or remote[key]!=base[key]): result[key]=remote[key]
            elif key not in remote:
                if key not in base or local[key]!=base[key]: result[key]=local[key]
            else:
                result[key]=merge(base.get(key),local[key],remote[key])
        return result
    return local

def main():
    if os.getenv("REFRESH_NEEDED","").casefold()=="true":
        data=json.loads(DATA.read_text(encoding="utf-8"))
        match=data.get("target_match") or {}
        key="|".join(str(match.get(k) or "") for k in ("team_1","team_2","date"))
        if match.get("team_1"):
            data["research_refresh"]={"target_match_key":key,"refreshed_at":datetime.now(timezone.utc).isoformat()}
            DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")

    base_text=git("show","HEAD:data/research.json",capture=True).stdout
    local_text=DATA.read_text(encoding="utf-8")
    base=json.loads(base_text)
    local=json.loads(local_text)
    # Always align the checkout with main, even when there are no local
    # research changes. The later Telegram receipt step also persists to main.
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
    git("reset","--hard","origin/main")
    remote=json.loads(DATA.read_text(encoding="utf-8"))
    if local_text==base_text:
        print("No research-data changes to persist; checkout aligned with origin/main.")
        return
    merged=merge(base,local,remote)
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
    git("push","origin","HEAD:main")
    print("Persisted research updates with conflict-safe merge.")

if __name__=="__main__":
    try: main()
    except Exception as exc:
        print("Research data persistence failed: "+str(exc),file=sys.stderr)
        sys.exit(1)
