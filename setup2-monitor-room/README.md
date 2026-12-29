# MONITOR ROOM — Setup 2

MONITOR ROOM is isolated from GOOGLE IT (Setup 1). It accepts a complete report through the explicit inbox contract, then owns only its own state, event snapshots, cache and generated monitoring output.

## Activation and handoff

Place one JSON report at `setup2-monitor-room/inbox/<match_key>.json`. The key is the normalized fixture identity `team_1|team_2|date`. The report must contain:
- `schema_version: "1.0"`
- `report_status: "complete"`
- `match`: team_1, team_2, date, scheduled_start_utc (ISO-8601 UTC), venue
- `sections`: all six report sections, each with `complete: true` and non-empty `verified_records`
- `published_squads`: both teams, each with a non-empty player list

The validator rejects missing sections, unverified/empty sections, malformed fixture identity, or incomplete squads. It never edits the inbox report.

## Operating rules

- Watchdog becomes eligible at scheduled start minus exactly one hour.
- The scheduler runs on a five-minute cadence. It records toss observations and verified official-XI observations supplied as fixture-bound event snapshots.
- An XI is accepted only with an official source URL, observed timestamp, exact fixture identity, and exactly 11 unique players for each team.
- Non-XI squad members are removed from MONITOR ROOM's active player lists only at scheduled match start, not when the XI is first announced.
- Live dismissal snapshots must identify the exact fixture, both teams, source URL, observation time and explicit dismissal status for each player. Only explicit `out` rows matching registered XI names are removed.
- Ambiguous, stale, mismatched or incomplete snapshots do not change player lists.
- Match-end cleanup removes only this match's MONITOR ROOM state/events/cache/output and verifies their absence. It does not delete the inbox report or any GOOGLE IT files.

## Current implementation boundary

This foundation implements the contract, state transitions, validation and safe cleanup. A live provider adapter and the GOOGLE IT handoff publisher must be connected and tested against a real match before this setup can be marked READY. Until then its status is **NOT READY**.
