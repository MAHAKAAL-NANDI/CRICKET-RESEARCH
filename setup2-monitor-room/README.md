# MONITOR ROOM — Setup 2

MONITOR ROOM is isolated from GOOGLE IT (Setup 1). GOOGLE IT publishes a handoff only after its full-squad preview validator or final-XI validator passes. A blocked or partial report is never handed off.

## Handoff contract

The publisher is `scripts/publish_monitor_room_handoff.py`. It converts the validated research state and selected fixture's published squads into `setup2-monitor-room/inbox/<safe-match-key>.json`. The original GOOGLE IT research and fixture are not changed by MONITOR ROOM.

The handoff must include:
- schema version 1.0 and report status complete
- exact team/date/venue fixture identity and UTC scheduled kickoff
- all seven complete sections: head-to-head, team form, venue last 10, same-ground last 5, ground metrics, and both player-history panels
- both published squads with unique player names
- official source URLs and optional Cricbuzz fixture ID for monitoring

MONITOR ROOM rejects incomplete sections, malformed fixture identity, and missing/duplicate published-squad players. The report inbox copy is MONITOR ROOM-owned and is deleted at verified match-end cleanup; GOOGLE IT's source report and research history are preserved.

## Watchdog and match monitoring

- No source polling before scheduled start minus exactly one hour.
- Once active, GitHub Actions schedules a five-minute monitoring cycle.
- Toss and XI are read only from explicitly configured official cricket sources on the approved host allowlist. Pages must match both fixture teams and date.
- An official XI must contain exactly 11 unique names per team and map to the published squads. Announcement time is preserved when provided; otherwise an official live-scorecard observation timestamp and explicit XI evidence are retained.
- Non-XI players are removed only at scheduled match start, not when the XI is first observed.
- The Cricbuzz live scorecard is used only as a third-party live scorecard reader, never as official XI authority. Exact fixture teams and explicit dismissed batter rows are required.
- If `SPORTMONKS_API_TOKEN` is configured, Sportmonks is also queried as an independent live reader; its fixture, venue, date, teams, XI lineup and player-ID mapping must all match exactly before wicket events are accepted.
- Only explicit, exact-name `out` rows remove players. Stale snapshots, ambiguous names, mismatched fixtures and provider errors do not change player lists.
- The monitor-owned `output/<match-key>/live_report.json` contains the current player lists. Dismissed names are removed from both active player lists and the corresponding player-history panel rows.

## Match-end cleanup

An explicit terminal status for the exact fixture triggers cleanup of that match's MONITOR ROOM inbox copy, state, event files, cache and generated output. Cleanup verifies that all match-specific paths are absent. It never deletes GOOGLE IT's source report, source evidence, research files, or another match's data.

## Readiness

**Status: NOT READY.** The adapters and handoff are connected in this branch, but the workflow has not yet been validated on a real fixture. Scheduled GitHub Actions execution may be delayed; a five-minute cron schedule is not a guarantee of exact wall-clock polling. No Telegram message is sent by MONITOR ROOM.
