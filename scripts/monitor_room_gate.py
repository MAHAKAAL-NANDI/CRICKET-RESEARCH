"""Fail-closed scheduled activation gate for the live Monitor Room (Setup 2)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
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
    watch_start = kickoff - timedelta(hours=1)
    if current < watch_start:
        return False, "Monitor Room is waiting for the kickoff-minus-one-hour activation boundary."

    # GOOGLE IT may persist the confirmed delivery under either field:
    # image_delivery (final report) or squad_preview_delivery (published squads).
    # Check both so a valid, fixture-bound preview receipt cannot be hidden by
    # an empty/stale image_delivery field.
    receipts = [
        data.get("image_delivery"),
        data.get("squad_preview_delivery"),
    ]
    receipts = [receipt for receipt in receipts if isinstance(receipt, dict)]
    if not receipts:
        return False, "No verified Telegram report receipt exists."

    matching = [receipt for receipt in receipts if receipt.get("target_match_key") == key]
    if not matching:
        return False, "Telegram receipt belongs to a different fixture."

    failure_reasons = []
    for receipt in matching:
        if receipt.get("report_stage") not in {"squad_preview", "final_xi"}:
            failure_reasons.append("Telegram receipt is not for a verified GOOGLE IT report.")
            continue
        if receipt.get("status") != "telegram_confirmed":
            failure_reasons.append("Telegram has not confirmed the verified GOOGLE IT report.")
            continue

        message_id = receipt.get("telegram_message_id")
        if not isinstance(message_id, int) or isinstance(message_id, bool) or message_id <= 0:
            failure_reasons.append("Telegram receipt has no valid message ID.")
            continue
        if not _valid_sha256(receipt.get("payload_sha256")):
            failure_reasons.append("Telegram receipt has no valid report-image SHA-256.")
            continue
        if not _valid_sha256(receipt.get("report_data_sha256")):
            failure_reasons.append("Telegram receipt has no valid report-data SHA-256.")
            continue

        try:
            sent_at = datetime.fromisoformat(
                str(receipt.get("first_sent_at") or receipt.get("sent_at") or "").replace("Z", "+00:00")
            )
        except (TypeError, ValueError):
            failure_reasons.append("Telegram receipt send timestamp is malformed.")
            continue
        if sent_at.tzinfo is None or sent_at.utcoffset() is None:
            failure_reasons.append("Telegram receipt send timestamp must include a timezone.")
            continue
        if sent_at.astimezone(kickoff.tzinfo) >= kickoff:
            failure_reasons.append("The verified GOOGLE IT Telegram report was not sent before kickoff.")
            continue

        return True, "verified GOOGLE IT Telegram receipt exists and the kickoff-minus-one-hour boundary has arrived."

    return False, failure_reasons[0] if failure_reasons else "No valid GOOGLE IT Telegram receipt exists."
