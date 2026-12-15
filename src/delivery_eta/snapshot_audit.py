"""Read-only reconciliation of an operator CSV snapshot against its intake manifest.

The snapshot is processed locally and in memory. Only aggregate audit evidence can
optionally be written to MongoDB; raw rows and local file paths are never returned.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from collections import Counter
from datetime import timezone
from pathlib import Path
from typing import Any, Mapping

from .event_audit import MAX_EVENT_ROWS, REQUIRED_COLUMNS, audit_operational_event_csv
from .intake_manifest import validate_operator_intake_manifest
from .time_utils import parse_aware_datetime

SNAPSHOT_AUDIT_VERSION = "1.0"
MAX_SNAPSHOT_BYTES = 16 * 1024 * 1024
_RESERVED_COLUMNS = frozenset({"order_id", "source_system", "schema_version"})


class SnapshotAuditInputError(ValueError):
    """Raised when the snapshot cannot be safely opened or bounded."""


def _snapshot_id(snapshot_reference: str) -> str:
    material = json.dumps(
        ["snapshot", snapshot_reference],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def _stable_event_id(source_system: str, event_id: str) -> str:
    material = json.dumps(
        [source_system.casefold(), event_id],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def _base_report(manifest: Mapping[str, Any]) -> dict[str, Any]:
    export = manifest.get("export", {})
    if not isinstance(export, Mapping):
        export = {}
    return {
        "snapshot_audit_version": SNAPSHOT_AUDIT_VERSION,
        "snapshot_id": (
            _snapshot_id(export["snapshot_reference"])
            if isinstance(export.get("snapshot_reference"), str)
            else None
        ),
        "snapshot": {

            "expected_sha256": export.get("snapshot_sha256"),
            "actual_sha256": None,
            "checksum_matches": False,
            "expected_row_count": export.get("row_count"),
            "actual_row_count": None,
            "row_count_matches": False,
            "row_count_complete": False,
            "byte_count": None,
            "content_status": "not_verified",
        },
        "source_contract": {
            "status": "not_run",
            "declared_source_count": (
                len(manifest.get("source_systems", []))
                if isinstance(manifest.get("source_systems"), list)
                else 0
            ),
            "mapped_rows": 0,
            "rejected_rows": 0,
            "error_counts": {},
        },
        "event_audit": None,
        "overall_status": "rejected",
        "error_codes": [],
        "training_readiness": "not_established_by_snapshot_audit",
        "privacy": {
            "raw_rows_persisted": False,
            "identifiers_returned": False,
            "local_path_returned": False,
            "processing": "local_in_memory_aggregate_only",
        },
    }


def _finish(
    report: dict[str, Any],
    errors: Counter[str],
    *,
    source_contract_ok: bool,
    event_audit: dict[str, Any] | None,
) -> dict[str, Any]:
    report["source_contract"]["status"] = "pass" if source_contract_ok else "rejected"
    report["source_contract"]["error_counts"] = dict(sorted(errors.items()))
    report["event_audit"] = event_audit
    if event_audit is not None and event_audit.get("quality_status") == "warnings":
        errors["lifecycle_audit_warnings"] += 1
    elif event_audit is not None and event_audit.get("quality_status") == "blocked":
        errors["lifecycle_audit_blocked"] += 1
    report["error_codes"] = sorted(
        set(errors)
        | (
            {"snapshot_checksum_mismatch"}
            if not report["snapshot"]["checksum_matches"]
            else set()
        )
        | (
            {"snapshot_row_count_mismatch"}
            if report["snapshot"]["actual_row_count"] is not None
            and not report["snapshot"]["row_count_matches"]
            else set()
        )
    )

    content_verified = (
        report["snapshot"]["checksum_matches"]
        and report["snapshot"]["row_count_matches"]
    )
    report["snapshot"]["content_status"] = (
        "verified" if content_verified else "rejected"
    )

    if not content_verified or not source_contract_ok or event_audit is None:
        report["overall_status"] = "rejected"
    elif event_audit["quality_status"] == "pass":
        report["overall_status"] = "verified"
    elif event_audit["quality_status"] == "warnings":
        report["overall_status"] = "verified_with_warnings"
    else:
        report["overall_status"] = "rejected"
    return report


def audit_operator_snapshot(
    snapshot_path: str | Path,
    manifest: Mapping[str, Any],
) -> dict[str, Any]:
    """Verify a manifest-bound snapshot and run the existing aggregate lifecycle audit."""
    manifest_report = validate_operator_intake_manifest(manifest)
    report = _base_report(manifest if isinstance(manifest, Mapping) else {})
    if manifest_report["manifest_status"] != "structurally_valid":
        report["error_codes"] = ["invalid_intake_manifest"]
        report["source_contract"]["error_counts"] = {
            code: 1 for code in manifest_report["error_codes"]
        }
        return report

    source_errors: Counter[str] = Counter()
    path = Path(snapshot_path)
    if path.is_symlink():
        raise SnapshotAuditInputError("snapshot_symlink_not_allowed")
    if not path.is_file():
        raise SnapshotAuditInputError("snapshot_file_unavailable")

    try:
        byte_count = path.stat().st_size
        if byte_count <= 0:
            raise SnapshotAuditInputError("snapshot_file_empty")
        if byte_count > MAX_SNAPSHOT_BYTES:
            raise SnapshotAuditInputError("snapshot_exceeds_byte_limit")
        raw_bytes = path.read_bytes()
    except SnapshotAuditInputError:
        raise
    except OSError:
        raise SnapshotAuditInputError("snapshot_file_unavailable") from None

    if len(raw_bytes) > MAX_SNAPSHOT_BYTES:
        raise SnapshotAuditInputError("snapshot_exceeds_byte_limit")

    expected_sha256 = manifest["export"]["snapshot_sha256"]
    actual_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    expected_rows = manifest["export"]["row_count"]
    report["snapshot"].update(
        {
            "actual_sha256": actual_sha256,
            "checksum_matches": actual_sha256 == expected_sha256,
            "byte_count": len(raw_bytes),
        }
    )

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        source_errors["snapshot_must_be_utf8"] += 1
        return _finish(
            report, source_errors, source_contract_ok=False, event_audit=None
        )

    try:
        reader = csv.DictReader(io.StringIO(text, newline=""))
        headers = reader.fieldnames
    except csv.Error:
        source_errors["snapshot_csv_header_invalid"] += 1
        return _finish(
            report, source_errors, source_contract_ok=False, event_audit=None
        )

    if not headers:
        source_errors["snapshot_csv_header_missing"] += 1
        return _finish(
            report, source_errors, source_contract_ok=False, event_audit=None
        )
    if len(headers) != len(set(headers)):
        source_errors["snapshot_duplicate_column_names"] += 1
        return _finish(
            report, source_errors, source_contract_ok=False, event_audit=None
        )

    source_definitions: dict[str, Mapping[str, Any]] = {}
    source_field_names: set[str] = set()
    for source in manifest["source_systems"]:
        source_name = source["source_system"].strip()
        source_key = source_name.casefold()
        if source_key in source_definitions:
            source_errors["source_system_names_collide_after_normalization"] += 1
            continue
        source_definitions[source_key] = source
        source_fields = (
            source["event_id_field"],
            source["event_type_field"],
            source["event_time_field"],
            source["ingested_at_field"],
        )
        if len(set(source_fields)) != len(source_fields):
            source_errors["source_field_mapping_is_ambiguous"] += 1
            continue
        source_field_names.update(source_fields)

    ambiguous_fields = source_field_names.intersection(_RESERVED_COLUMNS)
    if ambiguous_fields:
        source_errors["source_field_mapping_conflicts_with_reserved_column"] += 1
        return _finish(
            report, source_errors, source_contract_ok=False, event_audit=None
        )

    expected_columns = _RESERVED_COLUMNS | source_field_names
    missing_columns = expected_columns - set(headers)
    unexpected_columns = set(headers) - expected_columns
    if missing_columns:
        source_errors["snapshot_missing_required_columns"] += len(missing_columns)
    if unexpected_columns:
        source_errors["snapshot_contains_unsupported_columns"] += len(unexpected_columns)
    if missing_columns or unexpected_columns:
        return _finish(
            report, source_errors, source_contract_ok=False, event_audit=None
        )

    mappings: dict[tuple[str, str], str] = {}
    for mapping in manifest["event_mappings"]:
        source_key = mapping["source_system"].strip().casefold()
        mappings[(source_key, mapping["source_event_type"])] = mapping[
            "canonical_event_type"
        ]

    window_start = parse_aware_datetime(
        manifest["export"]["window_start"]
    ).astimezone(timezone.utc)
    window_end = parse_aware_datetime(
        manifest["export"]["window_end"]
    ).astimezone(timezone.utc)

    canonical_csv = io.StringIO(newline="")
    writer = csv.writer(canonical_csv, lineterminator="\n")
    writer.writerow(REQUIRED_COLUMNS)

    actual_rows = 0
    mapped_rows = 0
    rejected_rows = 0
    row_count_complete = True
    try:
        for row in reader:
            if not row or all(value in (None, "") for value in row.values()):
                continue

            actual_rows += 1
            if actual_rows > MAX_EVENT_ROWS:
                source_errors["snapshot_exceeds_event_row_limit"] += 1
                row_count_complete = False
                break

            row_has_errors = False
            if None in row:
                source_errors["row_has_more_values_than_headers"] += 1
                row_has_errors = True

            source_name = (row.get("source_system") or "").strip()
            source_key = source_name.casefold()
            schema_version = (row.get("schema_version") or "").strip()
            source = source_definitions.get(source_key)
            if source is None:
                source_errors["unknown_source_system"] += 1
                row_has_errors = True
            elif schema_version != source["schema_version"]:
                source_errors["source_schema_version_mismatch"] += 1
                row_has_errors = True

            if source is None or row_has_errors:
                rejected_rows += 1
                continue

            event_id = (row.get(source["event_id_field"]) or "").strip()
            source_event_type = (row.get(source["event_type_field"]) or "").strip()
            event_time = (row.get(source["event_time_field"]) or "").strip()
            ingested_at = (row.get(source["ingested_at_field"]) or "").strip()
            order_id = (row.get("order_id") or "").strip()

            if not event_id:
                source_errors["missing_source_event_id"] += 1
                row_has_errors = True
            elif len(event_id) > 256:
                source_errors["source_event_id_exceeds_256_characters"] += 1
                row_has_errors = True
            if not source_event_type:
                source_errors["missing_source_event_type"] += 1
                row_has_errors = True

            canonical_event_type = mappings.get((source_key, source_event_type))
            if source_event_type and canonical_event_type is None:
                source_errors["unmapped_source_event_type"] += 1
                row_has_errors = True

            if event_time:
                try:
                    parsed_event_time = parse_aware_datetime(event_time).astimezone(
                        timezone.utc
                    )
                    if parsed_event_time < window_start or parsed_event_time > window_end:
                        source_errors["event_time_outside_declared_window"] += 1
                        row_has_errors = True
                except ValueError:
                    # The shared event audit owns the detailed timestamp diagnostic.
                    pass

            if row_has_errors:
                rejected_rows += 1
                continue

            writer.writerow(
                [
                    order_id,
                    _stable_event_id(source_key, event_id),
                    canonical_event_type,
                    event_time,
                    ingested_at,
                    source["source_system"].strip(),
                    schema_version,
                ]
            )
            mapped_rows += 1
    except csv.Error:
        source_errors["snapshot_csv_row_parse_error"] += 1
        row_count_complete = False

    report["snapshot"]["actual_row_count"] = actual_rows
    report["snapshot"]["row_count_complete"] = row_count_complete
    report["snapshot"]["row_count_matches"] = (
        row_count_complete and actual_rows == expected_rows
    )
    report["source_contract"].update(
        {
            "mapped_rows": mapped_rows,
            "rejected_rows": rejected_rows,
        }
    )

    if actual_rows == 0:
        source_errors["snapshot_has_no_data_rows"] += 1

    if mapped_rows:
        try:
            event_report = audit_operational_event_csv(
                canonical_csv.getvalue().encode("utf-8")
            )
        except ValueError:
            source_errors["canonical_event_audit_failed"] += 1
            event_report = None
    else:
        event_report = None

    source_contract_ok = (
        not source_errors
        and rejected_rows == 0
        and mapped_rows == actual_rows
        and actual_rows <= MAX_EVENT_ROWS
    )
    return _finish(
        report,
        source_errors,
        source_contract_ok=source_contract_ok,
        event_audit=event_report,
    )
