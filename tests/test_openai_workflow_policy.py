"""Static safety contract for the credentialed OpenAI GitHub Actions workflow.

These tests are offline: they inspect workflow source and never dispatch the live provider job.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path


WORKFLOW = (
    Path(__file__).resolve().parents[1]
    / ".github"
    / "workflows"
    / "openai-shadow-e2e.yml"
)


class OpenAIWorkflowPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = WORKFLOW.read_text(encoding="utf-8")

    def test_live_workflow_is_manual_only(self) -> None:
        trigger_block = self.source.split("\npermissions:", 1)[0]
        self.assertRegex(trigger_block, r"(?m)^on:\s*\n  workflow_dispatch:")
        self.assertNotRegex(trigger_block, r"(?m)^  (push|pull_request|schedule):")

    def test_cost_confirmation_is_required_and_defaults_to_false(self) -> None:
        self.assertRegex(
            self.source,
            r"(?s)confirm_provider_cost:\s*\n"
            r"\s+description:.*\n"
            r"\s+type: boolean\s*\n"
            r"\s+required: true\s*\n"
            r"\s+default: false",
        )

    def test_confirmation_guard_precedes_checkout_and_provider_work(self) -> None:
        guard = self.source.index("name: Require explicit cost and synthetic-data confirmation")
        checkout = self.source.index("name: Checkout")
        credentials = self.source.index("name: Require live provider credentials")
        install = self.source.index("name: Install application and test dependencies")
        invoke = self.source.index("name: Exercise the live provider through the FastAPI comparison route")
        self.assertLess(guard, checkout)
        self.assertLess(checkout, credentials)
        self.assertLess(credentials, install)
        self.assertLess(install, invoke)
        self.assertIn('test "$CONFIRM_PROVIDER_COST" = "true"', self.source[guard:checkout])

    def test_provider_credentials_are_step_scoped_not_job_scoped(self) -> None:
        self.assertNotRegex(self.source, r"(?m)^    env:")
        step_blocks = re.split(r"(?m)^      - name: ", self.source)[1:]
        credential_blocks = [
            block for block in step_blocks
            if block.startswith("Require live provider credentials")
            or block.startswith("Exercise the live provider through the FastAPI comparison route")
        ]
        self.assertEqual(len(credential_blocks), 2)
        for block in credential_blocks:
            self.assertIn("OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}", block)
            self.assertIn("DELIVERY_ETA_OPENAI_MODEL: ${{ vars.DELIVERY_ETA_OPENAI_MODEL }}", block)
        for block in step_blocks:
            if not (
                block.startswith("Require live provider credentials")
                or block.startswith("Exercise the live provider through the FastAPI comparison route")
            ):
                self.assertNotIn("OPENAI_API_KEY", block)

    def test_shadow_flags_and_feature_allowlist_are_invocation_scoped(self) -> None:
        step_blocks = re.split(r"(?m)^      - name: ", self.source)[1:]
        invocation_blocks = [
            block for block in step_blocks
            if block.startswith("Exercise the live provider through the FastAPI comparison route")
        ]
        self.assertEqual(len(invocation_blocks), 1)
        for variable in (
            'DELIVERY_ETA_OPENAI_SHADOW_ENABLED: "true"',
            'DELIVERY_ETA_OPENAI_DATA_APPROVED: "true"',
            'DELIVERY_ETA_OPENAI_FEATURE_ALLOWLIST: "order_hour,distance_km,zone"',
        ):
            self.assertIn(variable, invocation_blocks[0])
            for block in step_blocks:
                if block is not invocation_blocks[0]:
                    self.assertNotIn(variable, block)

    def test_live_workflow_uses_synthetic_allowlist_and_sanitized_artifact(self) -> None:
        self.assertIn('DELIVERY_ETA_OPENAI_FEATURE_ALLOWLIST: "order_hour,distance_km,zone"', self.source)
        self.assertIn("name: Upload sanitized live integration evidence", self.source)
        self.assertIn("retention-days: 30", self.source)


if __name__ == "__main__":
    unittest.main()
