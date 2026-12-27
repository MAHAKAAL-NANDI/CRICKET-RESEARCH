"""GOOGLE IT isolated venue metrics; copied from the verified report metric implementation."""
import re

def derive_ground_stats(venue_records):
    """Calculate the six ground metrics from the exact ten validated venue scorecards."""
    if not isinstance(venue_records, list) or len(venue_records) != 10:
        return None, "ground metrics require exactly ten verified venue scorecards."
    first_scores, second_scores, completed_scores = [], [], []
    chases, defences = [], []
    completed_count = 0
    for row in venue_records:
        score_parts = re.split(r"\s+vs\s+", str(row.get("score") or ""), maxsplit=1, flags=re.I)
        team_parts = re.split(r"\s+vs\s+", str(row.get("teams") or ""), maxsplit=1, flags=re.I)
        if len(score_parts) != 2 or len(team_parts) != 2:
            return None, "ground metrics cannot parse both innings and team labels."
        totals = []
        for part in score_parts:
            match = re.match(r"\s*(\d+)", part)
            if not match:
                return None, "ground metrics require two numeric innings totals per scorecard."
            totals.append(int(match.group(1)))
        first_scores.append(totals[0])
        result = str(row.get("result") or "")
        if any(tag in result.casefold() for tag in ("no result", "abandoned", "match abandoned")):
            continue
        completed_count += 1
        second_scores.append(totals[1])
        completed_scores.extend(totals)
        winner = result.split(" won by ", 1)[0].strip().casefold()
        winner_idx = next((i for i, team in enumerate(team_parts) if team.strip().casefold() == winner), None)
        result_lower = result.casefold()
        # A successful chase is a wicket-based win by the second innings team;
        # a successful defence is a run-based win by the first innings team.
        # Do not infer chase/defence solely from team ordering: that mislabels
        # run wins as chases and wicket wins as defences.
        if winner_idx == 1 and "wicket" in result_lower:
            chases.append(totals[1])
        elif winner_idx == 0 and "run" in result_lower:
            defences.append(totals[0])
    if not completed_count or not second_scores:
        return None, "ten-match sample has no completed innings for ground metrics."
    if not chases or not defences:
        return None, "ten-match sample cannot establish both a successful chase and a successful defence."
    return {
        "sample_size": completed_count,
        "average_first_innings": round(sum(first_scores) / len(first_scores), 1),
        "average_second_innings": round(sum(second_scores) / len(second_scores), 1),
        "highest_innings": max(completed_scores),
        "lowest_completed_innings": min(completed_scores),
        "highest_successful_chase": max(chases),
        "lowest_successful_defence": min(defences),
    }, ""
