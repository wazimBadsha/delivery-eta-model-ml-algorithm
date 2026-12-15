"""MongoDB-backed metadata registration and idempotent lifecycle-event persistence.

The module deliberately avoids importing PyMongo at import time so the analytical
CLI remains dependency-light. The FastAPI application installs PyMongo through its
optional app extra.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping
from uuid import uuid4

from .intake_manifest import validate_operator_intake_manifest

DATABASE_COLLECTIONS = frozenset(
    {
        "source_systems",
        "event_mappings",
        "ingestion_runs",
        "operational_events",
        "dataset_snapshots",
        "data_quality_reports",
        "model_experiments",
    }
)
_DATABASE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,63}$")


class MongoStoreError(ValueError):
    """Base class for safe, user-facing MongoDB integration failures."""


class MongoConfigurationError(MongoStoreError):
    """MongoDB configuration is missing or invalid."""


class MongoConnectionError(MongoStoreError):
    """The configured MongoDB deployment could not be reached."""


class MongoSchemaError(MongoStoreError):
    """The target database does not contain the expected collection scaffold."""


class ManifestRegistrationError(MongoStoreError):
    """An intake manifest cannot be registered without consistent metadata."""


class RegistryConflictError(MongoStoreError):
    """An immutable source or event mapping conflicts with an existing registration."""


class SourceNotRegisteredError(MongoStoreError):
    """A source system and schema version have not been registered."""


class SnapshotAuditRegistrationError(MongoStoreError):
    """Snapshot audit evidence cannot be linked to its registered immutable snapshot."""


class EventMappingNotApprovedError(MongoStoreError):
    """A source event has no approved canonical event mapping."""


def _stable_id(*parts: str) -> str:
    """Return a deterministic opaque MongoDB _id for the supplied identity parts."""
    material = json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def _source_system_id(source_system: str) -> str:
    normalized = source_system.strip().casefold()
    return "src_" + _stable_id(normalized)[:24]


def _source_registration_id(source_system_id: str, schema_version: str) -> str:
    return _stable_id("source", source_system_id, schema_version)


def _mapping_id(
    source_system_id: str, schema_version: str, source_event_type: str
) -> str:
    return _stable_id("mapping", source_system_id, schema_version, source_event_type)


def _aware_utc(value: Any, field_name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise MongoStoreError(f"{field_name} must be a timezone-aware datetime.")
    return value.astimezone(timezone.utc)


def _parse_manifest_datetime(value: str, field_name: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError):
        raise ManifestRegistrationError(
            f"Manifest field {field_name} is not a valid ISO-8601 timestamp."
        ) from None
    return _aware_utc(parsed, field_name)


def _normalise_bson_value(value: Any) -> Any:
    """Compare BSON values consistently with PyMongo's default naive-UTC decoding."""
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            value = value.replace(tzinfo=timezone.utc)
        else:
            value = value.astimezone(timezone.utc)
        # BSON dates have millisecond precision.
        return value.replace(microsecond=(value.microsecond // 1000) * 1000)
    if isinstance(value, Mapping):
        return {key: _normalise_bson_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalise_bson_value(item) for item in value]
    return value


def _canonical_hash(value: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class MongoSettings:
    """Application MongoDB settings sourced from environment variables."""

    uri: str = field(repr=False)
    database: str = "delivery_eta"

    @classmethod
    def from_env(
        cls, environ: Mapping[str, str] | None = None
    ) -> MongoSettings | None:
        source = os.environ if environ is None else environ
        uri = (source.get("MONGODB_URI") or "").strip()
        if not uri:
            return None
        if not uri.startswith(("mongodb://", "mongodb+srv://")):
            raise MongoConfigurationError("MONGODB_URI must be a MongoDB connection URI.")

        database = (source.get("MONGODB_DATABASE") or "delivery_eta").strip()
        if not _DATABASE_NAME_RE.fullmatch(database):
            raise MongoConfigurationError("MONGODB_DATABASE contains an invalid database name.")
        return cls(uri=uri, database=database)


class MongoEventStore:
    """Persistence boundary for approved source metadata and lifecycle events."""

    def __init__(self, database: Any) -> None:
        self._database = database

    def _collection(self, name: str) -> Any:
        return self._database[name]

    @staticmethod
    def _find_one(collection: Any, query: dict[str, Any], failure_message: str) -> Any:
        try:
            return collection.find_one(query)
        except Exception:
            raise MongoStoreError(failure_message) from None

    @staticmethod
    def _insert_immutable(collection: Any, document: dict[str, Any]) -> bool:
        """Insert once by deterministic _id; reject attempts to mutate registered metadata."""
        try:
            result = collection.update_one(
                {"_id": document["_id"]},
                {"$setOnInsert": document},
                upsert=True,
            )
        except Exception as exc:
            # A concurrent upsert can win the same deterministic _id race.
            if getattr(exc, "code", None) != 11000:
                raise MongoStoreError("MongoDB metadata registration failed.") from None
            result = None

        existing = MongoEventStore._find_one(
            collection,
            {"_id": document["_id"]},
            "MongoDB metadata verification failed.",
        )
        if existing is None:
            raise MongoStoreError("MongoDB did not return the registered metadata record.")

        immutable_fields = set(document) - {"registered_at", "created_at"}
        if any(
            _normalise_bson_value(existing.get(key))
            != _normalise_bson_value(document.get(key))
            for key in immutable_fields
        ):
            raise RegistryConflictError(
                "Existing source metadata or event mapping conflicts with this manifest. "
                "Use a new schema version for an approved semantic change."
            )
        return getattr(result, "upserted_id", None) is not None

    def register_intake_manifest(self, manifest: Any) -> dict[str, int]:
        """Register validated source/mapping/snapshot metadata, never raw event rows."""
        report = validate_operator_intake_manifest(manifest)
        if report["manifest_status"] != "structurally_valid":
            raise ManifestRegistrationError(
                "Intake manifest is invalid; error codes: "
                + ", ".join(report["error_codes"])
            )

        now = datetime.now(timezone.utc)
        source_ids: dict[str, str] = {}
        source_schema_versions: dict[str, str] = {}
        for source in manifest["source_systems"]:
            source_name = source["source_system"].strip()
            source_key = source_name.casefold()
            if source_key in source_schema_versions:
                raise ManifestRegistrationError(
                    "Manifest contains source-system names that collide after normalization."
                )
            source_ids[source_key] = _source_system_id(source_name)
            source_schema_versions[source_key] = source["schema_version"]
        counts = {
            "source_systems_created": 0,
            "source_systems_already_registered": 0,
            "event_mappings_created": 0,
            "event_mappings_already_registered": 0,
            "snapshots_created": 0,
            "snapshots_already_registered": 0,
        }

        export = manifest["export"]
        export_reference = export["export_reference"]

        for source in manifest["source_systems"]:
            source_name = source["source_system"].strip()
            source_key = source_name.casefold()
            source_id = source_ids[source_key]
            source_document = {
                "_id": _source_registration_id(source_id, source["schema_version"]),
                "source_system_id": source_id,
                "source_system": source_name,
                "schema_version": source["schema_version"],
                "event_id_field": source["event_id_field"],
                "event_type_field": source["event_type_field"],
                "event_time_field": source["event_time_field"],
                "ingested_at_field": source["ingested_at_field"],
                "idempotency_policy_reference": source["idempotency_policy_reference"],
                "late_arrival_policy_reference": source["late_arrival_policy_reference"],
                "status": "active",
                "registered_at": now,
            }
            created = self._insert_immutable(
                self._collection("source_systems"), source_document
            )
            counts[
                "source_systems_created" if created else "source_systems_already_registered"
            ] += 1

        for mapping in manifest["event_mappings"]:
            source_name = mapping["source_system"].strip()
            source_key = source_name.casefold()
            source_id = source_ids[source_key]
            schema_version = source_schema_versions[source_key]
            mapping_document = {
                "_id": _mapping_id(
                    source_id, schema_version, mapping["source_event_type"]
                ),
                "source_system_id": source_id,
                "source_system": source_name,
                "schema_version": schema_version,
                "source_event_type": mapping["source_event_type"],
                "canonical_event_type": mapping["canonical_event_type"],
                "semantic_definition": mapping["semantic_definition"],
                "approved_by_role": mapping["approved_by_role"],
                "approved_at": _parse_manifest_datetime(
                    mapping["approved_at"], "event_mapping.approved_at"
                ),
                "approval_reference": mapping["approval_reference"],
                "status": "approved",
                "registered_at": now,
            }
            created = self._insert_immutable(
                self._collection("event_mappings"), mapping_document
            )
            counts[
                "event_mappings_created" if created else "event_mappings_already_registered"
            ] += 1

        snapshot_reference = export["snapshot_reference"]
        snapshot_id = _stable_id("snapshot", snapshot_reference)
        snapshot_document = {
            "_id": snapshot_id,
            "snapshot_id": snapshot_id,
            "operator_reference": export["operator_reference"],
            "export_reference": export_reference,
            "snapshot_reference": snapshot_reference,
            "snapshot_sha256": export["snapshot_sha256"],
            "row_count": export["row_count"],
            "window_start": _parse_manifest_datetime(
                export["window_start"], "export.window_start"
            ),
            "window_end": _parse_manifest_datetime(
                export["window_end"], "export.window_end"
            ),
            "exported_at": _parse_manifest_datetime(
                export["exported_at"], "export.exported_at"
            ),
            "source_timezone": export["source_timezone"],
            "data_classification": export["data_classification"],
            "contains_direct_identifiers": export["contains_direct_identifiers"],
            "pseudonymisation_method_reference": export[
                "pseudonymisation_method_reference"
            ],
            "source_system_ids": sorted(set(source_ids.values())),
            "approval_references": dict(manifest["approvals"]),
            "registration_status": "declared_pending_snapshot_audit",
            "registered_at": now,
        }
        created = self._insert_immutable(
            self._collection("dataset_snapshots"), snapshot_document
        )
        counts["snapshots_created" if created else "snapshots_already_registered"] += 1
        return counts


    @staticmethod
    def _validate_snapshot_audit_report(
        audit_report: Any, export: Mapping[str, Any], snapshot_id: str
    ) -> Mapping[str, Any]:
        """Reject forged/inconsistent reports and unapproved fields before persistence."""
        allowed_top_level = {
            "snapshot_audit_version",
            "snapshot_id",
            "snapshot",
            "source_contract",
            "event_audit",
            "overall_status",
            "error_codes",
            "training_readiness",
            "privacy",
        }
        if not isinstance(audit_report, Mapping):
            raise SnapshotAuditRegistrationError("Snapshot audit report must be an object.")
        if set(audit_report) != allowed_top_level:
            raise SnapshotAuditRegistrationError(
                "Snapshot audit report contains missing or unsupported fields."
            )
        if audit_report.get("snapshot_audit_version") != "1.0":
            raise SnapshotAuditRegistrationError("Unsupported snapshot audit report version.")
        if audit_report.get("snapshot_id") != snapshot_id:
            raise SnapshotAuditRegistrationError(
                "Snapshot audit report does not match the manifest snapshot identity."
            )
        if audit_report.get("training_readiness") != "not_established_by_snapshot_audit":
            raise SnapshotAuditRegistrationError(
                "Snapshot audit report cannot establish training readiness."
            )

        snapshot = audit_report.get("snapshot")
        allowed_snapshot_fields = {
            "expected_sha256",
            "actual_sha256",
            "checksum_matches",
            "expected_row_count",
            "actual_row_count",
            "row_count_matches",
            "row_count_complete",
            "byte_count",
            "content_status",
        }
        if not isinstance(snapshot, Mapping) or set(snapshot) != allowed_snapshot_fields:
            raise SnapshotAuditRegistrationError(
                "Snapshot verification metadata is incomplete or unsupported."
            )

        expected_sha256 = export["snapshot_sha256"]
        actual_sha256 = snapshot.get("actual_sha256")
        expected_rows = export["row_count"]
        actual_rows = snapshot.get("actual_row_count")
        byte_count = snapshot.get("byte_count")
        row_count_complete = snapshot.get("row_count_complete")
        if (
            snapshot.get("expected_sha256") != expected_sha256
            or snapshot.get("expected_row_count") != expected_rows
            or not isinstance(actual_sha256, str)
            or not re.fullmatch(r"^[0-9a-f]{64}$", actual_sha256)
            or type(byte_count) is not int
            or byte_count <= 0
            or type(row_count_complete) is not bool
            or (actual_rows is not None and (type(actual_rows) is not int or actual_rows < 0))
        ):
            raise SnapshotAuditRegistrationError(
                "Snapshot verification metadata does not match the registered contract."
            )

        checksum_matches = actual_sha256 == expected_sha256
        row_count_matches = (
            row_count_complete and actual_rows == expected_rows
        )
        content_verified = checksum_matches and row_count_matches
        if (
            type(snapshot.get("checksum_matches")) is not bool
            or snapshot["checksum_matches"] is not checksum_matches
            or type(snapshot.get("row_count_matches")) is not bool
            or snapshot["row_count_matches"] is not row_count_matches
            or snapshot.get("content_status")
            != ("verified" if content_verified else "rejected")
        ):
            raise SnapshotAuditRegistrationError(
                "Snapshot verification status is inconsistent with its evidence."
            )

        source_contract = audit_report.get("source_contract")
        if not isinstance(source_contract, Mapping) or set(source_contract) != {
            "status",
            "declared_source_count",
            "mapped_rows",
            "rejected_rows",
            "error_counts",
        }:
            raise SnapshotAuditRegistrationError("Source contract summary is invalid.")
        if source_contract.get("status") not in {"pass", "rejected", "not_run"}:
            raise SnapshotAuditRegistrationError("Source contract status is invalid.")
        for field_name in ("declared_source_count", "mapped_rows", "rejected_rows"):
            if type(source_contract.get(field_name)) is not int or source_contract[field_name] < 0:
                raise SnapshotAuditRegistrationError("Source contract counts are invalid.")
        source_errors = source_contract.get("error_counts")
        if not isinstance(source_errors, Mapping) or any(
            not isinstance(key, str)
            or not re.fullmatch(r"[a-z0-9_]{1,100}", key)
            or type(value) is not int
            or value < 0
            for key, value in source_errors.items()
        ):
            raise SnapshotAuditRegistrationError("Source contract error codes are invalid.")
        error_codes = audit_report.get("error_codes")
        if not isinstance(error_codes, list) or any(
            not isinstance(code, str) or not re.fullmatch(r"[a-z0-9_]{1,100}", code)
            for code in error_codes
        ):
            raise SnapshotAuditRegistrationError("Snapshot audit error codes are invalid.")

        if row_count_complete and (
            actual_rows is None
            or source_contract["mapped_rows"] + source_contract["rejected_rows"] != actual_rows
        ):
            raise SnapshotAuditRegistrationError(
                "Source contract row totals do not reconcile with the verified snapshot row count."
            )
        if source_contract["status"] == "pass" and (
            source_contract["rejected_rows"] != 0 or source_errors
        ):
            raise SnapshotAuditRegistrationError(
                "A passing source contract cannot contain rejected rows or errors."
            )

        event_audit = audit_report.get("event_audit")
        if event_audit is not None:
            if not isinstance(event_audit, Mapping) or set(event_audit) != {
                "quality_status",
                "training_readiness",
                "privacy",
                "input",
                "integrity",
                "order_lifecycle",
                "stage_metrics",
                "limitations",
            }:
                raise SnapshotAuditRegistrationError("Event audit report shape is invalid.")
            if (
                event_audit.get("quality_status") not in {"pass", "warnings", "blocked"}
                or event_audit.get("training_readiness")
                != "requires_event_semantics_signoff_and_slice_support"
            ):
                raise SnapshotAuditRegistrationError("Event audit status is invalid.")

            event_privacy = event_audit.get("privacy")
            if (
                not isinstance(event_privacy, Mapping)
                or set(event_privacy)
                != {"raw_rows_persisted", "identifiers_returned", "processing"}
                or event_privacy.get("raw_rows_persisted") is not False
                or event_privacy.get("identifiers_returned") is not False
                or event_privacy.get("processing") != "in_memory_aggregate_only"
            ):
                raise SnapshotAuditRegistrationError("Event audit privacy metadata is invalid.")

            input_summary = event_audit.get("input")
            if not isinstance(input_summary, Mapping) or set(input_summary) != {
                "rows_seen", "valid_rows", "invalid_rows", "distinct_orders"
            } or any(
                type(input_summary.get(key)) is not int or input_summary[key] < 0
                for key in ("rows_seen", "valid_rows", "invalid_rows", "distinct_orders")
            ):
                raise SnapshotAuditRegistrationError("Event audit input summary is invalid.")
            if (
                input_summary["rows_seen"] != source_contract["mapped_rows"]
                or input_summary["valid_rows"] + input_summary["invalid_rows"]
                != input_summary["rows_seen"]
                or input_summary["distinct_orders"] > input_summary["rows_seen"]
            ):
                raise SnapshotAuditRegistrationError(
                    "Event audit row totals do not reconcile with the source contract."
                )

            integrity = event_audit.get("integrity")
            integrity_count_keys = {
                "duplicate_event_ids",
                "duplicate_event_id_cross_order",
                "chronology_violations",
                "future_or_clock_skewed_events",
                "delivered_orders_missing_required_events",
            }
            canonical_events = {
                "order_created", "restaurant_accepted", "courier_assigned",
                "courier_arrived_restaurant", "food_ready", "order_picked_up",
                "delivered", "courier_reassigned", "cancelled",
            }
            if not isinstance(integrity, Mapping) or set(integrity) != (
                integrity_count_keys | {"row_error_counts", "ingestion_lag_minutes", "event_counts"}
            ):
                raise SnapshotAuditRegistrationError("Event audit integrity summary is invalid.")
            if any(
                type(integrity.get(key)) is not int or integrity[key] < 0
                for key in integrity_count_keys
            ):
                raise SnapshotAuditRegistrationError("Event audit integrity counts are invalid.")

            row_errors = integrity.get("row_error_counts")
            if not isinstance(row_errors, Mapping) or any(
                not isinstance(key, str)
                or not re.fullmatch(r"[a-z0-9_]{1,100}", key)
                or type(value) is not int
                or value < 0
                for key, value in row_errors.items()
            ):
                raise SnapshotAuditRegistrationError("Event audit row error codes are invalid.")

            lag_summary = integrity.get("ingestion_lag_minutes")
            if not isinstance(lag_summary, Mapping) or set(lag_summary) != {"p50", "p95"}:
                raise SnapshotAuditRegistrationError("Event audit ingestion lag summary is invalid.")
            if any(
                value is not None
                and (
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                )
                for value in lag_summary.values()
            ):
                raise SnapshotAuditRegistrationError("Event audit lag values are invalid.")

            event_counts = integrity.get("event_counts")
            if not isinstance(event_counts, Mapping) or set(event_counts) != canonical_events:
                raise SnapshotAuditRegistrationError("Event audit event counts are invalid.")
            if (
                any(type(value) is not int or value < 0 for value in event_counts.values())
                or sum(event_counts.values()) != input_summary["valid_rows"]
            ):
                raise SnapshotAuditRegistrationError("Event audit event counts are invalid.")

            lifecycle = event_audit.get("order_lifecycle")
            lifecycle_events = {
                "order_created", "restaurant_accepted", "courier_assigned",
                "courier_arrived_restaurant", "food_ready", "order_picked_up", "delivered",
            }
            stage_metric_names = {
                "order_to_assignment", "first_mile", "prep_elapsed_from_order",
                "restaurant_acceptance", "kitchen_preparation", "last_mile",
                "end_to_end", "courier_wait",
            }
            ambiguous_stage_names = {
                "order_to_assignment", "first_mile", "prep_elapsed_from_order",
                "restaurant_acceptance", "kitchen_preparation", "last_mile",
                "end_to_end",
            }
            if not isinstance(lifecycle, Mapping) or set(lifecycle) != {
                "delivered_orders",
                "complete_stage_timelines",
                "cancelled_orders",
                "delivered_and_cancelled_orders",
                "orders_missing_event",
                "ambiguous_stage_orders",
            }:
                raise SnapshotAuditRegistrationError("Event audit lifecycle summary is invalid.")
            if any(
                type(lifecycle.get(key)) is not int or lifecycle[key] < 0
                for key in (
                    "delivered_orders", "complete_stage_timelines",
                    "cancelled_orders", "delivered_and_cancelled_orders",
                )
            ):
                raise SnapshotAuditRegistrationError("Event audit lifecycle counts are invalid.")
            for field_name, allowed in (
                ("orders_missing_event", lifecycle_events),
                ("ambiguous_stage_orders", ambiguous_stage_names),
            ):
                values = lifecycle.get(field_name)
                if (
                    not isinstance(values, Mapping)
                    or set(values) != allowed
                    or any(type(value) is not int or value < 0 for value in values.values())
                ):
                    raise SnapshotAuditRegistrationError("Event audit lifecycle breakdown is invalid.")

            stage_metrics = event_audit.get("stage_metrics")
            if not isinstance(stage_metrics, Mapping) or not set(stage_metrics).issubset(stage_metric_names):
                raise SnapshotAuditRegistrationError("Event audit stage metrics are invalid.")
            for metrics in stage_metrics.values():
                if not isinstance(metrics, Mapping) or set(metrics) != {
                    "support", "p50_minutes", "p75_minutes", "p90_minutes", "mean_minutes"
                }:
                    raise SnapshotAuditRegistrationError("Event audit stage metrics are invalid.")
                if type(metrics.get("support")) is not int or metrics["support"] < 0:
                    raise SnapshotAuditRegistrationError("Event audit stage support is invalid.")
                if any(
                    value is not None
                    and (
                        isinstance(value, bool)
                        or not isinstance(value, (int, float))
                        or not math.isfinite(value)
                        or value < 0
                    )
                    for name, value in metrics.items()
                    if name != "support"
                ):
                    raise SnapshotAuditRegistrationError("Event audit stage values are invalid.")

            expected_limitations = [
                "The audit checks structural and timestamp consistency, not the business meaning of each source event.",
                "The operator must approve event-to-stage mappings and timestamp semantics before stage training.",
                "Observed stage support is not evidence of representative coverage or production model readiness.",
                "No raw event row, order identifier, event identifier, courier identifier, or customer field is returned or persisted.",
            ]
            if event_audit.get("limitations") != expected_limitations:
                raise SnapshotAuditRegistrationError("Event audit limitations metadata is invalid.")

        overall_status = audit_report.get("overall_status")
        if event_audit is None and overall_status != "rejected":
            raise SnapshotAuditRegistrationError(
                "A snapshot without an event-audit result cannot be marked verified."
            )
        if overall_status not in {"verified", "verified_with_warnings", "rejected"}:
            raise SnapshotAuditRegistrationError("Snapshot audit status is invalid.")
        if overall_status == "verified" and not (
            content_verified
            and source_contract.get("status") == "pass"
            and isinstance(event_audit, Mapping)
            and event_audit.get("quality_status") == "pass"
        ):
            raise SnapshotAuditRegistrationError(
                "A verified audit requires matching content, source contract and event audit."
            )
        if overall_status == "verified_with_warnings" and not (
            content_verified
            and source_contract.get("status") == "pass"
            and isinstance(event_audit, Mapping)
            and event_audit.get("quality_status") == "warnings"
        ):
            raise SnapshotAuditRegistrationError(
                "A warning audit requires verified content and warning-only event diagnostics."
            )
        if overall_status == "rejected" and (
            content_verified
            and source_contract.get("status") == "pass"
            and isinstance(event_audit, Mapping)
            and event_audit.get("quality_status") == "pass"
        ):
            raise SnapshotAuditRegistrationError(
                "A rejected audit conflicts with its reported passing evidence."
            )

        privacy = audit_report.get("privacy")
        if (
            not isinstance(privacy, Mapping)
            or set(privacy)
            != {
                "raw_rows_persisted",
                "identifiers_returned",
                "local_path_returned",
                "processing",
            }
            or privacy.get("raw_rows_persisted") is not False
            or privacy.get("identifiers_returned") is not False
            or privacy.get("local_path_returned") is not False
            or privacy.get("processing") != "local_in_memory_aggregate_only"
        ):
            raise SnapshotAuditRegistrationError(
                "Only strict aggregate-only snapshot audit reports can be persisted."
            )
        return audit_report

    def record_snapshot_audit(
        self, manifest: Any, audit_report: Mapping[str, Any]
    ) -> dict[str, Any]:
        """Append an immutable aggregate audit report for an already registered snapshot."""
        manifest_report = validate_operator_intake_manifest(manifest)
        if manifest_report["manifest_status"] != "structurally_valid":
            raise SnapshotAuditRegistrationError(
                "A structurally valid intake manifest is required."
            )
        export = manifest["export"]
        snapshot_reference = export["snapshot_reference"]
        snapshot_id = _stable_id("snapshot", snapshot_reference)
        validated_report = self._validate_snapshot_audit_report(
            audit_report, export, snapshot_id
        )
        registered_snapshot = self._find_one(
            self._collection("dataset_snapshots"),
            {"_id": snapshot_id},
            "MongoDB snapshot registry lookup failed.",
        )
        if registered_snapshot is None:
            raise SnapshotAuditRegistrationError(
                "Register the intake manifest before recording its snapshot audit."
            )
        if (
            registered_snapshot.get("snapshot_sha256") != export["snapshot_sha256"]
            or registered_snapshot.get("row_count") != export["row_count"]
        ):
            raise SnapshotAuditRegistrationError(
                "Registered snapshot metadata conflicts with the intake manifest."
            )

        encoded_report = json.dumps(
            validated_report,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
        report_sha256 = hashlib.sha256(encoded_report).hexdigest()
        audit_id = _stable_id("snapshot-audit", snapshot_id, report_sha256)
        snapshot_metadata = validated_report["snapshot"]
        event_audit = validated_report.get("event_audit") or {}
        now = datetime.now(timezone.utc)
        document = {
            "_id": audit_id,
            "audit_id": audit_id,
            "audit_type": "operator_snapshot_audit",
            "audit_version": validated_report["snapshot_audit_version"],
            "snapshot_id": snapshot_id,
            "expected_sha256": snapshot_metadata.get("expected_sha256"),
            "actual_sha256": snapshot_metadata.get("actual_sha256"),
            "expected_row_count": snapshot_metadata.get("expected_row_count"),
            "actual_row_count": snapshot_metadata.get("actual_row_count"),
            "byte_count": snapshot_metadata.get("byte_count"),
            "content_status": snapshot_metadata.get("content_status"),
            "source_contract_status": (
                validated_report.get("source_contract", {}).get("status", "not_run")
            ),
            "event_quality_status": event_audit.get("quality_status", "not_run"),
            "overall_status": validated_report.get("overall_status", "rejected"),
            "report_sha256": report_sha256,
            "aggregate_report": dict(validated_report),
            "created_at": now,
        }
        created = self._insert_immutable(
            self._collection("data_quality_reports"), document
        )
        return {
            "audit_id": audit_id,
            "created": created,
            "already_recorded": not created,
            "report_sha256": report_sha256,
        }

    def ingest_batch(
        self,
        *,
        source_system: str,
        schema_version: str,
        events: list[Mapping[str, Any]],
    ) -> dict[str, Any]:
        """Persist a bounded event batch with deterministic, immutable event identity."""
        source_name = source_system.strip()
        source_id = _source_system_id(source_name)
        source_record = self._find_one(
            self._collection("source_systems"),
            {"source_system_id": source_id, "schema_version": schema_version},
            "MongoDB source registry lookup failed.",
        )
        if source_record is None or source_record.get("status") != "active":
            raise SourceNotRegisteredError(
                "The source system/schema version is not registered as active."
            )

        mappings: dict[str, Mapping[str, Any]] = {}
        for event in events:
            source_event_type = str(event["event_type"])
            if source_event_type not in mappings:
                mapping = self._find_one(
                    self._collection("event_mappings"),
                    {
                        "source_system_id": source_id,
                        "schema_version": schema_version,
                        "source_event_type": source_event_type,
                    },
                    "MongoDB event mapping lookup failed.",
                )
                if mapping is None or mapping.get("status") != "approved":
                    raise EventMappingNotApprovedError(
                        "One or more source event types have no approved canonical mapping."
                    )
                mappings[source_event_type] = mapping

        run_id = uuid4().hex
        started_at = datetime.now(timezone.utc)
        run_document = {
            "_id": run_id,
            "ingestion_run_id": run_id,
            "source_system_id": source_id,
            "source_system": source_name,
            "schema_version": schema_version,
            "status": "running",
            "received_count": len(events),
            "inserted_count": 0,
            "duplicate_count": 0,
            "conflict_count": 0,
            "started_at": started_at,
        }
        try:
            self._collection("ingestion_runs").insert_one(run_document)
        except Exception:
            raise MongoStoreError("Could not create the ingestion-run record.") from None

        inserted_count = 0
        duplicate_count = 0
        conflict_count = 0
        received_at = datetime.now(timezone.utc)
        event_collection = self._collection("operational_events")

        try:
            for event in events:
                event_id = str(event["event_id"])
                order_id = str(event["order_id"])
                source_event_type = str(event["event_type"])
                event_time = _aware_utc(event["event_time"], "event_time")
                ingested_at = _aware_utc(event["ingested_at"], "ingested_at")
                mapping = mappings[source_event_type]
                canonical_event_type = str(mapping["canonical_event_type"])

                identity = _stable_id("event", source_id, event_id)
                digest = _canonical_hash(
                    {
                        "source_system_id": source_id,
                        "source_event_id": event_id,
                        "schema_version": schema_version,
                        "source_event_type": source_event_type,
                        "canonical_event_type": canonical_event_type,
                        "order_id": order_id,
                        "event_time": event_time.isoformat(),
                        "ingested_at": ingested_at.isoformat(),
                    }
                )
                event_document = {
                    "_id": identity,
                    "source_system_id": source_id,
                    "source_system": source_name,
                    "source_event_id": event_id,
                    "order_id": order_id,
                    "schema_version": schema_version,
                    "source_event_type": source_event_type,
                    "canonical_event_type": canonical_event_type,
                    "event_mapping_id": str(mapping["_id"]),
                    "event_time": event_time,
                    "ingested_at": ingested_at,
                    "received_at": received_at,
                    "first_ingestion_run_id": run_id,
                    "payload_sha256": digest,
                }

                try:
                    write_result = event_collection.update_one(
                        {"_id": identity},
                        {"$setOnInsert": event_document},
                        upsert=True,
                    )
                    existing = self._find_one(
                        event_collection,
                        {"source_system_id": source_id, "source_event_id": event_id},
                        "MongoDB event verification failed.",
                    )
                except Exception as exc:
                    if getattr(exc, "code", None) != 11000:
                        raise
                    existing = self._find_one(
                        event_collection,
                        {"source_system_id": source_id, "source_event_id": event_id},
                        "MongoDB duplicate-event verification failed.",
                    )
                    if existing is None:
                        raise
                    write_result = None

                if existing is None:
                    raise MongoStoreError("MongoDB did not return the persisted event.")
                if getattr(write_result, "upserted_id", None) is not None:
                    inserted_count += 1
                elif existing.get("payload_sha256") == digest:
                    duplicate_count += 1
                else:
                    conflict_count += 1

            final_status = "completed_with_conflicts" if conflict_count else "completed"
            self._collection("ingestion_runs").update_one(
                {"_id": run_id},
                {
                    "$set": {
                        "status": final_status,
                        "inserted_count": inserted_count,
                        "duplicate_count": duplicate_count,
                        "conflict_count": conflict_count,
                        "completed_at": datetime.now(timezone.utc),
                    }
                },
            )
        except Exception:
            try:
                self._collection("ingestion_runs").update_one(
                    {"_id": run_id},
                    {
                        "$set": {
                            "status": "failed",
                            "inserted_count": inserted_count,
                            "duplicate_count": duplicate_count,
                            "conflict_count": conflict_count,
                            "failure_code": "persistence_error",
                            "completed_at": datetime.now(timezone.utc),
                        }
                    },
                )
            except Exception:
                pass
            raise MongoStoreError(
                "The event batch could not be fully persisted. Check the ingestion run record."
            ) from None

        return {
            "ingestion_run_id": run_id,
            "status": final_status,
            "received_count": len(events),
            "inserted_count": inserted_count,
            "duplicate_count": duplicate_count,
            "conflict_count": conflict_count,
        }


def create_mongo_event_store(settings: MongoSettings) -> tuple[Any, MongoEventStore]:
    """Create one reusable PyMongo client, verify connectivity and validate the DB scaffold."""
    try:
        from pymongo import MongoClient
    except ImportError:
        raise MongoConfigurationError(
            'Install MongoDB support with: python -m pip install -e ".[app]"'
        ) from None

    client = MongoClient(settings.uri, appname="delivery-eta-model")
    try:
        client.admin.command("ping")
        database = client[settings.database]
        existing = set(database.list_collection_names())
        missing = sorted(DATABASE_COLLECTIONS - existing)
        if missing:
            raise MongoSchemaError(
                "MongoDB database is missing required collections: " + ", ".join(missing)
            )
        return client, MongoEventStore(database)
    except MongoStoreError:
        client.close()
        raise
    except Exception:
        client.close()
        raise MongoConnectionError(
            "MongoDB connectivity check failed. Verify the runtime database user's "
            "permissions, Atlas network access and cluster state."
        ) from None
