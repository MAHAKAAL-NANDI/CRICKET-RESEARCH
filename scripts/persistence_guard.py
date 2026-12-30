"""Guard research persistence against stale mainline checkouts."""
ALLOWED_OTHER_SLOT_DATA_PATHS = {"data/research.json", "data/match2/research.json"}


def require_current_head(run_start_sha, remote_sha, target_path, changed_paths):
    """Permit a stale checkout only when main advanced solely on the other match slot."""
    run_start_sha = str(run_start_sha or "").strip()
    remote_sha = str(remote_sha or "").strip()
    target_path = str(target_path or "").replace("\\", "/").strip()
    changed = {str(path or "").replace("\\", "/").strip() for path in (changed_paths or [])}
    if not run_start_sha or not remote_sha:
        raise RuntimeError("Refusing research persistence without both run-start and remote main SHAs.")
    if run_start_sha == remote_sha:
        return True
    if (target_path in ALLOWED_OTHER_SLOT_DATA_PATHS
            and changed
            and target_path not in changed
            and changed.issubset(ALLOWED_OTHER_SLOT_DATA_PATHS)):
        return True
    raise RuntimeError(
        "Stale research persistence run: main advanced after this run started, "
        "and the changes are not limited to the other match slot's research data. "
        "Refusing to overwrite newer mainline data."
    )
