"""Prediction-quality, feature-drift and service-health monitors with retrain gates."""
from __future__ import annotations

import math
from typing import Any, Sequence


def population_stability_index(reference: Sequence[float], current: Sequence[float],
                                bins: int = 10, epsilon: float = 1e-6) -> float:
    if len(reference) < 20 or len(current) < 20 or bins < 2:
        raise ValueError("drift detection needs at least 20 reference and current values.")
    ref = sorted(float(v) for v in reference)
    cur = [float(v) for v in current]
    if any(not math.isfinite(v) for v in ref + cur):
        raise ValueError("drift inputs must be finite.")
    edges = [ref[min(len(ref) - 1, int(i * len(ref) / bins))] for i in range(1, bins)]
    def shares(values: Sequence[float]) -> list[float]:
        counts = [0] * bins
        for value in values:
            index = 0
            while index < len(edges) and value > edges[index]:
                index += 1
            counts[index] += 1
        total = len(values)
        return [max(epsilon, count / total) for count in counts]
    expected, observed = shares(ref), shares(cur)
    return sum((actual - base) * math.log(actual / base) for base, actual in zip(expected, observed))


def evaluate_service_health(latencies_ms: Sequence[float], error_count: int, request_count: int,
                            eta_absolute_errors: Sequence[float] = (),
                            max_p95_latency_ms: float = 500,
                            max_error_rate: float = 0.02,
                            max_eta_mae_minutes: float = 8) -> dict[str, Any]:
    if request_count < 0 or error_count < 0 or error_count > request_count:
        raise ValueError("error_count/request_count are inconsistent.")
    values = sorted(float(v) for v in latencies_ms)
    if any(not math.isfinite(v) or v < 0 for v in values):
        raise ValueError("latencies must be finite and non-negative.")
    p95 = values[min(len(values) - 1, math.ceil(0.95 * len(values)) - 1)] if values else None
    error_rate = error_count / request_count if request_count else 0.0
    errors = [float(v) for v in eta_absolute_errors]
    eta_mae = sum(errors) / len(errors) if errors else None
    healthy = ((p95 is None or p95 <= max_p95_latency_ms) and error_rate <= max_error_rate
               and (eta_mae is None or eta_mae <= max_eta_mae_minutes))
    return {"healthy": healthy, "p95_latency_ms": p95, "error_rate": error_rate,
            "eta_mae_minutes": eta_mae, "request_count": request_count}


def retraining_decision(reference_features: Sequence[float], current_features: Sequence[float],
                        eta_absolute_errors: Sequence[float], min_recent_predictions: int = 100,
                        psi_threshold: float = 0.2, mae_threshold_minutes: float = 8.0) -> dict[str, Any]:
    if len(eta_absolute_errors) < min_recent_predictions:
        return {"trigger": False, "reason": "insufficient_recent_labeled_predictions",
                "support": len(eta_absolute_errors)}
    psi = population_stability_index(reference_features, current_features)
    mae = sum(abs(float(v)) for v in eta_absolute_errors) / len(eta_absolute_errors)
    trigger = psi >= psi_threshold or mae >= mae_threshold_minutes
    return {"trigger": trigger, "reason": "drift_or_accuracy_threshold" if trigger else "within_thresholds",
            "psi": round(psi, 4), "eta_mae_minutes": round(mae, 3),
            "support": len(eta_absolute_errors),
            "action": "queue_reviewed_retraining_run" if trigger else "continue_monitoring"}
