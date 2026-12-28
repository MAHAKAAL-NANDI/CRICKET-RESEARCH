#!/usr/bin/env python3
"""Authenticated BigBallsData smoke test for the cricket research workflow.

This verifies the configured secret and discovers the BBL records exposed by
the account. It deliberately does not mutate research.json or claim that this
provider supplies first-party playing-XI announcements.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.bigballsdata.com"
USER_AGENT = "Nandi-Cricket-Research/1.0"


class ProviderError(RuntimeError):
    pass


def request_json(path, api_key=None):
    headers = {
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    request = urllib.request.Request(BASE + path, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Do not print response bodies or request headers: never risk leaking
        # credentials through provider error messages or CI logs.
        if exc.code == 401:
            raise ProviderError("BigBallsData rejected BIGBALLSDATA_API_KEY (401).") from None
        if exc.code == 403:
            raise ProviderError("BigBallsData denied this endpoint for the current plan (403).") from None
        if exc.code == 429:
            raise ProviderError("BigBallsData rate limit reached (429).") from None
        raise ProviderError("BigBallsData request failed with HTTP " + str(exc.code) + ".") from None
    except (urllib.error.URLError, TimeoutError):
        raise ProviderError("BigBallsData request could not reach the API.") from None
    except json.JSONDecodeError:
        raise ProviderError("BigBallsData returned invalid JSON.") from None
    if not isinstance(payload, dict):
        raise ProviderError("BigBallsData returned an unexpected response envelope.")
    if payload.get("error"):
        code = (payload.get("error") or {}).get("code", "provider_error")
        raise ProviderError("BigBallsData returned provider error: " + str(code)[:80] + ".")
    return payload


def extract_list(payload):
    data = payload.get("data")
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("data", "series", "matches", "items"):
            value = data.get(key)
            if isinstance(value, list):
                return value
    return []


def main():
    key = os.environ.get("BIGBALLSDATA_API_KEY", "").strip()
    if not key:
        print("BIGBALLSDATA_API_KEY is not configured; optional provider check skipped.")
        return 0

    try:
        account = request_json("/v1/user/me", key)
        account_data = account.get("data")
        if not isinstance(account_data, dict) or not account_data.get("plan"):
            raise ProviderError("BigBallsData authentication response was missing account/plan details.")
        plan = str(account_data.get("plan"))
        limits = account_data.get("limits") or {}
        per_day = limits.get("per_day", "unknown")
        per_minute = limits.get("per_minute", "unknown")

        series_payload = request_json("/v1/cricket/series", key)
        series = extract_list(series_payload)
        if not series:
            raise ProviderError("BigBallsData authenticated, but returned no cricket series records.")

        bbl = [
            row for row in series
            if isinstance(row, dict)
            and "big bash league" in str(row.get("name") or row.get("league") or "").casefold()
        ]
        if not bbl:
            print("BigBallsData authenticated. Plan=" + plan +
                  "; quota=" + str(per_day) + "/day, " + str(per_minute) +
                  "/minute; BBL series not present in the account's cricket series response.")
            return 0

        # A small read-only sample confirms that the BBL match route is reachable.
        query = urllib.parse.urlencode({"series": "Big Bash League", "limit": 5})
        matches_payload = request_json("/v1/cricket/matches?" + query, key)
        matches = extract_list(matches_payload)
        print("BigBallsData authenticated. Plan=" + plan +
              "; quota=" + str(per_day) + "/day, " + str(per_minute) +
              "/minute; BBL series=" + str(len(bbl)) +
              "; BBL match sample rows=" + str(len(matches)) + ".")
        if matches:
            latest = matches[0]
            if isinstance(latest, dict):
                print("Latest BBL API sample: " +
                      str(latest.get("date") or latest.get("starting_at") or "date unavailable") +
                      "; status=" + str(latest.get("status") or "unknown") + ".")
        print("Note: this is an authentication/coverage check only; it does not populate player histories or verify official XIs.")
        return 0
    except ProviderError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
