#!/usr/bin/env python3
"""Small authenticated OpenCricket API smoke test; makes one Starter-plan request.

This deliberately does not claim to fill player histories. It verifies that the
GitHub Actions secret is present, accepted, and reports the plan/quota headers.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://opencricketapi.com/v1/search"


def main():
    key = os.environ.get("OPENCRICKET_API_KEY", "").strip()
    if not key:
        print("OPENCRICKET_API_KEY is not configured; smoke test skipped.")
        return 0

    query = urllib.parse.urlencode({"q": "Sydney Thunder", "type": "team", "limit": 1})
    request = urllib.request.Request(
        BASE + "?" + query,
        headers={
            "Authorization": "Bearer " + key,
            "Accept": "application/json",
            "User-Agent": "Nandi-Cricket-Research/1.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
            plan = response.headers.get("X-Plan", "unknown")
            remaining = response.headers.get("X-Quota-Remaining", "unknown")
            limit = response.headers.get("X-Quota-Limit", "unknown")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:500]
        if exc.code == 429:
            print("OpenCricket API quota/rate limit reached: " + body, file=sys.stderr)
        elif exc.code == 401:
            print("OpenCricket API rejected OPENCRICKET_API_KEY (401).", file=sys.stderr)
        else:
            print("OpenCricket API smoke test failed HTTP " + str(exc.code) + ": " + body, file=sys.stderr)
        return 1
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print("OpenCricket API smoke test failed: " + str(exc), file=sys.stderr)
        return 1

    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list) or not isinstance(payload.get("meta"), dict):
        print("OpenCricket API response did not match documented JSON envelope.", file=sys.stderr)
        return 1
    print("OpenCricket API authenticated successfully. Plan=" + plan +
          "; quota_remaining=" + remaining + "/" + limit +
          "; search_results=" + str(len(payload["data"])) + ".")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
