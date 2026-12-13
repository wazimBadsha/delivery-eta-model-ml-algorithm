"""Regression metrics for ETA evaluation."""

from __future__ import annotations

import math
from collections.abc import Sequence


def regression_metrics(actual: Sequence[float], predicted: Sequence[float]) -> dict[str, float]:
    """Compute MAE, RMSE and signed error (prediction minus actual), in target units."""
    if len(actual) != len(predicted):
        raise ValueError("actual and predicted must have equal lengths")
    if not actual:
        raise ValueError("cannot evaluate an empty prediction set")

    errors: list[float] = []
    for index, (truth, estimate) in enumerate(zip(actual, predicted, strict=True)):
        if not math.isfinite(truth) or not math.isfinite(estimate):
            raise ValueError(f"non-finite value at position {index}")
        errors.append(estimate - truth)

    mae = sum(abs(error) for error in errors) / len(errors)
    mse = sum(error * error for error in errors) / len(errors)
    bias = sum(errors) / len(errors)
    return {"mae": mae, "rmse": math.sqrt(mse), "mean_signed_error": bias}
