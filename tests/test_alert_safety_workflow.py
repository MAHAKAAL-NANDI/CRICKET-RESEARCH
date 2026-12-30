"""Regression checks for high-risk Telegram delivery and live-update gates."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class AlertSafetyWorkflowTests(unittest.TestCase):
    def test_report_preview_gate_writes_a_real_newline_to_github_output(self):
        workflow = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8")
        expected = 'output.write("should_render=" + ("true" if should_render else "false") + "\\n")'
        self.assertIn(expected, workflow)

    def test_delivery_receipt_is_persisted_before_research_refresh(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        receipt = workflow.index("- name: Record confirmed Telegram report delivery")
        persist = workflow.index("- name: Persist refreshed research data")
        self.assertLess(receipt, persist)
        self.assertIn('"first_sent_at": first_sent', workflow)
        self.assertIn('existing.get("first_sent_at") or existing.get("sent_at")', workflow)

    def test_pending_send_autostashes_and_restores_active_slot_before_telegram(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        pending = workflow.split("- name: Persist Telegram send intent before first-time send", 1)[1].split(
            "- name: Send exact-format report image to Telegram", 1
        )[0]
        self.assertIn("git -c rebase.autoStash=true rebase", pending)
        push = pending.index('git push origin "HEAD:refs/heads/$PERSIST_BRANCH"')
        restore = pending.index("python3 scripts/match_slot.py stage")
        ready = pending.index('echo "ready=true"')
        self.assertLess(push, restore)
        self.assertLess(restore, ready)

    def test_unchanged_telegram_edit_does_not_rewrite_delivery_receipt(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        send = workflow[workflow.index("name: Send exact-format report image to Telegram"):
                        workflow.index("name: Record confirmed Telegram report delivery")]
        self.assertIn('message_not_modified=" + ("true" if message_not_modified else "false")', send)
        record = workflow[workflow.index("name: Record confirmed Telegram report delivery"):
                          workflow.index("name: Persist refreshed research data")]
        self.assertIn("MESSAGE_NOT_MODIFIED: ${{ steps.telegram.outputs.message_not_modified }}", record)
        self.assertIn('receipt.get("target_match_key") != key', record)
        self.assertIn('receipt.get("status") != "telegram_confirmed"', record)
        self.assertIn('receipt.get("telegram_message_id") != message_id', record)
        self.assertIn("Refusing unchanged-edit no-op without the exact fixture's confirmed delivery receipt.", record)
        self.assertIn("steps.report_gate.outputs.ready == 'true'", record)

    def test_confirmed_receipt_autostashes_and_restages_before_final_persistence(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        receipt = workflow.split("- name: Record confirmed Telegram report delivery", 1)[1].split(
            "- name: Persist refreshed research data", 1
        )[0]
        self.assertIn("git -c rebase.autoStash=true rebase", receipt)
        push = receipt.index('git push origin "HEAD:refs/heads/$PERSIST_BRANCH"')
        restore = receipt.index("python3 scripts/match_slot.py stage")
        self.assertLess(push, restore)

    def test_report_stage_summary_receives_preview_readiness(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        stage = workflow.split("- name: Publish explicit report stage", 1)[1].split(
            "- name: Resolve validated report delivery gate", 1
        )[0]
        self.assertIn("PREVIEW_READY: ${{ steps.squad_preview.outputs.ready }}", stage)

    def test_live_dismissal_monitor_requests_in_place_refresh(self):
        monitor = (ROOT / ".github/workflows/cricbuzz-dismissal-monitor.yml").read_text(encoding="utf-8")
        builder = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        self.assertIn("live_refresh: true", monitor)
        self.assertIn('"dismissed_players": (data.get("live_state") or {}).get("dismissed_players")', builder)

    def test_failed_telegram_deletion_retains_fixture_and_skips_persistence(self):
        workflow = (ROOT / ".github/workflows/cricbuzz-dismissal-monitor.yml").read_text(encoding="utf-8")
        purge = workflow.split("- name: Purge fixture file, generated reports, and retained report artifacts", 1)[1]
        purge_condition = next(line.strip() for line in purge.splitlines() if line.strip().startswith("if:"))
        self.assertIn("steps.telegram_delete.outcome == 'success'", purge_condition)
        persist = workflow.split("- name: Commit confirmed dismissal state and completion cleanup", 1)[1]
        persist_condition = next(line.strip() for line in persist.splitlines() if line.strip().startswith("if:"))
        self.assertIn("steps.telegram_delete.outcome == 'success'", persist_condition)
        self.assertIn("Fail safely when Telegram report deletion was not confirmed", workflow)

    def test_telegram_deletion_is_attempted_before_local_purge(self):
        workflow = (ROOT / ".github/workflows/cricbuzz-dismissal-monitor.yml").read_text(encoding="utf-8")
        self.assertLess(
            workflow.index("- name: Delete the public Telegram match report after verified completion"),
            workflow.index("- name: Purge fixture file, generated reports, and retained report artifacts"),
        )


if __name__ == "__main__":
    unittest.main()
