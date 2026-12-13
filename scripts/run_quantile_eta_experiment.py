#!/usr/bin/env python3
"""Train and evaluate time-ordered P75/P80 LightGBM ETA prototypes.

Uses the audited dataset helpers from run_public_dataset_experiment.py. A later
training-window calibration slice is disjoint from model fitting and test.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

import run_public_dataset_experiment as core


def build_pipeline(alpha: float) -> Pipeline:
    numeric = Pipeline([("imputer", SimpleImputer(strategy="median"))])
    categorical = Pipeline([
        ("imputer", SimpleImputer(strategy="most_frequent")),
        ("onehot", OneHotEncoder(handle_unknown="ignore")),
    ])
    preprocessor = ColumnTransformer([
        ("numeric", numeric, core.NUMERIC_FEATURES),
        ("categorical", categorical, core.CATEGORICAL_FEATURES),
    ])
    model = LGBMRegressor(
        objective="quantile",
        alpha=alpha,
        n_estimators=500,
        learning_rate=0.035,
        num_leaves=31,
        max_depth=-1,
        min_child_samples=30,
        subsample=0.85,
        colsample_bytree=0.85,
        reg_lambda=1.0,
        random_state=42,
        n_jobs=2,
        deterministic=True,
        force_col_wise=True,
        verbosity=-1,
    )
    return Pipeline([("preprocess", preprocessor), ("model", model)])


def split_calibration_window(
    train: pd.DataFrame, calibration_fraction: float = 0.15
) -> tuple[pd.DataFrame, pd.DataFrame, str]:
    ordered = train.sort_values("order_timestamp", kind="mergesort").reset_index(drop=True)
    boundary = int(math.floor(len(ordered) * (1 - calibration_fraction)))
    boundary = min(max(boundary, 1), len(ordered) - 1)
    cutoff = ordered.loc[boundary, "order_timestamp"]
    model_train = ordered.loc[ordered["order_timestamp"] < cutoff].copy()
    calibration = ordered.loc[ordered["order_timestamp"] >= cutoff].copy()
    if model_train.empty or calibration.empty:
        raise ValueError("Quantile model/calibration split produced an empty partition")
    if model_train["order_timestamp"].max() >= calibration["order_timestamp"].min():
        raise AssertionError("Temporal overlap between model training and calibration")
    return model_train, calibration, cutoff.isoformat()


def summarize(actual: np.ndarray, predicted: np.ndarray, alpha: float) -> dict[str, float | int]:
    residual = actual - predicted
    pinball = np.maximum(alpha * residual, (alpha - 1.0) * residual)
    return {
        "sample_count": int(len(actual)),
        "coverage": float(np.mean(actual <= predicted)),
        "mae_minutes": float(mean_absolute_error(actual, predicted)),
        "rmse_minutes": float(math.sqrt(mean_squared_error(actual, predicted))),
        "mean_signed_error_minutes": float(np.mean(predicted - actual)),
        "pinball_loss": float(np.mean(pinball)),
        "mean_predicted_minutes": float(np.mean(predicted)),
    }


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def run(input_path: Path, output_dir: Path, test_fraction: float) -> dict[str, Any]:
    frame, profile = core.load_and_audit(input_path)
    train, test, test_cutoff = core.temporal_split(frame, test_fraction)
    model_train, calibration, calibration_cutoff = split_calibration_window(train)
    y_cal = calibration[core.TARGET].to_numpy(dtype=float)
    y_test = test[core.TARGET].to_numpy(dtype=float)

    metrics: dict[str, Any] = {
        "experiment": "public_zomato_quantile_eta_prototype",
        "dataset_sha256": profile["sha256"],
        "prediction_surface": "strict_pre_checkout_order_time_estimate",
        "target": core.TARGET,
        "test_window": {
            "cutoff": test_cutoff,
            "train_rows": int(len(train)),
            "test_rows": int(len(test)),
        },
        "calibration_window": {
            "strategy": "chronological holdout from the tail of the training window",
            "model_train_rows": int(len(model_train)),
            "calibration_rows": int(len(calibration)),
            "calibration_start": calibration_cutoff,
            "calibration_end": calibration["order_timestamp"].max().isoformat(),
        },
        "models": {},
    }

    prediction_frame = pd.DataFrame({"actual_minutes": y_test})
    slice_rows: list[dict[str, Any]] = []

    for alpha in (0.75, 0.80):
        label = f"p{int(alpha * 100)}"
        pipeline = build_pipeline(alpha)
        pipeline.fit(model_train[core.FEATURES], model_train[core.TARGET].astype(float))

        calibration_prediction = pipeline.predict(calibration[core.FEATURES]).astype(float)
        calibration_residual = y_cal - calibration_prediction
        # Correct aggregate coverage using only the later, disjoint calibration window.
        offset = float(np.quantile(calibration_residual, alpha, method="higher"))

        raw_prediction = pipeline.predict(test[core.FEATURES]).astype(float)
        adjusted_prediction = np.maximum(0.0, raw_prediction + offset)

        # Hierarchical calibration: estimate a group residual offset only when the
        # disjoint calibration slice has adequate support; sparse groups use global.
        minimum_group_support = 200
        calibration_city = calibration["City"].fillna("__MISSING__").astype(str)
        test_city = test["City"].fillna("__MISSING__").astype(str)
        city_offsets: dict[str, float] = {}
        city_support: dict[str, int] = {}
        for city, indices in calibration_city.groupby(calibration_city).groups.items():
            mask = calibration_city.index.isin(indices)
            support = int(mask.sum())
            city_support[str(city)] = support
            if support >= minimum_group_support:
                city_offsets[str(city)] = float(
                    np.quantile(calibration_residual[mask], alpha, method="higher")
                )
        row_offsets = test_city.map(lambda city: city_offsets.get(city, offset)).to_numpy(dtype=float)
        city_adjusted_prediction = np.maximum(0.0, raw_prediction + row_offsets)
        fallback_groups = sorted(set(test_city.unique()) - set(city_offsets))

        metrics["models"][label] = {
            "alpha": alpha,
            "calibration_offset_minutes": offset,
            "raw": summarize(y_test, raw_prediction, alpha),
            "calibration_adjusted": summarize(y_test, adjusted_prediction, alpha),
            "city_hierarchical_calibration": {
                "group_column": "City",
                "minimum_calibration_support": minimum_group_support,
                "group_offsets_minutes": city_offsets,
                "calibration_group_sample_counts": city_support,
                "groups_using_global_fallback": fallback_groups,
                "test_metrics": summarize(y_test, city_adjusted_prediction, alpha),
            },
        }
        prediction_frame[f"{label}_raw_minutes"] = raw_prediction
        prediction_frame[f"{label}_global_calibrated_minutes"] = adjusted_prediction
        prediction_frame[f"{label}_city_calibrated_minutes"] = city_adjusted_prediction
        joblib.dump(pipeline, output_dir / f"lgbm_{label}_pipeline.joblib", compress=3)

        for strategy, candidate_prediction in (
            ("global", adjusted_prediction),
            ("city_hierarchical", city_adjusted_prediction),
        ):
            grouped = test[["City", "order_hour"]].copy()
            grouped["actual"] = y_test
            grouped["predicted"] = candidate_prediction
            for column in ("City", "order_hour"):
                for value, group in grouped.groupby(column, dropna=False):
                    if len(group) < 10:
                        continue
                    slice_rows.append({
                        "quantile": label,
                        "calibration_strategy": strategy,
                        "slice": column,
                        "value": str(value),
                        "sample_count": int(len(group)),
                        "calibrated_coverage": float(np.mean(group["actual"] <= group["predicted"])),
                        "calibrated_bias_minutes": float(np.mean(group["predicted"] - group["actual"])),
                    })

    write_json(output_dir / "quantile_metrics.json", metrics)
    prediction_frame.to_csv(output_dir / "quantile_predictions_anonymous.csv", index=False)
    slice_frame = pd.DataFrame(slice_rows)
    if not slice_frame.empty:
        slice_frame.to_csv(output_dir / "quantile_slice_metrics.csv", index=False)

    lines = [
        "# Quantile ETA Experiment",
        "",
        "P75/P80 LightGBM quantile models were fitted on the earlier part of the training window. A single additive residual offset was calibrated on a later, non-overlapping training-window slice, then evaluated on the untouched future test window.",
        "",
        "| Quantile | Global offset (min) | Raw coverage | Global-cal coverage | City-cal coverage | City-cal MAE (min) | City-cal bias (min) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for label, result in metrics["models"].items():
        raw = result["raw"]
        adjusted = result["calibration_adjusted"]
        city_calibrated = result["city_hierarchical_calibration"]["test_metrics"]
        lines.append(
            f"| {label.upper()} | {result['calibration_offset_minutes']:.3f} | "
            f"{raw['coverage']:.3%} | {adjusted['coverage']:.3%} | "
            f"{city_calibrated['coverage']:.3%} | {city_calibrated['mae_minutes']:.3f} | "
            f"{city_calibrated['mean_signed_error_minutes']:.3f} |"
        )
    lines += [
        "",
        f"Model-training rows: {len(model_train):,}; calibration rows: {len(calibration):,}; test rows: {len(test):,}.",
        f"Calibration window begins: {calibration_cutoff}; test window begins: {test_cutoff}.",
        "",
        "The global offset uses a later, disjoint calibration slice. A second hierarchical variant estimates a separate City-type residual offset only when that calibration cohort has at least 200 examples; smaller or unseen groups fall back to the global offset.",
        "These are empirical future-window diagnostics, not guarantees. City-type adjustment does not establish hour-level or production calibration; inspect both calibration strategies in quantile_slice_metrics.csv.",
        "",
    ]
    (output_dir / "quantile_report.md").write_text("\n".join(lines), encoding="utf-8")

    report = output_dir / "benchmark_report.md"
    if report.exists():
        with report.open("a", encoding="utf-8") as handle:
            handle.write("\n\n" + "\n".join(lines))
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--test-fraction", type=float, default=0.2)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    print(json.dumps(run(args.input, args.output_dir, args.test_fraction), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
