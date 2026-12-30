"""Authenticated Google Search discovery through Serper.

Search results are discovery hints only. Callers must fetch and validate the
linked source pages before using any result as cricket evidence.
"""
from __future__ import annotations

import html
import json
import os
import urllib.error
import urllib.request
from typing import Any


SERPER_ENDPOINT = "https://google.serper.dev/search"


class SerperSearchError(RuntimeError):
    """Raised when Google discovery cannot be completed safely."""


def search_google(query: str, *, api_key: str | None = None,
                  opener=None, num: int = 20) -> list[dict[str, Any]]:
    """Return Serper organic results for a query without treating snippets as evidence."""
    key = (api_key if api_key is not None else os.environ.get("SERPER_API_KEY", "")).strip()
    if not key:
        raise SerperSearchError("SERPER_API_KEY is not configured in the environment.")
    query = str(query or "").strip()
    if not query:
        raise ValueError("Google search query must not be empty.")
    if not 1 <= int(num) <= 100:
        raise ValueError("Serper result count must be between 1 and 100.")

    payload = json.dumps({"q": query, "num": int(num)}).encode("utf-8")
    request = urllib.request.Request(
        SERPER_ENDPOINT,
        data=payload,
        headers={
            "X-API-KEY": key,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "MAHAKAAL-Cricket-Research/1.0",
        },
        method="POST",
    )
    send = opener or urllib.request.urlopen
    try:
        with send(request, timeout=25) as response:
            status = getattr(response, "status", 200)
            if status != 200:
                raise SerperSearchError(f"Serper returned HTTP {status}.")
            raw = response.read()
    except urllib.error.HTTPError as exc:
        # Never include request headers or the API key in error output.
        raise SerperSearchError(f"Serper returned HTTP {exc.code}.") from None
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
    organic = data.get("organic")
    if organic is None:
        organic = []
    if not isinstance(organic, list):
        raise SerperSearchError("Serper organic results had an unexpected format.")

    results = []
    for item in organic:
        if not isinstance(item, dict):
            continue
        link = str(item.get("link") or "").strip()
        if not link.startswith("https://"):
            continue
        results.append({
            "title": str(item.get("title") or "").strip(),
            "link": link,
            "snippet": str(item.get("snippet") or "").strip(),
        })
    return results


def search_google_html(query: str, *, num: int = 100, opener=None) -> str:
    """Compatibility adapter for existing HTML-anchor discovery parsers."""
    anchors = []
    for result in search_google(query, num=min(max(int(num), 1), 100), opener=opener):
        title = html.escape(result["title"] or result["link"])
        href = html.escape(result["link"], quote=True)
        anchors.append(f'<a href="{href}">{title}</a>')
    return "\n".join(anchors)
