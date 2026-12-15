"""Structural validation for privacy-safe operator export manifests.

A structurally valid manifest is an intake prerequisite only. It does not grant
permission to process data or establish event semantics, representativeness,
point-in-time correctness, or model-training readiness.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .event_audit import ALLOWED_EVENT_TYPES
from .time_utils import parse_aware_datetime

_MANIFEST_KEYS = {"manifest_version", "export", "source_systems", "event_mappings", "approvals"}
_EXPORT_KEYS = {
    "operator_reference", "export_reference", "snapshot_reference", "snapshot_sha256",
    "row_count", "window_start", "window_end", "exported_at", "source_timezone",
    "data_classification", "contains_direct_identifiers", "pseudonymisation_method_reference",
}
_SOURCE_KEYS = {
    "source_system", "schema_version", "event_id_field", "event_type_field",
    "event_time_field", "ingested_at_field", "idempotency_policy_reference",
    "late_arrival_policy_reference",
}
_MAPPING_KEYS = {
    "source_system", "source_event_type", "canonical_event_type", "semantic_definition",
    "approved_by_role", "approved_at", "approval_reference",
}
_APPROVAL_KEYS = {
    "data_owner_reference", "privacy_review_reference",
    "semantic_signoff_reference", "point_in_time_review_reference",
}
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
MAX_MANIFEST_BYTES = 1_000_000


def _object(value: Any) -> bool:
    return isinstance(value, Mapping)


def _required_keys(value: Mapping[str, Any], expected: set[str], prefix: str, errors: set[str]) -> None:
    for key in expected - value.keys():
        errors.add(f"missing_{prefix}_{key}")
    for key in value.keys() - expected:
        errors.add(f"unsupported_{prefix}_field")


def _non_empty(value: Any, max_length: int = 256) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value.strip()) <= max_length


def _aware_timestamp(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parse_aware_datetime(value)
    except ValueError:
        return False
    return True


def validate_operator_intake_manifest(manifest: Any) -> dict[str, Any]:
    """Return aggregate-only structural diagnostics without echoing supplied values."""
    errors: set[str] = set()
    if not _object(manifest):
        return {
            "manifest_status": "invalid",
            "training_readiness": "not_established_by_manifest_validation",
            "error_codes": ["manifest_must_be_an_object"],
            "counts": {"source_systems": 0, "event_mappings": 0},
            "privacy_attestation": "not_validated",
        }

    _required_keys(manifest, _MANIFEST_KEYS, "manifest", errors)
    if manifest.get("manifest_version") != "1.0":
        errors.add("unsupported_manifest_version")

    export = manifest.get("export")
    if not _object(export):
        errors.add("export_must_be_an_object")
        export = {}
    else:
        _required_keys(export, _EXPORT_KEYS, "export", errors)

    for key in (
        "operator_reference", "export_reference", "snapshot_reference",
        "pseudonymisation_method_reference",
    ):
        if not _non_empty(export.get(key)):
            errors.add(f"invalid_export_{key}")

    checksum = export.get("snapshot_sha256")
    if not isinstance(checksum, str) or not _SHA256_RE.fullmatch(checksum):
        errors.add("invalid_snapshot_sha256")

    row_count = export.get("row_count")
    if type(row_count) is not int or row_count <= 0:
        errors.add("invalid_snapshot_row_count")

    timestamps: dict[str, Any] = {}
    for key in ("window_start", "window_end", "exported_at"):
        value = export.get(key)
        if not _aware_timestamp(value):
            errors.add(f"invalid_export_{key}")
        else:
            timestamps[key] = parse_aware_datetime(value)

    if "window_start" in timestamps and "window_end" in timestamps:
        if timestamps["window_start"] >= timestamps["window_end"]:
            errors.add("invalid_export_window_order")
    if "exported_at" in timestamps and "window_end" in timestamps:
        if timestamps["exported_at"] < timestamps["window_end"]:
            errors.add("export_precedes_window_end")

    timezone_name = export.get("source_timezone")
    if not _non_empty(timezone_name, 128):
        errors.add("invalid_source_timezone")
    else:
        try:
            ZoneInfo(timezone_name)
        except (ZoneInfoNotFoundError, TypeError, ValueError):
            errors.add("unknown_source_timezone")

    if export.get("data_classification") != "pseudonymized":
        errors.add("data_must_be_declared_pseudonymized")
    if export.get("contains_direct_identifiers") is not False:
        errors.add("direct_identifiers_must_be_absent")

    raw_sources = manifest.get("source_systems")
    sources: list[Mapping[str, Any]] = []
    if not isinstance(raw_sources, list) or not raw_sources:
        errors.add("source_systems_must_be_non_empty_array")
    else:
        seen_sources: set[str] = set()
        for source in raw_sources:
            if not _object(source):
                errors.add("source_system_entry_must_be_object")
                continue
            _required_keys(source, _SOURCE_KEYS, "source_system", errors)
            for key in _SOURCE_KEYS:
                if not _non_empty(source.get(key), 256):
                    errors.add(f"invalid_source_system_{key}")
            name = source.get("source_system")
            if isinstance(name, str) and name in seen_sources:
                errors.add("duplicate_source_system")
            elif isinstance(name, str):
                seen_sources.add(name)
            sources.append(source)

    raw_mappings = manifest.get("event_mappings")
    mappings: list[Mapping[str, Any]] = []
    if not isinstance(raw_mappings, list) or not raw_mappings:
        errors.add("event_mappings_must_be_non_empty_array")
    else:
        seen_mappings: set[tuple[str, str]] = set()
        source_names = {
            source.get("source_system") for source in sources
            if isinstance(source.get("source_system"), str)
        }
        for mapping in raw_mappings:
            if not _object(mapping):
                errors.add("event_mapping_entry_must_be_object")
                continue
            _required_keys(mapping, _MAPPING_KEYS, "event_mapping", errors)
            for key in ("source_system", "source_event_type", "semantic_definition",
                        "approved_by_role", "approval_reference"):
                if not _non_empty(mapping.get(key), 512):
                    errors.add(f"invalid_event_mapping_{key}")
            if mapping.get("source_system") not in source_names:
                errors.add("event_mapping_references_unknown_source")
            canonical = mapping.get("canonical_event_type")
            if canonical not in ALLOWED_EVENT_TYPES:
                errors.add("unsupported_canonical_event_type")
            approved_at = mapping.get("approved_at")
            if not _aware_timestamp(approved_at):
                errors.add("invalid_event_mapping_approved_at")
            pair = (str(mapping.get("source_system", "")), str(mapping.get("source_event_type", "")))
            if pair in seen_mappings:
                errors.add("duplicate_source_event_mapping")
            seen_mappings.add(pair)
            mappings.append(mapping)

    approvals = manifest.get("approvals")
    if not _object(approvals):
        errors.add("approvals_must_be_an_object")
    else:
        _required_keys(approvals, _APPROVAL_KEYS, "approval", errors)
        for key in _APPROVAL_KEYS:
            if not _non_empty(approvals.get(key), 256):
                errors.add(f"invalid_approval_{key}")

    error_codes = sorted(errors)
    return {
        "manifest_status": "structurally_valid" if not error_codes else "invalid",
        "training_readiness": "not_established_by_manifest_validation",
        "error_codes": error_codes,
        "counts": {
            "source_systems": len(sources),
            "event_mappings": len(mappings),
            "snapshot_rows": row_count if type(row_count) is int and row_count > 0 else None,
        },
        "privacy_attestation": (
            "declares_no_direct_identifiers"
            if export.get("data_classification") == "pseudonymized"
            and export.get("contains_direct_identifiers") is False
            else "not_validated"
        ),
    }
