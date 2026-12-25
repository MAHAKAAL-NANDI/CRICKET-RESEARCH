#!/usr/bin/env python3
"""Throttle official-XI report build dispatches until a final Telegram receipt exists."""
import json
import os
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


def has_final_xi_receipt(data, key):
    receipt = data.get("image_delivery") or {}
    message_id = receipt.get("telegram_message_id")
    return (
        receipt.get("target_match_key") == key
        and receipt.get("report_stage") == "final_xi"
        and receipt.get("status") == "telegram_confirmed"
        and bool(receipt.get("sent_at"))
        and isinstance(message_id, int)
        and not isinstance(message_id, bool)
        and message_id > 0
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
    """Return (dispatch, updated_data, reason); require exact-fixture verified XI."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    key = fixture_key(data)
    if not key or key.count("|") != 2:
        raise SystemExit("Refusing final-XI dispatch: target fixture identity is incomplete.")
    verified, reason = validate_official_xi(data)
    if not verified:
        raise SystemExit("Refusing final-XI dispatch: official XI is not verified for this fixture. " + reason)
    if has_final_xi_receipt(data, key):
        return False, data, "A confirmed final-XI Telegram receipt already exists for this fixture."
    try:
        kickoff = parse_kickoff_ist(data.get("target_match") or {})
    except (TypeError, ValueError) as exc:
        raise SystemExit("Refusing final-XI dispatch: fixture kickoff is missing or malformed. " + str(exc))
    if now.astimezone(kickoff.tzinfo) >= kickoff:
        return False, data, "Kickoff has passed; watcher will not initiate a new Telegram report send."
    if last_dispatch_is_recent(data, key, now):
        return False, data, "Final-XI report build was dispatched within the five-minute cooldown."
    data["xi_report_dispatch"] = {
        "target_match_key": key,
        "last_dispatched_at": now.isoformat(),
        "status": "dispatch_requested",
    }
    return True, data, "Dispatching a final-XI report build; retries are throttled to one per five minutes."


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
