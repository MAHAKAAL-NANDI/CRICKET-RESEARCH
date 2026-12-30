import unittest
from pathlib import Path

from scripts.persistence_guard import require_current_head

ROOT = Path(__file__).resolve().parents[1]


class PersistenceGuardTests(unittest.TestCase):
    def test_accepts_same_run_start_and_remote_head(self):
        self.assertTrue(require_current_head("abc123", "abc123", "data/research.json", []))

    def test_allows_only_other_match_slot_data_to_advance_main(self):
        self.assertTrue(require_current_head(
            "abc123", "def456", "data/research.json", ["data/match2/research.json"]
        ))
        self.assertTrue(require_current_head(
            "abc123", "def456", "data/match2/research.json", ["data/research.json"]
        ))

    def test_rejects_remote_change_to_the_same_slot_data(self):
        with self.assertRaisesRegex(RuntimeError, "Stale research persistence run"):
            require_current_head("abc123", "def456", "data/research.json", ["data/research.json"])

    def test_rejects_code_or_fixture_changes_after_run_start(self):
        for path in ("scripts/enforce_t20_histories.py", "data/fixture.json", "README.md"):
            with self.subTest(path=path):
                with self.assertRaisesRegex(RuntimeError, "Stale research persistence run"):
                    require_current_head("abc123", "def456", "data/research.json", [path])

    def test_rejects_missing_sha_and_empty_changed_path_set(self):
        with self.assertRaisesRegex(RuntimeError, "both run-start and remote main SHAs"):
            require_current_head("", "def456", "data/research.json", [])
        with self.assertRaisesRegex(RuntimeError, "Stale research persistence run"):
            require_current_head("abc123", "def456", "data/research.json", [])

    def test_persistence_script_checks_guard_before_resetting_to_remote(self):
        source = (ROOT / "scripts" / "persist_research_data.py").read_text(encoding="utf-8")
        self.assertLess(
            source.index("require_current_head(run_start_sha, remote_head, target.as_posix(), changed_paths)"),
            source.index('git("reset", "--hard", "origin/" + branch)'),
        )
        self.assertLess(
            source.index('run_start_sha = git("rev-parse", "HEAD", capture=True).stdout.strip()'),
            source.index('if os.getenv("REFRESH_NEEDED", "").casefold() == "true":'),
        )


if __name__ == "__main__":
    unittest.main()
