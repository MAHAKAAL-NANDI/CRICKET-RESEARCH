# Sportmonks Cricket API v2 dismissal source

## Setup

1. Create a Sportmonks account and obtain a Cricket API v2 token.
2. Add the token in this repository's GitHub Actions secrets as `SPORTMONKS_API_TOKEN`.
3. Confirm the selected competition/fixture is included in your Sportmonks plan. API feature coverage varies by competition.
4. Keep the existing exact fixture selected in `data/research.json`; the adapter resolves its provider fixture from livescores using teams, local date, venue and explicit `live: true`.

## Behavior

The scheduled dismissal monitor calls `scripts/poll_sportmonks_dismissals.py`. The adapter requests Sportmonks Cricket API v2 livescores and then the resolved fixture with `balls,lineup,venue,localteam,visitorteam` includes. It requires exactly one live fixture match for the target teams/date/ground, a complete 11-player registered XI per side, and a provider lineup that exactly binds by team and player names.

Only explicit `balls[].score.is_wicket == true` events remove a player, using the delivery's `batsman_id` matched against the provider lineup. Unknown IDs, incomplete lineup, no exact fixture, stale/not-live fixture, missing ball feed, or provider errors fail closed. API tokens are not printed in logs.

The active dismissal monitor uses two adapters: Cricbuzz's public match-centre scorecard (with the fixture-bound Cricket Australia scorecard as its fallback) and Sportmonks Cricket API v2 when its API token is configured. FanCode is not used. Both adapters must bind to the selected fixture; live dismissal updates are rejected unless the exact official XI is verified and the registered player lists contain exactly those 11 names per team. The adapters do not bypass full-report readiness or alert-delivery gates.

## Validation limitation

Unit tests exercise fixture binding and wicket mapping with representative response structures. CI success does not substitute for an authenticated live poll. Before relying on Sportmonks, confirm that the repository secret `SPORTMONKS_API_TOKEN` is configured and test an actual authorized fixture. The workflow runs every five minutes for both configured match slots. A missing token is reported as `not_configured`; a provider error fails that adapter closed and does not authorize a guessed dismissal.
