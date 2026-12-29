"""Fail-closed activation gate for the live Monitor Room (Setup 2)."""
from __future__ import annotations

from datetime import datetime, timezone
import re

from scripts.poll_cricbuzz_dismissals import validate_registered_official_xi


def fixture_key(data: dict) -> str:
    match = data.get("target_match") or {}
    values = [str(match.get(key) or "").strip() for key in ("team_1", "team_2", "date")]
    return "|".join(values) if all(values) else ""


def _valid_sha256(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def validate_monitor_room_activation(data: dict, now=None) -> tuple[bool, str]:
    """Require a verified exact XI and a confirmed final-XI Telegram receipt."""
    if not isinstance(data, dict):
        return False, "Research data is not an object."

    key = fixture_key(data)
    if not key:
        return False, "The active fixture identity is incomplete."

    xi_ok, xi_reason = validate_registered_official_xi(data)
    if not xi_ok:
        return False, "Official XI/registered player lists are not verified: " + xi_reason

    receipt = data.get("image_delivery")
    if not isinstance(receipt, dict):
        return False, "No final-XI Telegram delivery receipt exists."

    if receipt.get("target_match_key") != key:
        return False, "Telegram receipt belongs to a different fixture."
    if receipt.get("report_stage") != "final_xi":
        return False, "Telegram receipt is not for the final-XI report."
    if receipt.get("status") != "telegram_confirmed":
        return False, "Telegram has not confirmed final-XI report delivery."

    message_id = receipt.get("telegram_message_id")
    if not isinstance(message_id, int) or isinstance(message_id, bool) or message_id <= 0:
        return False, "Telegram receipt has no valid message ID."
    if not receipt.get("sent_at"):
        return False, "Telegram receipt has no confirmed send timestamp."
    if not _valid_sha256(receipt.get("payload_sha256")):
        return False, "Telegram receipt has no valid report-image SHA-256."
    if not _valid_sha256(receipt.get("report_data_sha256")):
        return False, "Telegram receipt has no valid report-data SHA-256."

    try:
        sent_at = datetime.fromisoformat(str(receipt["sent_at"]).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False, "Telegram receipt send timestamp is malformed."
    if sent_at.tzinfo is None or sent_at.utcoffset() is None:
        return False, "Telegram receipt send timestamp must include a timezone."
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        current = current.replace(tzinfo=timezone.utc)
    if sent_at.astimezone(timezone.utc) > current.astimezone(timezone.utc):
        return False, "Telegram receipt timestamp is in the future."

    return True, "final-XI Telegram receipt and exact verified playing XIs are confirmed."
