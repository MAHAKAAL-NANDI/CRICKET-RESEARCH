#!/usr/bin/env python3
"""Persist research.json to main without replacing the active workflow checkout."""
import json, os, subprocess, sys, tempfile, time
from datetime import datetime, timezone
from pathlib import Path

DATA = Path("data/research.json")

def git(*args, cwd=None, capture=False):
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, text=True, capture_output=capture
    )

def merge(base, local, remote):
    if local == base:
        return remote
    if remote == base:
        return local
    if isinstance(local, dict) and isinstance(remote, dict):
        base = base if isinstance(base, dict) else {}
        result = {}
        for key in set(base) | set(local) | set(remote):
            if key not in local:
                if key in remote:
                    result[key] = remote[key]
            elif key not in remote:
                result[key] = local[key]
            else:
                result[key] = merge(base.get(key), local[key], remote[key])
        return result
    return local

def main():
    if os.getenv("REFRESH_NEEDED", "").casefold() == "true":
        data = json.loads(DATA.read_text(encoding="utf-8"))
        match = data.get("target_match") or {}
        key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
        data["research_refresh"] = {
            "target_match_key": key,
            "refreshed_at": datetime.now(timezone.utc).isoformat(),
        }
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    base_text = git("show", "HEAD:data/research.json", capture=True).stdout
    local_text = DATA.read_text(encoding="utf-8")
    if local_text == base_text:
        print("No research-data changes to persist.")
        return

    base = json.loads(base_text)
    local = json.loads(local_text)
    for attempt in range(1, 5):
        try:
            git("fetch", "origin", "main")
            break
        except subprocess.CalledProcessError:
            if attempt == 4:
                raise
            delay = attempt * 8
            print(f"Git fetch failed (attempt {attempt}/4); retrying in {delay}s.")
            time.sleep(delay)

    # Work on main in a separate worktree. Never reset the active checkout:
    # later pipeline steps must continue using the code from the PR branch.
    with tempfile.TemporaryDirectory(prefix="cricket-main-") as tmp:
        worktree = Path(tmp) / "main"
        git("worktree", "add", "--detach", str(worktree), "origin/main")
        try:
            remote_path = worktree / DATA
            remote = json.loads(remote_path.read_text(encoding="utf-8"))
            merged = merge(base, local, remote)
            merged_text = json.dumps(merged, indent=2, ensure_ascii=False) + "\n"
            if merged_text == remote_path.read_text(encoding="utf-8"):
                print("No merged research-data changes to commit.")
                return
            remote_path.write_text(merged_text, encoding="utf-8")
            git("add", "data/research.json", cwd=worktree)
            git("config", "user.name", "github-actions[bot]", cwd=worktree)
            git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com", cwd=worktree)
            git("commit", "-m", "Persist sourced cricket research refresh [skip ci]", cwd=worktree)
            git("push", "origin", "HEAD:main", cwd=worktree)
            print("Persisted research updates to main in an isolated worktree; active pipeline checkout unchanged.")
        finally:
            git("worktree", "remove", "--force", str(worktree))

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Research data persistence failed: " + str(exc), file=sys.stderr)
        sys.exit(1)
