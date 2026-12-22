#!/usr/bin/env python3
"""Read-only Roanuz Cricket API authentication smoke check.

Uses the documented v5 auth endpoint. Requires both project key and API key
stored in Actions secrets. Never logs credentials or the access token.
"""
import json
import os
import sys
import urllib.error
import urllib.request

BASE = "https://api.sports.roanuz.com/v5/core"


def main():
    project = os.environ.get("ROANUZ_CRICKET_PROJECT_KEY", "").strip()
    api_key = os.environ.get("ROANUZ_CRICKET_API_KEY", "").strip()
    if not project and not api_key:
        print("Roanuz credentials are not configured; optional source check skipped.")
        return 0
    if not project or not api_key:
        print("Roanuz check requires both ROANUZ_CRICKET_PROJECT_KEY and ROANUZ_CRICKET_API_KEY.", file=sys.stderr)
        return 1
    url = BASE + "/" + project + "/auth/"
    body = json.dumps({"api_key": api_key}).encode("utf-8")
    request = urllib.request.Request(url, data=body, headers={"Accept": "application/json",
        "Content-Type": "application/json", "User-Agent": "Nandi-Cricket-Research/1.0"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status = response.status
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            print("Roanuz rejected credentials or denied project access (HTTP " + str(exc.code) + ").", file=sys.stderr)
        else:
            print("Roanuz authentication endpoint returned HTTP " + str(exc.code) + ".", file=sys.stderr)
        return 1
    except (urllib.error.URLError, TimeoutError):
        print("Roanuz API could not be reached.", file=sys.stderr)
        return 1
    except (UnicodeDecodeError, json.JSONDecodeError):
        print("Roanuz returned invalid JSON.", file=sys.stderr)
        return 1
    data = payload.get("data") if isinstance(payload, dict) else None
    token = data.get("token") if isinstance(data, dict) else None
    if status != 200 or not isinstance(token, str) or not token:
        print("Roanuz authentication response did not contain an access token.", file=sys.stderr)
        return 1
    print("Roanuz project authentication succeeded (HTTP 200). Access token is withheld.")
    print("Authentication smoke check only: no player timeline or match data was collected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
