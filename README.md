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
- The live score monitor must write confirmed dismissals to `live_state.dismissed_players` and trigger a workbook rebuild. Filtering is implemented in the report generator; the live-score feed/automatic dismissal trigger is not yet connected.

## Data integrity
Only verified player and match data should be entered in `data/research.json`. Recent matches must be completed before the target match and newest first. Venue records must be from the exact same ground. Missing values remain blank; never estimate or fabricate figures. Players are grouped by their supplied role.

## Build
```bash
python -m pip install -r requirements.txt
python scripts/build_report.py
```
Output: `output/cricket_research_report.xlsx`.

GitHub Actions builds the workbook when the input data or report generator changes and stores the Excel file as a workflow artifact.

## Current data status
The workbook layout and automation are prepared. The current match template still needs verified playing XI names, each player's recent-match records, and the venue's recent-match history before it becomes a completed research report.
