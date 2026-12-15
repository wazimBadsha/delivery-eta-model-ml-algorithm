"""Residual-quantile calibration and explicit customer promise policy."""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence


def _quantile(values: Sequence[float], probability: float) -> float:
    if not values or not 0 < probability < 1:
        raise ValueError("quantile requires data and a probability between 0 and 1.")
    ordered = sorted(float(v) for v in values)
    position = (len(ordered) - 1) * probability
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def pinball_loss(actual: float, predicted_quantile: float, quantile: float) -> float:
    error = actual - predicted_quantile
    return max(quantile * error, (quantile - 1) * error)


def calibrate_residual_quantiles(actual: Sequence[float], predicted: Sequence[float],
                                 quantiles: Sequence[float] = (0.5, 0.8, 0.9, 0.95)) -> dict[str, Any]:
    if len(actual) != len(predicted) or len(actual) < 20:
        raise ValueError("calibration requires at least 20 aligned examples.")
    residuals = [float(a) - float(p) for a, p in zip(actual, predicted)]
    if any(not math.isfinite(v) for v in residuals):
        raise ValueError("calibration values must be finite.")
    offsets = {str(q): _quantile(residuals, q) for q in quantiles}
    return {"sample_count": len(residuals), "residual_offsets_minutes": offsets,
            "calibration_method": "empirical_disjoint_calibration_residuals"}


def enforce_monotonic_quantiles(values: Mapping[str, float]) -> dict[str, float]:
    levels = sorted((float(level), float(value)) for level, value in values.items())
    adjusted = {}
    maximum = 0.0
    for level, value in levels:
        maximum = max(maximum, value)
        adjusted[str(level)] = max(0.0, maximum)
    return adjusted


def evaluate_quantile(actual: Sequence[float], predicted: Sequence[float], quantile: float) -> dict[str, float]:
    if len(actual) != len(predicted) or not actual:
        raise ValueError("evaluation requires aligned non-empty values.")
    losses = [pinball_loss(float(a), float(p), quantile) for a, p in zip(actual, predicted)]
    coverage = sum(1 for a, p in zip(actual, predicted) if float(a) <= float(p)) / len(actual)
    return {"pinball_loss": sum(losses) / len(losses), "empirical_coverage": coverage,
            "absolute_calibration_error": abs(coverage - quantile), "support": len(actual)}


def customer_promise_window(predicted_quantiles: Mapping[str, float], target_on_time_rate: float = 0.9,
                            max_padding_minutes: float = 60.0, min_calibration_support: int = 100,
                            calibration_support: int = 0) -> dict[str, Any]:
    if not 0.5 <= target_on_time_rate <= 0.99:
        raise ValueError("target_on_time_rate must be between 0.5 and 0.99.")
    if max_padding_minutes < 0 or not math.isfinite(max_padding_minutes):
        raise ValueError("max_padding_minutes must be finite and non-negative.")
    if calibration_support < min_calibration_support:
        return {"eligible": False, "reason": "insufficient_calibration_support",
                "target_on_time_rate": target_on_time_rate}
    ordered = enforce_monotonic_quantiles(predicted_quantiles)
    target_key = min(ordered, key=lambda key: abs(float(key) - target_on_time_rate))
    estimate = ordered[target_key]
    base = min(ordered, key=lambda key: abs(float(key) - 0.5))
    padding = max(0.0, estimate - ordered[base])
    if padding > max_padding_minutes:
        return {"eligible": False, "reason": "promise_padding_limit_exceeded",
                "required_padding_minutes": round(padding, 2)}
    return {"eligible": True, "target_on_time_rate": target_on_time_rate,
            "eta_lower_minutes": round(ordered[base], 2), "eta_upper_minutes": round(estimate, 2),
            "padding_minutes": round(padding, 2), "calibration_support": calibration_support,
            "promise_policy": "quantile_window_v1"}
