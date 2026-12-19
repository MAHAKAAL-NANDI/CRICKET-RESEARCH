# NANDI Research — Cricket Match Preparation

## Mandatory Telegram alert format — non-negotiable

**Every match alert sent by this repository MUST use the exact 2304×2304 (1:1 square, 2x high-resolution) “CRICKET MATCH ANALYSIS & PRE-MATCH STATS” visual template supplied by the repository owner. This is a mandatory output contract, not a style suggestion. No other alert format is permitted.**

The generated Telegram alert image is rendered at 2304×2304 (2x the 1152×1152 reference canvas), preserving the square aspect ratio and the reference template's two-column composition, header/subtitle, panel order, colours, borders, typography hierarchy, spacing, and compact table structure. Only match-specific content may change.

### Squad-preview and confirmed-XI lifecycle

Before the official playing XI is announced, the alert may show the **entire published match squad for both teams**, clearly labelled **PUBLISHED SQUAD — NOT CONFIRMED XI**. Squad size is source-dependent; do not assume 14 players. Do not omit published squad members merely to force the table to 11 rows.

When a first-party/verified official playing XI for this exact fixture is announced, replace each squad list with exactly those 11 names, remove every non-XI squad member, and update player histories only for the confirmed XI. Keep the report clearly marked as a preview until both XIs are verified. Never present a squad preview as an official XI.

### Required sections — all must appear in every report

1. **LAST 5 HEAD TO HEAD** — Team A and Team B displayed side by side, with score and W/L result indicators.
2. **LAST 5 MATCHES (OVERALL FORM)** — Team A vs Other and Team B vs Other, side by side, with score and W/L indicators.
3. **LAST 10 MATCHES (RECENT) ON TODAY'S MATCH VENUE** — both teams' venue sample panels, including average first-innings score, average second-innings score, highest score, lowest score, highest successful chase, and lowest successful defence. These metrics must be calculated from the same ten most recent completed matches at the exact target ground before the fixture.
4. **LAST 5 MATCHES ON SAME GROUND** — both teams displayed side by side.
5. **TEAM A (PLAYERS) (11) - ACCORDING (BEST TO NEXT)** — exactly the official 11 players, in the required best-to-next order.
6. **TEAM B (PLAYERS) (11) - ACCORDING (BEST TO NEXT)** — exactly the official 11 players, in the required best-to-next order.

### Mandatory player-table structure

- Each team table must contain exactly 11 player entries — no extra names and no missing players.
- Preserve the numbered columns **1 through 11**.
- Every player must occupy exactly two subrows: **BAT** and **BALL**.
- Preserve the **PLAYER** and **TYPE** columns and the reference table's alignment and compact grid.
- Use the official, verified playing XI only. Do not fill a table with probable, placeholder, bench, substitute, or unconfirmed players.

### Fail-closed Telegram delivery gate

The Telegram send step MUST be blocked unless the applicable preview or confirmed-XI checks below pass:

- The target fixture, date, venue, and teams are verified and the match has not passed its scheduled start time.
- For a pre-XI preview: both complete published squads are verified for this exact fixture and labelled as previews. For the final report: both official playing XIs are confirmed and contain exactly 11 unique players each.
- All six report sections above are present and populated from verified source data. Unknown values must be marked unavailable/left blank as appropriate; never estimate or fabricate statistics.
- The rendered image matches the approved square reference layout and includes both complete published-squad tables for a preview, or both complete 11-player tables for the final report.
- The report belongs to the current target fixture; stale reports and previously generated images for another fixture must never be sent.

If any applicable check fails, **do not send a text-only, alternative-layout, placeholder, incomplete, or stale Telegram alert**. Report the failure in the workflow logs and wait for corrected/verified data. A successful workflow run by itself does not prove that Telegram delivery succeeded; delivery must be confirmed by the Telegram send step.

### Implementation status note

The square reference-layout PNG renderer, 2304×2304 integrity validator, A3 landscape Excel build, and workflow artifact uploads are implemented and passed in [GitHub Actions run 273](https://github.com/MAHAKAAL-NANDI/CRICKET-RESEARCH/actions/runs/50383821882). The exact-format Telegram send was not repeated for this historical fixture because the target match had already passed its scheduled start and the saved delivery state was already confirmed. Therefore, this run validates report generation and artifact integrity, not a fresh Telegram delivery of the redesigned image.

---

This project builds **one consolidated Excel workbook with one comparison worksheet** for the complete match research setup.

## Single-sheet report
- Both team names appear at the top.
- All 11 players from each team are grouped and compared side by side in this order: best batsmen, best all-rounders, best bowlers.
- Up to 10 unique, sourced T20 appearances before the target match are shown alongside each player. The per-player minimum is stored in `history_required_records`; if fewer than 10 prior appearances are verified, the unavailable cells remain blank and no figures are fabricated.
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

The Gulf Giants vs Dubai Capitals Qualifier 2 fixture has confirmed official XIs, five unique H2H records, ten unique venue records, five overall-form records per team, and five same-ground records per team. Player history tables contain up to 10 distinct verified prior appearances; a subset has 9 available prior records and is explicitly marked with `history_required_records=9`. The successful report-generation workflow produced the exact-format PNG and A3 landscape workbook artifacts. The target fixture is historical, so no new pre-match Telegram send is attempted.

## Corrected venue-sample rule
The venue profile is based only on the **10 most recent completed matches at the target ground, involving any teams, before the target fixture**. The average first-innings and second-innings scores, highest/lowest innings scores, highest successful chase, and lowest successful defence must all be calculated from that same ten-match sample. Do not substitute a team's venue-only history or all-time/season venue aggregates.

Run the sample calculator with:
```bash
python scripts/calculate_venue_sample_stats.py
```
It validates that ten score pairs are available and writes `output/venue_last10_stats.json`. Missing or unparsable score pairs fail closed rather than producing guessed metrics. This helper computes a separate JSON summary for validation. The square PNG renderer must integrate these six metrics into the reference-layout venue panel.
