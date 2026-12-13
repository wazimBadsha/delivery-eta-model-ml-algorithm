"""Leakage-aware chronological splitting helpers."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .time_utils import parse_aware_datetime


@dataclass(frozen=True, slots=True)
class TemporalSplit:
    train: list[Mapping[str, Any]]
    test: list[Mapping[str, Any]]
    cutoff: datetime


def chronological_split(
    rows: Sequence[Mapping[str, Any]],
    *,
    timestamp_column: str,
    test_start: str,
) -> TemporalSplit:
    """Split records by a fixed, timezone-aware cutoff; no random shuffling is used."""
    cutoff = parse_aware_datetime(test_start, field_name="test_start")
    train: list[Mapping[str, Any]] = []
    test: list[Mapping[str, Any]] = []
    invalid_rows: list[int] = []

    for index, row in enumerate(rows, start=1):
        try:
            observed_at = parse_aware_datetime(
                str(row.get(timestamp_column, "")), field_name=timestamp_column
            )
        except ValueError:
            invalid_rows.append(index)
            continue
        if observed_at < cutoff:
            train.append(row)
        else:
            test.append(row)

    if invalid_rows:
        preview = ", ".join(str(i) for i in invalid_rows[:10])
        suffix = "..." if len(invalid_rows) > 10 else ""
        raise ValueError(
            f"{len(invalid_rows)} rows have invalid or timezone-naive {timestamp_column} values; "
            f"row numbers: {preview}{suffix}"
        )
    if not train:
        raise ValueError("Temporal split produced an empty training set")
    if not test:
        raise ValueError("Temporal split produced an empty test set")
    return TemporalSplit(train=train, test=test, cutoff=cutoff)


def assert_features_available_at_prediction(
    *,
    prediction_at: str,
    feature_available_at: Mapping[str, str],
) -> None:
    """Reject feature values that became available after the prediction timestamp.

    Callers should provide the actual availability timestamp for each feature value,
    not merely the source event timestamp. This utility cannot infer provenance itself.
    """
    prediction_time = parse_aware_datetime(prediction_at, field_name="prediction_at")
    late_features: list[str] = []
    for feature_name, available_at in feature_available_at.items():
        available_time = parse_aware_datetime(
            available_at, field_name=f"availability[{feature_name}]"
        )
        if available_time > prediction_time:
            late_features.append(feature_name)
    if late_features:
        raise ValueError(
            "Point-in-time leakage: feature(s) unavailable at prediction time: "
            + ", ".join(sorted(late_features))
        )
