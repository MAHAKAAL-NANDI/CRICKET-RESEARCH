#!/usr/bin/env python3
"""Calculate venue profile from the exact latest-10 venue sample in research.json."""
import json
import re
from pathlib import Path

try:
    from validate_research_ready import derive_ground_stats
except ModuleNotFoundError:
    from scripts.validate_research_ready import derive_ground_stats

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"
OUT = Path(__file__).resolve().parents[1] / "output" / "venue_last10_stats.json"
SCORE_RE = re.compile(r"^\s*(\d+)(?:/\d+)?(?:\s*\(\s*\d+(?:\.\d)?\s*\))?\s*$")


def score_value(value):
    match = SCORE_RE.match(str(value or ""))
    return int(match.group(1)) if match else None


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    sample = data.get("venue_last_10_matches", [])[:10]
    if len(sample) != 10:
        raise SystemExit(f"Need exactly 10 completed venue records; found {len(sample)}.")

    metrics, reason = derive_ground_stats(sample)
    if metrics is None:
        raise SystemExit("Verified venue sample cannot produce all required ground metrics: " + reason)

    # Keep the canonical metrics beside the records consumed by both validators.
    # This prevents stale/provider-specific strings from overriding calculations.
    data["ground_stats"] = metrics
    data["ground_stats"]["sample_description"] = (
        "10 most recent completed matches at target venue, any teams, before target match"
    )
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
