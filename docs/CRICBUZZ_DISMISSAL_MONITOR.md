# Cricbuzz dismissal monitor

## What it does
- Polls the public Cricbuzz match-centre commentary endpoint and scorecard endpoint.
- Only accepts a match that the commentary response identifies as live/in progress.
- Reads confirmed batter dismissal descriptions from the scorecard; it does not infer an out from the wicket count.
- Applies exact player-name matching (case/whitespace normalization only) against the registered XI.
- Removes the dismissed player's batting and bowling rows from the active comparison workbook while retaining the XI and historical match records.
- Stores dismissal state in data/research.json and rebuilds the workbook.

## Free-source caveat
Cricbuzz does not publish this as a supported developer API. These are unofficial public website endpoints and can change, rate-limit, or block automated requests. Use only for personal research at a polite five-minute polling interval. No uptime or continuity is guaranteed.

## Enable monitoring
1. Open repository Settings -> Secrets and variables -> Actions -> Variables.
2. Add repository variable CRICBUZZ_MATCH_ID containing the numeric match ID from the Cricbuzz live-match URL.
3. Enable GitHub Actions if disabled. The workflow runs every five minutes while the variable is set.
4. For a one-off test, open Actions -> Cricbuzz Live Dismissal Monitor -> Run workflow and enter the match ID.

The monitor will not run a scheduled poll until CRICBUZZ_MATCH_ID is configured. It does not send Telegram messages; it updates the workbook artifact and repository dismissal state. The match ID must refer to the same match as data/research.json's target_match.

## Safety
- Unknown player names stop the run instead of fuzzy-matching.
- Provider errors, unexpected payload shapes, and non-live match states do not change dismissal state.
- A blank/unknown status is not treated as live.
