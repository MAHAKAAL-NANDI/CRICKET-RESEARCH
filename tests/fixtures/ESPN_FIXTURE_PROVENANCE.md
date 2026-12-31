# ESPN parser fixture provenance

These HTML fixtures are **synthetic test fixtures**, not archived/captured live ESPNcricinfo responses. They were authored to exercise the parser's expected table and identity-heading shapes. Player names, dates, match labels, and scorecard-like URLs are illustrative fixture data; they are not evidence that the linked pages were fetched or that the player IDs were independently verified.

- `espn_player_matches_harry_dixon_five_column.html`: hand-authored example of a profile match table without a bowling column.
- `espn_player_matches_jake_scott_six_column.html`: hand-authored example of a profile match table with a bowling column.
- `espn_profile_austin_anlezark_heading.html`: hand-authored example of the visible `Austin Anlezark HOME` heading used for identity matcher tests.

No live capture URL, capture timestamp, or capture method is claimed for these fixtures. Live page markup and profile-ID correspondence remain unverified and must be established independently before treating them as source evidence. The fixtures only test parsing/identity logic; profile-summary records remain diagnostic-only and cannot satisfy full-scorecard history readiness.