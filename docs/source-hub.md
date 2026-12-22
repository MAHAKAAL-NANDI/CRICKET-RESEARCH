# Central cricket source hub

The collectors remain responsible for fetching and parsing providers. Existing collectors write their normal section payloads to `data/research.json`; the shared hub indexes those records in one place after collection. `SOURCE_REGISTRY` also catalogs additional first-party boards and specialist data services for future adapters. A catalogue entry is not proof that a provider is currently fetched.

## Official franchise-league sources
- BBL: https://www.cricket.com.au/matches/series/CA%3A4691/kfc-big-bash-league-2026-27 is Cricket Australia's official BBL series page. The fixture collector parses its rendered match cards and follows the official Match Centre URL; this supplies fixture metadata only, not a scorecard, squad or XI.
- BPL: https://www.bplt20.com.bd/ is catalogued as the official Bangladesh Premier League source for fixtures, teams, match centre and player content.
- SA20: https://www.sa20.co.za/ is catalogued as the official Betway SA20 source for fixtures, teams, league announcements and player content.
- BBL fixture-card extraction and SA20 structured fixture extraction are wired into the refresh. BPL remains a first-party candidate whose current page may be unavailable (bandwidth-limit response); the collector records no data when it cannot verify a fixture. These adapters do not yet supply full scorecards, squads, player histories or confirmed XIs. The official XI verifier accepts the league domains, but a playing XI is confirmed only when the exact fixture page visibly contains all 22 names and a fixture-specific announcement timestamp is supplied. Board/team sources remain useful as independent corroboration.

## Additional cricket media and channel sources
The source registry includes Cricmetric and Cricket.com as statistics candidates; Wisden, BBC Sport Cricket and Sky Sports Cricket as cricket coverage candidates; and ICC.tv plus the named Cricket YouTube channel as video/broadcast discovery candidates. These are catalogued for potential adapters and source attribution, not claimed as active fetchers. Video/channel metadata is not treated as scorecard evidence; playing XI confirmation remains restricted to fixture-specific first-party text with the full XI and announcement timestamp.

## Pipeline

1. Each provider collector fetches scorecards, player appearances, squad/XI data, or venue statistics.
2. `python scripts/source_hub.py` builds a runner-local `output/source_hub.json` for the current report run.
3. The temporary hub stores a common record ID, record type, normalized data, all source URLs/providers, and the report sections currently using the record.
4. Report and validation code can query the shared index instead of being tied to one collector or one provider.

## Query API

Import `query_hub` from `scripts/source_hub.py` (the workflow adds `scripts/` to the Python import path):

```python
from source_hub import query_hub

# Any source's scorecards, regardless of the section that first collected them.
records = query_hub(hub, record_types=["match"])

# Find all indexed player appearances for a named player.
history = query_hub(hub, record_types=["player_appearance"], player="Player Name")

# Restrict by provider, venue, or the sections currently referencing the record.
venue_records = query_hub(hub, record_types=["match"], venue="Ground Name")
```

Filters can be combined. Omitting `sections` means the query is not restricted to the section that originally collected the record.

## Provenance and safety

- Every source URL is retained, including secondary URLs stored in a collector's `sources` list; provider filters can find a record through any of those sources. Host matching uses exact domain boundaries so lookalike domains cannot impersonate a registered provider.
- Match identity prefers date + teams + innings totals, allowing different provider IDs for the same scorecard to merge. Provider match IDs remain in the merged record.
- Player appearances are keyed by date + opponent + player when those fields exist.
- Records without an HTTPS source are retained as candidates but labelled `unverified`; the hub does not upgrade them to verified facts.
- Existing report fields remain intact for backward compatibility. The hub is transient in the workflow runner and is not copied into the persistent research database, artifacts, or archives. This preserves the existing match-retention/cleanup policy. It does not change report layout, section order, or XI policy.
- Providers marked `integration: active` have collectors in this repository. `active_optional` means a tested adapter is wired into the workflow but runs only when its API key is configured. `active_discovery_only` means search-assisted discovery, not a direct data feed. Providers marked `candidate` are catalogued but are not automatically fetched until an adapter is implemented and tested.
- First-party board sites (ICC, BCCI, ECB, PCB, CSA, NZC, CWI, BCB, SLC, ACB and Cricket Ireland) are preferred for official squads and playing XIs. A verified XI still requires the exact fixture, a first-party source URL and announcement time.
- The official-board catalogue and XI URL allowlist also cover KNCB (Netherlands), Cricket Hong Kong, Cricket Association of Nepal, Malaysian Cricket Association, Namibia Cricket, Cricket Scotland, Emirates Cricket Board, USA Cricket and Uganda Cricket. These are first-party candidates, not automatic collectors; the official-page verifier only confirms a fixture-bound XI when all 22 names are visible on the exact page and a timezone-aware announcement timestamp is supplied.
- Cricket Database API is catalogued as a free-key candidate, not yet an active collector. Its free key advertises 50 calls/day, full scorecards for the last 30 days, older archive summaries/samples, and free player career stats and venue lookups. It needs a dedicated adapter and an API key secret before any data is fetched. Paid archive/live/analytics features are excluded. See https://cricketdatabase.com/ and https://cricketdatabase.com/documentation.
- CricStats (https://github.com/patilamay/cricstats) publishes daily public JSON/Parquet/DuckDB datasets for careers, leaderboards and scorecards. Its pipeline derives match data from Cricsheet and supplements international careers and older scorecards from Wikipedia. It is catalogued as a candidate derived dataset, not an independent scorecard source; no adapter is active yet.
- CricketWise (https://cricketwise.org/data-sources/) publishes Cricsheet-derived match and player statistics with ODC-BY attribution. It is a candidate mirror only, not independent evidence; its published coverage notes missing historical and women's records. No adapter is active yet.
- OpenCricket API has an optional free Starter integration for player career profiles (1,000 requests/month; 10/minute). The collector uses only the free search and player-profile endpoints, is capped at the current two squads, and records the underlying Cricsheet/ESPN source and licence. Its scorecard archive is substantially Cricsheet-derived, so it is not counted as an independent match source. It requires the GitHub Actions secret `OPENCRICKET_API_KEY`; without it the collector skips safely. Live scores, deliveries, venue profiles and other Developer-only endpoints are not called.
- ACS Online Cricket Records is a free public statistical resource, with coverage focused on historical English cricket records. It is catalogued for discovery only: the site notes that its records draw on CricketArchive, and automated ingestion is not enabled until access, reuse terms, coverage, and a stable machine-readable interface are verified. Howstat remains a candidate archive pending confirmation of its current reuse terms and an adapter test. CricketArchive may require licensed access. Sportradar, Roanuz Cricket API and API-Sports are candidate commercial feeds and are not used under the free-only policy. No paid service is activated by this catalogue.
- Add a provider host mapping to `_infer_provider` and a tested collector adapter before treating a candidate as a live source.
