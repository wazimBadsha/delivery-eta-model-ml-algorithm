"""Streaming CSV data-quality profiler. It never emits raw field values."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any


class CsvAuditError(ValueError):
    """Raised when the input CSV cannot be safely profiled."""


def profile_csv(
    path: str | Path,
    *,
    timestamp_column: str | None = None,
    target_column: str | None = None,
    check_duplicates: bool = True,
) -> dict[str, Any]:
    """Profile a UTF-8 CSV with streaming counters and optional exact duplicate checks."""
    source = Path(path)
    if not source.is_file():
        raise CsvAuditError(f"input file does not exist: {source}")

    missing: Counter[str] = Counter()
    numeric: dict[str, dict[str, float | int]] = {}
    timestamp_invalid = 0
    timestamp_naive = 0
    target_non_numeric = 0
    target_non_positive = 0
    duplicate_hashes: set[bytes] = set()
    duplicate_rows = 0
    row_count = 0
    row_shape_errors = 0

    try:
        with source.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            headers = reader.fieldnames
            if not headers:
                raise CsvAuditError("CSV has no header row")
            if len(headers) != len(set(headers)):
                raise CsvAuditError("CSV contains duplicate column names")
            if timestamp_column and timestamp_column not in headers:
                raise CsvAuditError(f"timestamp column not found: {timestamp_column}")
            if target_column and target_column not in headers:
                raise CsvAuditError(f"target column not found: {target_column}")

            numeric_stats: dict[str, dict[str, float | int]] = {
                name: {"count": 0, "min": math.inf, "max": -math.inf, "sum": 0.0}
                for name in headers
            }

            for row in reader:
                row_count += 1
                if None in row or any(row.get(name) is None for name in headers):
                    row_shape_errors += 1
                normalized = {name: (row.get(name) or "").strip() for name in headers}
                for name, value in normalized.items():
                    if not value:
                        missing[name] += 1
                    else:
                        try:
                            number = float(value)
                        except ValueError:
                            continue
                        if math.isfinite(number):
                            stats = numeric_stats[name]
                            stats["count"] = int(stats["count"]) + 1
                            stats["min"] = min(float(stats["min"]), number)
                            stats["max"] = max(float(stats["max"]), number)
                            stats["sum"] = float(stats["sum"]) + number

                if timestamp_column:
                    raw_timestamp = normalized[timestamp_column]
                    if raw_timestamp:
                        try:
                            # Distinguish malformed values from parseable but timezone-naive values.
                            parsed = datetime.fromisoformat(raw_timestamp.replace("Z", "+00:00"))
                            if parsed.tzinfo is None or parsed.utcoffset() is None:
                                timestamp_naive += 1
                        except ValueError:
                            timestamp_invalid += 1
                    else:
                        timestamp_invalid += 1

                if target_column:
                    raw_target = normalized[target_column]
                    try:
                        target = float(raw_target)
                        if not math.isfinite(target):
                            raise ValueError("non-finite")
                        if target <= 0:
                            target_non_positive += 1
                    except ValueError:
                        target_non_numeric += 1

                if check_duplicates:
                    serialized = json.dumps(
                        [normalized[name] for name in headers],
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ).encode("utf-8")
                    digest = hashlib.sha256(serialized).digest()
                    if digest in duplicate_hashes:
                        duplicate_rows += 1
                    else:
                        duplicate_hashes.add(digest)

            if row_count == 0:
                raise CsvAuditError("CSV contains headers but no data rows")
    except UnicodeDecodeError as exc:
        raise CsvAuditError("CSV must be UTF-8 encoded") from exc
    except csv.Error as exc:
        raise CsvAuditError(f"invalid CSV structure: {exc}") from exc

    for name, stats in numeric_stats.items():
        count = int(stats["count"])
        if count:
            numeric[name] = {
                "count": count,
                "min": float(stats["min"]),
                "max": float(stats["max"]),
                "mean": float(stats["sum"]) / count,
            }

    result: dict[str, Any] = {
        "file_name": source.name,
        "row_count": row_count,
        "row_shape_errors": row_shape_errors,
        "column_count": len(headers),
        "columns": headers,
        "missing_values": {name: missing.get(name, 0) for name in headers},
        "numeric_summary": numeric,
        "duplicate_rows": duplicate_rows if check_duplicates else None,
        "duplicate_check_enabled": check_duplicates,
    }
    if timestamp_column:
        result["timestamp_quality"] = {
            "column": timestamp_column,
            "invalid_or_missing": timestamp_invalid,
            "timezone_naive": timestamp_naive,
        }
    if target_column:
        result["target_quality"] = {
            "column": target_column,
            "non_numeric_or_missing": target_non_numeric,
            "non_positive": target_non_positive,
        }
    return result
