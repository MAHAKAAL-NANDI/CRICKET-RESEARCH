import io
import json
import os
import unittest
import urllib.error
from unittest.mock import patch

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


class SerperSearchTests(unittest.TestCase):
    def test_posts_query_and_returns_only_https_organic_results(self):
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

        self.assertEqual(seen, {
            "url": "https://google.serper.dev/search",
            "method": "POST",
            "key": "test-secret",
            "payload": {"q": "ground T20 scorecard", "num": 20},
            "timeout": 25,
        })
        self.assertEqual(results, [{
            "title": "Scorecard",
            "link": "https://www.espncricinfo.com/series/x/full-scorecard",
            "snippet": "hint",
        }])

    def test_requires_secret_without_exposing_it(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(SerperSearchError, "SERPER_API_KEY"):
                search_google("player T20 history", api_key="")

    def test_uses_environment_secret(self):
        def opener(request, timeout):
            self.assertEqual(request.get_header("X-api-key"), "environment-key")
            return Response(b'{"organic": []}')

        with patch.dict(os.environ, {"SERPER_API_KEY": "environment-key"}):
            self.assertEqual(search_google("venue scorecards", opener=opener), [])

    def test_http_errors_do_not_leak_credentials(self):
        def opener(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 403, "forbidden", {}, io.BytesIO(b"secret"))

        with self.assertRaisesRegex(SerperSearchError, "HTTP 403") as error:
            search_google("query", api_key="do-not-leak", opener=opener)
        self.assertNotIn("do-not-leak", str(error.exception))

    def test_rejects_invalid_json(self):
        with self.assertRaisesRegex(SerperSearchError, "invalid JSON"):
            search_google("query", api_key="test", opener=lambda *a, **k: Response(b"not-json"))

    def test_rejects_unexpected_organic_shape(self):
        with self.assertRaisesRegex(SerperSearchError, "unexpected format"):
            search_google("query", api_key="test", opener=lambda *a, **k: Response(b'{"organic": {}}'))

    def test_html_adapter_returns_discovery_anchor_markup(self):
        def opener(request, timeout):
            return Response(json.dumps({
                "organic": [{"title": "Player profile", "link": "https://www.espncricinfo.com/cricketers/player-123"}]
            }).encode())

        with patch.dict(os.environ, {"SERPER_API_KEY": "test-secret"}):
            result = search_google_html("player profile", num=20, opener=opener)
        self.assertIn(
            '<a href="https://www.espncricinfo.com/cricketers/player-123">Player profile</a>',
            result,
        )

    def test_rejects_empty_query_and_invalid_result_count(self):
        with self.assertRaisesRegex(ValueError, "query"):
            search_google(" ", api_key="test")
        with self.assertRaisesRegex(ValueError, "between 1 and 100"):
            search_google("query", api_key="test", num=101)


if __name__ == "__main__":
    unittest.main()
