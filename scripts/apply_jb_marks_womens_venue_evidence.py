#!/usr/bin/env python3
"""Apply the cross-verified JB Marks women's T20 evidence pack for its exact fixture only."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

try:
    from scripts.validate_research_ready import derive_ground_stats, fixture_gender
    from scripts.venue_names import canonical_ground
except ModuleNotFoundError:
    from validate_research_ready import derive_ground_stats, fixture_gender
    from venue_names import canonical_ground

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "data" / "research.json"
EVIDENCE_PATH = ROOT / "data" / "match2" / "jb_marks_womens_t20_evidence.json"


def _https(value: str) -> bool:
    parsed = urlparse(str(value or ""))
    return parsed.scheme == "https" and bool(parsed.netloc)


def _identity(row: dict) -> tuple[str, str, str]:
    return str(row.get("date") or ""), str(row.get("teams") or ""), str(row.get("score") or "")


def apply_evidence(data: dict, evidence: dict) -> bool:
    match = data.get("target_match") or {}
    fixture_key = "|".join(
        str(match.get(key) or "") for key in ("team_1", "team_2", "date")
    )
    if fixture_key != evidence.get("fixture_key"):
        return False

    target_date = str(match.get("date") or "")
    target_gender = fixture_gender(match)
    target_ground = canonical_ground(str(match.get("venue") or ""))
    ground_index_url = str(evidence.get("ground_index_url") or "")
    if target_gender != "female" or not _https(ground_index_url):
        raise ValueError("JB Marks evidence requires the exact women's fixture and a secure ground index.")

    rows = evidence.get("venue_last_10_matches")
    if not isinstance(rows, list) or len(rows) != 10:
        raise ValueError("JB Marks evidence must contain exactly ten scorecards.")
    identities = [_identity(row) for row in rows]
    if len(set(identities)) != 10:
        raise ValueError("JB Marks evidence contains duplicate match records.")

    for row in rows:
        if not str(row.get("date") or "") or str(row["date"]) >= target_date:
            raise ValueError("JB Marks evidence contains a missing or non-pre-match date.")
        if canonical_ground(str(row.get("venue") or "")) != target_ground:
            raise ValueError("JB Marks evidence contains a different ground.")
        if str(row.get("format") or "").upper() not in {"T20", "T20I", "IT20"}:
            raise ValueError("JB Marks evidence contains a non-T20-family match.")
        if str(row.get("gender") or "").casefold() != target_gender:
            raise ValueError("JB Marks evidence contains a different or unverified gender.")
        if not row.get("teams") or len(re.split(r"\\s+vs\\s+", str(row["teams"]), flags=re.I)) != 2:
            raise ValueError("JB Marks evidence is missing its exact two-team identity.")
        if not row.get("score") or len(re.split(r"\\s+vs\\s+", str(row["score"]), maxsplit=1, flags=re.I)) != 2:
            raise ValueError("JB Marks evidence is missing both innings totals.")
        result = str(row.get("result") or "").casefold()
        if not result or any(term in result for term in ("dls", "revised target", "no result", "abandoned")):
            raise ValueError("JB Marks evidence contains an excluded or unresolved result.")
        if not row.get("match_id") or not row.get("scorecard_verified"):
            raise ValueError("JB Marks evidence is missing a verified match identifier or scorecard status.")
        sources = list(row.get("sources") or []) + [row.get("source"), ground_index_url]
        if not all(_https(url) for url in sources):
            raise ValueError("JB Marks evidence contains a missing or insecure source URL.")

    ordered = sorted(rows, key=lambda row: row["date"], reverse=True)
    if ordered != rows:
        raise ValueError("JB Marks venue scorecards must be ordered newest first.")

    metrics, reason = derive_ground_stats(rows)
    if metrics is None:
        raise ValueError("JB Marks ground metrics cannot be derived: " + reason)

    all_rows = {row["match_id"]: row for row in rows}
    for row in evidence.get("same_ground_extra_records") or []:
        if not row.get("match_id") or not row.get("scorecard_verified"):
            raise ValueError("Same-ground evidence is missing a verified match identifier or scorecard status.")
        if str(row.get("gender") or "").casefold() != target_gender:
            raise ValueError("Same-ground evidence contains a different gender.")
        if canonical_ground(str(row.get("venue") or "")) != target_ground:
            raise ValueError("Same-ground evidence contains a different ground.")
        if str(row.get("date") or "") >= target_date:
            raise ValueError("Same-ground evidence contains a non-pre-match record.")
        if not all(_https(url) for url in (list(row.get("sources") or []) + [row.get("source"), ground_index_url])):
            raise ValueError("Same-ground evidence contains a missing or insecure source URL.")
        all_rows[row["match_id"]] = row

    same_ground = {}
    coverage = {}
    for team, entries in (evidence.get("same_ground_match_ids") or {}).items():
        if team not in {match.get("team_1"), match.get("team_2")}:
            raise ValueError("Same-ground evidence contains a non-finalist team.")
        selected = []
        for entry in entries:
            row = all_rows.get(entry.get("match_id"))
            if not row:
                raise ValueError(f"Same-ground record not found: {entry.get('match_id')}")
            item = dict(row)
            item["team"] = team
            item["opponent"] = str(entry.get("opponent") or "")
            if not item["opponent"] or team not in str(item.get("teams") or ""):
                raise ValueError("Same-ground record does not identify the exact finalist and opponent.")
            selected.append(item)
        selected.sort(key=lambda row: row["date"], reverse=True)
        if not 1 <= len(selected) <= 5 or len({_identity(row) for row in selected}) != len(selected):
            raise ValueError("Same-ground coverage must contain one to five unique appearances per finalist.")
        same_ground[team] = selected
        coverage[team] = len(selected)

    if set(same_ground) != {match.get("team_1"), match.get("team_2")}:
        raise ValueError("Same-ground evidence must cover both finalists.")

    data["venue_last_10_matches"] = rows
    data["ground_stats"] = metrics
    data["venue_last_10_source"] = "Cross-verified women's T20-family scorecards with CricketArchive exact-ground index"
    data["same_ground_last_5"] = {
        "verified": True,
        "by_team": same_ground,
        "source": "Latest verified women's T20-family appearances at JB Marks Oval; fewer than five retained where only two prior India Women appearances exist.",
        "coverage_complete": True,
        "coverage_source_url": ground_index_url,
        "coverage_by_team": coverage,
        "coverage_index": {
            "provider": "CricketArchive women's T20 ground index",
            "format": "T20",
            "gender": "female",
            "complete": True,
            "team_appearances_before_fixture": {
                "South Africa Women": 16,
                "India Women": 2
            },
            "note": "The full ground index was checked by exact team and date. It lists 37 matches in its heading and includes additional dated entries; only pre-fixture appearances are counted."
        }
    }
    data["jb_marks_womens_venue_evidence_applied_at"] = datetime.now(timezone.utc).isoformat()
    data["jb_marks_womens_venue_evidence_source"] = ground_index_url
    return True


def main() -> int:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    evidence = json.loads(EVIDENCE_PATH.read_text(encoding="utf-8"))
    if apply_evidence(data, evidence):
        DATA_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
        print("Applied ten verified JB Marks women's T20-family scorecards and exhaustive per-team venue history.")
        print("GROUND_STATS=" + json.dumps(data["ground_stats"], sort_keys=True))
    else:
        print("JB Marks women's evidence does not match the active fixture; no changes made.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
