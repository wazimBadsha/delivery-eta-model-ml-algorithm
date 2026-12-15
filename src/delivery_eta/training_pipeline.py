"""Runnable five-stage training and temporal evaluation pipeline."""
from __future__ import annotations

import argparse
import json
import math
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
        if not approvals_acknowledged or len(approval_references) < 4:
            raise ValueError("operator training requires explicit acknowledgement and four approval references.")
        if any(not isinstance(ref, str) or not ref.strip() for ref in approval_references):
            raise ValueError("approval references must be non-empty opaque identifiers.")
    datasets = build_stage_datasets(orders, events)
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
            "split_support": {name: len(splits[stage][name]) for name in ("train", "validation", "test")},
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
