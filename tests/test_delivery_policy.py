"""Guard the rule that unconfirmed squad previews never reach Telegram."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TelegramDeliveryPolicyTests(unittest.TestCase):
    def test_build_report_delivery_gate_requires_verified_official_xi(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        gate = workflow.split("      - name: Resolve validated report delivery gate", 1)[1]
        self.assertIn('if [ "$FINAL_READY" = "true" ] && [ "$XI_CONFIRMED" = "true" ]; then', gate)
        self.assertIn('echo "ready=false"', gate)
        self.assertIn('stage=squad_preview_internal_only', gate)
        self.assertNotIn('echo "ready=true" >> "$GITHUB_OUTPUT"\n            echo "stage=squad_preview"', gate)

    def test_research_workflow_fails_closed_when_readiness_validation_fails(self):
        workflow = (ROOT / ".github/workflows/research-only.yml").read_text(encoding="utf-8")
        final_gate = workflow.split("      - name: Validate final XI readiness", 1)[1].split(
            "      - name: Validate published-squad preview readiness", 1
        )[0]
        preview_gate = workflow.split("      - name: Validate published-squad preview readiness", 1)[1].split(
            "      - name: Build and validate exact-format preview", 1
        )[0]
        self.assertNotIn("continue-on-error: true", final_gate)
        self.assertNotIn("continue-on-error: true", preview_gate)

    def test_delivery_script_fails_closed_without_verified_xi(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        self.assertIn('if not (xi_confirmed and final_ready):', workflow)
        self.assertIn('expected_stage = "final_xi"', workflow)
        self.assertIn("Published-squad previews are internal-only.", workflow)


if __name__ == "__main__":
    unittest.main()
