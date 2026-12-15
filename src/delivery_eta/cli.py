"""Command-line entry points for dataset audit and baseline evaluation."""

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
                raw_manifest = Path(args.input).read_bytes()
                if len(raw_manifest) > MAX_MANIFEST_BYTES:
                    error_code = "manifest_exceeds_size_limit"
                else:
                    manifest = json.loads(
                        raw_manifest.decode("utf-8"),
                        object_pairs_hook=_unique_json_object,
                    )
                    error_code = None
            except DuplicateJsonKeyError:
                error_code = "duplicate_json_key"
            except json.JSONDecodeError:
                error_code = "invalid_json"
            except UnicodeError:
                error_code = "manifest_must_be_utf8"

            if error_code is not None:
                _write_json(
                    {
                        "manifest_status": "invalid",
                        "training_readiness": "not_established_by_manifest_validation",
                        "error_codes": [error_code],
                        "counts": {"source_systems": 0, "event_mappings": 0},
                        "privacy_attestation": "not_validated",
                    },
                    args.output,
                )
                return 2
            report = validate_operator_intake_manifest(manifest)
            _write_json(report, args.output)
            return 0 if report["manifest_status"] == "structurally_valid" else 2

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
