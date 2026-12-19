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
                if key in remote: result[key]=remote[key]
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
        key="|".join(str(match.get(k) or "") for k in ("team_1","team_2","date"))
        data["research_refresh"]={"target_match_key":key,"refreshed_at":datetime.now(timezone.utc).isoformat()}
        DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")

    base_text=git("show","HEAD:data/research.json",capture=True).stdout
    local_text=DATA.read_text(encoding="utf-8")
    if local_text==base_text:
        print("No research-data changes to persist.")
        return
    base=json.loads(base_text)
    local=json.loads(local_text)
    # The reusable report workflow can be called from main while explicitly
    # checking out the active report branch. GITHUB_REF_NAME then names the
    # caller branch, not the checked-out code branch; use the actual checkout.
    branch=git("branch","--show-current",capture=True).stdout.strip()
    if branch != "fix/fail-closed-xi-delivery":
        raise RuntimeError(f"Refusing to persist research on unexpected checkout branch: {branch or 'detached HEAD'}.")
    # Merge against the current workflow branch, never origin/main: main may
    # contain a different fixture and must not overwrite this branch's target_match.
    for attempt in range(1,5):
        try:
            git("fetch","origin",branch)
            break
        except subprocess.CalledProcessError:
            if attempt==4: raise
            delay=attempt*8
            print(f"Git fetch failed (attempt {attempt}/4); retrying in {delay}s.")
            time.sleep(delay)
    remote_ref=f"origin/{branch}"
    remote_text=git("show",f"{remote_ref}:data/research.json",capture=True).stdout
    remote=json.loads(remote_text)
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

    # A human/code commit can land after the first fetch but before this push.
    # Retry by merging JSON against the newest remote branch, then recreate the
    # persistence commit on top of that remote tip. This avoids losing either
    # the collector output or concurrent fixture/code metadata changes.
    merge_base = base
    merge_local = json.loads(DATA.read_text(encoding="utf-8"))
    for push_attempt in range(1, 6):
        try:
            git("push","origin",f"HEAD:refs/heads/{branch}")
            print(f"Persisted sourced research updates to {branch}.")
            return
        except subprocess.CalledProcessError:
            if push_attempt == 5:
                raise
            print(f"Research-data push raced with another branch update (attempt {push_attempt}/5); merging latest remote state.")
            git("fetch","origin",branch)
            remote_text=git("show",f"origin/{branch}:data/research.json",capture=True).stdout
            latest_remote=json.loads(remote_text)
            merged=merge(merge_base,merge_local,latest_remote)
            # Move the worktree and index cleanly to the newest remote tip.
            # A soft reset can leave concurrent workflow-file changes staged;
            # that makes the Actions token attempt to push .github/workflows
            # and fail for lack of the separate workflows permission.
            git("reset","--hard",f"origin/{branch}")
            DATA.write_text(json.dumps(merged,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
            git("add","data/research.json")
            staged=git("diff","--cached","--name-only",capture=True).stdout.splitlines()
            if staged != ["data/research.json"]:
                raise RuntimeError(f"Refusing to persist unexpected staged paths: {staged}")
            check=subprocess.run(["git","diff","--cached","--quiet"])
            if check.returncode==0:
                print("Latest remote branch already contains all merged research changes.")
                return
            if check.returncode not in (0,1):
                raise RuntimeError("Could not inspect merged research changes before retrying push.")
            git("commit","-m","Persist sourced cricket research refresh [skip ci]")
            merge_base=latest_remote
            merge_local=merged

if __name__=="__main__":
    try: main()
    except Exception as exc:
        print("Research data persistence failed: "+str(exc),file=sys.stderr)
        sys.exit(1)
