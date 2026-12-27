# GOOGLE IT — Independent Research Setup

## Purpose

GOOGLE IT is a new, isolated research setup built alongside DATA ROOM. It is an experimental candidate for permanent Setup 1. DATA ROOM remains unchanged and operational during the experiment.

GOOGLE IT uses Google as its sole discovery/search engine. Google results are discovery hints only: report values must be extracted from the underlying cricket source pages and validated before they are accepted.

## Non-negotiable isolation

- Do not import DATA ROOM collectors, adapters, persistence helpers, caches, or validators.
- Do not read from or write to `data/research.json`, `data/fixture.json`, DATA ROOM output files, or its cache.
- Use only the separate `data/google_it/` namespace for GOOGLE IT state and evidence. The copied modules are rooted under `scripts/google_it/` and import their copied dependencies from that package.
- Do not change existing workflows, production schedules, Telegram settings, or DATA ROOM code while building this setup.
- No Telegram delivery from GOOGLE IT during the experiment.
- Keep the approved report design and all existing data-quality rules.

## Research sections

Each section has its own query planner, evidence collection, parser, validator, completeness calculation, and gap list:

1. Head-to-head: latest five actual meetings between the two target teams.
2. Team A overall form: latest five completed matches before the target fixture.
3. Team B overall form: latest five completed matches before the target fixture.
4. Exact-ground sample: latest ten qualifying men's T20/T20I/IT20 matches at the exact target ground, involving any teams, before the fixture.
5. Exact-ground metrics calculated from that same ten-match sample: average first innings, average second innings, highest completed innings, lowest completed innings, highest successful chase, and lowest successful defence.
6. Team A same-ground form: latest five qualifying completed matches at the exact target ground.
7. Team B same-ground form: latest five qualifying completed matches at the exact target ground.
8. Published squads: full published squad for each team, not merely the playing XI.
9. Player history: verified batting and bowling history for every player in both published squads.

The exact-ground sample excludes Tests, ODIs, women's matches, unknown-gender records, no-results, abandoned matches, DLS/revised-target matches, and shortened matches. Score and wickets remain separate numeric fields. Ground metrics must be numeric values calculated from the validated sample, not copied from unrelated all-time aggregates.

## Existing Google system copied into GOOGLE IT

The current Google-assisted implementation has been copied into the isolated package:
- `google_scorecard_bridge.py`: multi-query Google discovery of ESPNcricinfo scorecards, scorecard retrieval, validation, and merging of verified H2H, team-form, venue, and same-ground panels.
- `fetch_google_discovered_venue.py`: Google discovery of venue-record pages. This legacy path yields aggregate venue summaries and is not accepted as proof of a complete scorecard-reconciled venue sample.
- `fetch_espncricinfo_statsguru_direct.py`: ESPNcricinfo T20 innings history retrieval with Google-assisted player-ID discovery as its fallback.
- Isolated dependencies: `scorecard_validation.py`, `espncricinfo_scorecard_parser.py`, `venue_scorecard_collector.py`, `venue_metrics.py`, `venue_names.py`, `venue_filters.py`, and `readiness.py`.
- `section_search_loops.py`: performs independently planned Google query rounds for each report section, records each section's query ledger and candidate URLs, and resumes with fresh query variants on subsequent workflow invocations.\n- `run_google_it.py`: executes the section-specific search rounds, isolated scorecard bridge, player-history collector, squad collector, and report-wide fail-closed gate using only GOOGLE IT fixture, research and cache paths.
- Copied regression tests live under `tests/test_google_it_*.py`.

The copied system is the existing Google implementation, not a claim that it already searches every required section to completion. A new isolated `published_squad_collector.py` has been added. It runs multi-query Google discovery, retrieves candidate pages from an explicit cricket-source host allowlist, records source URLs and retrieval timestamps, and preserves candidate rosters as unverified until independent verification is completed. The new `end_to_end_gate.py` evaluates all report sections (including both teams' squads, both batting and bowling history per squad member, and numeric venue metrics) fail-closed; its output hard-codes Telegram as disallowed. The section-specific iterative Google query loop has now been wired into the runner. It stores candidate URLs/query history separately per section and uses new round variants on each invocation. This is a discovery loop, not by itself proof that all data is fulfilled: URL candidates still need to be consumed by section collectors and independently verified. The live end-to-end workflow still needs integration validation and real-fixture evidence before the setup can pass acceptance.

The aggregate-only venue discovery script is copied for completeness but is deliberately excluded from the main runner because its output is not equivalent to individually retrieved and validated scorecards.

## Google-led gap-search loop

For each incomplete section:

1. Generate multiple targeted Google queries using distinct wording, team/player names, fixture identity, venue aliases, competition, date range, and source-specific terms.
2. Search Google and collect candidate result URLs.
3. Follow result links to underlying source pages and discover linked scorecards, player profiles, squad announcements, and venue records.
4. Extract source records with URL, source name, retrieval timestamp, page/match identity, and relevant raw evidence.
5. Validate identity, format, gender, venue, date, result, innings, player identity, and eligibility rules.
6. Deduplicate by stable match/player identity without collapsing distinct formats or appearances.
7. Update only that section's evidence store and recompute completeness.
8. Build the next Google query round from the exact missing fields and failed candidates.
9. Repeat distinct query rounds independently for each section; the loop persists its round number and URL ledger so later invocations continue with fresh query formulations rather than restarting.\n10. Candidate URL discovery alone does not fulfill a section: downstream source extraction and validation must consume the URLs and prove every required field. Keep section status `incomplete_searching` until the independent completeness gate passes. If Google is blocked, retain the failure and resume later; never fabricate data or claim completion.

Google snippets, search rankings, prediction pages, unverified aggregates, and generic team pages are not report evidence.

## Evidence and storage contract

All state is namespaced under `data/google_it/`. Preserve raw candidate URLs, canonical URLs, retrieval timestamps, source page identity, extraction status, validation failures, and the independent verification timestamp when available. Never overwrite a verified record with weaker or older evidence.

A missing field is not zero. A failed search is not proof that a statistic does not exist. Distinguish:
- `complete_verified`
- `incomplete_searching`
- `blocked_source_access`
- `not_found_after_exhaustive_search`
- `rejected_invalid_evidence`

## Readiness and safety gates

GOOGLE IT is not ready until:
- every required report section passes its own completeness and validation checks;
- the full published squads are verified;
- each squad player's batting and bowling history is independently checked, with genuine non-participation distinguished from missing data;
- exact-ground records and all six metrics are calculated from the same validated ten-match sample;
- a full real-fixture dry run generates the report from GOOGLE IT storage only;
- regression tests prove DATA ROOM files and state are unchanged;
- no Telegram send can be triggered by this experimental setup.

## Promotion plan

1. Build GOOGLE IT on an isolated feature branch.
2. Review the implementation diff before merge.
3. Run unit, integration, isolation, and real-fixture tests.
4. Compare its complete report against independently verified source evidence.
5. Keep DATA ROOM intact until GOOGLE IT passes all gates.
6. Only after explicit user approval, remove DATA ROOM and promote GOOGLE IT to permanent Setup 1.
7. Start Setup 2 only after that promotion is verified.

This document records the design boundary and acceptance criteria. It does not claim that the collectors or live Google search loop are already implemented or passed.
