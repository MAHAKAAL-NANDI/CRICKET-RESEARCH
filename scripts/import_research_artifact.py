#!/usr/bin/env python3
"""Import and validate the exact-fixture research artifact from an upstream job."""
from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path

IDENTITY_KEYS = ("team_1", "team_2", "date", "venue", "format")
REQUIRED_ARTIFACTS = (
    "data/fixture.json",
    "data/research.json",
    "output/section_research_status.json",
)


def fixture_identity(document: dict) -> tuple[str, ...]:
    match = document.get("target_match") or {}
    return tuple(" ".join(str(match.get(key) or "").split()).casefold()
                 for key in IDENTITY_KEYS)


def import_research_artifact(
    artifact_dir: Path,
    expected_fixture_path: Path,
    destination_root: Path = Path("."),
) -> dict:
    artifact_dir = Path(artifact_dir)
    expected_fixture_path = Path(expected_fixture_path)
    destination_root = Path(destination_root)

    missing = [name for name in REQUIRED_ARTIFACTS
               if not (artifact_dir / name).is_file()]
    if missing:
        raise ValueError("Research artifact is missing required files: " + ", ".join(missing))

    expected = json.loads(expected_fixture_path.read_text(encoding="utf-8"))
    artifact_fixture = json.loads((artifact_dir / "data/fixture.json").read_text(encoding="utf-8"))
    research = json.loads((artifact_dir / "data/research.json").read_text(encoding="utf-8"))
    expected_identity = fixture_identity(expected)
    artifact_identity = fixture_identity(artifact_fixture)
    research_identity = fixture_identity(research)

    if not all(expected_identity):
        raise ValueError("Staged fixture identity is incomplete.")
    if artifact_identity != expected_identity:
        raise ValueError(
            "Research artifact fixture mismatch: expected "
            + repr(expected_identity) + ", received " + repr(artifact_identity)
        )
    if research_identity != expected_identity:
        raise ValueError(
            "Research data fixture mismatch: expected "
            + repr(expected_identity) + ", received " + repr(research_identity)
        )

    status = json.loads(
        (artifact_dir / "output/section_research_status.json").read_text(encoding="utf-8")
    )
    copied = []
    candidate_files = (
        "data/fixture.json",
        "data/research.json",
        "output/source_hub.json",
        "output/section_research_status.json",
        "output/venue_last10_stats.json",
        "output/cricket_match_analysis.png",
        "output/cricket_research_report.xlsx",
    )
    for relative in candidate_files:
        source = artifact_dir / relative
        if not source.is_file():
            continue
        destination = destination_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        copied.append(relative)

    result = {
        "imported": True,
        "complete": status.get("complete") is True,
        "target_match": " | ".join(expected_identity),
        "copied_files": copied,
    }
    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as handle:
            handle.write("imported=true\n")
            handle.write("complete=" + ("true" if result["complete"] else "false") + "\n")
    print("Imported verified research artifact for " + result["target_match"])
    print("SECTION_AUDIT_COMPLETE=" + ("true" if result["complete"] else "false"))
    print("COPIED_FILES=" + ", ".join(copied))
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifact-dir", default=".research-artifact")
    parser.add_argument("--expected-fixture", default="data/fixture.json")
    parser.add_argument("--destination-root", default=".")
    args = parser.parse_args()
    try:
        import_research_artifact(
            Path(args.artifact_dir), Path(args.expected_fixture), Path(args.destination_root)
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise SystemExit("Research artifact import blocked: " + str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
