# MONITOR ROOM readiness

**Status: NOT READY**

Implemented on the isolated Setup 2 branch:
- Complete GOOGLE IT report handoff publisher, gated by the existing full-squad preview or final-XI validators.
- Strict seven-section handoff validation and published-squad identity checks.
- Per-match isolated state, report copy and live report output.
- One-hour-before watchdog activation; no polling before that boundary.
- Five-minute GitHub Actions schedule.
- Official-source toss and playing-XI reader with fixture date/team checks and exact 11-player roster mapping.
- XI trimming only at scheduled match start.
- Cricbuzz live scorecard reader and optional Sportmonks reader; both require exact fixture matching and explicit dismissal rows/player mapping.
- Stale scorecard rejection and exact-name dismissal removal from the monitor-owned player-list sections.
- Match-scoped cleanup of inbox copy, state, event/cache paths and generated output, with source GOOGLE IT report preserved.
- CI tests for validation, timing, XI filtering, dismissal behavior, source gates and cleanup.

Still required before READY:
- Latest CI must pass on the current branch head.
- Validate the handoff publisher against a real, validator-approved GOOGLE IT report.
- Confirm official source URLs and the Cricbuzz match ID are present in the selected fixture; verify whether the Sportmonks secret is configured without exposing its value.
- Complete a real-match test covering toss, both official XIs, match-start trimming, successive dismissals, terminal status and cleanup.
- Confirm GitHub Actions schedule, write permissions, and state persistence on the default branch after the PR is reviewed and merged.

No real-match run has been completed. No provider is claimed to be currently connected or returning live data. No Telegram messages are sent by MONITOR ROOM.
