"""CLI contract tests for MongoDB-backed intake manifest registration."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from delivery_eta.cli import build_parser, main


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


class FakeClient:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class FakeStore:
    def __init__(self) -> None:
        self.registered_manifest = None

    def register_intake_manifest(self, manifest: dict) -> dict[str, int]:
        self.registered_manifest = manifest
        return {
            "source_systems_created": 1,
            "event_mappings_created": 1,
            "snapshots_created": 1,
        }


class MongoRegistrationCliTests(unittest.TestCase):
    def _write_manifest(self, manifest: object) -> str:
        handle = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".json", delete=False)
        with handle:
            json.dump(manifest, handle)
        self.addCleanup(Path(handle.name).unlink, missing_ok=True)
        return handle.name

    def test_register_command_requires_explicit_approval_acknowledgement(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            build_parser().parse_args(
                ["register-intake-manifest", "manifest.json"]
            )
        self.assertEqual(raised.exception.code, 2)

    def test_register_command_writes_metadata_and_closes_client(self) -> None:
        path = self._write_manifest(valid_manifest())
        client = FakeClient()
        store = FakeStore()
        output = StringIO()

        with (
            patch.dict(os.environ, {"MONGODB_URI": "mongodb+srv://user:secret@example.mongodb.net/"}),
            patch(
                "delivery_eta.mongodb_store.create_mongo_event_store",
                return_value=(client, store),
            ) as create_store,
            redirect_stdout(output),
        ):
            exit_code = main(
                [
                    "register-intake-manifest",
                    path,
                    "--confirm-operator-approvals",
                ]
            )

        self.assertEqual(exit_code, 0)
        self.assertTrue(client.closed)
        create_store.assert_called_once()
        self.assertEqual(store.registered_manifest, valid_manifest())
        result = json.loads(output.getvalue())
        self.assertEqual(result["registration_status"], "registered")
        self.assertEqual(result["registration_counts"]["source_systems_created"], 1)
        self.assertEqual(
            result["training_readiness"],
            "not_established_by_manifest_validation",
        )
        self.assertNotIn("secret", output.getvalue())

    def test_invalid_manifest_is_rejected_before_database_connection(self) -> None:
        path = self._write_manifest({"manifest_version": "unsupported"})
        output = StringIO()

        with (
            patch.dict(os.environ, {"MONGODB_URI": "mongodb+srv://user:secret@example.mongodb.net/"}),
            patch("delivery_eta.mongodb_store.create_mongo_event_store") as create_store,
            redirect_stdout(output),
        ):
            exit_code = main(
                [
                    "register-intake-manifest",
                    path,
                    "--confirm-operator-approvals",
                ]
            )

        self.assertEqual(exit_code, 2)
        create_store.assert_not_called()
        result = json.loads(output.getvalue())
        self.assertEqual(result["registration_status"], "rejected")
        self.assertEqual(
            result["training_readiness"],
            "not_established_by_manifest_validation",
        )


if __name__ == "__main__":
    unittest.main()
