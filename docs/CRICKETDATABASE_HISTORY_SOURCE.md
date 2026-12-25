# Cricket Database API player-history supplement

The build workflow can supplement incomplete men's T20/T20I squad player histories from the Cricket Database API.

## Configure the credential

1. Create a key at https://cricketdatabase.com/ (the API documents a free tier).
2. In this repository, open **Settings → Secrets and variables → Actions → New repository secret**.
3. Add the secret named `CRICKETDATABASE_API_KEY` with the API key value.

Do not commit the key to the repository or add it to fixture/data JSON.

## Collector behavior and guardrails

- Runs only as a supplementary source during a research refresh.
- Uses API player search and accepts only a unique exact displayed-name match. It refuses fuzzy or ambiguous identity resolution.
- Requests T20 and T20I batting innings and bowling logs, merges entries by match/date/format, and retains HTTPS provenance.
- Skips players already holding ten recent records and caps processing at eight gap players per run to fit a conservative free-tier call budget.
- The API player logs do not provide a ground field; records label the venue as not supplied by that API.
- This adapter does not assert debut status or short-career completeness. Existing readiness validators still require ten verified records or independent, source-audited career coverage. Incomplete coverage remains a hard report/alert block.
- If the key is absent, invalid, quota-limited, or the API lacks an exact player record, the collector exits safely and existing source checks remain authoritative.

API documentation:
- https://cricketdatabase.com/documentation/players
- https://cricketdatabase.com/documentation/player-innings
- https://cricketdatabase.com/documentation/player-bowling
