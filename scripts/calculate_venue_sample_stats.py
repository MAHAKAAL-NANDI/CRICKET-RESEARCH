#!/usr/bin/env python3
"""Calculate venue profile from the exact latest-10 venue match sample in research.json.

Scores are read as listed (team order corresponds to the two score strings).
The sample must contain ten completed matches; no all-time/season aggregates are mixed in.
"""
import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"
OUT = Path(__file__).resolve().parents[1] / "output" / "venue_last10_stats.json"
SCORE_RE = re.compile(r"^\\s*(\\d+)(?:/\\d+)?\\s*$")


def score_value(value):
    match = SCORE_RE.match(str(value or ""))
    return int(match.group(1)) if match else None


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    sample = data.get("venue_last_10_matches", [])[:10]
    if len(sample) != 10:
        raise SystemExit(f"Need exactly 10 completed venue records; found {len(sample)}.")

    innings1, innings2 = [], []
    chase_wins, defends = [], []
    for item in sample:
        scores = re.split(r"\\s+vs\\s+", str(item.get("score") or ""), maxsplit=1, flags=re.I)
        if len(scores) != 2:
            raise SystemExit(f"Cannot parse score pair for {item.get('date')}: {item.get('score')}")
        first, second = score_value(scores[0]), score_value(scores[1])
        if first is None or second is None:
            raise SystemExit(f"Cannot parse innings scores for {item.get('date')}: {item.get('score')}")
        innings1.append(first)
        innings2.append(second)
        result = str(item.get("result") or "").casefold()
        if "won by" in result and "wicket" in result:
            chase_wins.append(second)
        elif "won by" in result and "run" in result:
            defends.append(first)

    all_scores = innings1 + innings2
    metrics = {
        "sample_count": 10,
        "sample_description": "10 most recent completed matches at target venue, any teams, before target match",
        "average_first_innings": round(sum(innings1) / 10, 2),
        "average_second_innings": round(sum(innings2) / 10, 2),
        "highest_innings_score": max(all_scores),
        "lowest_innings_score": min(all_scores),
        "highest_successful_chase": max(chase_wins) if chase_wins else None,
        "lowest_successful_defence": min(defends) if defends else None,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(metrics, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
