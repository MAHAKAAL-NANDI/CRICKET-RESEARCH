# ESPN parser fixture provenance

All fixtures below are **synthetic test fixtures**, not archived/captured live ESPNcricinfo responses. They exercise parser layouts and identity matching; illustrative player names and match records are not evidence that those records were fetched or independently verified.

- `espn_player_matches_harry_dixon_five_column_synthetic.html`: hand-authored example of a profile match table without a bowling column.
- `espn_player_matches_jake_scott_six_column_synthetic.html`: hand-authored example of a profile match table with a bowling column.
- `espn_profile_austin_anlezark_heading_synthetic.html`: hand-authored identity matcher sample (not a live capture).

## Synthetic identity and parser example

- `espn_player_matches_austin_anlezark_synthetic.html`: hand-authored synthetic example of an ESPN profile heading and match table. It is not a captured or retrieved ESPN page.
- The example exists only to exercise the parser's five/six-column handling and visible-heading identity matcher; its sample row is not evidence of a real match or player history.

All fixtures are synthetic and do not represent captured live records. Profile-summary records remain diagnostic-only and cannot satisfy full-scorecard history readiness. Statsguru innings logs and abbreviated profile tables are not ten independently verified full-scorecard records. Do not infer or fabricate coverage from these fixtures.
