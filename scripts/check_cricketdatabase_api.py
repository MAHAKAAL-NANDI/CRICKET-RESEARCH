#!/usr/bin/env python3
"""Read-only Cricket Database API authentication check.

This validates CRICKET_DATABASE_API_KEY without printing or persisting it.
It does not claim data collection or official-XI verification.
"""
import json
import os
import sys
import urllib.error
import urllib.request

BASE = "https://api.cricketdatabase.com/v1"


def main():
    key = os.environ.get("CRICKET_DATABASE_API_KEY", "").strip()
    if not key:
        print("CRICKET_DATABASE_API_KEY is not configured; optional provider check skipped.")
        return 0
    request = urllib.request.Request(
        BASE + "/usage",
        headers={"Accept": "application/json", "Authorization": "Bearer " + key,
                  "User-Agent": "Nandi-Cricket-Research/1.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status = response.status
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            print("Cricket Database API key was rejected or lacks access (HTTP " + str(exc.code) + ").", file=sys.stderr)
        elif exc.code == 429:
            print("Cricket Database API quota/rate limit returned HTTP 429.", file=sys.stderr)
        else:
            print("Cricket Database API returned HTTP " + str(exc.code) + ".", file=sys.stderr)
        return 1
    except (urllib.error.URLError, TimeoutError):
        print("Cricket Database API could not be reached.", file=sys.stderr)
        return 1
    except json.JSONDecodeError:
        print("Cricket Database API returned invalid JSON.", file=sys.stderr)
        return 1
    if status != 200 or not isinstance(payload, dict) or not isinstance(payload.get("data"), (dict, list)):
        print("Cricket Database API returned an unexpected response envelope.", file=sys.stderr)
        return 1
    meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
    plan = str(meta.get("plan") or "unknown")
    print("Cricket Database API authentication succeeded (HTTP 200); plan=" + plan + ".")
    print("Authentication smoke check only: this step does not collect match/player/venue data or verify official XIs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
