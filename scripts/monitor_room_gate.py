"""Fail-closed scheduled activation gate for the live Monitor Room (Setup 2)."""
from __future__ import annotations

from datetime import datetime, timezone
import re

from scripts.poll_official_xi import parse_kickoff_ist


def fixture_key(data: dict) -> str:
    match = data.get("target_match") or {}
    values = [str(match.get(key) or "").strip() for key in ("team_1", "team_2", "date")]
    return "|".join(values) if all(values) else ""


def _valid_sha256(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def validate_monitor_room_activation(data: dict, now=None) -> tuple[bool, str]:
    """Require a verified report receipt and wait until exactly T-minus-one-hour.

    Official-XI verification is deliberately independent: the XI watchdog starts
    at the same one-hour boundary and keeps polling every five minutes. Monitor
    Room must not wait for XI confirmation before becoming active.
    """
    if not isinstance(data, dict):
        return False, "Research data is not an object."

    match = data.get("target_match") or {}
    key = fixture_key(data)
    if not key:
        return False, "The active fixture identity is incomplete."

    try:
        kickoff = parse_kickoff_ist(match)
    except (TypeError, ValueError) as exc:
        return False, "The scheduled fixture kickoff is missing or invalid: " + str(exc)

    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        return False, "Current time must include a timezone."
    current = current.astimezone(kickoff.tzinfo)
    watch_start = kickoff.replace() - __import__("datetime").timedelta(hours=1)
    if current < watch_start:
        return False, "Monitor Room is waiting for the kickoff-minus-one-hour activation boundary."

    receipt = data.get("image_delivery")
    if not isinstance(receipt, dict):
        return False, "No verified Telegram report receipt exists."

    if receipt.get("target_match_key") != key:
        return False, "Telegram receipt belongs to a different fixture."
    if receipt.get("report_stage") not in {"squad_preview", "final_xi"}:
        return False, "Telegram receipt is not for a verified GOOGLE IT report."
    if receipt.get("status") != "telegram_confirmed":
        return False, "Telegram has not confirmed the verified GOOGLE IT report."

    message_id = receipt.get("telegram_message_id")
    if not isinstance(message_id, int) or isinstance(message_id, bool) or message_id <= 0:
        return False, "Telegram receipt has no valid message ID."
    if not _valid_sha256(receipt.get("payload_sha256")):
        return False, "Telegram receipt has no valid report-image SHA-256."
    if not _valid_sha256(receipt.get("report_data_sha256")):
        return False, "Telegram receipt has no valid report-data SHA-256."

    try:
        sent_at = datetime.fromisoformat(
            str(receipt.get("first_sent_at") or receipt.get("sent_at") or "").replace("Z", "+00:00")
        )
    except (TypeError, ValueError):
        return False, "Telegram receipt send timestamp is malformed."
    if sent_at.tzinfo is None or sent_at.utcoffset() is None:
        return False, "Telegram receipt send timestamp must include a timezone."
    if sent_at.astimezone(kickoff.tzinfo) >= kickoff:
        return False, "The verified GOOGLE IT Telegram report was not sent before kickoff."

    return True, "verified GOOGLE IT Telegram receipt exists and the kickoff-minus-one-hour boundary has arrived."
