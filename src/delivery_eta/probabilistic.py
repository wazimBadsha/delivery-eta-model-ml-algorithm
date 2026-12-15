"""Residual-quantile calibration and explicit customer promise policy."""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence


def _quantile(values: Sequence[float], probability: float) -> float:
    if not values or isinstance(probability, bool) or not math.isfinite(probability) or not 0 < probability < 1:
        raise ValueError("quantile requires data and a probability between 0 and 1.")
    ordered = sorted(float(v) for v in values)
    if any(not math.isfinite(value) for value in ordered):
        raise ValueError("quantile values must be finite.")
    position = (len(ordered) - 1) * probability
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def pinball_loss(actual: float, predicted_quantile: float, quantile: float) -> float:
    if (isinstance(quantile, bool) or not math.isfinite(quantile)
            or not 0 < quantile < 1):
        raise ValueError("quantile must be between 0 and 1.")
    if not math.isfinite(actual) or not math.isfinite(predicted_quantile):
        raise ValueError("pinball-loss inputs must be finite.")
    error = actual - predicted_quantile
    return max(quantile * error, (quantile - 1) * error)


def calibrate_residual_quantiles(
    actual: Sequence[float],
    predicted: Sequence[float],
    quantiles: Sequence[float] = (0.5, 0.8, 0.9, 0.95),
) -> dict[str, Any]:
    if len(actual) != len(predicted) or len(actual) < 20:
        raise ValueError("calibration requires at least 20 aligned examples.")
    residuals = [float(a) - float(p) for a, p in zip(actual, predicted)]
    if any(not math.isfinite(value) for value in residuals):
        raise ValueError("calibration values must be finite.")
    if len(set(quantiles)) != len(quantiles):
        raise ValueError("calibration quantiles must be unique.")
    offsets = {str(q): _quantile(residuals, q) for q in quantiles}
    return {
        "sample_count": len(residuals),
        "residual_offsets_minutes": offsets,
        "calibration_method": "empirical_disjoint_calibration_residuals",
    }


def enforce_monotonic_quantiles(values: Mapping[str, float]) -> dict[str, float]:
    if not values:
        raise ValueError("at least one predicted quantile is required.")
    parsed = [(float(level), float(value)) for level, value in values.items()]
    if any(not math.isfinite(level) or not 0 < level < 1 for level, _ in parsed):
        raise ValueError("quantile levels must be finite and between 0 and 1.")
    if any(not math.isfinite(value) for _, value in parsed):
        raise ValueError("predicted quantile values must be finite.")
    if len({level for level, _ in parsed}) != len(parsed):
        raise ValueError("quantile levels must be unique.")
    adjusted: dict[str, float] = {}
    maximum = 0.0
    for level, value in sorted(parsed):
        maximum = max(maximum, value)
        adjusted[str(level)] = max(0.0, maximum)
    return adjusted


def evaluate_quantile(
    actual: Sequence[float],
    predicted: Sequence[float],
    quantile: float,
) -> dict[str, float]:
    if len(actual) != len(predicted) or not actual:
        raise ValueError("evaluation requires aligned non-empty values.")
    losses = [pinball_loss(float(a), float(p), quantile) for a, p in zip(actual, predicted)]
    coverage = sum(1 for a, p in zip(actual, predicted) if float(a) <= float(p)) / len(actual)
    return {
        "pinball_loss": sum(losses) / len(losses),
        "empirical_coverage": coverage,
        "absolute_calibration_error": abs(coverage - quantile),
        "support": len(actual),
    }


def customer_promise_window(
    predicted_quantiles: Mapping[str, float],
    target_on_time_rate: float = 0.9,
    max_padding_minutes: float = 60.0,
    min_calibration_support: int = 100,
    calibration_support: int = 0,
) -> dict[str, Any]:
    if (isinstance(target_on_time_rate, bool) or not math.isfinite(target_on_time_rate)
            or not 0.5 <= target_on_time_rate <= 0.99):
        raise ValueError("target_on_time_rate must be between 0.5 and 0.99.")
    if (isinstance(max_padding_minutes, bool) or not math.isfinite(max_padding_minutes)
            or max_padding_minutes < 0):
        raise ValueError("max_padding_minutes must be finite and non-negative.")
    if (type(min_calibration_support) is not int or min_calibration_support < 1
            or type(calibration_support) is not int or calibration_support < 0):
        raise ValueError("calibration support values must be non-negative integers.")
    if calibration_support < min_calibration_support:
        return {
            "eligible": False,
            "reason": "insufficient_calibration_support",
            "target_on_time_rate": target_on_time_rate,
        }

    ordered = enforce_monotonic_quantiles(predicted_quantiles)
    levels = {float(key): key for key in ordered}
    median_key = levels.get(0.5)
    if median_key is None:
        return {
            "eligible": False,
            "reason": "missing_p50_quantile",
            "target_on_time_rate": target_on_time_rate,
        }

    # Never select a quantile below the requested SLA: doing so can under-promise.
    eligible_levels = [level for level in levels if level >= target_on_time_rate]
    if not eligible_levels:
        return {
            "eligible": False,
            "reason": "missing_quantile_at_or_above_target",
            "target_on_time_rate": target_on_time_rate,
        }
    selected_level = min(eligible_levels)
    target_key = levels[selected_level]
    estimate = ordered[target_key]
    lower = ordered[median_key]
    padding = max(0.0, estimate - lower)
    if padding > max_padding_minutes:
        return {
            "eligible": False,
            "reason": "promise_padding_limit_exceeded",
            "required_padding_minutes": round(padding, 2),
        }
    return {
        "eligible": True,
        "target_on_time_rate": target_on_time_rate,
        "selected_quantile": selected_level,
        "eta_lower_minutes": round(lower, 2),
        "eta_upper_minutes": round(estimate, 2),
        "padding_minutes": round(padding, 2),
        "calibration_support": calibration_support,
        "promise_policy": "quantile_window_v1",
    }
