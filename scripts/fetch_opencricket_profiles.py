#!/usr/bin/env python3
"""Optional free-tier OpenCricket player career-profile supplement.

Starter limits are 1,000 requests/month and 10/minute. This collector is
strictly bounded to the current fixture's published squad/players, uses only
the Starter search/profile endpoints, and never requests paid live or delivery
endpoints. API key is supplied via OPENCRICKET_API_KEY.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
BASE = "https://opencricketapi.com/v1"
SOURCE = "OpenCricket API"
# One run can cover a complete two-team published squad. The upper bound
# protects the Starter API's monthly allowance; the workflow sets 40 explicitly.
MAX_PLAYERS = max(1, min(int(os.getenv("OPENCRICKET_MAX_PLAYERS", "40")), 40))


def norm(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


def api_get(path, key, params=None):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    # OpenCricket's documented authentication contract is Bearer, not X-API-Key.
    request = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + key,
        "Accept": "application/json",
        "User-Agent": "NandiCricketResearch/1.0",
    })
    with urllib.request.urlopen(request, timeout=25) as response:
        payload = json.loads(response.read().decode("utf-8"))
        return payload, dict(response.headers.items()), url


def search_rows(payload):
    """Accept the documented data envelope without assuming list-only responses."""
    data = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("results", "items", "players"):
            rows = data.get(key)
            if isinstance(rows, list):
                return rows
    return []


def exact_player_id(results, player_name):
    wanted = norm(player_name)
    exact = [
        row for row in results
        if isinstance(row, dict) and row.get("type") == "player"
        and norm(row.get("name")) == wanted and row.get("id")
    ]
    return exact[0]["id"] if len(exact) == 1 else None


def profile_record(player_name, payload, endpoint_url):
    data = payload.get("data") or {}
    meta = payload.get("meta") or {}
    if norm(data.get("name")) != norm(player_name) or not isinstance(data.get("career"), dict):
        return None
    source_url = str(meta.get("source_url") or "").strip()
    licence = meta.get("licence")
    sources = [{"provider": "opencricket", "url": endpoint_url}]
    if source_url.startswith("https://"):
        source_name = str(meta.get("source") or "").casefold()
        source_provider = {"cricsheet": "cricsheet", "espn": "espncricinfo"}.get(source_name, "")
        source_entry = {"url": source_url, "licence": licence}
        if source_provider:
            source_entry["provider"] = source_provider
        sources.append(source_entry)
    return {
        "name": data.get("name"),
        "full_name": data.get("full_name"),
        "matches": data.get("matches"),
        "first_date": data.get("first_date"),
        "last_date": data.get("last_date"),
        "career": data.get("career"),
        "recent_matches": data.get("recent_matches") or [],
        "registry_id": data.get("registry_id"),
        "source": SOURCE,
        "source_url": endpoint_url,
        "sources": sources,
        "source_licence": licence,
        "source_note": meta.get("source_note") or meta.get("note"),
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def collect(data, key, max_players=MAX_PLAYERS, get=api_get):
    # Career profiles are useful for the full published squad before toss;
    # the later XI stage automatically narrows the retained player list.
    target = data.get("target_match") or {}
    target_key = "|".join(str(target.get(k) or "") for k in ("team_1", "team_2", "date"))
    batch = data.get("opencricket_profile_batch") or {}
    # Version 1 batches pre-marked the entire selected squad before requests
    # completed. Ignore those stale names once so failed/unreached players can
    # be retried under the corrected success-only ledger.
    prior_names = (list(batch.get("player_names") or [])
                   if batch.get("target_match_key") == target_key and batch.get("version") == 2
                   else [])
    prior_names.extend(
        str(player.get("name") or "")
        for team in (data.get("teams") or [])
        for player in (team.get("players") or [])
        if player.get("opencricket_profile")
    )
    attempted = {norm(name) for name in prior_names if norm(name)}
    force_refresh = os.getenv("OPENCRICKET_FORCE_REFRESH", "").strip() == "1"
    remaining = max(0, int(max_players) - len(attempted))
    if force_refresh:
        remaining = max(1, int(max_players))
    if remaining <= 0 and not force_refresh:
        data["opencricket_profile_status"] = "fixture_quota_capped"
        return 0, ["Skipped: this fixture has already used its configured OpenCricket profile allowance."]

    updated = 0
    errors = []
    team_players = []
    for team in data.get("teams") or []:
        group = []
        for player in team.get("players") or []:
            name = str(player.get("name") or "").strip()
            if name and not player.get("opencricket_profile") and norm(name) not in attempted:
                group.append((name, player))
        team_players.append(group)

    # Round-robin both teams so the small Starter quota is not spent on one squad.
    seen = set()
    unique = []
    while any(team_players):
        for group in team_players:
            if not group:
                continue
            name, player = group.pop(0)
            k = norm(name)
            if k and k not in seen:
                seen.add(k)
                unique.append((name, player))
    selected = unique[:remaining]
    # Do not mark a whole selected batch as attempted before the API calls run.
    # A 429 can stop this collector midway; only successfully completed profiles
    # consume the per-fixture profile allowance. Failed/unreached players remain
    # eligible for a later run instead of being permanently skipped.
    batch_names = list(dict.fromkeys(prior_names))
    data["opencricket_profile_batch"] = {
        "version": 2, "target_match_key": target_key, "player_names": batch_names,
        "requested_players": len(batch_names),
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "request_count": int(batch.get("request_count") or 0),
    }

    last_request = [0.0]
    request_count = [0]
    def rate_limited_get(path, params=None):
        # Respect the Starter tier's 10-request/minute limit and recover from
        # transient provider throttling instead of abandoning the remaining
        # published-squad players after the first HTTP 429.
        for attempt in range(3):
            elapsed = time.monotonic() - last_request[0] if last_request[0] else 6.1
            if last_request[0] and elapsed < 6.1:
                time.sleep(6.1 - elapsed)
            try:
                return get(path, key, params)
            except urllib.error.HTTPError as exc:
                if exc.code != 429 or attempt == 2:
                    raise
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                try:
                    delay = max(6.1, float(retry_after))
                except (TypeError, ValueError):
                    delay = 60.0 * (2 ** attempt)
                time.sleep(min(delay, 300.0))
            finally:
                last_request[0] = time.monotonic()
                request_count[0] += 1

    for name, player in selected:
        try:
            search_payload, _, _ = rate_limited_get("/search", {"q": name, "type": "player", "limit": 10})
            player_id = exact_player_id(search_rows(search_payload), name)
            if not player_id:
                message = name + ": no unique exact-name player match"
                errors.append(message)
                player["opencricket_history_recovery"] = {
                    "status": "IDENTITY_UNVERIFIED", "last_error": message,
                    "checked_at": datetime.now(timezone.utc).isoformat(),
                }
                continue
            profile_payload, _, profile_url = rate_limited_get("/players/" + urllib.parse.quote(player_id, safe="_-"))
            record = profile_record(name, profile_payload, profile_url)
            if not record:
                message = name + ": profile response did not match requested player"
                errors.append(message)
                player["opencricket_history_recovery"] = {
                    "status": "IDENTITY_UNVERIFIED", "last_error": message,
                    "checked_at": datetime.now(timezone.utc).isoformat(),
                }
                continue
            player["opencricket_profile"] = record
            player["opencricket_history_recovery"] = {
                "status": "SOURCE_PROFILE_FOUND", "last_error": "",
                "checked_at": datetime.now(timezone.utc).isoformat(),
            }
            batch_names.append(name)
            updated += 1
        except urllib.error.HTTPError as exc:
            message = name + ": HTTP " + str(exc.code)
            errors.append(message)
            player["opencricket_history_recovery"] = {
                "status": "RETRY_REQUIRED", "last_error": message,
                "checked_at": datetime.now(timezone.utc).isoformat(),
            }
            if exc.code == 429:
                # Stop spending requests while the provider is throttling, but
                # leave this and all unprocessed players out of player_names so
                # the next research run can resume them safely.
                break
        except Exception as exc:
            message = name + ": " + str(exc)[:180]
            errors.append(message)
            player["opencricket_history_recovery"] = {
                "status": "RETRY_REQUIRED", "last_error": message,
                "checked_at": datetime.now(timezone.utc).isoformat(),
            }
    data["opencricket_profile_batch"]["player_names"] = list(dict.fromkeys(batch_names))
    data["opencricket_profile_batch"]["requested_players"] = len(set(norm(name) for name in batch_names))
    data["opencricket_profile_batch"]["request_count"] = int(batch.get("request_count") or 0) + request_count[0]
    data["opencricket_profile_batch"]["checked_at"] = datetime.now(timezone.utc).isoformat()
    data["opencricket_profile_status"] = "success" if updated else ("partial" if errors else "no_new_profiles")
    data["opencricket_profiles_updated"] = updated
    data["opencricket_profiles_checked_at"] = datetime.now(timezone.utc).isoformat()
    data["opencricket_profile_errors"] = errors[:10]
    return updated, errors


def main():
    key = os.getenv("OPENCRICKET_API_KEY", "").strip()
    if not key:
        print("OPENCRICKET_API_KEY is not configured; optional free source skipped.")
        return 0
    data = json.loads(DATA.read_text(encoding="utf-8"))
    updated, errors = collect(data, key)
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("OpenCricket free Starter profile records added: " + str(updated))
    for error in errors[:5]:
        print("Warning: " + error, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
