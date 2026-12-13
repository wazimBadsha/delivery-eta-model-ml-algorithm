"""Simple zone-hour median baseline for Phase 0 evaluation."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
import math
from statistics import median
from typing import Any

from .metrics import regression_metrics


class ZoneHourMedianBaseline:
    """Predict a zone-hour median, falling back to zone then global median."""

    def __init__(self, *, zone_column: str, hour_column: str, target_column: str) -> None:
        self.zone_column = zone_column
        self.hour_column = hour_column
        self.target_column = target_column
        self._global_median: float | None = None
        self._zone_medians: dict[str, float] = {}
        self._zone_hour_medians: dict[tuple[str, str], float] = {}

    def fit(self, rows: Sequence[Mapping[str, Any]]) -> "ZoneHourMedianBaseline":
        if not rows:
            raise ValueError("cannot fit baseline on an empty dataset")
        global_values: list[float] = []
        zone_values: dict[str, list[float]] = defaultdict(list)
        zone_hour_values: dict[tuple[str, str], list[float]] = defaultdict(list)

        for index, row in enumerate(rows, start=1):
            try:
                target = float(row[self.target_column])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"invalid target at training row {index}") from exc
            if not math.isfinite(target):
                raise ValueError(f"target must be finite at training row {index}")
            if target <= 0:
                raise ValueError(f"target must be positive at training row {index}")
            zone = str(row.get(self.zone_column, "")).strip()
            hour = str(row.get(self.hour_column, "")).strip()
            if not zone or not hour:
                raise ValueError(f"missing zone/hour at training row {index}")
            global_values.append(target)
            zone_values[zone].append(target)
            zone_hour_values[(zone, hour)].append(target)

        self._global_median = float(median(global_values))
        self._zone_medians = {key: float(median(values)) for key, values in zone_values.items()}
        self._zone_hour_medians = {
            key: float(median(values)) for key, values in zone_hour_values.items()
        }
        return self

    def predict_one(self, row: Mapping[str, Any]) -> tuple[float, str]:
        if self._global_median is None:
            raise RuntimeError("baseline must be fitted before prediction")
        zone = str(row.get(self.zone_column, "")).strip()
        hour = str(row.get(self.hour_column, "")).strip()
        key = (zone, hour)
        if key in self._zone_hour_medians:
            return self._zone_hour_medians[key], "zone_hour"
        if zone in self._zone_medians:
            return self._zone_medians[zone], "zone"
        return self._global_median, "global"

    def evaluate(self, rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        if not rows:
            raise ValueError("cannot evaluate baseline on an empty dataset")
        actual: list[float] = []
        predicted: list[float] = []
        fallbacks = {"zone_hour": 0, "zone": 0, "global": 0}
        for index, row in enumerate(rows, start=1):
            try:
                truth = float(row[self.target_column])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"invalid target at evaluation row {index}") from exc
            if not math.isfinite(truth) or truth <= 0:
                raise ValueError(f"target must be finite and positive at evaluation row {index}")
            estimate, level = self.predict_one(row)
            actual.append(truth)
            predicted.append(estimate)
            fallbacks[level] += 1
        return {
            "sample_count": len(rows),
            "metrics": regression_metrics(actual, predicted),
            "fallback_counts": fallbacks,
        }
