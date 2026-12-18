# NANDI Research — Cricket Match Preparation

This project builds **one consolidated Excel workbook with one comparison worksheet** for the complete match research setup.

## Single-sheet report
- Both team names appear at the top.
- All 11 players from each team are grouped and compared side by side in this order: best batsmen, best all-rounders, best bowlers.
- Every player's 10 most recent completed matches before the target match are shown alongside their name.
- Each player has exactly two record rows: Batting and Bowling.
- The last 10 completed matches at the target venue appear at the bottom of the same worksheet.
- The worksheet is configured for one-page A3 landscape printing.

## Live dismissal rule
- The active best-to-next-best comparison list excludes players named in `live_state.dismissed_players` in `data/research.json`.
- A dismissed player is removed from the visible list (both Batting and Bowling rows); remaining players keep their existing order.
- The official playing XI and historical player records remain preserved in the source data.
- `scripts/update_dismissals.py` applies confirmed `status: out` entries from a normalized live-scorecard JSON payload to `live_state.dismissed_players`. It accepts only live match payloads, requires exact player-name matches after case/whitespace normalization, and refuses unknown names. The report generator then removes both rows for those players while preserving the source XI and historical records.\n- **Live-feed limitation:** this repository still has no connected scorecard provider or always-on poller that supplies that normalized payload. The dismissal filter and ingestion adapter are implemented and tested, but automatic real-time updates are not active until a live score feed is connected.

## Data integrity
Only verified player and match data should be entered in `data/research.json`. Recent matches must be completed before the target match and newest first. Venue records must be from the exact same ground. Missing values remain blank; never estimate or fabricate figures. Players are grouped by their supplied role.


## Free live dismissal monitor (experimental)
- A separate GitHub Actions workflow polls Cricbuzz's public, unofficial match-centre endpoints every 5 minutes.
- It requires the numeric match ID in the repository Actions variable `CRICBUZZ_MATCH_ID`, or a match ID supplied when manually running the workflow.
- Only explicit dismissal descriptions in a live scorecard are considered; wicket-count changes alone never remove a player.
- Exact player-name matching is enforced. Unknown names fail safely.
- The monitor updates `live_state.dismissed_players`, rebuilds the Excel report, and commits confirmed changes.
- Setup and limitations: see [Cricbuzz dismissal monitor](docs/CRICBUZZ_DISMISSAL_MONITOR.md).

**Important:** Cricbuzz does not provide a supported public developer API. This free integration uses undocumented public website endpoints, which may change or block automated access. The monitor is experimental and is not considered operational until a live match test succeeds. The current template has blank XI names, so populate the verified playing XI before expecting dismissal updates.

## Build
```bash
python -m pip install -r requirements.txt
python scripts/build_report.py
```
Output: `output/cricket_research_report.xlsx`.

GitHub Actions builds the workbook when the input data or report generator changes and stores the Excel file as a workflow artifact.

## Current data status
The workbook layout and automation are prepared. The current match template still needs verified playing XI names, each player's recent-match records, and the venue's recent-match history before it becomes a completed research report.

## Corrected venue-sample rule
The venue profile is based only on the **10 most recent completed matches at the target ground, involving any teams, before the target fixture**. The average first-innings and second-innings scores, highest/lowest innings scores, highest successful chase, and lowest successful defence must all be calculated from that same ten-match sample. Do not substitute a team's venue-only history or all-time/season venue aggregates.

Run the sample calculator with:
```bash
python scripts/calculate_venue_sample_stats.py
```
It validates that ten score pairs are available and writes `output/venue_last10_stats.json`. Missing or unparsable score pairs fail closed rather than producing guessed metrics. This helper currently computes a separate JSON summary; the workbook integration and visual two-column reference-template redesign remain follow-up work.
