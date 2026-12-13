"""Transparent ETA scenario composition for the business showcase.

These functions do not invoke a trained model. They combine operator-entered,
illustrative stage-duration inputs using the project's parallel-stage contract.
"""
from __future__ import annotations
import math
from typing import Any

MAX_STAGE_MINUTES = 360.0


def _duration(value: float, field_name: str) -> float:
    """Validate a finite, non-negative duration with a defensive upper bound."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{field_name} must be a number")
    if not math.isfinite(value):
        raise ValueError(f"{field_name} must be finite")
    if value < 0:
        raise ValueError(f"{field_name} must be non-negative")
    if value > MAX_STAGE_MINUTES:
        raise ValueError(f"{field_name} must be at most {MAX_STAGE_MINUTES:g} minutes")
    return float(value)


def _rounded(value: float) -> float:
    return round(value, 2)


def pre_checkout_preview(
    *, order_to_assignment_minutes: float, first_mile_minutes: float,
    prep_time_minutes: float, last_mile_minutes: float,
) -> dict[str, Any]:
    """Compose a pre-checkout scenario where dispatch and kitchen prep run in parallel."""
    o2a = _duration(order_to_assignment_minutes, "order_to_assignment_minutes")
    first_mile = _duration(first_mile_minutes, "first_mile_minutes")
    prep = _duration(prep_time_minutes, "prep_time_minutes")
    last_mile = _duration(last_mile_minutes, "last_mile_minutes")
    dispatch_path = o2a + first_mile
    parallel_path = max(dispatch_path, prep)
    courier_wait = max(0.0, prep - dispatch_path)
    estimate = parallel_path + last_mile
    return {
        "estimate_minutes": _rounded(estimate),
        "formula": "max(O2A + FM, Prep) + LM",
        "dispatch_to_restaurant_minutes": _rounded(dispatch_path),
        "parallel_path_minutes": _rounded(parallel_path),
        "courier_wait_minutes": _rounded(courier_wait),
        "stage_breakdown_minutes": {
            "order_to_assignment": _rounded(o2a),
            "first_mile": _rounded(first_mile),
            "prep_time": _rounded(prep),
            "last_mile": _rounded(last_mile),
        },
        "interpretation": (
            "Illustrative arithmetic from operator-entered durations; no model inference "
            "or live operational data is used."
        ),
    }


def post_assignment_preview(
    *, first_mile_remaining_minutes: float, prep_remaining_minutes: float,
    last_mile_minutes: float,
) -> dict[str, Any]:
    """Compose remaining ETA after assignment, with courier travel and prep in parallel."""
    first_mile = _duration(first_mile_remaining_minutes, "first_mile_remaining_minutes")
    prep = _duration(prep_remaining_minutes, "prep_remaining_minutes")
    last_mile = _duration(last_mile_minutes, "last_mile_minutes")
    parallel_path = max(first_mile, prep)
    courier_wait = max(0.0, prep - first_mile)
    estimate = parallel_path + last_mile
    return {
        "estimate_minutes": _rounded(estimate),
        "formula": "max(FM remaining, Prep remaining) + LM",
        "parallel_path_minutes": _rounded(parallel_path),
        "courier_wait_minutes": _rounded(courier_wait),
        "stage_breakdown_minutes": {
            "first_mile_remaining": _rounded(first_mile),
            "prep_remaining": _rounded(prep),
            "last_mile": _rounded(last_mile),
        },
        "interpretation": (
            "Illustrative remaining-time arithmetic after assignment; O2A is already "
            "complete and is not counted again."
        ),
    }


def picked_up_preview(*, last_mile_remaining_minutes: float) -> dict[str, Any]:
    """Return the last-mile-only scenario after courier pickup."""
    last_mile = _duration(last_mile_remaining_minutes, "last_mile_remaining_minutes")
    return {
        "estimate_minutes": _rounded(last_mile),
        "formula": "LM remaining",
        "parallel_path_minutes": 0.0,
        "courier_wait_minutes": 0.0,
        "stage_breakdown_minutes": {"last_mile_remaining": _rounded(last_mile)},
        "interpretation": (
            "Illustrative last-mile arithmetic after pickup; route progress is not connected."
        ),
    }
