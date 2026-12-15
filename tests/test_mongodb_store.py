"""Unit tests for MongoDB metadata registration and idempotent event writes."""
from __future__ import annotations

import copy
import json
import unittest
from datetime import datetime, timezone
from typing import Any

from delivery_eta.event_audit import audit_operational_event_csv
from delivery_eta.mongodb_store import (
    EventMappingNotApprovedError,
    MongoConfigurationError,
    MongoEventStore,
    MongoSettings,
    RegistryConflictError,
    SourceNotRegisteredError,
    _stable_id,
    SnapshotAuditRegistrationError,
)


class FakeUpdateResult:
    def __init__(self, upserted_id: str | None = None, matched_count: int = 0) -> None:
        self.upserted_id = upserted_id
        self.matched_count = matched_count


class FakeCollection:
    def __init__(self) -> None:
        self.documents: dict[str, dict[str, Any]] = {}

    def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for document in self.documents.values():
            if all(document.get(key) == value for key, value in query.items()):
                return copy.deepcopy(document)
        return None

    def update_one(
        self,
        query: dict[str, Any],
        update: dict[str, Any],
        upsert: bool = False,
    ) -> FakeUpdateResult:
        identity = query["_id"]
        current = self.documents.get(identity)
        if current is None:
            if not upsert:
                return FakeUpdateResult()
            current = copy.deepcopy(update.get("$setOnInsert", {}))
            self.documents[identity] = current
            return FakeUpdateResult(upserted_id=identity)

        if "$set" in update:
            current.update(copy.deepcopy(update["$set"]))
        return FakeUpdateResult(matched_count=1)

    def insert_one(self, document: dict[str, Any]) -> FakeUpdateResult:
        identity = document["_id"]
        if identity in self.documents:
            raise AssertionError("unexpected duplicate insert in test fake")
        self.documents[identity] = copy.deepcopy(document)
        return FakeUpdateResult(upserted_id=identity)


class FakeDatabase:
    def __init__(self) -> None:
        self.collections: dict[str, FakeCollection] = {}

    def __getitem__(self, name: str) -> FakeCollection:
        return self.collections.setdefault(name, FakeCollection())


def valid_manifest() -> dict[str, Any]:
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


def sample_event() -> dict[str, Any]:
    return {
        "event_id": "source-event-001",
        "order_id": "pseudonymous-order-001",
        "event_type": "ORDER_CREATED",
        "event_time": datetime(2026, 12, 1, 4, 30, tzinfo=timezone.utc),
        "ingested_at": datetime(2026, 12, 1, 4, 30, 2, tzinfo=timezone.utc),
    }



def sample_snapshot_audit_report() -> dict[str, Any]:
    header = (
        "order_id,event_id,event_type,event_time,ingested_at,source_system,schema_version\n"
    )
    rows = "".join(
        f"pseudo-order-{index},source-event-{index},order_created,"
        "2026-10-04T04:30:00+00:00,2026-10-04T04:30:02+00:00,oms,v3\n"
        for index in range(1250)
    )
    event_audit = audit_operational_event_csv((header + rows).encode("utf-8"))
    return {
        "snapshot_audit_version": "1.0",
        "snapshot_id": _stable_id("snapshot", "controlled-snapshot-ref-01"),
        "snapshot": {
            "expected_sha256": "a" * 64,
            "actual_sha256": "a" * 64,
            "checksum_matches": True,
            "expected_row_count": 1250,
            "actual_row_count": 1250,
            "row_count_matches": True,
            "row_count_complete": True,
            "byte_count": 4096,
            "content_status": "verified",
        },
        "source_contract": {
            "status": "pass",
            "declared_source_count": 1,
            "mapped_rows": 1250,
            "rejected_rows": 0,
            "error_counts": {},
        },
        "event_audit": event_audit,
        "overall_status": "verified",
        "error_codes": [],
        "training_readiness": "not_established_by_snapshot_audit",
        "privacy": {
            "raw_rows_persisted": False,
            "identifiers_returned": False,
            "local_path_returned": False,
            "processing": "local_in_memory_aggregate_only",
        },
    }


class MongoSettingsTests(unittest.TestCase):
    def test_deterministic_ids_are_unambiguous_for_null_containing_parts(self) -> None:
        self.assertNotEqual(
            _stable_id("a\x00b", "c"),
            _stable_id("a", "b\x00c"),
        )

    def test_missing_uri_disables_optional_database_integration(self) -> None:
        self.assertIsNone(MongoSettings.from_env({}))

    def test_reads_database_name_without_exposing_credentials(self) -> None:
        settings = MongoSettings.from_env(
            {
                "MONGODB_URI": "mongodb+srv://user:secret@example.mongodb.net/",
                "MONGODB_DATABASE": "delivery_eta",
            }
        )
        self.assertEqual(settings.database, "delivery_eta")
        self.assertNotIn("secret", repr(settings))

    def test_rejects_invalid_uri_and_database_name(self) -> None:
        with self.assertRaises(MongoConfigurationError):
            MongoSettings.from_env({"MONGODB_URI": "https://example.mongodb.net"})
        with self.assertRaises(MongoConfigurationError):
            MongoSettings.from_env(
                {
                    "MONGODB_URI": "mongodb+srv://example.mongodb.net",
                    "MONGODB_DATABASE": "bad.database",
                }
            )


class MongoEventStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.database = FakeDatabase()
        self.store = MongoEventStore(self.database)
        self.manifest = valid_manifest()
        self.store.register_intake_manifest(self.manifest)

    def test_manifest_registration_is_idempotent_and_metadata_only(self) -> None:
        repeated = self.store.register_intake_manifest(self.manifest)
        self.assertEqual(repeated["source_systems_created"], 0)
        self.assertEqual(repeated["source_systems_already_registered"], 1)
        self.assertEqual(repeated["event_mappings_created"], 0)
        self.assertEqual(repeated["event_mappings_already_registered"], 1)
        self.assertEqual(repeated["snapshots_already_registered"], 1)
        self.assertEqual(len(self.database["operational_events"].documents), 0)
        snapshot = next(iter(self.database["dataset_snapshots"].documents.values()))
        self.assertEqual(snapshot["snapshot_sha256"], "a" * 64)
        self.assertNotIn("raw_rows", snapshot)


    def test_registration_reuses_mapping_across_export_snapshots(self) -> None:
        next_export = copy.deepcopy(self.manifest)
        next_export["export"]["export_reference"] = "export-ref-02"
        next_export["export"]["snapshot_reference"] = "controlled-snapshot-ref-02"
        next_export["export"]["snapshot_sha256"] = "b" * 64
        result = self.store.register_intake_manifest(next_export)
        self.assertEqual(result["source_systems_already_registered"], 1)
        self.assertEqual(result["event_mappings_already_registered"], 1)
        self.assertEqual(result["snapshots_created"], 1)
        self.assertEqual(len(self.database["event_mappings"].documents), 1)
        self.assertEqual(len(self.database["dataset_snapshots"].documents), 2)

    def test_registration_handles_pymongo_naive_utc_datetime_decoding(self) -> None:
        def make_bson_dates_naive(value: Any) -> Any:
            if isinstance(value, datetime):
                return value.astimezone(timezone.utc).replace(tzinfo=None)
            if isinstance(value, dict):
                return {key: make_bson_dates_naive(item) for key, item in value.items()}
            if isinstance(value, list):
                return [make_bson_dates_naive(item) for item in value]
            return value

        for collection in self.database.collections.values():
            for identity, document in list(collection.documents.items()):
                collection.documents[identity] = make_bson_dates_naive(document)

        repeated = self.store.register_intake_manifest(self.manifest)
        self.assertEqual(repeated["source_systems_already_registered"], 1)
        self.assertEqual(repeated["event_mappings_already_registered"], 1)
        self.assertEqual(repeated["snapshots_already_registered"], 1)

    def test_conflicting_approved_mapping_is_rejected(self) -> None:
        changed = copy.deepcopy(self.manifest)
        changed["event_mappings"][0]["canonical_event_type"] = "delivered"
        with self.assertRaises(RegistryConflictError):
            self.store.register_intake_manifest(changed)


    def test_snapshot_audit_report_is_immutable_and_idempotent(self) -> None:
        report = sample_snapshot_audit_report()
        first = self.store.record_snapshot_audit(self.manifest, report)
        repeated = self.store.record_snapshot_audit(self.manifest, report)

        self.assertTrue(first["created"])
        self.assertFalse(first["already_recorded"])
        self.assertFalse(repeated["created"])
        self.assertTrue(repeated["already_recorded"])
        self.assertEqual(first["audit_id"], repeated["audit_id"])
        self.assertEqual(len(self.database["data_quality_reports"].documents), 1)

        saved = next(iter(self.database["data_quality_reports"].documents.values()))
        self.assertEqual(saved["audit_type"], "operator_snapshot_audit")
        self.assertEqual(saved["overall_status"], "verified")
        self.assertNotIn("raw_rows", saved)
        self.assertNotIn("snapshot_path", saved)
        self.assertNotIn(
            "source-event-001",
            json.dumps(saved["aggregate_report"]),
        )
        self.assertEqual(saved["snapshot_id"], _stable_id("snapshot", "controlled-snapshot-ref-01"))

    def test_snapshot_audit_rejects_report_bound_to_another_checksum(self) -> None:
        report = sample_snapshot_audit_report()
        report["snapshot"]["expected_sha256"] = "b" * 64
        with self.assertRaises(SnapshotAuditRegistrationError):
            self.store.record_snapshot_audit(self.manifest, report)
        self.assertEqual(len(self.database["data_quality_reports"].documents), 0)

    def test_snapshot_audit_rejects_unapproved_report_fields(self) -> None:
        report = sample_snapshot_audit_report()
        report["local_path"] = "/private/operator/export.csv"
        with self.assertRaises(SnapshotAuditRegistrationError):
            self.store.record_snapshot_audit(self.manifest, report)
        self.assertEqual(len(self.database["data_quality_reports"].documents), 0)

    def test_snapshot_audit_rejects_inconsistent_verified_evidence(self) -> None:
        report = sample_snapshot_audit_report()
        report["snapshot"]["actual_sha256"] = "b" * 64
        with self.assertRaises(SnapshotAuditRegistrationError):
            self.store.record_snapshot_audit(self.manifest, report)
        self.assertEqual(len(self.database["data_quality_reports"].documents), 0)

    def test_snapshot_audit_requires_previously_registered_snapshot(self) -> None:
        store_without_registration = MongoEventStore(FakeDatabase())
        with self.assertRaises(SnapshotAuditRegistrationError):
            store_without_registration.record_snapshot_audit(
                self.manifest, sample_snapshot_audit_report()
            )

    def test_unregistered_source_is_rejected_before_run_creation(self) -> None:
        with self.assertRaises(SourceNotRegisteredError):
            self.store.ingest_batch(
                source_system="dispatch",
                schema_version="v1",
                events=[sample_event()],
            )
        self.assertEqual(len(self.database["ingestion_runs"].documents), 0)

    def test_unapproved_source_event_type_is_rejected_before_run_creation(self) -> None:
        event = sample_event()
        event["event_type"] = "UNAPPROVED_EVENT"
        with self.assertRaises(EventMappingNotApprovedError):
            self.store.ingest_batch(
                source_system="oms",
                schema_version="v3",
                events=[event],
            )
        self.assertEqual(len(self.database["ingestion_runs"].documents), 0)

    def test_same_event_replay_is_idempotent(self) -> None:
        event = sample_event()
        first = self.store.ingest_batch(
            source_system="oms", schema_version="v3", events=[event]
        )
        replay = self.store.ingest_batch(
            source_system="oms", schema_version="v3", events=[event]
        )
        self.assertEqual(first["inserted_count"], 1)
        self.assertEqual(first["duplicate_count"], 0)
        self.assertEqual(replay["inserted_count"], 0)
        self.assertEqual(replay["duplicate_count"], 1)
        self.assertEqual(replay["conflict_count"], 0)
        self.assertEqual(len(self.database["operational_events"].documents), 1)

    def test_reused_event_identity_with_changed_content_is_a_conflict(self) -> None:
        original = sample_event()
        self.store.ingest_batch(source_system="oms", schema_version="v3", events=[original])
        changed = sample_event()
        changed["order_id"] = "different-pseudonymous-order"
        result = self.store.ingest_batch(
            source_system="oms", schema_version="v3", events=[changed]
        )
        self.assertEqual(result["status"], "completed_with_conflicts")
        self.assertEqual(result["conflict_count"], 1)
        self.assertEqual(result["inserted_count"], 0)
        self.assertEqual(len(self.database["operational_events"].documents), 1)

    def test_source_event_times_are_normalized_to_utc(self) -> None:
        event = sample_event()
        event["event_time"] = datetime.fromisoformat("2026-12-01T10:00:00+05:30")
        result = self.store.ingest_batch(
            source_system="oms", schema_version="v3", events=[event]
        )
        document = next(iter(self.database["operational_events"].documents.values()))
        self.assertEqual(result["inserted_count"], 1)
        self.assertEqual(document["event_time"].utcoffset(), timezone.utc.utcoffset(None))
        self.assertEqual(document["canonical_event_type"], "order_created")


if __name__ == "__main__":
    unittest.main()
