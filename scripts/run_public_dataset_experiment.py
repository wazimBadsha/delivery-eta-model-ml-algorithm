#!/usr/bin/env python3
"""Run a leakage-conscious retrospective ETA benchmark on the public Zomato CSV.

This is a dataset-specific experiment, not the production multi-stage ETA system.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import lightgbm
import numpy as np
import pandas as pd
import sklearn
from lightgbm import LGBMRegressor
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, mean_squared_error, median_absolute_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

DATASET_NAME = "Zomato Delivery Operations — cleaned public derivative"
DATASET_REPOSITORY = "allenborochin/zomato_delivery_EDA"
DATASET_REVISION = "f0dcc5c"
DATASET_FILE = "zomato_cleaned.csv"
DATASET_URL = (
    "https://huggingface.co/datasets/allenborochin/zomato_delivery_EDA/"
    f"resolve/{DATASET_REVISION}/{DATASET_FILE}"
)
TARGET = "Time_taken (min)"
REQUIRED = {
    "Restaurant_latitude", "Restaurant_longitude", "Delivery_location_latitude",
    "Delivery_location_longitude", "Order_Date", "Time_Orderd", TARGET,
}
NUMERIC_FEATURES = [
    "order_hour", "order_minute", "order_weekday", "order_month", "is_weekend",
    "distance_km", "restaurant_lat_rounded", "restaurant_lon_rounded",
    "delivery_lat_rounded", "delivery_lon_rounded",
]
CATEGORICAL_FEATURES = ["City", "Type_of_order", "Festival"]
FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_time_to_minutes(value: Any) -> tuple[float, str]:
    """Handle HH:MM and fractional-day numeric values seen in the published CSV."""
    if pd.isna(value):
        return math.nan, "missing"
    raw = str(value).strip()
    if not raw or raw.lower() in {"nan", "none", "nat"}:
        return math.nan, "missing"
    try:
        numeric = float(raw)
        if 0 <= numeric < 1:
            total_minutes = int(round(numeric * 24 * 60)) % (24 * 60)
            return float(total_minutes), "fractional_day"
    except ValueError:
        pass
    parsed = pd.to_datetime(raw, format="%H:%M", errors="coerce")
    if pd.isna(parsed):
        parsed = pd.to_datetime(raw, format="%H:%M:%S", errors="coerce")
    if pd.isna(parsed):
        return math.nan, "invalid"
    return float(parsed.hour * 60 + parsed.minute), "hhmm"


def haversine_km(lat1: pd.Series, lon1: pd.Series, lat2: pd.Series, lon2: pd.Series) -> pd.Series:
    """Calculate great-circle distance in kilometres from source coordinates."""
    radius_km = 6371.0088
    phi1 = np.radians(lat1.astype(float))
    phi2 = np.radians(lat2.astype(float))
    delta_phi = np.radians(lat2.astype(float) - lat1.astype(float))
    delta_lambda = np.radians(lon2.astype(float) - lon1.astype(float))
    a = np.sin(delta_phi / 2) ** 2 + np.cos(phi1) * np.cos(phi2) * np.sin(delta_lambda / 2) ** 2
    a = np.clip(a, 0.0, 1.0)
    return pd.Series(2 * radius_km * np.arcsin(np.sqrt(a)), index=lat1.index)


def build_order_timestamp(frame: pd.DataFrame) -> tuple[pd.Series, dict[str, int]]:
    dates = pd.to_datetime(frame["Order_Date"], format="%d-%m-%Y", errors="coerce")
    parsed = frame["Time_Orderd"].map(parse_time_to_minutes)
    minutes = parsed.map(lambda item: item[0]).astype(float)
    kinds = parsed.map(lambda item: item[1]).value_counts(dropna=False).to_dict()
    timestamp = dates + pd.to_timedelta(minutes, unit="m")
    # All source orders are from Indian operating locations; use the shared IST zone.
    timestamp = timestamp.dt.tz_localize("Asia/Kolkata", ambiguous="NaT", nonexistent="NaT")
    return timestamp, {str(k): int(v) for k, v in kinds.items()}


def summarize_numeric(series: pd.Series) -> dict[str, float | int | None]:
    clean = pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    if clean.empty:
        return {"count": 0, "min": None, "median": None, "mean": None, "max": None}
    return {
        "count": int(clean.size),
        "min": float(clean.min()),
        "median": float(clean.median()),
        "mean": float(clean.mean()),
        "max": float(clean.max()),
    }


def load_and_audit(path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    frame = pd.read_csv(path, low_memory=False)
    missing_required = sorted(REQUIRED.difference(frame.columns))
    if missing_required:
        raise ValueError(f"Dataset is missing required columns: {missing_required}")

    raw_rows = int(len(frame))
    duplicate_rows = int(frame.duplicated().sum())
    missing_by_column = {str(column): int(count) for column, count in frame.isna().sum().items()}

    frame[TARGET] = pd.to_numeric(frame[TARGET], errors="coerce")
    coordinate_columns = [
        "Restaurant_latitude", "Restaurant_longitude",
        "Delivery_location_latitude", "Delivery_location_longitude",
    ]
    for column in coordinate_columns:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")

    timestamp, time_parse_counts = build_order_timestamp(frame)
    frame["order_timestamp"] = timestamp
    frame["distance_km_recomputed"] = haversine_km(
        frame["Restaurant_latitude"], frame["Restaurant_longitude"],
        frame["Delivery_location_latitude"], frame["Delivery_location_longitude"],
    )

    restaurant_is_null_island = (
        frame["Restaurant_latitude"].eq(0) & frame["Restaurant_longitude"].eq(0)
    )
    delivery_is_null_island = (
        frame["Delivery_location_latitude"].eq(0)
        & frame["Delivery_location_longitude"].eq(0)
    )
    coords_valid = (
        frame["Restaurant_latitude"].between(-90, 90)
        & frame["Delivery_location_latitude"].between(-90, 90)
        & frame["Restaurant_longitude"].between(-180, 180)
        & frame["Delivery_location_longitude"].between(-180, 180)
        & ~restaurant_is_null_island
        & ~delivery_is_null_island
        & frame["distance_km_recomputed"].notna()
        & np.isfinite(frame["distance_km_recomputed"])
    )
    target_valid = frame[TARGET].notna() & np.isfinite(frame[TARGET]) & (frame[TARGET] > 0)
    timestamp_valid = frame["order_timestamp"].notna()
    row_valid = coords_valid & target_valid & timestamp_valid
    filtered = frame.loc[row_valid].copy().drop_duplicates().copy()
    if len(filtered) < 100:
        raise ValueError(f"Only {len(filtered)} valid rows remain; refusing to train an unreliable experiment")

    filtered["order_hour"] = filtered["order_timestamp"].dt.hour.astype(int)
    filtered["order_minute"] = filtered["order_timestamp"].dt.minute.astype(int)
    filtered["order_weekday"] = filtered["order_timestamp"].dt.dayofweek.astype(int)
    filtered["order_month"] = filtered["order_timestamp"].dt.month.astype(int)
    filtered["is_weekend"] = (filtered["order_weekday"] >= 5).astype(int)
    filtered["distance_km"] = filtered["distance_km_recomputed"]
    filtered["restaurant_lat_rounded"] = filtered["Restaurant_latitude"].round(2)
    filtered["restaurant_lon_rounded"] = filtered["Restaurant_longitude"].round(2)
    filtered["delivery_lat_rounded"] = filtered["Delivery_location_latitude"].round(2)
    filtered["delivery_lon_rounded"] = filtered["Delivery_location_longitude"].round(2)

    for column in CATEGORICAL_FEATURES:
        if column not in filtered.columns:
            filtered[column] = "__MISSING__"
        filtered[column] = filtered[column].fillna("__MISSING__").astype(str).str.strip()
        filtered.loc[filtered[column].eq(""), column] = "__MISSING__"

    excluded_columns = [
        "ID", "Delivery_person_ID", "Delivery_person_Age", "Delivery_person_Ratings",
        "Vehicle_condition", "Type_of_vehicle", "multiple_deliveries", "Time_Order_picked",
        "Weather_conditions", "Road_traffic_density", "delivery_speed", TARGET,
    ]
    profile = {
        "dataset_name": DATASET_NAME,
        "source_repository": DATASET_REPOSITORY,
        "source_revision": DATASET_REVISION,
        "source_file": DATASET_FILE,
        "source_url": DATASET_URL,
        "license_declared_by_dataset_card": "MIT",
        "upstream_attribution": "Kaggle: saurabhbadole/zomato-delivery-operations-analytics-dataset",
        "sha256": sha256_file(path),
        "file_size_bytes": path.stat().st_size,
        "raw_rows": raw_rows,
        "raw_columns": int(frame.shape[1] - 2),
        "source_columns": [
            str(column) for column in frame.columns
            if column not in {"order_timestamp", "distance_km_recomputed"}
        ],
        "duplicate_rows_before_filtering": duplicate_rows,
        "missing_values_by_source_column": missing_by_column,
        "timestamp_parse_kinds": time_parse_counts,
        "valid_timestamp_rows": int(timestamp_valid.sum()),
        "valid_coordinate_rows": int(coords_valid.sum()),
        "valid_positive_target_rows": int(target_valid.sum()),
        "rows_retained_for_experiment": int(len(filtered)),
        "rows_excluded": int(raw_rows - len(filtered)),
        "target_summary_minutes": summarize_numeric(filtered[TARGET]),
        "recomputed_distance_summary_km": summarize_numeric(filtered["distance_km"]),
        "timestamp_start": filtered["order_timestamp"].min().isoformat(),
        "timestamp_end": filtered["order_timestamp"].max().isoformat(),
        "timezone_assumption": "Asia/Kolkata (IST), because the public dataset describes Indian-city operations",
        "pre_checkout_features": FEATURES,
        "explicitly_excluded_features": sorted(set(excluded_columns)),
        "excluded_feature_reason": {
            "courier_identity_and_attributes": "Not known at listing/cart prediction time; some are assigned post-order.",
            "pickup_time": "Post-order event that would leak information into an order-time estimate.",
            "weather_and_traffic": "Dataset does not record when these retrospective values became available; excluded from the strict feature set.",
            "multiple_deliveries": "Dispatch/batching outcome not guaranteed to be known at order placement.",
            "delivery_speed": "Target-derived category; direct leakage from Time_taken (min).",
            "source_distance_km": "Recomputed independently from coordinates rather than trusting the pre-engineered column.",
        },
        "limitations": [
            "The target Time_taken (min) is documented as delivery time, but exact event start/end semantics are not fully specified by the dataset card.",
            "The dataset has no separate O2A, FM, food-ready, wait-time, pickup-handover or customer-handover labels.",
            "The dataset has no source event/ingestion timestamps proving when retrospective weather/traffic/courier fields were available.",
            "This retrospective benchmark is not evidence of live production accuracy or current traffic performance.",
        ],
    }
    return filtered, profile


def temporal_split(frame: pd.DataFrame, test_fraction: float = 0.2) -> tuple[pd.DataFrame, pd.DataFrame, str]:
    if not 0.1 <= test_fraction <= 0.4:
        raise ValueError("test_fraction must be between 0.10 and 0.40")
    ordered = frame.sort_values(["order_timestamp"], kind="mergesort").reset_index(drop=True)
    split_index = int(math.floor(len(ordered) * (1 - test_fraction)))
    split_index = min(max(split_index, 1), len(ordered) - 1)
    cutoff = ordered.loc[split_index, "order_timestamp"]
    train = ordered.loc[ordered["order_timestamp"] < cutoff].copy()
    test = ordered.loc[ordered["order_timestamp"] >= cutoff].copy()
    if train.empty or test.empty:
        raise ValueError("Chronological split yielded an empty partition")
    if train["order_timestamp"].max() >= test["order_timestamp"].min():
        raise AssertionError("Temporal leakage: train and test windows overlap")
    return train, test, cutoff.isoformat()


def evaluate_predictions(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float | int]:
    return {
        "sample_count": int(len(actual)),
        "mae_minutes": float(mean_absolute_error(actual, predicted)),
        "rmse_minutes": float(math.sqrt(mean_squared_error(actual, predicted))),
        "median_absolute_error_minutes": float(median_absolute_error(actual, predicted)),
        "mean_signed_error_minutes": float(np.mean(predicted - actual)),
        "r2": float(r2_score(actual, predicted)),
        "promise_coverage_no_buffer": float(np.mean(actual <= predicted)),
    }


def fit_city_hour_baseline(train: pd.DataFrame, test: pd.DataFrame) -> tuple[np.ndarray, dict[str, int]]:
    global_median = float(train[TARGET].median())
    city_medians = train.groupby("City", dropna=False)[TARGET].median().to_dict()
    city_hour = train.groupby(["City", "order_hour"], dropna=False)[TARGET].median().to_dict()
    predictions: list[float] = []
    fallback_counts = {"city_hour": 0, "city": 0, "global": 0}
    for row in test.itertuples(index=False):
        city = getattr(row, "City")
        hour = getattr(row, "order_hour")
        key = (city, hour)
        if key in city_hour:
            predictions.append(float(city_hour[key]))
            fallback_counts["city_hour"] += 1
        elif city in city_medians:
            predictions.append(float(city_medians[city]))
            fallback_counts["city"] += 1
        else:
            predictions.append(global_median)
            fallback_counts["global"] += 1
    return np.asarray(predictions, dtype=float), fallback_counts


def train_and_evaluate(train: pd.DataFrame, test: pd.DataFrame) -> tuple[dict[str, Any], pd.DataFrame, dict[str, Any]]:
    numeric_pipe = Pipeline([("imputer", SimpleImputer(strategy="median"))])
    categorical_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="most_frequent")),
        ("onehot", OneHotEncoder(handle_unknown="ignore")),
    ])
    preprocessor = ColumnTransformer([
        ("numeric", numeric_pipe, NUMERIC_FEATURES),
        ("categorical", categorical_pipe, CATEGORICAL_FEATURES),
    ])
    estimator = LGBMRegressor(
        objective="regression_l1",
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
    pipeline = Pipeline([("preprocess", preprocessor), ("model", estimator)])
    pipeline.fit(train[FEATURES], train[TARGET].astype(float))
    predictions = pipeline.predict(test[FEATURES]).astype(float)
    actual = test[TARGET].to_numpy(dtype=float)
    metrics = evaluate_predictions(actual, predictions)

    transformed_names = pipeline.named_steps["preprocess"].get_feature_names_out()
    importances = pipeline.named_steps["model"].feature_importances_
    importance_frame = pd.DataFrame({"feature": transformed_names, "importance": importances})
    importance_frame = importance_frame.sort_values("importance", ascending=False).head(30)
    model_metadata = {
        "model": "LightGBM LGBMRegressor",
        "objective": "regression_l1",
        "parameters": {
            "n_estimators": 500,
            "learning_rate": 0.035,
            "num_leaves": 31,
            "min_child_samples": 30,
            "subsample": 0.85,
            "colsample_bytree": 0.85,
            "reg_lambda": 1.0,
            "random_state": 42,
            "deterministic": True,
        },
        "feature_count_before_encoding": len(FEATURES),
        "numeric_features": NUMERIC_FEATURES,
        "categorical_features": CATEGORICAL_FEATURES,
    }
    prediction_frame = pd.DataFrame({"actual_minutes": actual, "predicted_minutes": predictions})
    return metrics, importance_frame, {
        "metadata": model_metadata, "predictions": prediction_frame, "pipeline": pipeline
    }


def write_json(path: Path, content: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(content, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--test-fraction", type=float, default=0.2)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    frame, profile = load_and_audit(args.input)
    train, test, cutoff = temporal_split(frame, args.test_fraction)
    baseline_predictions, fallback_counts = fit_city_hour_baseline(train, test)
    baseline_metrics = evaluate_predictions(test[TARGET].to_numpy(dtype=float), baseline_predictions)
    lgbm_metrics, importance, model_output = train_and_evaluate(train, test)

    improvement = (
        100 * (baseline_metrics["mae_minutes"] - lgbm_metrics["mae_minutes"])
        / baseline_metrics["mae_minutes"]
    )
    metrics = {
        "experiment": "public_zomato_order_time_total_eta_retrospective_benchmark",
        "prediction_surface": "strict_pre_checkout_order_time_estimate",
        "target": TARGET,
        "target_semantics_warning": "Dataset card does not fully define the exact timestamp interval represented by the target.",
        "split": {
            "strategy": "chronological holdout",
            "test_fraction_requested": args.test_fraction,
            "train_rows": int(len(train)),
            "test_rows": int(len(test)),
            "cutoff_inclusive_for_test": cutoff,
            "train_end": train["order_timestamp"].max().isoformat(),
            "test_start": test["order_timestamp"].min().isoformat(),
        },
        "baseline": {
            "name": "city_type_hour_median_with_city_and_global_fallback",
            "metrics": baseline_metrics,
            "fallback_counts": fallback_counts,
        },
        "lightgbm": {
            "metrics": lgbm_metrics,
            "mae_improvement_over_baseline_percent": float(improvement),
            "model": model_output["metadata"],
        },
        "release_interpretation": (
            "Research benchmark only. A lower MAE is not a production promotion decision; target semantics, "
            "prediction-time feature provenance, city/time slices and independent operational validation remain required."
        ),
    }
    environment = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "pandas": pd.__version__,
        "numpy": np.__version__,
        "scikit_learn": sklearn.__version__,
        "lightgbm": lightgbm.__version__,
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    write_json(args.output_dir / "dataset_profile.json", profile)
    write_json(args.output_dir / "benchmark_metrics.json", metrics)
    write_json(args.output_dir / "environment.json", environment)
    importance.to_csv(args.output_dir / "feature_importance_top30.csv", index=False)
    model_output["predictions"].to_csv(
        args.output_dir / "test_predictions_anonymous.csv", index=False
    )
    joblib.dump(model_output["pipeline"], args.output_dir / "lgbm_pipeline.joblib", compress=3)

    slice_rows: list[dict[str, Any]] = []
    slice_test = test[["City", "order_hour", TARGET]].copy()
    slice_test["baseline_prediction"] = baseline_predictions
    slice_test["lightgbm_prediction"] = model_output["predictions"]["predicted_minutes"].to_numpy()
    for slice_column in ["City", "order_hour"]:
        for slice_value, group in slice_test.groupby(slice_column, dropna=False):
            if len(group) < 10:
                continue
            truth = group[TARGET].to_numpy(dtype=float)
            slice_rows.append({
                "slice": slice_column,
                "value": str(slice_value),
                "sample_count": int(len(group)),
                "baseline_mae_minutes": float(mean_absolute_error(truth, group["baseline_prediction"])),
                "lightgbm_mae_minutes": float(mean_absolute_error(truth, group["lightgbm_prediction"])),
                "lightgbm_bias_minutes": float(np.mean(group["lightgbm_prediction"].to_numpy() - truth)),
            })
    slice_frame = pd.DataFrame(slice_rows)
    if not slice_frame.empty:
        slice_frame.to_csv(args.output_dir / "slice_metrics.csv", index=False)

    report_lines = [
        "# Public Dataset Benchmark — Zomato Delivery Operations",
        "",
        "> Research-only retrospective benchmark. This is not a production ETA validation.",
        "",
        "## Provenance",
        f"- Dataset: `{DATASET_REPOSITORY}`",
        f"- File revision: `{DATASET_REVISION}` (`{DATASET_FILE}`)",
        f"- SHA-256: `{profile['sha256']}`",
        f"- File size: {profile['file_size_bytes']:,} bytes",
        f"- Source URL: {DATASET_URL}",
        "- Dataset card declares MIT; the source card attributes the upstream Kaggle dataset. Verify upstream terms independently before redistribution.",
        "",
        "## Data audit",
        f"- Raw rows: {profile['raw_rows']:,}",
        f"- Source columns: {len(profile['source_columns'])}",
        f"- Full duplicate rows before filtering: {profile['duplicate_rows_before_filtering']:,}",
        f"- Rows retained: {profile['rows_retained_for_experiment']:,}",
        f"- Rows excluded: {profile['rows_excluded']:,}",
        f"- Valid timestamp rows: {profile['valid_timestamp_rows']:,}",
        f"- Valid coordinate rows: {profile['valid_coordinate_rows']:,}",
        f"- Valid positive target rows: {profile['valid_positive_target_rows']:,}",
        f"- Timestamp span: {profile['timestamp_start']} to {profile['timestamp_end']}",
        f"- Target summary (minutes): `{json.dumps(profile['target_summary_minutes'], sort_keys=True)}`",
        f"- Recomputed distance summary (km): `{json.dumps(profile['recomputed_distance_summary_km'], sort_keys=True)}`",
        "",
        "## Feature leakage controls",
        "The order-time feature set uses basket type, city class, festival flag, order time/calendar and coarse coordinates plus independently recomputed Haversine distance.",
        "Courier identity/attributes, pickup time, weather, traffic, multiple-delivery outcome, source-computed distance and target-derived delivery-speed class are excluded from the strict pre-checkout model.",
        "",
        "## Temporal evaluation",
        f"- Strategy: chronological holdout, requested test fraction {args.test_fraction:.0%}.",
        f"- Training rows: {len(train):,}; test rows: {len(test):,}.",
        f"- Test cutoff: {cutoff}.",
        "",
        "| Model | MAE (min) | RMSE (min) | Median AE (min) | Signed bias (min) | R² | P(actual ≤ ETA) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for label, values in [
        ("City-type × hour median", baseline_metrics), ("LightGBM", lgbm_metrics)
    ]:
        report_lines.append(
            f"| {label} | {values['mae_minutes']:.3f} | {values['rmse_minutes']:.3f} | "
            f"{values['median_absolute_error_minutes']:.3f} | {values['mean_signed_error_minutes']:.3f} | "
            f"{values['r2']:.4f} | {values['promise_coverage_no_buffer']:.3%} |"
        )
    report_lines += [
        "",
        f"LightGBM MAE change vs baseline: **{improvement:+.2f}%** (positive means lower MAE).",
        "",
        "## Highest feature importances",
        "",
        "| Feature | Importance |",
        "|---|---:|",
    ]
    for row in importance.head(15).itertuples(index=False):
        report_lines.append(f"| `{row.feature}` | {int(row.importance)} |")
    report_lines += [
        "",
        "## Interpretation and limitations",
        "- The dataset card identifies `Time_taken (min)` as the target but does not completely define the underlying start/end events; treat all metrics as conditional on that target definition.",
        "- There are no independent operational labels for O2A, FM, food readiness, courier wait or LM. This dataset cannot train the decomposed production stages.",
        "- The split is temporal and the model excludes features with uncertain order-time availability. Nevertheless, this is a retrospective benchmark on a cleaned public derivative, not an unbiased live evaluation.",
        "- P(actual ≤ ETA) is empirical coverage at the model's point estimate, not a calibrated percentile guarantee.",
        "- Feature importance is predictive association, not causal impact.",
        "- City and hour slice metrics are included as a first diagnostic; small cohorts are omitted, and no micro-segment calibration claim is made.",
        "- Do not use this benchmark to claim current Bengaluru traffic performance, production compliance or conversion lift.",
        "",
        "## Environment",
        f"- Python {environment['python']}; pandas {environment['pandas']}; NumPy {environment['numpy']}; scikit-learn {environment['scikit_learn']}; LightGBM {environment['lightgbm']}.",
        f"- Executed at {environment['executed_at_utc']}.",
        "",
    ]
    (args.output_dir / "benchmark_report.md").write_text(
        "\n".join(report_lines), encoding="utf-8"
    )
    print(json.dumps({"profile": profile, "metrics": metrics, "environment": environment}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
