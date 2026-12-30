import io
import json
import urllib.error

import pytest

from scripts.serper_search import (
    SerperSearchError,
    search_google,
    search_google_html,
)


class Response:
    status = 200

    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


def test_search_google_posts_query_and_returns_only_https_organic_results():
    seen = {}

    def opener(request, timeout):
        seen["url"] = request.full_url
        seen["method"] = request.get_method()
        seen["key"] = request.get_header("X-api-key")
        seen["payload"] = json.loads(request.data)
        seen["timeout"] = timeout
        return Response(json.dumps({
            "organic": [
                {"title": "Scorecard", "link": "https://www.espncricinfo.com/series/x/full-scorecard", "snippet": "hint"},
                {"title": "Unsafe", "link": "http://example.com"},
                {"title": "No URL"},
            ]
        }).encode())

    results = search_google("ground T20 scorecard", api_key="test-secret", opener=opener)

    assert seen == {
        "url": "https://google.serper.dev/search",
        "method": "POST",
        "key": "test-secret",
        "payload": {"q": "ground T20 scorecard", "num": 20},
        "timeout": 25,
    }
    assert results == [{
        "title": "Scorecard",
        "link": "https://www.espncricinfo.com/series/x/full-scorecard",
        "snippet": "hint",
    }]


def test_search_google_requires_secret_without_exposing_it(monkeypatch):
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    with pytest.raises(SerperSearchError, match="SERPER_API_KEY"):
        search_google("player T20 history", api_key="")


def test_search_google_uses_environment_secret(monkeypatch):
    monkeypatch.setenv("SERPER_API_KEY", "environment-key")

    def opener(request, timeout):
        assert request.get_header("X-api-key") == "environment-key"
        return Response(b'{"organic": []}')

    assert search_google("venue scorecards", opener=opener) == []


def test_search_google_reports_http_errors_without_leaking_credentials():
    def opener(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 403, "forbidden", {}, io.BytesIO(b"secret"))

    with pytest.raises(SerperSearchError, match="HTTP 403") as error:
        search_google("query", api_key="do-not-leak", opener=opener)
    assert "do-not-leak" not in str(error.value)


def test_search_google_rejects_invalid_json():
    with pytest.raises(SerperSearchError, match="invalid JSON"):
        search_google("query", api_key="test", opener=lambda *a, **k: Response(b"not-json"))


def test_search_google_rejects_unexpected_organic_shape():
    with pytest.raises(SerperSearchError, match="unexpected format"):
        search_google("query", api_key="test", opener=lambda *a, **k: Response(b'{"organic": {}}'))


def test_search_google_html_is_only_discovery_anchor_markup():
    def opener(request, timeout):
        return Response(json.dumps({
            "organic": [{"title": "Player profile", "link": "https://www.espncricinfo.com/cricketers/player-123"}]
        }).encode())

    result = search_google_html("player profile", num=20, opener=opener)
    assert '<a href="https://www.espncricinfo.com/cricketers/player-123">Player profile</a>' in result


def test_search_google_rejects_empty_query_and_invalid_result_count():
    with pytest.raises(ValueError, match="query"):
        search_google(" ", api_key="test")
    with pytest.raises(ValueError, match="between 1 and 100"):
        search_google("query", api_key="test", num=101)
