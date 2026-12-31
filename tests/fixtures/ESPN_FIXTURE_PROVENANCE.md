# ESPN parser fixture provenance

Most fixtures below are **synthetic test fixtures**, not archived/captured live ESPNcricinfo responses. They exercise parser layouts and identity matching; illustrative player names and match records are not evidence that those records were fetched or independently verified.

- `espn_player_matches_harry_dixon_five_column.html`: hand-authored example of a profile match table without a bowling column.
- `espn_player_matches_jake_scott_six_column.html`: hand-authored example of a profile match table with a bowling column.
- `espn_profile_austin_anlezark_heading.html`: hand-authored identity matcher sample (not a live capture).

## Live capture excerpt

- `espn_player_matches_austin_anlezark_live_capture.html`: excerpt captured from the live ESPNcricinfo profile at https://espncricinfo.com/cricketers/austin-anlezark-1357425
- Retrieval date: 2026-12-31 (UTC date); Firecrawl basic proxy; HTTP 200; page's visible H1 was `Austin Anlezark HOME`.
- Captured excerpt includes the page H1 and one recent-match row (Victoria vs South Aust, 24-Nov-2026, Adelaide, format FC). The linked scorecard URL ends with match ID 1544878.
- This fixture is narrow parser/identity evidence for that single profile and does **not** establish registry correctness for other players or full-history readiness.

Profile-summary records remain diagnostic-only and cannot satisfy full-scorecard history readiness. Statsguru innings logs and abbreviated profile tables are not ten independently verified full-scorecard records. Do not infer or fabricate coverage from these fixtures.
