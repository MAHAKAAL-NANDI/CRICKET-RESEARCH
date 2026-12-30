"""Authenticated Google Search discovery through Serper with Google CSE fallback.

Search results are discovery hints only. Callers must fetch and validate the
linked source pages before using any result as cricket evidence.
"""
from __future__ import annotations

import html
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

SERPER_ENDPOINT = "https://google.serper.dev/search"
GOOGLE_CSE_ENDPOINT = "https://www.googleapis.com/customsearch/v1"


class SerperSearchError(RuntimeError):
    """Raised when Google discovery cannot be completed safely."""


def _normalize_organic(items: Any) -> list[dict[str, str]]:
    if not isinstance(items, list):
        raise SerperSearchError("Google search provider returned an unexpected result format.")
    results = []
    for item in items:
        if not isinstance(item, dict):
            continue
        link = str(item.get("link") or "").strip()
        if link.startswith("https://"):
            results.append({
                "title": str(item.get("title") or "").strip(),
                "link": link,
                "snippet": str(item.get("snippet") or "").strip(),
            })
    return results


def _serper_search(query: str, key: str, *, opener=None, num: int = 20):
    payload = json.dumps({"q": query, "num": int(num)}).encode("utf-8")
    request = urllib.request.Request(
        SERPER_ENDPOINT, data=payload,
        headers={"X-API-KEY": key, "Content-Type": "application/json",
                 "Accept": "application/json", "User-Agent": "MAHAKAAL-Cricket-Research/1.0"},
        method="POST",
    )
    send = opener or urllib.request.urlopen
    try:
        with send(request, timeout=25) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        # Keep provider diagnostics useful without ever printing request headers.
        detail = ""
        try:
            detail = exc.read(512).decode("utf-8", errors="replace").replace("\n", " ")[:300]
        except Exception:
            pass
        raise SerperSearchError(
            f"Serper returned HTTP {exc.code}" + (f": {detail}" if detail else "") + "."
        ) from None
    except urllib.error.URLError as exc:
        raise SerperSearchError(f"Serper request failed: {exc.reason}.") from None
    except TimeoutError:
        raise SerperSearchError("Serper request timed out.") from None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise SerperSearchError("Serper returned invalid JSON.") from None
    if not isinstance(data, dict):
        raise SerperSearchError("Serper returned an unexpected response.")
    organic = data.get("organic")\n    if organic is None:\n        organic = []\n    return _normalize_organic(organic)


def _google_cse_search(query: str, key: str, cx: str, *, opener=None, num: int = 20):
    params = urllib.parse.urlencode({
        "key": key, "cx": cx, "q": query, "num": min(int(num), 10),
    })
    request = urllib.request.Request(
        GOOGLE_CSE_ENDPOINT + "?" + params,
        headers={"Accept": "application/json", "User-Agent": "MAHAKAAL-Cricket-Research/1.0"},
    )
    send = opener or urllib.request.urlopen
    try:
        with send(request, timeout=25) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raise SerperSearchError(f"Google CSE fallback returned HTTP {exc.code}.") from None
    except urllib.error.URLError as exc:
        raise SerperSearchError(f"Google CSE fallback request failed: {exc.reason}.") from None
    except TimeoutError:
        raise SerperSearchError("Google CSE fallback request timed out.") from None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise SerperSearchError("Google CSE fallback returned invalid JSON.") from None
    if not isinstance(data, dict):
        raise SerperSearchError("Google CSE fallback returned an unexpected response.")
    items = data.get("items") or []
    if not isinstance(items, list):
        raise SerperSearchError("Google CSE fallback returned an unexpected result format.")
    return _normalize_organic(items)


def search_google(query: str, *, api_key: str | None = None,
                  opener=None, num: int = 20) -> list[dict[str, Any]]:
    """Search Google through Serper first, then configured Google CSE."""
    query = str(query or "").strip()
    if not query:
        raise ValueError("Google search query must not be empty.")
    if not 1 <= int(num) <= 100:
        raise ValueError("Google search result count must be between 1 and 100.")

    key = (api_key if api_key is not None else os.environ.get("SERPER_API_KEY", "")).strip()
    cse_key = os.environ.get("GOOGLE_CSE_API_KEY", "").strip()
    cse_cx = os.environ.get("GOOGLE_CSE_CX", "").strip()
    serper_error = None
    if key:
        try:
            return _serper_search(query, key, opener=opener, num=num)
        except SerperSearchError as exc:
            serper_error = str(exc)
    else:
        serper_error = "SERPER_API_KEY is not configured."

    if cse_key and cse_cx:
        try:
            results = _google_cse_search(query, cse_key, cse_cx, opener=opener, num=num)
            print("Google Search provider: Google CSE fallback used after Serper failure.", flush=True)
            return results
        except SerperSearchError as exc:
            raise SerperSearchError(f"{serper_error} Google CSE fallback also failed: {exc}") from None

    raise SerperSearchError(
        f"{serper_error} Configure GOOGLE_CSE_API_KEY and GOOGLE_CSE_CX for the approved fallback."
    )


def search_google_html(query: str, *, num: int = 100, opener=None) -> str:
    """Compatibility adapter for existing HTML-anchor discovery parsers."""
    anchors = []
    for result in search_google(query, num=min(max(int(num), 1), 100), opener=opener):
        title = html.escape(result["title"] or result["link"])
        href = html.escape(result["link"], quote=True)
        anchors.append(f'<a href="{href}">{title}</a>')
    return "\n".join(anchors)
