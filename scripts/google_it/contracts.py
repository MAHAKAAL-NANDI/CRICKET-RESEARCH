"""Typed section and evidence contracts for the independent GOOGLE IT setup."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class SectionStatus(StrEnum):
    COMPLETE_VERIFIED = "complete_verified"
    INCOMPLETE_SEARCHING = "incomplete_searching"
    BLOCKED_SOURCE_ACCESS = "blocked_source_access"
    NOT_FOUND_AFTER_EXHAUSTIVE_SEARCH = "not_found_after_exhaustive_search"
    REJECTED_INVALID_EVIDENCE = "rejected_invalid_evidence"


@dataclass(frozen=True)
class SectionSpec:
    key: str
    description: str
    required_records: int
    independent_collector: bool = True


SECTION_SPECS = (
    SectionSpec("h2h_last_5", "Latest five actual meetings between the target teams", 5),
    SectionSpec("team_a_form_last_5", "Team A latest five completed matches", 5),
    SectionSpec("team_b_form_last_5", "Team B latest five completed matches", 5),
    SectionSpec("venue_last_10", "Latest ten eligible men's T20-family matches at the exact ground", 10),
    SectionSpec("team_a_same_ground_last_5", "Team A latest five eligible matches at the exact ground", 5),
    SectionSpec("team_b_same_ground_last_5", "Team B latest five eligible matches at the exact ground", 5),
    SectionSpec("published_squads", "Full published squads for both teams", 2),
    SectionSpec("player_histories", "Verified batting and bowling history for every published-squad player", 1),
)

VENUE_METRIC_KEYS = (
    "average_first_innings",
    "average_second_innings",
    "highest_completed_innings",
    "lowest_completed_innings",
    "highest_successful_chase",
    "lowest_successful_defence",
)

QUALIFYING_FORMATS = frozenset({"T20", "T20I", "IT20"})
EXCLUDED_RESULT_TERMS = (
    "DLS", "Duckworth", "revised target", "no result", "abandoned",
    "washed out", "cancelled",
)


def section_keys() -> tuple[str, ...]:
    """Return stable section identifiers in report order."""
    return tuple(spec.key for spec in SECTION_SPECS)


def is_section_complete(
    key: str,
    *,
    verified_record_count: int,
    required_field_count: int,
    populated_required_field_count: int,
    validation_errors: int,
) -> bool:
    """Fail closed: count and every required field must validate."""
    spec = next((item for item in SECTION_SPECS if item.key == key), None)
    if spec is None:
        raise KeyError(f"Unknown GOOGLE IT section: {key}")
    return (
        verified_record_count >= spec.required_records
        and required_field_count > 0
        and populated_required_field_count == required_field_count
        and validation_errors == 0
    )
