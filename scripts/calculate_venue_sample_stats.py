#!/usr/bin/env python3
"""Calculate venue profile from the exact latest-10 venue sample in research.json."""
import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"
OUT = Path(__file__).resolve().parents[1] / "output" / "venue_last10_stats.json"
SCORE_RE = re.compile(r"^\s*(\d+)(?:/\d+)?\s*$")


def score_value(value):
    match = SCORE_RE.match(str(value or ""))
    return int(match.group(1)) if match else None


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    target = data.get("target_match") or {}
    target_format = str(target.get("format") or "T20").upper()
    if target_format not in {"T20", "T20I"}:
        raise SystemExit(f"Venue metric calculator currently supports T20/T20I only; target format is {target_format}.")
    raw_sample = data.get("venue_last_10_matches", []) or []
    # Never blend Tests or multi-day domestic matches into a T20 profile.
    sample = [item for item in raw_sample if str(item.get("format") or "").upper() in {"T20", "T20I"}][:10]
    if len(sample) != 10:
        excluded = sum(1 for item in raw_sample if str(item.get("format") or "").upper() not in {"T20", "T20I"})
        raise SystemExit(f"Need 10 verified T20/T20I venue records; found {len(sample)}. Excluded {excluded} mixed/unknown-format records. Refresh the exact-ground T20 sample; no mixed-format averages will be calculated.")

    first_innings, second_innings = [], []
    chase_scores, defend_scores = [], []
    for item in sample:
        scores = re.split(r"\s+vs\s+", str(item.get("score") or ""), maxsplit=1, flags=re.I)
        teams = re.split(r"\s+vs\s+", str(item.get("teams") or ""), maxsplit=1, flags=re.I)
        if len(scores) != 2 or len(teams) != 2:
            raise SystemExit(f"Cannot parse teams/score pair for {item.get('date')}.")
        first, second = score_value(scores[0]), score_value(scores[1])
        if first is None or second is None:
            raise SystemExit(f"Cannot parse innings scores for {item.get('date')}: {item.get('score')}")
        first_innings.append(first)
        second_innings.append(second)
        result = str(item.get("result") or "")
        winner = result.split(" won by ", 1)[0].strip().casefold()
        if " won by " not in result:
            continue
        if "wicket" in result.casefold():
            winner_idx = next((i for i, team in enumerate(teams) if team.strip().casefold() == winner), None)
            if winner_idx is not None:
                chase_scores.append((first, second)[winner_idx])
        elif "run" in result.casefold():
            winner_idx = next((i for i, team in enumerate(teams) if team.strip().casefold() == winner), None)
            if winner_idx is not None:
                defend_scores.append((first, second)[winner_idx])

    all_scores = first_innings + second_innings
    metrics = {
        "sample_count": 10,
        "sample_description": "10 most recent completed matches at target venue, any teams, before target match",
        "average_first_innings": round(sum(first_innings) / 10, 2),
        "average_second_innings": round(sum(second_innings) / 10, 2),
        "highest_innings_score": max(all_scores),
        "lowest_innings_score": min(all_scores),
        "highest_successful_chase": max(chase_scores) if chase_scores else None,
        "lowest_successful_defence": min(defend_scores) if defend_scores else None,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
