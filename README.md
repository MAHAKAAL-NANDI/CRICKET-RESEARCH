# GOOGLE IT — Cricket Match Preparation

## Mandatory Telegram alert format — non-negotiable

**Every match alert must preserve the approved 1254×1254 square, two-column visual template. The header must contain only the two team names, venue, and match start date/time. Do not add a report title or extra header captions.**

The generated Telegram alert image must preserve the 1254×1254 square aspect ratio, two-column composition, panel order, colours, borders, typography hierarchy, spacing, and table structure. Only match-specific content may change.

### Required sections — all must appear in every report

1. **LAST 5 HEAD TO HEAD** — Team A and Team B displayed side by side, with score and W/L result indicators.
2. **LAST 5 MATCHES (OVERALL FORM)** — Team A vs Other and Team B vs Other, side by side, with score and W/L indicators.
3. **LAST 10 MATCHES (RECENT) ON TODAY'S MATCH VENUE** — both teams' venue sample panels, including average first-innings score, average second-innings score, highest score, lowest score, highest successful chase, and lowest successful defence. These metrics must be calculated from the same ten most recent completed matches at the exact target ground before the fixture.
4. **LAST 5 MATCHES ON SAME GROUND** — both teams displayed side by side.
5. **TEAM A (PLAYERS) - ACCORDING (BEST TO NEXT)** — all verified published-squad players before official XI confirmation; exactly the confirmed 11 afterward.
6. **TEAM B (PLAYERS) - ACCORDING (BEST TO NEXT)** — all verified published-squad players before official XI confirmation; exactly the confirmed 11 afterward.

### Mandatory player-table structure

- Before official XI confirmation, each team table contains every player in its verified published squad. After confirmation, each table contains exactly the 11 verified playing-XI members — no extras and no missing players.
- Preserve the numbered columns **1 through 11**.
- Every player must occupy exactly two subrows: **BAT** and **BALL**.
- Preserve the **PLAYER** and **TYPE** columns and the reference table's alignment and compact grid.
- Before official XIs are verified, show every player in both verified published squads with complete verified history. After both official XIs are verified, replace each published squad with exactly the confirmed 11. Never label a probable, bench, substitute, or unconfirmed player as an official XI member.

### Fail-closed Telegram delivery gate

The Telegram send step MUST be blocked unless all of the following checks pass:

- The target fixture, date, venue, and teams are verified and the match has not passed its scheduled start time.
- Both published squads are verified against the exact fixture and every published-squad player has complete, source-verified history. Official XI confirmation is not required for the first alert; Setup 2 applies the confirmed 11 later.
- All six report sections above are present and populated from verified source data. Unknown values must be marked unavailable/left blank as appropriate; never estimate or fabricate statistics.
- The rendered image matches the approved square reference layout and includes the complete published-squad player tables before toss, or exactly 11 verified players per team after XI confirmation.
- The report belongs to the current target fixture; stale reports and previously generated images for another fixture must never be sent.

If any check fails, **do not send a partial, text-only, alternative-layout, placeholder, or stale Telegram alert**. Report the failure in the workflow logs and wait for corrected/verified data. A successful workflow run by itself does not prove that Telegram delivery succeeded; delivery must be confirmed by the Telegram send step.

### Implementation status note

The square reference-layout PNG renderer, 1254×1254 integrity validator, A3 landscape Excel build, and workflow artifact uploads are implemented and passed in [GitHub Actions run 273](https://github.com/MAHAKAAL-NANDI/CRICKET-RESEARCH/actions/runs/50383821882). The exact-format Telegram send was not repeated for this historical fixture because the target match had already passed its scheduled start and the saved delivery state was already confirmed. Therefore, this run validates report generation and artifact integrity, not a fresh Telegram delivery of the redesigned image.

---

This project builds **one consolidated Excel workbook with one comparison worksheet** for the complete match research setup.

## Single-sheet report
- Both team names appear at the top.
- Before official XI confirmation, all verified published-squad players are grouped and compared side by side; after confirmation, exactly the official 11 per team remain. Group order: best batsmen, best all-rounders, best bowlers.
- Up to 10 unique, sourced T20 appearances before the target match are shown alongside each player. The per-player minimum is stored in `history_required_records`; if fewer than 10 prior appearances are verified, the unavailable cells remain blank and no figures are fabricated.
- Each player has exactly two record rows: Batting and Bowling.
- The last 10 completed matches at the target venue appear at the bottom of the same worksheet.
- The worksheet is configured for one-page A3 landscape printing.

## Live dismissal rule
- The live batting pair excludes only explicitly confirmed dismissed batters in `live_state.dismissed_players`; this does not remove anyone from the official XI or player-history tables.
- A dismissed batter leaves the active live batting pair. The player remains in the official XI and historical player records.
- The official playing XI and historical player records remain preserved in the source data.
- `scripts/update_dismissals.py` applies confirmed `status: out` entries from a normalized live-scorecard JSON payload to `live_state.dismissed_players`. It accepts only live match payloads, requires exact player-name matches after case/whitespace normalization, and refuses unknown names. The live batting display removes confirmed dismissed batters from the active pair; the player-history tables retain every official-XI member and all historical records.\n- **Live-feed status:** Cricbuzz and Sportmonks polling adapters are wired into the scheduled five-minute Monitor Room. Each provider must still resolve the exact active fixture and pass the official-XI/player identity checks before it can update live state. Treat a provider as operational for a match only when that run's logs confirm a successful exact-fixture poll.

## Data integrity
Only verified player and match data should be entered in `data/research.json`. Recent matches must be completed before the target match and newest first. Venue records must be from the exact same ground. Missing values remain blank; never estimate or fabricate figures. Players are grouped by their supplied role.


## Free live dismissal monitor (experimental)
- A separate GitHub Actions workflow polls Cricbuzz's public, unofficial match-centre endpoints every 5 minutes.
- It requires the numeric match ID in the repository Actions variable `CRICBUZZ_MATCH_ID`, or a match ID supplied when manually running the workflow.
- Only explicit dismissal descriptions in a live scorecard are considered; wicket-count changes alone never remove a player.
- Exact player-name matching is enforced. Unknown names fail safely.
- The monitor updates `live_state.dismissed_players`, rebuilds the Excel report, and commits confirmed changes.
- Setup and limitations: see [Cricbuzz dismissal monitor](docs/CRICBUZZ_DISMISSAL_MONITOR.md).

**Important:** Cricbuzz does not provide a supported public developer API. This free integration uses undocumented public website endpoints, which may change or block automated access. The monitor is experimental and is not considered operational until a live match test succeeds. The Monitor Room waits until the kickoff-minus-one-hour boundary and a fixture-bound verified GOOGLE IT Telegram receipt. It then checks official XI sources every five minutes until both teams are verified; live dismissal updates remain fail-closed until the exact official XI is registered.


## Build
```bash
python -m pip install -r requirements.txt
python scripts/build_report.py
```
Output: `output/cricket_research_report.xlsx`.

GitHub Actions builds the workbook when the input data or report generator changes and stores the Excel file as a workflow artifact.

## Current data status

Current fixture and research readiness are fixture-dependent and are tracked in `data/fixture.json` and `data/research.json`. Do not treat a historical fixture snapshot or prior workflow result as proof that the active match's XI or Telegram delivery is confirmed. Consult the latest GitHub Actions run and delivery receipt before asserting readiness.

## Corrected venue-sample rule
The venue profile is based only on the **10 most recent completed matches at the target ground, involving any teams, before the target fixture**. The average first-innings and second-innings scores, highest/lowest innings scores, highest successful chase, and lowest successful defence must all be calculated from that same ten-match sample. Do not substitute a team's venue-only history or all-time/season venue aggregates.

Run the sample calculator with:
```bash
python scripts/calculate_venue_sample_stats.py
```
It validates that ten score pairs are available and writes `output/venue_last10_stats.json`. Missing or unparsable score pairs fail closed rather than producing guessed metrics. This helper computes a separate JSON summary for validation. The square PNG renderer now integrates these six metrics into the reference-layout venue panel.


## Two matches per day

- Match 1: `data/fixture.json`. Match 2: `data/match2/fixture.json` (same format).
- Each match has its own research data, Telegram receipt, artifacts and completion cleanup.
- Telegram sends/edits require repository variable `TELEGRAM_ALERTS_ENABLED=true` and a fully validated GOOGLE IT report. A complete published-squad report may be sent before official XIs; incomplete reports remain blocked.
- The two monitor slots run independently every five minutes after this workflow is merged to the default branch.

## MONITOR ROOM — Setup 2 handoff

- GOOGLE IT completes and verifies every required report section and the full published-squad player histories. Incomplete or unverified reports are never sent.
- As soon as the complete published-squad report passes validation, Telegram sends the report immediately. This first alert does not wait for official playing XIs.
- Exactly one hour before scheduled kickoff, the Official XI Watcher and MONITOR ROOM become active. The watcher checks official sources every five minutes and repeats until both teams' official XIs are verified.
- Once verified, Setup 2 replaces each published squad with exactly the confirmed 11 players per team and updates the existing Telegram report in place.
- During the match, the five-minute live monitor removes only explicitly confirmed dismissed players from the active player list and updates the report. It continues until verified match completion.
- After completion, the workflow removes the Telegram report and purges the completed match's data, receipts, and generated artifacts from both match slots/setups before they are reused for new fixtures. Cleanup remains fail-closed if match completion or Telegram deletion cannot be verified.
- Monitor Room reuses the existing `.github/workflows/official-xi-watcher.yml`, `.github/workflows/monitor-schedule.yml`, and `.github/workflows/cricbuzz-dismissal-monitor.yml`; it does not create a duplicate research pipeline or source hub.
