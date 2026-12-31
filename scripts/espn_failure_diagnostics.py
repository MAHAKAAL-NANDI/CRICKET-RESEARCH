"""Collector-owned ESPN failure maps with a derived legacy aggregate view."""
PROFILE_FAILURES_KEY = "espncricinfo_profile_failures"
STATSGURU_FAILURES_KEY = "espncricinfo_statsguru_failures"
AGGREGATE_FAILURES_KEY = "espncricinfo_direct_failures"


def build_espn_failure_view(data):
    """Derive aggregate failures from owned maps; stale legacy keys are discarded."""
    merged = {}
    merged.update(data.get(PROFILE_FAILURES_KEY) or {})
    merged.update(data.get(STATSGURU_FAILURES_KEY) or {})
    return merged
