# FanCode live dismissal source integration

## Authorization and current adapter contract

FanCode's public site terms prohibit scraping or automated extraction unless expressly authorized. This repository therefore does **not** scrape FanCode webpages. The monitor accepts FanCode data only from a FanCode API/feed URL that the repository owner is authorized to access.

Configure these repository settings on the Cricket Research repository:
- Actions variable `FANCODE_MATCH_DATA_URL`: HTTPS URL for the authorized FanCode match data endpoint, scoped to the selected match.
- Actions secret `FANCODE_API_TOKEN`: bearer token if the authorized endpoint requires it. Leave unset only if the feed uses another approved auth arrangement or is public.

The endpoint response must use the following JSON shape (a `data` object wrapper is also accepted):

```json
{
  "match_id": "the FanCode fixture ID",
  "date": "YYYY-MM-DD",
  "venue": "exact venue string",
  "status": "LIVE",
  "teams": [
    {
      "name": "Team A",
      "players": [
        {"name": "Player 1", "status": "out"},
        {"name": "Player 2", "status": "not_out"}
      ]
    },
    {
      "name": "Team B",
      "players": [
        {"name": "Player 1", "status": "not_out"}
      ]
    }
  ]
}
```

Each team must contain exactly 11 player-status rows and the names must exactly match the verified official XI. The adapter verifies fixture ID, date, venue, both teams, live status, complete XI rows, unique names, and allowed player statuses. It fails closed on mismatch or incomplete feed data. Only explicit `out` status removes a player. FanCode source is polled in the live dismissal monitor, and a changed snapshot causes the existing report-refresh workflow to run (still gated by the complete report readiness rules).

## Important activation state

The adapter and CI tests are added on branch `feat/fancode-dismissal-source`. FanCode live data is **not activated until** a valid, authorized FanCode endpoint is configured in `FANCODE_MATCH_DATA_URL`, the optional bearer credential is set, and an end-to-end fixture poll is validated. No FanCode API credentials or feed URL are embedded in source code.
