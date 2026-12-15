"""Tests for manifest-bound operator snapshot verification."""
from __future__ import annotations

import copy
import csv
import hashlib
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from delivery_eta.cli import build_parser, main
from delivery_eta.snapshot_audit import SnapshotAuditInputError, audit_operator_snapshot


def valid_manifest() -> dict:
    return {
        "manifest_version": "1.0",
        "export": {
            "operator_reference": "operator-ref-01",
            "export_reference": "export-ref-01",
            "snapshot_reference": "controlled-snapshot-ref-01",
            "snapshot_sha256": "",
            "row_count": 1,
            "window_start": "2026-10-01T00:00:00+00:00",
            "window_end": "2026-10-08T00:00:00+00:00",
            "exported_at": "2026-10-08T01:00:00+00:00",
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
                "approved_at": "2026-10-09T10:00:00+00:00",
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


def csv_bytes(rows: list[dict[str, str]], fieldnames: list[str] | None = None) -> bytes:
    columns = fieldnames or [
        "order_id",
        "event_id",
        "event_type",
        "event_time",
        "ingested_at",
        "source_system",
        "schema_version",
    ]
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


def event_row(**overrides: str) -> dict[str, str]:
    row = {
        "order_id": "pseudo-order-001",
        "event_id": "source-event-001",
        "event_type": "ORDER_CREATED",
        "event_time": "2026-10-04T04:30:00+00:00",
        "ingested_at": "2026-10-04T04:30:02+00:00",
        "source_system": "oms",
        "schema_version": "v3",
    }
    row.update(overrides)
    return row


def write_snapshot(directory: str, content: bytes, name: str = "snapshot.csv") -> Path:
    path = Path(directory) / name
    path.write_bytes(content)
    return path


class SnapshotAuditTests(unittest.TestCase):
    def _audit(self, manifest: dict, content: bytes) -> dict:
        with tempfile.TemporaryDirectory() as directory:
            path = write_snapshot(directory, content)
            return audit_operator_snapshot(path, manifest)

    def _manifest_for(self, content: bytes) -> dict:
        manifest = valid_manifest()
        manifest["export"]["snapshot_sha256"] = hashlib.sha256(content).hexdigest()
        return manifest

    def test_verifies_exact_snapshot_and_reuses_aggregate_event_audit(self) -> None:
        content = csv_bytes([event_row()])
        manifest = self._manifest_for(content)
        report = self._audit(manifest, content)

        self.assertEqual(report["overall_status"], "verified")
        self.assertEqual(report["snapshot"]["content_status"], "verified")
        self.assertTrue(report["snapshot"]["checksum_matches"])
        self.assertTrue(report["snapshot"]["row_count_matches"])
        self.assertEqual(report["snapshot"]["actual_row_count"], 1)
        self.assertEqual(report["source_contract"]["mapped_rows"], 1)
        self.assertEqual(report["source_contract"]["status"], "pass")
        self.assertEqual(report["event_audit"]["quality_status"], "pass")
        self.assertEqual(report["training_readiness"], "not_established_by_snapshot_audit")
        self.assertFalse(report["privacy"]["raw_rows_persisted"])
        self.assertFalse(report["privacy"]["identifiers_returned"])
        rendered = json.dumps(report)
        self.assertNotIn("source-event-001", rendered)
        self.assertNotIn("pseudo-order-001", rendered)

    def test_rejects_checksum_mismatch_without_echoing_row_values(self) -> None:
        content = csv_bytes([event_row()])
        manifest = valid_manifest()
        manifest["export"]["snapshot_sha256"] = "a" * 64
        report = self._audit(manifest, content)

        self.assertEqual(report["overall_status"], "rejected")
        self.assertFalse(report["snapshot"]["checksum_matches"])
        self.assertIn("snapshot_checksum_mismatch", report["error_codes"])
        self.assertNotIn("source-event-001", json.dumps(report))

    def test_rejects_declared_row_count_mismatch(self) -> None:
        content = csv_bytes([event_row()])
        manifest = self._manifest_for(content)
        manifest["export"]["row_count"] = 2
        report = self._audit(manifest, content)

        self.assertEqual(report["overall_status"], "rejected")
        self.assertTrue(report["snapshot"]["checksum_matches"])
        self.assertFalse(report["snapshot"]["row_count_matches"])
        self.assertIn("snapshot_row_count_mismatch", report["error_codes"])

    def test_rejects_unmapped_source_event_type_without_exposing_values(self) -> None:
        content = csv_bytes([event_row(event_type="ORDER_DISPATCHED")])
        manifest = self._manifest_for(content)
        report = self._audit(manifest, content)

        self.assertEqual(report["overall_status"], "rejected")
        self.assertEqual(report["source_contract"]["status"], "rejected")
        self.assertEqual(
            report["source_contract"]["error_counts"]["unmapped_source_event_type"],
            1,
        )
        self.assertNotIn("ORDER_DISPATCHED", json.dumps(report))
        self.assertNotIn("source-event-001", json.dumps(report))

    def test_rejects_unapproved_extra_columns(self) -> None:
        columns = [
            "order_id",
            "event_id",
            "event_type",
            "event_time",
            "ingested_at",
            "source_system",
            "schema_version",
            "customer_phone",
        ]
        content = csv_bytes(
            [event_row(customer_phone="9876543210")],
            fieldnames=columns,
        )
        manifest = self._manifest_for(content)
        report = self._audit(manifest, content)

        self.assertEqual(report["overall_status"], "rejected")
        self.assertIn(
            "snapshot_contains_unsupported_columns",
            report["source_contract"]["error_counts"],
        )
        self.assertNotIn("9876543210", json.dumps(report))
        self.assertNotIn("customer_phone", json.dumps(report))

    def test_supports_source_specific_column_names(self) -> None:
        content = csv_bytes(
            [
                {
                    "order_id": "pseudo-order-002",
                    "source_system": "oms",
                    "schema_version": "v3",
                    "src_event_key": "source-event-002",
                    "src_action": "ORDER_CREATED",
                    "occurred_on": "2026-10-04T04:30:00+00:00",
                    "received_on": "2026-10-04T04:30:02+00:00",
                }
            ],
            fieldnames=[
                "order_id",
                "source_system",
                "schema_version",
                "src_event_key",
                "src_action",
                "occurred_on",
                "received_on",
            ],
        )
        manifest = self._manifest_for(content)
        source = manifest["source_systems"][0]
        source["event_id_field"] = "src_event_key"
        source["event_type_field"] = "src_action"
        source["event_time_field"] = "occurred_on"
        source["ingested_at_field"] = "received_on"

        report = self._audit(manifest, content)
        self.assertEqual(report["overall_status"], "verified")
        self.assertEqual(report["source_contract"]["mapped_rows"], 1)
        self.assertEqual(report["event_audit"]["integrity"]["event_counts"]["order_created"], 1)

    def test_source_scoped_event_ids_do_not_collide_across_sources(self) -> None:
        rows = [
            event_row(source_system="oms", event_id="shared-id", order_id="order-a"),
            event_row(source_system="dispatch", schema_version="v1", event_id="shared-id", order_id="order-b"),
        ]
        content = csv_bytes(rows)
        manifest = self._manifest_for(content)
        dispatch = copy.deepcopy(manifest["source_systems"][0])
        dispatch["source_system"] = "dispatch"
        dispatch["schema_version"] = "v1"
        manifest["source_systems"].append(dispatch)
        dispatch_mapping = copy.deepcopy(manifest["event_mappings"][0])
        dispatch_mapping["source_system"] = "dispatch"
        manifest["event_mappings"].append(dispatch_mapping)
        manifest["export"]["row_count"] = 2
        report = self._audit(manifest, content)

        self.assertEqual(report["overall_status"], "verified")
        self.assertEqual(report["event_audit"]["integrity"]["duplicate_event_ids"], 0)
        self.assertEqual(report["event_audit"]["input"]["valid_rows"], 2)

    def test_rejects_events_outside_the_manifest_window(self) -> None:
        content = csv_bytes([event_row(event_time="2026-10-09T04:30:00+00:00")])
        manifest = self._manifest_for(content)
        report = self._audit(manifest, content)
        self.assertEqual(report["overall_status"], "rejected")
        self.assertEqual(
            report["source_contract"]["error_counts"]["event_time_outside_declared_window"],
            1,
        )

    def test_rejects_casefold_colliding_source_registry(self) -> None:
        content = csv_bytes([event_row()])
        manifest = self._manifest_for(content)
        duplicate = copy.deepcopy(manifest["source_systems"][0])
        duplicate["source_system"] = "OMS"
        manifest["source_systems"].append(duplicate)
        report = self._audit(manifest, content)
        self.assertEqual(report["overall_status"], "rejected")
        self.assertIn(
            "source_system_names_collide_after_normalization",
            report["source_contract"]["error_counts"],
        )


    def test_invalid_nested_manifest_shape_returns_rejected_report(self) -> None:
        report = audit_operator_snapshot(
            "unused.csv",
            {"manifest_version": "1.0", "export": "not-an-object"},
        )
        self.assertEqual(report["overall_status"], "rejected")
        self.assertEqual(report["error_codes"], ["invalid_intake_manifest"])
        self.assertFalse(report["privacy"]["local_path_returned"])

    def test_invalid_utf8_snapshot_is_rejected_without_echoing_path(self) -> None:
        content = b"\\xff\\xfe\\x00not-csv"
        manifest = self._manifest_for(content)
        with tempfile.TemporaryDirectory() as directory:
            path = write_snapshot(directory, content)
            report = audit_operator_snapshot(path, manifest)

        self.assertEqual(report["overall_status"], "rejected")
        self.assertIn("snapshot_must_be_utf8", report["source_contract"]["error_counts"])
        self.assertEqual(report["snapshot"]["actual_row_count"], None)
        self.assertNotIn(directory, json.dumps(report))
        self.assertFalse(report["privacy"]["local_path_returned"])

    def test_rejects_symlinked_snapshot_path(self) -> None:
        content = csv_bytes([event_row()])
        manifest = self._manifest_for(content)
        with tempfile.TemporaryDirectory() as directory:
            actual = write_snapshot(directory, content, "actual.csv")
            link = Path(directory) / "snapshot-link.csv"
            try:
                link.symlink_to(actual)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks are not supported by this test environment")
            with self.assertRaisesRegex(SnapshotAuditInputError, "snapshot_symlink_not_allowed"):
                audit_operator_snapshot(link, manifest)

    def test_rejects_source_schema_version_mismatch(self) -> None:
        content = csv_bytes([event_row(schema_version="v2")])
        manifest = self._manifest_for(content)
        report = self._audit(manifest, content)
        self.assertEqual(report["overall_status"], "rejected")
        self.assertEqual(
            report["source_contract"]["error_counts"]["source_schema_version_mismatch"],
            1,
        )
        self.assertNotIn("pseudo-order-001", json.dumps(report))

    def test_same_source_event_id_reuse_is_a_lifecycle_warning(self) -> None:
        rows = [
            event_row(event_id="same-source-id", order_id="order-a"),
            event_row(event_id="same-source-id", order_id="order-b"),
        ]
        content = csv_bytes(rows)
        manifest = self._manifest_for(content)
        manifest["export"]["row_count"] = 2
        report = self._audit(manifest, content)

        self.assertEqual(report["overall_status"], "verified_with_warnings")
        self.assertEqual(report["event_audit"]["integrity"]["duplicate_event_ids"], 1)
        self.assertEqual(report["event_audit"]["integrity"]["duplicate_event_id_cross_order"], 1)
        self.assertEqual(report["error_codes"], ["lifecycle_audit_warnings"])
        self.assertNotIn("same-source-id", json.dumps(report))

    def test_cli_requires_operator_acknowledgement_and_outputs_no_identifiers(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            build_parser().parse_args(
                ["audit-intake-snapshot", "manifest.json", "snapshot.csv"]
            )
        self.assertEqual(raised.exception.code, 2)

        content = csv_bytes([event_row()])
        manifest = self._manifest_for(content)
        with tempfile.TemporaryDirectory() as directory:
            manifest_path = Path(directory) / "manifest.json"
            snapshot_path = write_snapshot(directory, content)
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            output = StringIO()
            with redirect_stdout(output):
                exit_code = main(
                    [
                        "audit-intake-snapshot",
                        str(manifest_path),
                        str(snapshot_path),
                        "--confirm-operator-approvals",
                    ]
                )

        self.assertEqual(exit_code, 0)
        rendered = output.getvalue()
        self.assertIn('"overall_status": "verified"', rendered)
        self.assertNotIn("source-event-001", rendered)
        self.assertNotIn("pseudo-order-001", rendered)
        self.assertNotIn(directory, rendered)

    def test_cli_can_record_aggregate_audit_evidence(self) -> None:
        content = csv_bytes([event_row()])
        manifest = self._manifest_for(content)
        with tempfile.TemporaryDirectory() as directory:
            manifest_path = Path(directory) / "manifest.json"
            snapshot_path = write_snapshot(directory, content)
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            client = FakeClient()
            store = FakeSnapshotAuditStore()
            output = StringIO()
            with (
                patch.dict(
                    "os.environ",
                    {"MONGODB_URI": "mongodb+srv://user:secret@example.mongodb.net/"},
                ),
                patch(
                    "delivery_eta.mongodb_store.create_mongo_event_store",
                    return_value=(client, store),
                ),
                redirect_stdout(output),
            ):
                exit_code = main(
                    [
                        "audit-intake-snapshot",
                        str(manifest_path),
                        str(snapshot_path),
                        "--confirm-operator-approvals",
                        "--record-in-mongodb",
                    ]
                )

        self.assertEqual(exit_code, 0)
        self.assertTrue(client.closed)
        self.assertEqual(store.calls, 1)
        result = json.loads(output.getvalue())
        self.assertEqual(result["mongodb_record"]["already_recorded"], True)
        self.assertNotIn("secret", output.getvalue())


class FakeClient:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class FakeSnapshotAuditStore:
    def __init__(self) -> None:
        self.calls = 0

    def record_snapshot_audit(self, manifest: dict, report: dict) -> dict:
        self.calls += 1
        self.asserted = report["privacy"]["raw_rows_persisted"] is False
        return {
            "audit_id": "audit-id",
            "created": False,
            "already_recorded": True,
            "report_sha256": "b" * 64,
        }


if __name__ == "__main__":
    unittest.main()
