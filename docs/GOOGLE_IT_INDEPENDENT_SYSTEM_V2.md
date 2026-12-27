# GOOGLE IT — Independent Research System v2

## Status
Architecture and migration contract. This document does not claim that the migration is implemented. The branch must remain unmerged until each section collector, workflow gate, and test suite proves the contract below.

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
5. **Google gap-fill per section** — after its first pass, each collector starts its own Google discovery/retrieval loop for missing fields and records. Google results are candidates, not automatically trusted evidence. Fetch and validate the underlying source page/scorecard.
6. **Continue until complete or explicitly blocked** — keep searching/retrying credible alternatives while useful sources remain. If no verifiable evidence exists, mark the field unresolved and keep the section incomplete. Never invent data or falsely mark complete.
7. **Automatic correction audit** — check fixture/date/time/venue mismatches, team/player identity, format/gender, duplicate match IDs and scorecards, conflicting source records, missing batting/bowling figures, invalid result types, score parsing, numeric metric types, arithmetic consistency, stale records and provenance.
8. **Section gates** — every required field must be present, verified and correction-audited. A search process ending does not mean a section is complete.
9. **Global forwarding gate** — forward to report setup only if every required section has status `COMPLETE`, every required field has accepted evidence, all audits pass, and the fixture identity matches. No partial report, preview, placeholder or incomplete package may be forwarded.
10. **Second setup** — render the approved report from the immutable validated package; revalidate before delivery.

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

## Delivery and XI safety
- Incomplete research must never reach the report-generation setup or Telegram.
- Telegram remains disabled/blocked unless the complete report passes all gates and the existing explicit delivery authorization is satisfied.
- Official-XI watcher remains separate from research completeness: start at scheduled kickoff minus one hour; check official sources once per five-minute cycle until both XIs are verified. No 20-second retry loop and no four-minute timeout.
- No FanCode and no OpenRouter.

## Migration rules
- Do not delete stable collectors, fixtures, research data, credentials, report templates, slot handling, or delivery safeguards merely because they are not part of the target architecture.
- Remove the hub only after every consumer has been migrated to direct collector-owned source access and tests prove equivalent or improved coverage.
- Delete obsolete hub modules, workflows, tests and documentation only after repository-wide reference search confirms there are no remaining imports, workflow calls, fixtures or runtime dependencies.
- Keep this migration on a feature branch and open a PR. Do not push an unverified architecture rewrite directly to main.
