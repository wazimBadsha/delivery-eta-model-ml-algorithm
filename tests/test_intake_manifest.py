"""Tests for the privacy-safe operator intake manifest gate."""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from delivery_eta.cli import main
from delivery_eta.intake_manifest import validate_operator_intake_manifest


def valid_manifest() -> dict:
    return {
        "manifest_version": "1.0",
        "export": {
            "operator_reference": "operator-ref-01",
            "export_reference": "export-ref-01",
            "snapshot_reference": "controlled-snapshot-ref-01",
            "snapshot_sha256": "a" * 64,
            "row_count": 1250,
            "window_start": "2026-10-01T00:00:00+05:30",
            "window_end": "2026-10-08T00:00:00+05:30",
            "exported_at": "2026-10-08T01:00:00+05:30",
            "source_timezone": "Asia/Kolkata",
            "data_classification": "pseudonymized",
            "contains_direct_identifiers": False,
            "pseudonymisation_method_reference": "privacy-control-ref-01",
        },
        "source_systems": [
            {
                "source_system": "oms",
                "schema_version": "v3",
                "event_id_field": "event_id",
                "event_type_field": "event_type",
                "event_time_field": "event_time",
                "ingested_at_field": "ingested_at",
                "idempotency_policy_reference": "oms-idempotency-policy",
                "late_arrival_policy_reference": "oms-late-event-policy",
            }
        ],
        "event_mappings": [
            {
                "source_system": "oms",
                "source_event_type": "ORDER_CREATED",
                "canonical_event_type": "order_created",
                "semantic_definition": "Order accepted by the ordering service.",
                "approved_by_role": "Operations data owner",
                "approved_at": "2026-10-09T10:00:00+05:30",
                "approval_reference": "semantics-approval-ref-01",
            }
        ],
        "approvals": {
            "data_owner_reference": "data-owner-approval-ref",
            "privacy_review_reference": "privacy-review-ref",
            "semantic_signoff_reference": "semantic-signoff-ref",
            "point_in_time_review_reference": "pit-review-ref",
        },
    }


class IntakeManifestTests(unittest.TestCase):
    def test_accepts_structurally_valid_manifest_without_claiming_training_readiness(self):
        report = validate_operator_intake_manifest(valid_manifest())
        self.assertEqual(report["manifest_status"], "structurally_valid")
        self.assertEqual(report["error_codes"], [])
        self.assertEqual(report["counts"]["source_systems"], 1)
        self.assertEqual(report["counts"]["event_mappings"], 1)
        self.assertEqual(report["counts"]["snapshot_rows"], 1250)
        self.assertEqual(
            report["training_readiness"], "not_established_by_manifest_validation"
        )

    def test_rejects_timezone_naive_export_timestamps(self):
        manifest = valid_manifest()
        manifest["export"]["window_start"] = "2026-10-01T00:00:00"
        report = validate_operator_intake_manifest(manifest)
        self.assertIn("invalid_export_window_start", report["error_codes"])

    def test_rejects_reversed_export_window(self):
        manifest = valid_manifest()
        manifest["export"]["window_start"] = "2026-10-09T00:00:00+05:30"
        manifest["export"]["window_end"] = "2026-10-08T00:00:00+05:30"
        report = validate_operator_intake_manifest(manifest)
        self.assertIn("invalid_export_window_order", report["error_codes"])

    def test_rejects_bad_checksum_row_count_and_unknown_timezone(self):
        manifest = valid_manifest()
        manifest["export"]["snapshot_sha256"] = "not-a-checksum"
        manifest["export"]["row_count"] = True
        manifest["export"]["source_timezone"] = "Mars/Olympus"
        report = validate_operator_intake_manifest(manifest)
        self.assertIn("invalid_snapshot_sha256", report["error_codes"])
        self.assertIn("invalid_snapshot_row_count", report["error_codes"])
        self.assertIn("unknown_source_timezone", report["error_codes"])

    def test_rejects_direct_identifiers_and_unknown_fields(self):
        manifest = valid_manifest()
        manifest["export"]["contains_direct_identifiers"] = True
        manifest["export"]["customer_phone"] = "must-not-be-returned"
        report = validate_operator_intake_manifest(manifest)
        self.assertIn("direct_identifiers_must_be_absent", report["error_codes"])
        self.assertIn("unsupported_export_field", report["error_codes"])
        self.assertNotIn("must-not-be-returned", json.dumps(report))

    def test_rejects_duplicate_sources_and_unapproved_or_unknown_event_mapping(self):
        manifest = valid_manifest()
        manifest["source_systems"].append(copy.deepcopy(manifest["source_systems"][0]))
        mapping = copy.deepcopy(manifest["event_mappings"][0])
        mapping["source_system"] = "unknown-system"
        mapping["canonical_event_type"] = "delivered-ish"
        mapping["approved_at"] = "2026-10-09T10:00:00"
        manifest["event_mappings"].append(mapping)
        report = validate_operator_intake_manifest(manifest)
        self.assertIn("duplicate_source_system", report["error_codes"])
        self.assertIn("event_mapping_references_unknown_source", report["error_codes"])
        self.assertIn("unsupported_canonical_event_type", report["error_codes"])
        self.assertIn("invalid_event_mapping_approved_at", report["error_codes"])

    def test_rejects_duplicate_source_event_mapping(self):
        manifest = valid_manifest()
        manifest["event_mappings"].append(copy.deepcopy(manifest["event_mappings"][0]))
        report = validate_operator_intake_manifest(manifest)
        self.assertIn("duplicate_source_event_mapping", report["error_codes"])

    def test_rejects_unknown_root_fields_and_non_object_input(self):
        manifest = valid_manifest()
        manifest["unreviewed_payload"] = {"customer_name": "private-value"}
        report = validate_operator_intake_manifest(manifest)
        self.assertIn("unsupported_manifest_field", report["error_codes"])
        self.assertNotIn("private-value", json.dumps(report))
        non_object = validate_operator_intake_manifest([])
        self.assertIn("manifest_must_be_an_object", non_object["error_codes"])

    def test_cli_returns_zero_for_valid_manifest_and_two_for_invalid(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps(valid_manifest()), encoding="utf-8")
            output = StringIO()
            with redirect_stdout(output):
                valid_code = main(["validate-intake-manifest", str(path)])
            self.assertEqual(valid_code, 0)
            self.assertEqual(json.loads(output.getvalue())["manifest_status"], "structurally_valid")

            path.write_text("{invalid", encoding="utf-8")
            output = StringIO()
            with redirect_stdout(output):
                invalid_code = main(["validate-intake-manifest", str(path)])
            self.assertEqual(invalid_code, 2)
            invalid_report = json.loads(output.getvalue())
            self.assertIn("invalid_json", invalid_report["error_codes"])

            path.write_text('{"manifest_version":"1.0","manifest_version":"1.0"}', encoding="utf-8")
            output = StringIO()
            with redirect_stdout(output):
                duplicate_code = main(["validate-intake-manifest", str(path)])
            self.assertEqual(duplicate_code, 2)
            self.assertIn("duplicate_json_key", json.loads(output.getvalue())["error_codes"])

            path.write_bytes(b" " * 1_000_001)
            output = StringIO()
            with redirect_stdout(output):
                oversized_code = main(["validate-intake-manifest", str(path)])
            self.assertEqual(oversized_code, 2)
            self.assertIn(
                "manifest_exceeds_size_limit",
                json.loads(output.getvalue())["error_codes"],
            )


if __name__ == "__main__":
    unittest.main()
