# Setting the next match

Edit `data/fixture.json` on `main`:

- `target_match`: `team_1`, `team_2`, `date` (YYYY-MM-DD), `time` (HH:MM IST), `venue`, `format`; `competition` and `cricbuzz_match_id` are optional.
- `squad_source`: https page that lists the published squads.
- `squads`: `{"Team 1 name": [11-30 players], "Team 2 name": [11-30 players]}`.

The next scheduled report build loads it and clears the previous match's head-to-head, venue, XI and delivery data.
A completed match is never reloaded. Squads are never treated as the official playing XI.
