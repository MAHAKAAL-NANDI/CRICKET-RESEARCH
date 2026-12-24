# Sportmonks Cricket API v2 dismissal source

## Setup

1. Create a Sportmonks account and obtain a Cricket API v2 token.
2. Add the token in this repository's GitHub Actions secrets as `SPORTMONKS_API_TOKEN`.
3. Confirm the selected competition/fixture is included in your Sportmonks plan. API feature coverage varies by competition.
4. Keep the existing exact fixture selected in `data/research.json`; the adapter resolves its provider fixture from livescores using teams, local date, venue and explicit `live: true`.

## Behavior

The scheduled dismissal monitor calls `scripts/poll_sportmonks_dismissals.py`. The adapter requests Sportmonks Cricket API v2 livescores and then the resolved fixture with `balls,lineup,venue,localteam,visitorteam` includes. It requires exactly one live fixture match for the target teams/date/ground, a complete 11-player registered XI per side, and a provider lineup that exactly binds by team and player names.

Only explicit `balls[].score.is_wicket == true` events remove a player, using the delivery's `batsman_id` matched against the provider lineup. Unknown IDs, incomplete lineup, no exact fixture, stale/not-live fixture, missing ball feed, or provider errors fail closed. API tokens are not printed in logs.

The source is integrated alongside the existing Cricbuzz and FanCode adapters. It does not bypass official-XI validation, full-report readiness, or alert delivery gates.

## Validation limitation

Unit tests exercise fixture binding and wicket mapping with representative response structures. CI success does not substitute for an authenticated live poll. Before relying on it, test against an actual authorized fixture and verify Sportmonks returns the expected relationship fields and wicket flags for the selected competition.
