#!/usr/bin/env python3
"""Throttle official-XI report refreshes and preserve the existing Telegram post."""
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from scripts.poll_official_xi import parse_kickoff_ist
except ModuleNotFoundError:
    from poll_official_xi import parse_kickoff_ist

try:
    from scripts.xi_validation import validate_official_xi
except ModuleNotFoundError:
    from xi_validation import validate_official_xi

DATA = Path("data/research.json")
COOLDOWN = timedelta(minutes=5)


def fixture_key(data):
    match = data.get("target_match") or {}
    return "|".join(str(match.get(key) or "") for key in ("team_1", "team_2", "date"))


def _receipt_candidates(data):
    return [
        receipt for receipt in (
            data.get("image_delivery"),
            data.get("squad_preview_delivery"),
        )
        if isinstance(receipt, dict)
    ]


def _valid_sha256(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _receipt_is_valid_for_fixture(receipt, key, kickoff):
    """Only a Telegram-confirmed, hash-bound pre-kickoff report can be edited."""
    if receipt.get("target_match_key") != key:
        return False
    if receipt.get("report_stage") not in {"squad_preview", "final_xi"}:
        return False
    if receipt.get("status") != "telegram_confirmed":
        return False
    message_id = receipt.get("telegram_message_id")
    if not isinstance(message_id, int) or isinstance(message_id, bool) or message_id <= 0:
        return False
    if not _valid_sha256(receipt.get("payload_sha256")):
        return False
    if not _valid_sha256(receipt.get("report_data_sha256")):
        return False
    raw = str(receipt.get("first_sent_at") or receipt.get("sent_at") or "").strip()
    try:
        sent_at = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    if sent_at.tzinfo is None or sent_at.utcoffset() is None:
        return False
    return sent_at.astimezone(kickoff.tzinfo) < kickoff


def has_existing_report_receipt(data, key, kickoff):
    return any(
        _receipt_is_valid_for_fixture(receipt, key, kickoff)
        for receipt in _receipt_candidates(data)
    )


def has_final_xi_receipt(data, key, kickoff):
    return any(
        receipt.get("report_stage") == "final_xi"
        and _receipt_is_valid_for_fixture(receipt, key, kickoff)
        for receipt in _receipt_candidates(data)
    )


def last_dispatch_is_recent(data, key, now, cooldown=COOLDOWN):
    marker = data.get("xi_report_dispatch") or {}
    if marker.get("target_match_key") != key:
        return False
    raw = str(marker.get("last_dispatched_at") or "").strip()
    if not raw:
        return False
    try:
        last = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return False
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    return now - last.astimezone(timezone.utc) < cooldown


def prepare(data, now=None):
    """Return (dispatch, updated_data, reason); downstream gates decide whether a first final-XI send is ready."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    key = fixture_key(data)
    if not key or key.count("|") != 2:
        raise SystemExit("Refusing final-XI dispatch: target fixture identity is incomplete.")

    verified, reason = validate_official_xi(data)
    if not verified:
        raise SystemExit("Refusing final-XI dispatch: official XI is not verified for this fixture. " + reason)

    try:
        kickoff = parse_kickoff_ist(data.get("target_match") or {})
    except (TypeError, ValueError) as exc:
        raise SystemExit("Refusing final-XI dispatch: fixture kickoff is missing or malformed. " + str(exc))

    if has_final_xi_receipt(data, key, kickoff):
        return False, data, "A confirmed final-XI Telegram receipt already exists for this fixture."

    existing_report = has_existing_report_receipt(data, key, kickoff)
    after_kickoff = now.astimezone(kickoff.tzinfo) >= kickoff

    if last_dispatch_is_recent(data, key, now):
        return False, data, "Final-XI report refresh was dispatched within the five-minute cooldown."

    data["xi_report_dispatch"] = {
        "target_match_key": key,
        "last_dispatched_at": now.isoformat(),
        "status": "in_place_refresh_requested" if existing_report else "initial_final_xi_send_requested",
    }
    if after_kickoff and existing_report:
        return True, data, "Official XI verified after kickoff; dispatching a live_refresh to edit the existing fixture-bound Telegram report in place."
    if after_kickoff:
        return True, data, "Official XI verified after kickoff; dispatching the final-XI build. Telegram's strict final-XI readiness gate decides whether a first alert is permitted."
    if existing_report:
        return True, data, "Official XI verified; dispatching a live_refresh to edit the existing Telegram report in place."
    return True, data, "Official XI verified before kickoff; dispatching the final-XI report build."


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    dispatch, updated, reason = prepare(data)
    if dispatch:
        DATA.write_text(json.dumps(updated, indent=2, ensure_ascii=False) + chr(10), encoding="utf-8")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write("dispatch=" + ("true" if dispatch else "false") + chr(10))
    print(reason)


if __name__ == "__main__":
    main()
