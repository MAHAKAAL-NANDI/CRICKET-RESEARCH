#!/usr/bin/env python3
"""Two independent match slots sharing scripts that read data/fixture.json."""
import os
import shutil
import sys
from pathlib import Path

DIRS = {"1": Path("data"), "2": Path("data/match2")}


def slot_dir(slot=None):
    slot = slot or os.getenv("MATCH_SLOT") or "1"
    if slot not in DIRS:
        raise SystemExit("MATCH_SLOT must be 1 or 2.")
    return DIRS[slot]


def stage(slot=None):
    """Stage a slot into the legacy data/ paths; return False if no fixture."""
    folder = slot_dir(slot)
    if not (folder / "fixture.json").is_file():
        return False
    if folder != DIRS["1"]:
        shutil.copyfile(folder / "fixture.json", "data/fixture.json")
        research = folder / "research.json"
        text = research.read_text(encoding="utf-8") if research.is_file() else "{}\n"
        Path("data/research.json").write_text(text, encoding="utf-8")
    return True


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "path":
        print((slot_dir() / "research.json").as_posix())
    elif command == "stage":
        active = "true" if stage() else "false"
        print("active=" + active)
        if os.getenv("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
                out.write("active=" + active + "\n")
    else:
        raise SystemExit("Usage: match_slot.py stage|path")
