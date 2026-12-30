#!/usr/bin/env python3
"""Persist one match slot with a conflict-safe merge against origin/main."""
import json, os, re, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path
from match_slot import slot_dir
try:
    from persistence_guard import require_current_head
except ModuleNotFoundError:
    from scripts.persistence_guard import require_current_head

DATA = Path("data/research.json")


def git(*args, capture=False):
    return subprocess.run(["git", *args], check=True, text=True, capture_output=capture)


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


def fixture_key(path):
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    match = payload.get("target_match") or {}
    parts = [str(match.get(k) or "").strip() for k in ("team_1", "team_2", "date")]
    return "|".join(parts) if all(parts) else None


def require_fixture_identity(folder, expected_key):
    actual_key = fixture_key(folder / "fixture.json")
    if not expected_key or actual_key != expected_key:
        raise RuntimeError(
            "Refusing match-data persistence/cleanup: selected fixture identity changed "
            f"(expected={expected_key!r}, current={actual_key!r})."
        )


def publish(folder, target, base, local, unchanged, cleaned, expected_key):
    fixture = folder / "fixture.json"
    require_fixture_identity(folder, expected_key)
    if cleaned:
        fixture.unlink(missing_ok=True)
        if folder == DATA.parent:
            DATA.write_text("{}\n", encoding="utf-8")
        else:
            target.unlink(missing_ok=True)
        paths = [fixture.as_posix(), target.as_posix()]
        message = "Delete completed match data [skip ci]"
    else:
        if not fixture.is_file():
            print("This match was removed from main; nothing written back.")
            return False
        remote = json.loads(target.read_text(encoding="utf-8")) if target.is_file() else {}
        merged = remote if unchanged else merge(base, local, remote)
        # Venue metrics are a deterministic derivative of the canonical last-ten
        # scorecards. Recompute after the conflict-safe merge so an older remote
        # snapshot or a concurrent collector cannot silently erase the six values.
        venue_rows = merged.get("venue_last_10_matches") or []
        # Some independent match slots may hold only a fixture marker or test
        # payload before research collection has populated venue scorecards.
        # Preserve those records unchanged; once a venue sample exists, never
        # persist it without all six metrics derived from that exact sample.
        if not cleaned and venue_rows:
            try:
                from scripts.validate_research_ready import derive_ground_stats
            except ModuleNotFoundError:
                # Executed as "python scripts/persist_research_data.py": in that
                # mode scripts/ is sys.path[0], so import the sibling module.
                from validate_research_ready import derive_ground_stats
            metrics, reason = derive_ground_stats(venue_rows)
            if metrics is None:
                # Keep collected research; readiness validators still block delivery.
                print("::warning::Ground metrics not saved: " + reason)
                merged["ground_stats"] = {}
            else:
                metrics["sample_description"] = (
                    "10 most recent completed matches at target venue, any teams, before target match"
                )
                merged["ground_stats"] = metrics
        text = json.dumps(merged, indent=2, ensure_ascii=False) + "\n"
        DATA.write_text(text, encoding="utf-8")
        if unchanged:
            print("No research-data changes to persist; checkout aligned with origin/main.")
            return False
        target.write_text(text, encoding="utf-8")
        paths = [target.as_posix()]
        message = "Persist sourced cricket research refresh [skip ci]"
    known = [p for p in paths if Path(p).exists() or git("ls-files", "--", p, capture=True).stdout]
    if known:
        git("add", "-A", "--", *known)
    check = subprocess.run(["git", "diff", "--cached", "--quiet"])
    if check.returncode == 0:
        print("No merged research-data changes to commit.")
        return False
    if check.returncode != 1:
        raise RuntimeError("Could not inspect staged research-data changes.")
    git("config", "user.name", "github-actions[bot]")
    git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    git("commit", "-m", message)
    return True


def main():
    # Capture the commit this workflow run began from before any local refresh
    # metadata is written. A stale run must not replace newer mainline research.
    run_start_sha = git("rev-parse", "HEAD", capture=True).stdout.strip()
    if os.getenv("REFRESH_NEEDED", "").casefold() == "true":
        data = json.loads(DATA.read_text(encoding="utf-8"))
        match = data.get("target_match") or {}
        key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
        data["research_refresh"] = {"target_match_key": key, "refreshed_at": datetime.now(timezone.utc).isoformat()}
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    folder = slot_dir()
    target = folder / "research.json"
    cleaned = os.getenv("MATCH_CLEANED", "").casefold() == "true"
    shown = subprocess.run(["git", "show", f"HEAD:{target.as_posix()}"], text=True, capture_output=True)
    base_text = shown.stdout if shown.returncode == 0 else "{}\n"
    local_text = DATA.read_text(encoding="utf-8")
    base = json.loads(base_text)
    local = json.loads(local_text)
    # Capture the slot identity before fetching/resetting origin; never let a
    # concurrent fixture replacement redirect a refresh or terminal cleanup.
    local_fixture_key = fixture_key(folder / "fixture.json")
    if not local_fixture_key:
        raise SystemExit("Selected match slot has no valid fixture identity; refusing persistence.")
    local_match = local.get("target_match") or {}
    local_target_key = "|".join(str(local_match.get(k) or "").strip() for k in ("team_1", "team_2", "date"))
    if not cleaned and local_target_key != local_fixture_key:
        raise SystemExit("Research target does not match selected slot fixture; refusing persistence.")
    expected_fixture_key = local_fixture_key
    branch = os.getenv("PERSIST_BRANCH", "main").strip()
    if not re.fullmatch(r"[A-Za-z0-9._/-]+", branch) or branch.startswith("/") or ".." in branch.split("/"):
        raise SystemExit("Invalid PERSIST_BRANCH; refusing to write research data.")
    for attempt in range(1, 5):
        try:
            git("fetch", "origin", branch)
            remote_head = git("rev-parse", "origin/" + branch, capture=True).stdout.strip()
            changed_paths = git(
                "diff", "--name-only", run_start_sha, remote_head, capture=True
            ).stdout.splitlines()
            require_current_head(run_start_sha, remote_head, target.as_posix(), changed_paths)
            git("reset", "--hard", "origin/" + branch)
            require_fixture_identity(folder, expected_fixture_key)
            if publish(folder, target, base, local, local_text == base_text, cleaned, expected_fixture_key):
                git("push", "origin", "HEAD:refs/heads/" + branch)
                print("Persisted research updates with conflict-safe merge.")
            return
        except subprocess.CalledProcessError:
            if attempt == 4:
                raise
            delay = attempt * 8
            print(f"Git sync failed (attempt {attempt}/4); retrying in {delay}s.")
            time.sleep(delay)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Research data persistence failed: " + str(exc), file=sys.stderr)
        sys.exit(1)
