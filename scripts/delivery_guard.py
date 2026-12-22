"""Idempotency guard for suppressing deliveries of fixtures already terminally cleaned."""


def fixture_was_completed(data, fixture_key):
    marker = data.get("last_completed_fixture_cleanup") or {}
    return (
        marker.get("fixture_key") == fixture_key
        and bool(marker.get("completed_status"))
        and bool(marker.get("completion_source"))
    )
