# GOOGLE IT — Independent Research System v2

## Status
Migration contract and implementation tracker. The branch remains unready and unmerged until every section collector, continuous Google gap-fill loop, handoff gate, and test suite proves the contract below.

## Non-negotiable architecture
There is no Central Sources Hub, Everything Hub, central source router, or central source orchestrator in the target system. Do not recreate one under another name.

Each section collector owns its own:
- direct access to configured sources and credible alternatives;
- source discovery and retrieval;
- Google discovery for that section's remaining gaps;
- parsing, normalization, provenance capture, validation, deduplication, retry and recovery;
- section completeness status and diagnostics.

A shared evidence/data store is permitted. It stores records and provenance only; it must not route requests, select providers, orchestrate collectors, or become a source hub.

## New match lifecycle
1. **New match** — accept only the manually supplied fixture; do not auto-select matches.
2. **Check fixture** — verify teams, competition, date, local start time/time zone, format, venue and stable fixture identity. Stop on ambiguous or conflicting fixture identity.
3. **Create section tasks** — launch independent collectors for:
   - H2H last five actual meetings;
   - each team's overall form last five;
   - exact-ground last ten qualifying matches;
   - each team's same-ground last five (or an audited proof that fewer exist);
   - ground metrics derived from the accepted venue sample;
   - every player in both published squads;
   - each published-squad player's batting history;
   - each published-squad player's bowling history.
4. **Collect broadly first** — each collector independently queries all configured and credible alternative sources. Do not make Google a prerequisite for this first pass.
5. **Google gap-fill per section** — after its first pass, each collector starts its own Google discovery/retrieval loop for missing fields and records. Keep searching with expanded queries, format aliases and historical windows until every required field in that section is populated with verified evidence. Google results are candidates, not automatically trusted evidence. Fetch and validate the underlying source page/scorecard.
6. **Continuous search rule** — Google searches are not a one-shot operation, a fixed number of retries, or a short time-box. Continue independent searches for each incomplete section until all required data fields are filled and verified. Never stop a section merely because one search cycle ended. If platform execution limits interrupt a run, preserve the section's incomplete state and resume the search on the next run. Never invent data or falsely mark complete.
7. **Automatic correction audit** — check fixture/date/time/venue mismatches, team/player identity, format/gender, duplicate match IDs and scorecards, conflicting source records, missing batting/bowling figures, invalid result types, score parsing, numeric metric types, arithmetic consistency, stale records and provenance.
8. **Section gates** — every required field must be present, verified and correction-audited. A search process ending does not mean a section is complete.
9. **Global forwarding gate** — forward to report setup only if every required section has status `COMPLETE`, every required field has accepted evidence, all audits pass, and the fixture identity matches. No partial report, preview, placeholder or incomplete package may be forwarded.
10. **Second setup** — receive only the complete immutable validated package, render the approved report, and perform final report validation. Report delivery and Telegram are exclusively owned by the second setup.

## Evidence contract
Every accepted fact/record retains source name, source URL, retrieved_at, last_independently_verified_at (null if not independently verified), raw evidence reference, normalized value, fixture/player identity, validation result and deduplication key. Conflicts are retained for review; do not silently overwrite them.

## Cricket-specific acceptance rules
- Venue samples: men's T20/T20I/IT20 only; exact target ground; before the target fixture; exclude Tests, ODIs, women's matches, no-results, abandoned matches and DLS/revised-target records as required by the existing policy.
- H2H: actual meetings between the exact two target teams.
- Form: last five qualifying matches for each target team.
- Venue: last ten qualifying matches at the exact target ground, with ground metrics calculated from those accepted records.
- Same-ground: last five per target team, or fewer only when an exhaustive source audit proves fewer qualifying records exist.
- Squads: collect the full published squad, not just the final XI. Every published-squad player is part of the research scope. XI confirmation is a separate downstream state and must not reduce or defer squad-history collection.
- Player histories: preserve batting and bowling evidence independently; never treat a blank section as complete.

## First/second setup boundary
- GOOGLE IT is the first setup. It owns fixture checking, research, Google gap-fill, evidence validation, correction audits and the mandatory complete-data handoff gate only.
- GOOGLE IT does not render reports, send Telegram messages, or own delivery credentials. Those responsibilities belong exclusively to the second setup.
- Incomplete research must never reach the second setup.
- Official-XI watcher remains separate from research completeness: start at scheduled kickoff minus one hour; check official sources once per five-minute cycle until both XIs are verified. No 20-second retry loop and no four-minute timeout.
- No FanCode and no OpenRouter.

## Implementation checkpoint (2026-12-28)
- Implemented on the feature branch: the research workflow no longer calls any central hub or adapter router; it invokes the second report/delivery workflow only after the mandatory all-sections gate passes; it calls retained collectors as separate workflow steps; official-XI polling is isolated in the five-minute watcher, which no longer dispatches or restarts GOOGLE IT research; the squad loader retains full published squads; the all-section validator is no longer blocked by kickoff or XI status; a continuous section-search loop and independent section query sets have been added for H2H, team form, venue, same-ground, ground metrics, published-squad source discovery, and each player's batting and bowling history; incomplete squad lists remain pending while other sections continue; search-round cursors and partial evidence are persisted to the isolated feature branch so interrupted searches can resume; after the global gate passes, the complete research data is persisted and the second report/delivery workflow is invoked; setup 2 skips source collection, squad reload and history normalization for handoff packages, and only performs XI/live verification, report rendering and delivery.
- Implemented: Google-discovered and fixture-configured squad URLs are fetched from allowlisted HTTPS cricket domains; redirects outside those domains are rejected; roster extraction is tied to the exact fixture teams, date or exact Cricbuzz match ID, venue, and team-column identity; only 11–30 distinct team-attributed player-profile links are accepted; retrieved URL, timestamp, page title and SHA-256 evidence are retained. The verified Google roster takes precedence over an unverified/manual candidate list.
- Implemented: the squad section remains incomplete until both source pages have been fetched and verified. The gap-fill loop retries rejected/temporary failures and continues searching separately for each team's source.
- Implemented: when a GitHub runner approaches its time limit, the search cursor and partial evidence are saved, and the workflow dispatches a continuation run that skips initial source collection and resumes Google gap-fill. The second setup is blocked during continuation.
- Implemented: after the complete all-section validator succeeds, `google_it_handoff_manifest.py` embeds a SHA-256 manifest bound to the exact fixture identity and seven required section statuses. Setup 2 verifies the manifest and recomputes the package digest before consuming handoff data; missing, incomplete, fixture-mismatched or modified packages are rejected.
- Implemented: the all-section validator now runs an additional correction audit across H2H, venue, team-form and same-ground panels. It rejects duplicate match IDs/rows within a panel, post-fixture records, excluded result types, non-men's-T20 formats, wrong-gender or unexpected target-team tags, and cross-section match-ID conflicts in dates, parsed score pairs or venue. Setup 2 reruns the full section validator and this audit before report work.
- Verification: the latest branch CI run (#1647, commit e5c4f639) passed workflow YAML validation and all 495 unit tests, including the end-to-end configured-source → fetched page → fixture-bound roster → published-squad loader test and partial-evidence continuation test.
- Still outstanding: a package checksum/manifest that independently proves handoff integrity; a complete live fixture run against all report sections; final production workflow/handoff verification.

- Removed the legacy central hub implementation, adapter runner, hub-only tests, hub-only workflow and hub documentation after removing their workflow consumers. Both first-stage and second-stage handoff paths now skip central routing.

## Migration rules
- Do not delete stable collectors, fixtures, research data, credentials, report templates, slot handling, or delivery safeguards merely because they are not part of the target architecture.
- Remove the hub only after every consumer has been migrated to direct collector-owned source access and tests prove equivalent or improved coverage.
- Delete obsolete hub modules, workflows, tests and documentation only after repository-wide reference search confirms there are no remaining imports, workflow calls, fixtures or runtime dependencies.
- Keep this migration on a feature branch and open a PR. Do not push an unverified architecture rewrite directly to main.
