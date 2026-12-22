# Central cricket source hub

The collectors remain responsible for fetching and parsing their providers. They write their normal section payloads to `data/research.json`; the shared hub indexes those records in one place after collection.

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

- Every source URL is retained; multiple providers can support one deduplicated record.
- Match identity prefers date + teams + innings totals, allowing different provider IDs for the same scorecard to merge. Provider match IDs remain in the merged record.
- Player appearances are keyed by date + opponent + player when those fields exist.
- Records without an HTTPS source are retained as candidates but labelled `unverified`; the hub does not upgrade them to verified facts.
- Existing report fields remain intact for backward compatibility. The hub is transient in the workflow runner and is not copied into the persistent research database, artifacts, or archives. This preserves the existing match-retention/cleanup policy. It does not change report layout, section order, or XI policy.
- Add new providers to `SOURCE_REGISTRY` and `_infer_provider`; their records then enter the same shared index.
