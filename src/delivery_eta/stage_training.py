"""Leakage-aware point-in-time stage dataset construction and pure-Python ridge models."""
from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

STAGES = ("O2A", "FM", "Prep", "WT", "LM")
TARGET_EVENTS = {
    "O2A": ("order_created", "restaurant_accepted"),
    "FM": ("restaurant_accepted", "courier_arrived_restaurant"),
    "Prep": ("restaurant_accepted", "food_ready"),
    "LM": ("order_picked_up", "delivered"),
}


def _time(value: Any, field: str) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        raise ValueError(f"{field} must be an ISO-8601 timestamp.")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware.")
    return parsed.astimezone(timezone.utc)


def _solve(matrix: list[list[float]], vector: list[float]) -> list[float]:
    """Solve a positive-definite regularized system with partial pivoting."""
    size = len(vector)
    augmented = [row[:] + [vector[i]] for i, row in enumerate(matrix)]
    for col in range(size):
        pivot = max(range(col, size), key=lambda row: abs(augmented[row][col]))
        if abs(augmented[pivot][col]) < 1e-12:
            raise ValueError("training design matrix is singular.")
        augmented[col], augmented[pivot] = augmented[pivot], augmented[col]
        scale = augmented[col][col]
        augmented[col] = [value / scale for value in augmented[col]]
        for row in range(size):
            if row == col:
                continue
            factor = augmented[row][col]
            if factor:
                augmented[row] = [
                    a - factor * b for a, b in zip(augmented[row], augmented[col])
                ]
    return [augmented[i][-1] for i in range(size)]


def _features_at(features: Mapping[str, Any], available_at: Mapping[str, Any], prediction_at: datetime) -> dict[str, Any]:
    visible: dict[str, Any] = {"prediction_hour": prediction_at.hour}
    for name, value in features.items():
        if name in {"order_id", "event_id", "customer_id", "courier_id"}:
            raise ValueError("identifier fields are not valid model features.")
        when = _time(available_at.get(name), f"feature_available_at.{name}")
        if when <= prediction_at:
            if isinstance(value, bool) or not isinstance(value, (int, float, str)):
                raise ValueError(f"feature {name} must be a scalar number or category.")
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"feature {name} must be finite.")
            visible[name] = value
    return visible


def build_stage_datasets(orders: Sequence[Mapping[str, Any]], events: Sequence[Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Build O2A/FM/Prep/WT/LM labels; features are filtered at each prediction time.

    Required order fields: order_id, created_at, features, feature_available_at.
    Event fields: order_id, event_type, event_time. Label events after prediction time
    are intentionally used only as targets and never copied into features.
    """
    by_order: dict[str, dict[str, list[datetime]]] = defaultdict(lambda: defaultdict(list))
    for event in events:
        order_id = str(event.get("order_id", "")).strip()
        event_type = str(event.get("event_type", "")).strip()
        if not order_id or not event_type:
            raise ValueError("event rows require order_id and event_type.")
        by_order[order_id][event_type].append(_time(event.get("event_time"), "event_time"))
    datasets = {stage: [] for stage in STAGES}
    for order in orders:
        order_id = str(order.get("order_id", "")).strip()
        if not order_id:
            raise ValueError("order rows require order_id.")
        created = _time(order.get("created_at"), "created_at")
        timeline = by_order.get(order_id, {})
        if "cancelled" in timeline and "delivered" in timeline:
            raise ValueError("an order cannot be both cancelled and delivered.")
        if "cancelled" in timeline:
            continue
        def single(name: str) -> datetime | None:
            values = timeline.get(name, [])
            if len(values) > 1:
                raise ValueError(f"ambiguous duplicate lifecycle event for {name}.")
            return values[0] if values else None
        base = {
            "order_id": order_id,
            "created_at": created,
            "features": order.get("features", {}),
            "feature_available_at": order.get("feature_available_at", {}),
        }
        if not isinstance(base["features"], Mapping) or not isinstance(base["feature_available_at"], Mapping):
            raise ValueError("features and feature_available_at must be objects.")
        pairs: dict[str, tuple[datetime | None, datetime | None, datetime]] = {}
        assigned = single("courier_assigned")
        arrived = single("courier_arrived_restaurant")
        accepted = single("restaurant_accepted")
        ready = single("food_ready")
        picked = single("order_picked_up")
        delivered = single("delivered")
        created_event = single("order_created") or created
        if accepted: pairs["O2A"] = (created_event, accepted, created_event)
        if accepted and arrived: pairs["FM"] = (accepted, arrived, accepted)
        if accepted and ready: pairs["Prep"] = (accepted, ready, accepted)
        if arrived and ready and picked:
            wait_start = max(arrived, ready)
            pairs["WT"] = (wait_start, picked, wait_start)
        if picked and delivered: pairs["LM"] = (picked, delivered, picked)
        for stage, (start, end, prediction_at) in pairs.items():
            if end < start:
                raise ValueError(f"negative target duration for stage {stage}.")
            if prediction_at < created:
                raise ValueError("stage prediction time precedes order creation.")
            available = _features_at(base["features"], base["feature_available_at"], prediction_at)
            available["order_age_minutes"] = round((prediction_at - created).total_seconds() / 60, 6)
            datasets[stage].append({
                "order_id": order_id,
                "prediction_at": prediction_at.isoformat(),
                "features": available,
                "target_minutes": (end - start).total_seconds() / 60,
            })
    return datasets


def temporal_split(examples: Sequence[Mapping[str, Any]], validation_start: str, test_start: str) -> dict[str, list[Mapping[str, Any]]]:
    validation_at = _time(validation_start, "validation_start")
    test_at = _time(test_start, "test_start")
    if validation_at >= test_at:
        raise ValueError("validation_start must be earlier than test_start.")
    split = {"train": [], "validation": [], "test": []}
    for row in examples:
        prediction_at = _time(row.get("prediction_at"), "prediction_at")
        if prediction_at < validation_at:
            split["train"].append(row)
        elif prediction_at < test_at:
            split["validation"].append(row)
        else:
            split["test"].append(row)
    if not split["train"] or not split["validation"] or not split["test"]:
        raise ValueError("temporal split must contain train, validation and test examples.")
    return split


class RidgeStageModel:
    """A serializable ridge regressor with train-only categorical vocabularies."""

    def __init__(self, feature_names: list[str], numeric: list[str], categories: dict[str, list[str]],
                 means: dict[str, float], scales: dict[str, float], coefficients: list[float],
                 support: int, ridge: float = 1e-3) -> None:
        self.feature_names = feature_names
        self.numeric = numeric
        self.categories = categories
        self.means = means
        self.scales = scales
        self.coefficients = coefficients
        self.support = support
        self.ridge = ridge

    @classmethod
    def fit(cls, examples: Sequence[Mapping[str, Any]], ridge: float = 1e-3) -> "RidgeStageModel":
        if len(examples) < 3:
            raise ValueError("each stage requires at least three training examples.")
        feature_maps = [row["features"] for row in examples]
        names = sorted(set().union(*(set(item) for item in feature_maps)))
        numeric, categories = [], {}
        for name in names:
            observed = [item[name] for item in feature_maps if name in item]
            if observed and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in observed):
                numeric.append(name)
            else:
                categories[name] = sorted({str(v) for v in observed})
        means, scales = {}, {}
        for name in numeric:
            values = [float(item[name]) for item in feature_maps if name in item]
            mean = sum(values) / len(values)
            variance = sum((v - mean) ** 2 for v in values) / max(1, len(values) - 1)
            means[name] = mean
            scales[name] = math.sqrt(variance) or 1.0
        width = 1 + len(numeric) + sum(len(values) for values in categories.values())
        gram = [[0.0] * width for _ in range(width)]
        rhs = [0.0] * width
        model = cls(names, numeric, categories, means, scales, [], len(examples), ridge)
        for row in examples:
            vector = model._vector(row["features"])
            target = float(row["target_minutes"])
            if not math.isfinite(target) or target < 0:
                raise ValueError("target_minutes must be finite and non-negative.")
            for i in range(width):
                rhs[i] += vector[i] * target
                for j in range(width):
                    gram[i][j] += vector[i] * vector[j]
        for i in range(1, width):
            gram[i][i] += ridge
        model.coefficients = _solve(gram, rhs)
        return model

    def _vector(self, features: Mapping[str, Any]) -> list[float]:
        values = [1.0]
        for name in self.numeric:
            value = float(features.get(name, self.means[name]))
            if not math.isfinite(value):
                raise ValueError(f"feature {name} must be finite.")
            values.append((value - self.means[name]) / self.scales[name])
        for name, levels in self.categories.items():
            actual = str(features[name]) if name in features else ""
            values.extend(1.0 if actual == level else 0.0 for level in levels)
        return values

    def predict(self, features: Mapping[str, Any]) -> float:
        vector = self._vector(features)
        return max(0.0, sum(a * b for a, b in zip(vector, self.coefficients)))

    def to_dict(self) -> dict[str, Any]:
        return {"kind": "ridge_linear_v1", "feature_names": self.feature_names, "numeric": self.numeric,
                "categories": self.categories, "means": self.means, "scales": self.scales,
                "coefficients": self.coefficients, "support": self.support, "ridge": self.ridge}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "RidgeStageModel":
        if value.get("kind") != "ridge_linear_v1":
            raise ValueError("unsupported stage model kind.")
        model = cls(list(value["feature_names"]), list(value["numeric"]), dict(value["categories"]),
                    dict(value["means"]), dict(value["scales"]), list(value["coefficients"]),
                    int(value["support"]), float(value["ridge"]))
        expected = 1 + len(model.numeric) + sum(len(levels) for levels in model.categories.values())
        if len(model.coefficients) != expected or model.support < 3:
            raise ValueError("invalid serialized stage model.")
        return model


def train_stage_models(datasets: Mapping[str, Sequence[Mapping[str, Any]]], ridge: float = 1e-3) -> dict[str, RidgeStageModel]:
    models = {}
    for stage in STAGES:
        examples = datasets.get(stage, [])
        if len(examples) < 3:
            raise ValueError(f"stage {stage} has insufficient samples for training.")
        models[stage] = RidgeStageModel.fit(examples, ridge)
    return models


def save_model_bundle(models: Mapping[str, RidgeStageModel], output: str, snapshot_sha256: str,
                      version: str) -> dict[str, Any]:
    if len(snapshot_sha256) != 64 or any(c not in "0123456789abcdef" for c in snapshot_sha256):
        raise ValueError("snapshot_sha256 must be a lowercase SHA-256 digest.")
    if set(models) != set(STAGES):
        raise ValueError("model bundle must contain all five stages.")
    bundle = {"bundle_version": "1.0", "model_version": version, "snapshot_sha256": snapshot_sha256,
              "models": {stage: models[stage].to_dict() for stage in STAGES}}
    with open(output, "w", encoding="utf-8") as handle:
        json.dump(bundle, handle, sort_keys=True, separators=(",", ":"), allow_nan=False)
        handle.write("\n")
    return bundle


def load_model_bundle(source: str) -> dict[str, RidgeStageModel]:
    with open(source, encoding="utf-8") as handle:
        value = json.load(handle)
    if value.get("bundle_version") != "1.0" or set(value.get("models", {})) != set(STAGES):
        raise ValueError("invalid model bundle.")
    return {stage: RidgeStageModel.from_dict(value["models"][stage]) for stage in STAGES}
