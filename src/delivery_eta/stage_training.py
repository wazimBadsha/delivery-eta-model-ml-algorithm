"""Leakage-aware point-in-time stage dataset construction and pure-Python ridge models."""
from __future__ import annotations

import json
import math
import re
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
    """Build stage labels using event time and prediction-time availability separately.

    Required order fields: order_id, created_at, features, feature_available_at.
    Event fields: order_id, event_type and timezone-aware event_time. When present,
    ingested_at determines when the event became usable; synthetic fixtures may omit
    it and use event_time as an explicit zero-latency proxy.
    """
    by_order: dict[str, dict[str, list[tuple[datetime, datetime]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for event in events:
        order_id = str(event.get("order_id", "")).strip()
        event_type = str(event.get("event_type", "")).strip()
        if not order_id or not event_type:
            raise ValueError("event rows require order_id and event_type.")
        event_time = _time(event.get("event_time"), "event_time")
        raw_ingested_at = event.get("ingested_at")
        available_at = (
            event_time
            if raw_ingested_at is None
            else max(event_time, _time(raw_ingested_at, "ingested_at"))
        )
        by_order[order_id][event_type].append((event_time, available_at))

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

        def single(name: str) -> tuple[datetime, datetime] | None:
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

        pairs: dict[str, tuple[datetime, datetime, datetime, datetime]] = {}
        assigned = single("courier_assigned")
        arrived = single("courier_arrived_restaurant")
        accepted = single("restaurant_accepted")
        ready = single("food_ready")
        picked = single("order_picked_up")
        delivered = single("delivered")
        created_event = single("order_created") or (created, created)

        if accepted:
            pairs["O2A"] = (
                created_event[0], accepted[0], created_event[1], accepted[1]
            )
        if accepted and arrived:
            pairs["FM"] = (accepted[0], arrived[0], accepted[1], arrived[1])
        if accepted and ready:
            pairs["Prep"] = (accepted[0], ready[0], accepted[1], ready[1])
        if arrived and ready and picked:
            wait_start = max(arrived[0], ready[0])
            wait_available_at = max(arrived[1], ready[1])
            pairs["WT"] = (
                wait_start, picked[0], wait_available_at, picked[1]
            )
        if picked and delivered:
            pairs["LM"] = (picked[0], delivered[0], picked[1], delivered[1])

        for stage, (start, end, prediction_at, label_available_at) in pairs.items():
            if end < start:
                raise ValueError(f"negative target duration for stage {stage}.")
            if prediction_at < created:
                raise ValueError("stage prediction time precedes order creation.")
            available = _features_at(
                base["features"], base["feature_available_at"], prediction_at
            )
            available["order_age_minutes"] = round(
                (prediction_at - created).total_seconds() / 60, 6
            )
            datasets[stage].append({
                "order_id": order_id,
                "prediction_at": prediction_at.isoformat(),
                "label_available_at": label_available_at.isoformat(),
                "features": available,
                "target_minutes": (end - start).total_seconds() / 60,
            })
    return datasets


def temporal_split(
    examples: Sequence[Mapping[str, Any]],
    validation_start: str,
    test_start: str,
) -> dict[str, list[Mapping[str, Any]]]:
    """Split by prediction time and embargo labels not known at each fit cutoff.

    Training labels must have arrived by validation_start. Validation labels must
    have arrived by test_start. Examples whose target was already available at
    prediction time are excluded because they could not represent a live prediction.
    """
    validation_at = _time(validation_start, "validation_start")
    test_at = _time(test_start, "test_start")
    if validation_at >= test_at:
        raise ValueError("validation_start must be earlier than test_start.")

    split: dict[str, list[Mapping[str, Any]]] = {
        "train": [],
        "validation": [],
        "test": [],
        "excluded_label_known_at_prediction": [],
        "excluded_train_label_unavailable_at_validation_start": [],
        "excluded_validation_label_unavailable_at_test_start": [],
    }
    for row in examples:
        prediction_at = _time(row.get("prediction_at"), "prediction_at")
        label_available_at = _time(
            row.get("label_available_at"), "label_available_at"
        )
        if label_available_at <= prediction_at:
            split["excluded_label_known_at_prediction"].append(row)
        elif prediction_at < validation_at:
            if label_available_at <= validation_at:
                split["train"].append(row)
            else:
                split["excluded_train_label_unavailable_at_validation_start"].append(row)
        elif prediction_at < test_at:
            if label_available_at <= test_at:
                split["validation"].append(row)
            else:
                split["excluded_validation_label_unavailable_at_test_start"].append(row)
        else:
            split["test"].append(row)

    if not split["train"] or not split["validation"] or not split["test"]:
        raise ValueError(
            "temporal split must contain train, validation and test examples after label-availability embargo."
        )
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
        required = {
            "kind", "feature_names", "numeric", "categories", "means",
            "scales", "coefficients", "support", "ridge",
        }
        if not isinstance(value, Mapping) or set(value) != required:
            raise ValueError("invalid serialized stage model fields.")
        if value.get("kind") != "ridge_linear_v1":
            raise ValueError("unsupported stage model kind.")

        feature_names = value["feature_names"]
        numeric = value["numeric"]
        categories = value["categories"]
        if (
            not isinstance(feature_names, list)
            or any(not isinstance(name, str) or not name or len(name) > 64 for name in feature_names)
            or len(feature_names) != len(set(feature_names))
        ):
            raise ValueError("invalid serialized feature names.")
        if (
            not isinstance(numeric, list)
            or any(not isinstance(name, str) for name in numeric)
            or len(numeric) != len(set(numeric))
        ):
            raise ValueError("invalid serialized numeric feature names.")
        if not isinstance(categories, Mapping):
            raise ValueError("invalid serialized categorical features.")

        numeric_names = set(numeric)
        category_names = set(categories)
        if numeric_names & category_names or numeric_names | category_names != set(feature_names):
            raise ValueError("serialized feature types do not match feature_names.")

        def finite_number(raw: Any, field_name: str) -> float:
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise ValueError(f"serialized {field_name} must be numeric.")
            try:
                number = float(raw)
            except (OverflowError, ValueError):
                raise ValueError(f"serialized {field_name} must be finite.") from None
            if not math.isfinite(number):
                raise ValueError(f"serialized {field_name} must be finite.")
            return number

        means = value["means"]
        scales = value["scales"]
        if not isinstance(means, Mapping) or not isinstance(scales, Mapping):
            raise ValueError("invalid serialized numeric scaling metadata.")
        if set(means) != numeric_names or set(scales) != numeric_names:
            raise ValueError("serialized numeric scaling keys do not match numeric features.")

        validated_categories: dict[str, list[str]] = {}
        for name, levels in categories.items():
            if (
                not isinstance(name, str)
                or not isinstance(levels, list)
                or not levels
                or any(not isinstance(level, str) for level in levels)
                or len(levels) != len(set(levels))
            ):
                raise ValueError("invalid serialized categorical levels.")
            validated_categories[name] = list(levels)

        validated_means = {name: finite_number(means[name], "feature mean") for name in numeric}
        validated_scales = {name: finite_number(scales[name], "feature scale") for name in numeric}
        if any(scale <= 0 for scale in validated_scales.values()):
            raise ValueError("serialized feature scales must be positive.")

        coefficients = value["coefficients"]
        if not isinstance(coefficients, list):
            raise ValueError("serialized coefficients must be an array.")
        validated_coefficients = [
            finite_number(coefficient, "coefficient") for coefficient in coefficients
        ]
        expected = 1 + len(numeric) + sum(len(levels) for levels in validated_categories.values())
        support = value["support"]
        if isinstance(support, bool) or not isinstance(support, int) or support < 3:
            raise ValueError("serialized model support must be an integer of at least three.")
        ridge = finite_number(value["ridge"], "ridge penalty")
        if ridge < 0:
            raise ValueError("serialized ridge penalty must be non-negative.")
        if len(validated_coefficients) != expected:
            raise ValueError("serialized coefficient count does not match the feature schema.")

        return cls(
            list(feature_names), list(numeric), validated_categories,
            validated_means, validated_scales, validated_coefficients, support, ridge,
        )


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
    if len(snapshot_sha256) != 64 or not re.fullmatch(r"[0-9a-f]{64}", snapshot_sha256):
        raise ValueError("snapshot_sha256 must be a lowercase SHA-256 digest.")
    if not isinstance(version, str) or not version.strip() or len(version) > 128:
        raise ValueError("model version must be a non-empty string up to 128 characters.")
    if set(models) != set(STAGES):
        raise ValueError("model bundle must contain all five stages.")
    serialized_models: dict[str, dict[str, Any]] = {}
    for stage in STAGES:
        model = models[stage]
        if not isinstance(model, RidgeStageModel):
            raise ValueError(f"model for stage {stage} is not a supported ridge model.")
        serialized = model.to_dict()
        RidgeStageModel.from_dict(serialized)
        serialized_models[stage] = serialized
    bundle = {
        "bundle_version": "1.0",
        "model_version": version,
        "snapshot_sha256": snapshot_sha256,
        "models": serialized_models,
    }
    with open(output, "w", encoding="utf-8") as handle:
        json.dump(bundle, handle, sort_keys=True, separators=(",", ":"), allow_nan=False)
        handle.write("\n")
    return bundle


MAX_MODEL_BUNDLE_BYTES = 64 * 1024 * 1024


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("model bundle contains duplicate JSON keys.")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"model bundle contains unsupported numeric constant: {value}.")


def load_model_bundle_document(source: str) -> tuple[dict[str, str], dict[str, RidgeStageModel]]:
    """Load one bounded, strictly validated model-bundle document and its stage models."""
    try:
        with open(source, "rb") as handle:
            content = handle.read(MAX_MODEL_BUNDLE_BYTES + 1)
    except OSError:
        raise ValueError("model bundle is unavailable.") from None
    if len(content) > MAX_MODEL_BUNDLE_BYTES:
        raise ValueError("model bundle exceeds the 64 MiB limit.")

    try:
        value = json.loads(
            content.decode("utf-8"),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError):
        raise ValueError("model bundle must be valid UTF-8 JSON without duplicate keys or non-finite constants.") from None

    required = {"bundle_version", "model_version", "snapshot_sha256", "models"}
    if not isinstance(value, dict) or set(value) != required:
        raise ValueError("invalid model bundle fields.")
    if value["bundle_version"] != "1.0":
        raise ValueError("unsupported model bundle version.")
    model_version = value["model_version"]
    snapshot_sha256 = value["snapshot_sha256"]
    if not isinstance(model_version, str) or not model_version.strip() or len(model_version) > 128:
        raise ValueError("model bundle version metadata is invalid.")
    if not isinstance(snapshot_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", snapshot_sha256):
        raise ValueError("model bundle snapshot lineage is invalid.")

    model_values = value["models"]
    if not isinstance(model_values, dict) or set(model_values) != set(STAGES):
        raise ValueError("model bundle must contain exactly the five required stages.")
    models = {stage: RidgeStageModel.from_dict(model_values[stage]) for stage in STAGES}
    metadata = {"model_version": model_version, "snapshot_sha256": snapshot_sha256}
    return metadata, models


def load_model_bundle(source: str) -> dict[str, RidgeStageModel]:
    """Backward-compatible stage-model loader with strict bundle validation."""
    return load_model_bundle_document(source)[1]
