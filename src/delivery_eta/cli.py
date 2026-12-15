"""Command-line entry points for dataset audit, manifest registration and baseline evaluation."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

from .baseline import ZoneHourMedianBaseline
from .csv_audit import CsvAuditError, profile_csv
from .intake_manifest import MAX_MANIFEST_BYTES, validate_operator_intake_manifest
from .snapshot_audit import audit_operator_snapshot
from .temporal import chronological_split


class DuplicateJsonKeyError(ValueError):
    """Raised when a JSON object repeats a key."""


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateJsonKeyError
        result[key] = value
    return result


def _read_csv(path: str) -> list[dict[str, Any]]:
    source = Path(path)
    if not source.is_file():
        raise ValueError(f"input file does not exist: {source}")
    with source.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError("CSV has no header row")
        return [dict(row) for row in reader]


def _read_manifest(path: str) -> dict[str, Any]:
    source = Path(path)
    try:
        raw_manifest = source.read_bytes()
    except OSError:
        raise ValueError("manifest_file_unavailable") from None
    if len(raw_manifest) > MAX_MANIFEST_BYTES:
        raise ValueError("manifest_exceeds_size_limit")
    try:
        manifest = json.loads(
            raw_manifest.decode("utf-8"),
            object_pairs_hook=_unique_json_object,
        )
    except DuplicateJsonKeyError:
        raise ValueError("duplicate_json_key") from None
    except json.JSONDecodeError:
        raise ValueError("invalid_json") from None
    except UnicodeError:
        raise ValueError("manifest_must_be_utf8") from None
    if not isinstance(manifest, dict):
        raise ValueError("manifest_must_be_an_object")
    return manifest


def _write_json(payload: dict[str, Any], output: str | None) -> None:
    rendered = json.dumps(payload, indent=2, sort_keys=True, allow_nan=False)
    if output:
        destination = Path(output)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="delivery-eta",
        description="Audit delivery ETA datasets and evaluate a chronological zone-hour baseline.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    profile = subparsers.add_parser("profile", help="Profile a CSV without printing raw row values.")
    profile.add_argument("input", help="Path to CSV dataset")
    profile.add_argument("--timestamp-column")
    profile.add_argument("--target-column")
    profile.add_argument("--skip-duplicate-check", action="store_true")
    profile.add_argument("--output", help="Optional JSON output path")

    intake = subparsers.add_parser(
        "validate-intake-manifest",
        help="Validate an operator export manifest without reading or uploading the data snapshot.",
    )
    intake.add_argument("input", help="Path to the operator intake manifest JSON")
    intake.add_argument("--output", help="Optional JSON output path")

    register = subparsers.add_parser(
        "register-intake-manifest",
        help=(
            "Register approved source/event mapping metadata in MongoDB. "
            "Requires an explicit operator approval acknowledgement."
        ),
    )
    register.add_argument("input", help="Path to the operator intake manifest JSON")
    register.add_argument(
        "--confirm-operator-approvals",
        action="store_true",
        required=True,
        help="Acknowledge that referenced data-owner, privacy and semantic approvals were verified.",
    )
    register.add_argument("--output", help="Optional aggregate-only JSON output path")

    snapshot_audit = subparsers.add_parser(
        "audit-intake-snapshot",
        help=(
            "Verify an operator CSV snapshot against its manifest and run the aggregate "
            "lifecycle audit without persisting raw rows."
        ),
    )
    snapshot_audit.add_argument("manifest", help="Path to the operator intake manifest JSON")
    snapshot_audit.add_argument("snapshot", help="Path to the operator CSV snapshot")
    snapshot_audit.add_argument(
        "--confirm-operator-approvals",
        action="store_true",
        required=True,
        help="Acknowledge that data-owner, privacy and semantic approvals were independently verified.",
    )
    snapshot_audit.add_argument(
        "--record-in-mongodb",
        action="store_true",
        help="Persist aggregate-only audit evidence for a previously registered snapshot.",
    )
    snapshot_audit.add_argument("--output", help="Optional aggregate-only JSON output path")

    baseline = subparsers.add_parser(
        "baseline", help="Evaluate the zone-hour median baseline on a temporal holdout."
    )
    baseline.add_argument("input", help="Path to CSV dataset")
    baseline.add_argument("--timestamp-column", required=True)
    baseline.add_argument("--test-start", required=True, help="Timezone-aware ISO-8601 cutoff")
    baseline.add_argument("--zone-column", required=True)
    baseline.add_argument("--hour-column", required=True)
    baseline.add_argument("--target-column", required=True)
    baseline.add_argument("--output", help="Optional JSON output path")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "profile":
            report = profile_csv(
                args.input,
                timestamp_column=args.timestamp_column,
                target_column=args.target_column,
                check_duplicates=not args.skip_duplicate_check,
            )
            _write_json(report, args.output)
            return 0

        if args.command == "validate-intake-manifest":
            try:
                manifest = _read_manifest(args.input)
            except ValueError as exc:
                _write_json(
                    {
                        "manifest_status": "invalid",
                        "training_readiness": "not_established_by_manifest_validation",
                        "error_codes": [str(exc)],
                        "counts": {"source_systems": 0, "event_mappings": 0},
                        "privacy_attestation": "not_validated",
                    },
                    args.output,
                )
                return 2
            report = validate_operator_intake_manifest(manifest)
            _write_json(report, args.output)
            return 0 if report["manifest_status"] == "structurally_valid" else 2

        if args.command == "audit-intake-snapshot":
            manifest = _read_manifest(args.manifest)
            manifest_report = validate_operator_intake_manifest(manifest)
            if manifest_report["manifest_status"] != "structurally_valid":
                _write_json(
                    {
                        "snapshot_audit_version": "1.0",
                        "overall_status": "rejected",
                        "error_codes": ["invalid_intake_manifest"],
                        "manifest_error_codes": manifest_report["error_codes"],
                        "training_readiness": "not_established_by_snapshot_audit",
                        "privacy": {
                            "raw_rows_persisted": False,
                            "identifiers_returned": False,
                            "local_path_returned": False,
                        },
                    },
                    args.output,
                )
                return 2

            from .snapshot_audit import SnapshotAuditInputError

            try:
                snapshot_report = audit_operator_snapshot(args.snapshot, manifest)
            except SnapshotAuditInputError as exc:
                _write_json(
                    {
                        "snapshot_audit_version": "1.0",
                        "overall_status": "rejected",
                        "error_codes": [str(exc)],
                        "training_readiness": "not_established_by_snapshot_audit",
                        "privacy": {
                            "raw_rows_persisted": False,
                            "identifiers_returned": False,
                            "local_path_returned": False,
                        },
                    },
                    args.output,
                )
                return 2

            if args.record_in_mongodb:
                from .mongodb_store import MongoSettings, create_mongo_event_store

                settings = MongoSettings.from_env()
                if settings is None:
                    raise ValueError(
                        "MONGODB_URI must be configured to record snapshot audit evidence."
                    )
                client, store = create_mongo_event_store(settings)
                try:
                    snapshot_report["mongodb_record"] = store.record_snapshot_audit(
                        manifest, snapshot_report
                    )
                finally:
                    client.close()

            _write_json(snapshot_report, args.output)
            if snapshot_report["overall_status"] == "verified":
                return 0
            if snapshot_report["overall_status"] == "verified_with_warnings":
                return 1
            return 2

        if args.command == "register-intake-manifest":
            manifest = _read_manifest(args.input)
            report = validate_operator_intake_manifest(manifest)
            if report["manifest_status"] != "structurally_valid":
                _write_json(
                    {
                        "registration_status": "rejected",
                        "training_readiness": "not_established_by_manifest_validation",
                        "error_codes": report["error_codes"],
                        "counts": report["counts"],
                    },
                    args.output,
                )
                return 2

            from .mongodb_store import MongoSettings, create_mongo_event_store

            settings = MongoSettings.from_env()
            if settings is None:
                raise ValueError("MONGODB_URI must be configured before registering a manifest.")

            client, store = create_mongo_event_store(settings)
            try:
                registration = store.register_intake_manifest(manifest)
            finally:
                client.close()

            _write_json(
                {
                    "registration_status": "registered",
                    "registration_counts": registration,
                    "training_readiness": "not_established_by_manifest_validation",
                },
                args.output,
            )
            return 0

        rows = _read_csv(args.input)
        split = chronological_split(
            rows, timestamp_column=args.timestamp_column, test_start=args.test_start
        )
        model = ZoneHourMedianBaseline(
            zone_column=args.zone_column,
            hour_column=args.hour_column,
            target_column=args.target_column,
        ).fit(split.train)
        evaluation = model.evaluate(split.test)
        _write_json(
            {
                "baseline": "zone_hour_median",
                "timestamp_column": args.timestamp_column,
                "test_start": split.cutoff.isoformat(),
                "train_sample_count": len(split.train),
                **evaluation,
                "interpretation": (
                    "Prototype baseline only; compare against later models using the same "
                    "temporal split and prediction surface."
                ),
            },
            args.output,
        )
        return 0
    except (CsvAuditError, OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
