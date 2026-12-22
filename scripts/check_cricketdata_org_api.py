#!/usr/bin/env python3
"""Read-only smoke check for CricketData.org's documented free score API.

No response data is persisted and the key is never printed. This check does
not imply historical scorecard/player-history collection is integrated.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.cricapi.com/v1/cricScore"


def main():
    key = os.environ.get("CRICKETDATA_ORG_API_KEY", "").strip()
    if not key:
        print("CRICKETDATA_ORG_API_KEY is not configured; optional source check skipped.")
        return 0
    url = BASE + "?" + urllib.parse.urlencode({"apikey": key})
    request = urllib.request.Request(url, headers={"Accept": "application/json",
        "User-Agent": "Nandi-Cricket-Research/1.0"}, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status = response.status
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        print("CricketData.org returned HTTP " + str(exc.code) + ".", file=sys.stderr)
        return 1
    except (urllib.error.URLError, TimeoutError):
        print("CricketData.org API could not be reached.", file=sys.stderr)
        return 1
    except (UnicodeDecodeError, json.JSONDecodeError):
        print("CricketData.org returned invalid JSON.", file=sys.stderr)
        return 1
    if status != 200 or not isinstance(payload, dict) or payload.get("status") != "success":
        message = str(payload.get("reason") or payload.get("message") or "API status was not success") if isinstance(payload, dict) else "unexpected response envelope"
        print("CricketData.org API key check failed: " + message[:180] + ".", file=sys.stderr)
        return 1
    rows = payload.get("data")
    count = len(rows) if isinstance(rows, (list, dict)) else 0
    info = payload.get("info") if isinstance(payload.get("info"), dict) else {}
    quota = info.get("hitsLimit", "not supplied")
    used = info.get("hitsToday", "not supplied")
    print("CricketData.org key accepted; current-score sample rows=" + str(count) +
          "; API-reported hits today=" + str(used) + "/" + str(quota) + ".")
    print("Smoke check only: current score API is not a historical match/player/venue collector.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
