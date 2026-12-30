#!/usr/bin/env python3
"""Select only fixture slots whose scheduled kickoff is still in the future."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

try:
    from fixture_time import parse_fixture_kickoff
except ModuleNotFoundError:
    from scripts.fixture_time import parse_fixture_kickoff

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATHS = {
    "1": ROOT / "data" / "fixture.json",
    "2": ROOT / "data" / "match2" / "fixture.json",
}


def select_research_slots(now=None, requested_slot=None, fixture_paths=None):
    """Return a manual slot, or all configured fixtures not yet started."""
    paths = fixture_paths or FIXTURE_PATHS
    if requested_slot:
        slot = str(requested_slot).strip()
        if slot not in FIXTURE_PATHS:
            raise ValueError("slot must be 1 or 2")
        path = paths.get(slot)
        if path is None or not Path(path).is_file():
            return []
        try:
            fixture = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return []
        if not isinstance(fixture, dict) or not isinstance(fixture.get("target_match"), dict):
            return []
        return [slot]

    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    selected = []
    for slot in ("1", "2"):
        path = paths.get(slot)
        if path is None:
            continue
        try:
            fixture = json.loads(Path(path).read_text(encoding="utf-8"))
            kickoff = parse_fixture_kickoff(fixture.get("target_match") or {})
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            continue
        if kickoff.astimezone(timezone.utc) > now.astimezone(timezone.utc):
            selected.append(slot)
    return selected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--slot", default="", help="Explicit slot for manual dispatch (1 or 2)")
    args = parser.parse_args()
    slots = select_research_slots(requested_slot=args.slot or None)
    print("slots=" + json.dumps(slots, separators=(",", ":")))


if __name__ == "__main__":
    main()
