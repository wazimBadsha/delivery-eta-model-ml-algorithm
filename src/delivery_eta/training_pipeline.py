"""Runnable five-stage training and temporal evaluation pipeline."""
from __future__ import annotations

import argparse
import json
import math
from collections.abc import Sequence as RuntimeSequence
from pathlib import Path
from typing import Any, Mapping, Sequence

from .stage_training import STAGES, build_stage_datasets, save_model_bundle, temporal_split, train_stage_models


def regression_metrics(actual: Sequence[float], predicted: Sequence[float]) -> dict[str, Any]:
    if len(actual) != len(predicted) or not actual:
        raise ValueError("metrics require aligned non-empty actual and predicted values.")
    errors = [float(p) - float(a) for a, p in zip(actual, predicted)]
    if any(not math.isfinite(v) for v in errors):
        raise ValueError("evaluation values must be finite.")
    absolute = [abs(v) for v in errors]
    mape_values = [abs(error) / float(a) for a, error in zip(actual, errors) if float(a) > 0]
    return {
        "support": len(actual),
        "mae_minutes": sum(absolute) / len(absolute),
        "rmse_minutes": math.sqrt(sum(error * error for error in errors) / len(errors)),
        "mape": sum(mape_values) / len(mape_values) if mape_values else None,
        "bias_minutes": sum(errors) / len(errors),
        "mape_support": len(mape_values),
    }


def _lifecycle_coverage(
    orders: Sequence[Mapping[str, Any]],
    events: Sequence[Mapping[str, Any]],
    datasets: Mapping[str, Sequence[Mapping[str, Any]]],
) -> dict[str, Any]:
    order_ids = [str(order.get("order_id", "")).strip() for order in orders]
    if any(not order_id for order_id in order_ids):
        raise ValueError("orders require non-empty order_id values.")
    if len(order_ids) != len(set(order_ids)):
        raise ValueError("training input contains duplicate order identifiers.")
    known = set(order_ids)
    event_types: dict[str, set[str]] = {order_id: set() for order_id in known}
    unknown_order_events = 0
    for event in events:
        order_id = str(event.get("order_id", "")).strip()
        event_type = str(event.get("event_type", "")).strip()
        if order_id not in known:
            unknown_order_events += 1
            continue
        event_types[order_id].add(event_type)
    cancelled = sum("cancelled" in kinds for kinds in event_types.values())
    delivered = sum("delivered" in kinds for kinds in event_types.values())
    conflicting_terminal_orders = sum(
        "cancelled" in kinds and "delivered" in kinds for kinds in event_types.values()
    )
    if conflicting_terminal_orders:
        raise ValueError("training data contains orders marked both delivered and cancelled.")
    non_terminal = sum(
        "cancelled" not in kinds and "delivered" not in kinds
        for kinds in event_types.values()
    )
    return {
        "input_orders": len(orders),
        "delivered_orders_observed": delivered,
        "cancelled_orders_excluded": cancelled,
        "non_terminal_orders_at_snapshot": non_terminal,
        "events_for_unknown_orders": unknown_order_events,
        "stage_label_support": {stage: len(datasets.get(stage, ())) for stage in STAGES},
        "selection_bias_warning": (
            "Cancelled orders are excluded from stage training; non-terminal orders may contribute only "
            "to stages with observed start/end events. Review cancellation and censoring bias before promotion."
        ),
    }


def train_stage_bundle(
    orders: Sequence[Mapping[str, Any]],
    events: Sequence[Mapping[str, Any]],
    snapshot_sha256: str,
    model_version: str,
    validation_start: str,
    test_start: str,
    artifact_path: str | Path,
    data_classification: str = "synthetic_contract_only",
    approval_references: Sequence[str] = (),
    approvals_acknowledged: bool = False,
) -> dict[str, Any]:
    if len(snapshot_sha256) != 64 or any(c not in "0123456789abcdef" for c in snapshot_sha256):
        raise ValueError("snapshot_sha256 must be a lowercase SHA-256 digest.")
    if data_classification not in {"synthetic_contract_only", "operator_approved"}:
        raise ValueError("unsupported data_classification.")
    if data_classification == "operator_approved":
        if not approvals_acknowledged:
            raise ValueError("operator training requires explicit acknowledgement.")
        if (
            isinstance(approval_references, (str, bytes))
            or not isinstance(approval_references, RuntimeSequence)
        ):
            raise ValueError("approval references must be supplied as an array of opaque identifiers.")
        if len(approval_references) < 4:
            raise ValueError("operator training requires at least four approval references.")
        if any(not isinstance(ref, str) or not ref.strip() for ref in approval_references):
            raise ValueError("approval references must be non-empty opaque identifiers.")
        normalized_references = tuple(ref.strip() for ref in approval_references)
        if len(normalized_references) != len(set(normalized_references)):
            raise ValueError("operator approval references must be distinct.")
        approval_references = normalized_references
        if any(
            not isinstance(event, Mapping) or event.get("ingested_at") is None
            for event in events
        ):
            raise ValueError(
                "operator-approved training requires ingested_at on every lifecycle event "
                "for label-availability-aware temporal validation."
            )
        order_ids = {str(order.get("order_id", "")).strip() for order in orders}
        order_created_ids = {
            str(event.get("order_id", "")).strip()
            for event in events
            if isinstance(event, Mapping)
            and str(event.get("event_type", "")).strip() == "order_created"
        }
        if order_ids - order_created_ids:
            raise ValueError(
                "operator-approved training requires an ingested order_created event for every order."
            )
    datasets = build_stage_datasets(orders, events)
    lifecycle_coverage = _lifecycle_coverage(orders, events, datasets)
    splits: dict[str, dict[str, list[Mapping[str, Any]]]] = {}
    for stage in STAGES:
        splits[stage] = temporal_split(datasets[stage], validation_start, test_start)
    models = train_stage_models({stage: splits[stage]["train"] for stage in STAGES})
    report: dict[str, Any] = {
        "report_version": "1.0",
        "model_version": model_version,
        "source_snapshot_sha256": snapshot_sha256,
        "data_classification": data_classification,
        "training_readiness": (
            "not_established_by_synthetic_contract" if data_classification == "synthetic_contract_only"
            else "requires_independent_data_and_model_review"
        ),
        "promotion_eligible": False,
        "approval_reference_count": len(approval_references),
        "lifecycle_coverage": lifecycle_coverage,
        "temporal_split_policy": {
            "prediction_time": "max(event_time, ingested_at) of stage trigger; WT waits for both trigger events",
            "label_availability": "max(target event_time, ingested_at); synthetic events without ingested_at use event_time",
            "training_cutoff": "label_available_at <= validation_start",
            "validation_cutoff": "label_available_at <= test_start",
            "preknown_labels": "excluded when label_available_at <= prediction_at",
        },
        "stage_metrics": {},
    }
    for stage in STAGES:
        model = models[stage]
        split_report = {}
        for split_name in ("train", "validation", "test"):
            rows = splits[stage][split_name]
            actual = [float(row["target_minutes"]) for row in rows]
            predicted = [model.predict(row["features"]) for row in rows]
            split_report[split_name] = regression_metrics(actual, predicted)
        report["stage_metrics"][stage] = {
            "training_support": model.support,
            "split_support": {
                name: len(splits[stage][name])
                for name in (
                    "train", "validation", "test",
                    "excluded_label_known_at_prediction",
                    "excluded_train_label_unavailable_at_validation_start",
                    "excluded_validation_label_unavailable_at_test_start",
                )
            },
            "metrics": split_report,
        }
    bundle = save_model_bundle(models, str(artifact_path), snapshot_sha256, model_version)
    report["artifact_path"] = str(Path(artifact_path))
    report["artifact_model_count"] = len(bundle["models"])
    return report


def _load_input(path: str) -> dict[str, Any]:
    try:
        content = Path(path).read_bytes()
    except OSError:
        raise ValueError("training_dataset_unavailable") from None
    if len(content) > 64 * 1024 * 1024:
        raise ValueError("training_dataset_exceeds_64_mib")
    try:
        value = json.loads(content.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        raise ValueError("training_dataset_must_be_valid_utf8_json") from None
    if not isinstance(value, dict) or not isinstance(value.get("orders"), list) or not isinstance(value.get("events"), list):
        raise ValueError("training_dataset_requires_orders_and_events_arrays")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Train and temporally evaluate the five stage ETA models.")
    parser.add_argument("dataset", help="JSON file containing orders, canonical events and snapshot metadata.")
    parser.add_argument("--validation-start", required=True, help="Timezone-aware validation cutoff.")
    parser.add_argument("--test-start", required=True, help="Timezone-aware final test cutoff.")
    parser.add_argument("--model-version", required=True)
    parser.add_argument("--artifact", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--confirm-operator-approvals", action="store_true")
    args = parser.parse_args(argv)
    try:
        data = _load_input(args.dataset)
        report = train_stage_bundle(
            data["orders"], data["events"], data["snapshot_sha256"], args.model_version,
            args.validation_start, args.test_start, args.artifact,
            data.get("data_classification", "synthetic_contract_only"),
            data.get("approval_references", ()), args.confirm_operator_approvals,
        )
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
        return 0
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(json.dumps({"training_status": "rejected", "error": str(exc)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
