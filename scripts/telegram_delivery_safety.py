"""Conservative Telegram delivery state helpers.

Telegram Bot API sendPhoto has no idempotency key. A persisted send_pending
receipt therefore blocks an automatic retry after an ambiguous interruption.
An operator must reconcile the Telegram chat and resolve that receipt manually.
"""
from __future__ import annotations


def is_unchanged_edit_response(status_code: int, response_body: str, edit_existing: bool) -> bool:
    """Treat Telegram's exact unchanged-media response as success only for a known message edit."""
    if status_code != 400 or not edit_existing:
        return False
    import json
    try:
        payload = json.loads(response_body)
    except (TypeError, ValueError):
        return False
    description = str(payload.get("description") or "").casefold()
    return payload.get("error_code") == 400 and "message is not modified" in description


def has_valid_message_id(receipt: dict) -> bool:
    value = receipt.get("telegram_message_id")
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def unresolved_send_for_fixture(receipt: dict, target_match_key: str) -> bool:
    return (
        receipt.get("target_match_key") == target_match_key
        and receipt.get("status") == "send_pending"
        and not has_valid_message_id(receipt)
    )


def make_pending_receipt(
    previous: dict,
    target_match_key: str,
    report_stage: str,
    payload_sha256: str,
    report_data_sha256: str,
    workflow_run_id: str,
    now: str,
) -> dict:
    if previous.get("target_match_key") == target_match_key:
        first_sent = previous.get("first_sent_at") or previous.get("sent_at") or now
    else:
        first_sent = now
    return {
        "target_match_key": target_match_key,
        "report_stage": report_stage,
        "first_sent_at": first_sent,
        "send_started_at": now,
        "sent_at": None,
        "status": "send_pending",
        "telegram_message_id": None,
        "payload_sha256": payload_sha256,
        "report_data_sha256": report_data_sha256,
        "workflow_run_id": workflow_run_id,
    }


def is_unchanged_edit_response(status_code: int, response_body: str, edit_existing: bool) -> bool:
    """Return true only for Telegram's exact unchanged-media response on an edit.

    A no-op edit is safe to treat as confirmed because the existing Telegram
    message is already present and has the same content. Never suppress this
    response for a first-time sendPhoto request.
    """
    if status_code != 400 or not edit_existing:
        return False
    import json

    try:
        payload = json.loads(response_body)
    except (TypeError, ValueError):
        return False
    description = str(payload.get("description") or "").casefold()
    return (
        payload.get("error_code") == 400
        and "message is not modified" in description
    )
