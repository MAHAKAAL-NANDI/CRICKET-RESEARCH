#!/usr/bin/env python3
"""Create and verify an integrity manifest embedded in data/research.json.

The digest covers the complete research package with the manifest field removed.
The manifest binds that digest to the exact fixture identity and the mandatory
GOOGLE IT section set. It is an integrity boundary, not a substitute for the
section validators that run before creation and again in setup 2.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "data" / "research.json"
MANIFEST_KEY = "google_it_handoff_manifest"
REQUIRED_SECTIONS = (
    "h2h", "team_form", "venue", "same_ground", "ground_metrics",
    "squads", "player_histories",
)
FIXTURE_FIELDS = ("team_1", "team_2", "competition", "date", "time", "venue", "format", "gender")


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def fixture_identity(data: dict) -> dict:
    match = data.get("target_match") or {}
    identity = {field: str(match.get(field) or "").strip() for field in FIXTURE_FIELDS}
    if not identity["team_1"] or not identity["team_2"] or identity["team_1"].casefold() == identity["team_2"].casefold():
        raise ValueError("target fixture must contain two distinct team names")
    for field in ("competition", "date", "time", "venue", "format"):
        if not identity[field]:
            raise ValueError(f"target fixture is missing {field}")
    return identity


def package_digest(data: dict) -> str:
    payload = dict(data)
    payload.pop(MANIFEST_KEY, None)
    return hashlib.sha256(canonical_json(payload)).hexdigest()


def create(data: dict) -> dict:
    identity = fixture_identity(data)
    manifest = {
        "schema_version": 1,
        "status": "complete_verified_package",
        "fixture_identity": identity,
        "required_sections": list(REQUIRED_SECTIONS),
        "section_status": {section: "COMPLETE" for section in REQUIRED_SECTIONS},
        "package_sha256": package_digest(data),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "integrity_algorithm": "sha256-canonical-json-utf8",
    }
    data[MANIFEST_KEY] = manifest
    return data


def verify(data: dict) -> None:
    manifest = data.get(MANIFEST_KEY)
    if not isinstance(manifest, dict):
        raise ValueError("handoff manifest is missing")
    if manifest.get("schema_version") != 1 or manifest.get("status") != "complete_verified_package":
        raise ValueError("handoff manifest schema or status is invalid")
    if manifest.get("integrity_algorithm") != "sha256-canonical-json-utf8":
        raise ValueError("unsupported handoff integrity algorithm")
    if manifest.get("required_sections") != list(REQUIRED_SECTIONS):
        raise ValueError("handoff manifest required-section list does not match this validator")
    expected_status = {section: "COMPLETE" for section in REQUIRED_SECTIONS}
    if manifest.get("section_status") != expected_status:
        raise ValueError("handoff manifest contains incomplete or unknown section statuses")
    identity = fixture_identity(data)
    if manifest.get("fixture_identity") != identity:
        raise ValueError("handoff manifest fixture identity does not match research package")
    expected_digest = package_digest(data)
    if manifest.get("package_sha256") != expected_digest:
        raise ValueError("research package SHA-256 does not match the handoff manifest")
    created_at = str(manifest.get("created_at") or "")
    try:
        created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        if created.tzinfo is None:
            raise ValueError("timestamp has no timezone")
    except ValueError as exc:
        raise ValueError("handoff manifest timestamp is missing, malformed or timezone-naive") from exc
    age_seconds = (datetime.now(timezone.utc) - created.astimezone(timezone.utc)).total_seconds()
    if age_seconds < -300 or age_seconds > 24 * 60 * 60:
        raise ValueError("handoff manifest is from the future or older than the 24-hour handoff window")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true", help="verify rather than create the manifest")
    args = parser.parse_args()
    try:
        data = json.loads(RESEARCH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("research package root must be an object")
        if args.verify:
            verify(data)
            print("GOOGLE IT handoff manifest verified: fixture identity, seven section gates and package SHA-256 match.")
        else:
            create(data)
            RESEARCH.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            verify(data)
            print("GOOGLE IT complete-package manifest created and independently re-verified.")
        return 0
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"GOOGLE IT handoff manifest rejected: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
