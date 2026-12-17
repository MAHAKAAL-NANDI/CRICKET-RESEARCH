# NANDI Research — Cricket Match Preparation

This repository creates an A4-printable Excel workbook for an upcoming cricket match.

## Report format
- Two teams, with 11 players per team.
- Each player's 10 most recent completed matches before the target match.
- Exactly two rows per player: Batting and Bowling.
- Separate venue sheet listing the 10 most recent completed matches at that ground before the target match.
- No predictions or unrelated statistics.

## Data integrity
The generator never invents statistics. Populate `data/research.json` with verified records and source references. Player match records must be completed matches before the target match, newest first. Venue records must be from the same ground. Missing values stay blank, not zero.

## Build
```bash
python -m pip install -r requirements.txt
python scripts/build_report.py
```
Output: `output/cricket_research_report.xlsx`.

The GitHub Actions workflow can also build the workbook on demand from the Actions tab or automatically when the input JSON/script changes.

## Current status
The repository contains a structured input template and report generator. Actual team/player/venue data must be supplied for the selected match before a populated research report can be produced.
