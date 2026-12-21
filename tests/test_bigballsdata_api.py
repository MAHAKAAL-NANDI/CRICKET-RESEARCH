import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "check_bigballsdata_api",
    Path(__file__).resolve().parents[1] / "scripts" / "check_bigballsdata_api.py",
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class BigBallsDataApiCheckTests(unittest.TestCase):
    def test_extracts_series_list(self):
        self.assertEqual(
            MODULE.extract_list({"data": [{"name": "Big Bash League"}]}),
            [{"name": "Big Bash League"}],
        )

    def test_extracts_nested_match_list(self):
        self.assertEqual(
            MODULE.extract_list({"data": {"matches": [{"id": "match-1"}]}}),
            [{"id": "match-1"}],
        )

    def test_missing_key_skips_optional_check(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(MODULE.main(), 0)

    def test_invalid_key_error_does_not_expose_response_body(self):
        with patch.object(MODULE, "request_json", side_effect=MODULE.ProviderError(
            "BigBallsData rejected BIGBALLSDATA_API_KEY (401)."
        )):
            with patch.dict("os.environ", {"BIGBALLSDATA_API_KEY": "do-not-print-this"}):
                with patch("builtins.print") as output:
                    self.assertEqual(MODULE.main(), 1)
                    rendered = " ".join(str(call.args) for call in output.call_args_list)
                    self.assertNotIn("do-not-print-this", rendered)


if __name__ == "__main__":
    unittest.main()
