"""Idempotency guard for suppressing delivery of a fixture already purged."""
import hashlib


def fixture_was_completed(data, fixture_key):
    marker = data.get("last_completed_fixture_cleanup") or {}
    token = hashlib.sha256(str(fixture_key).encode("utf-8")).hexdigest()
    return bool(fixture_key) and marker.get("fixture_token") == token
