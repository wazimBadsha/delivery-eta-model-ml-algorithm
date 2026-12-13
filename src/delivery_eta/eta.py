"""Correct parallel-stage ETA composition helpers."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class EtaComponents:
    """Predicted stage durations, expressed in one consistent unit (normally minutes)."""

    order_to_assignment: float
    first_mile: float
    prep_time: float
    last_mile: float

    def __post_init__(self) -> None:
        for name, value in self.as_dict().items():
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise TypeError(f"{name} must be a numeric duration")
            if not math.isfinite(value):
                raise ValueError(f"{name} must be finite")
            if value < 0:
                raise ValueError(f"{name} must be non-negative")

    def as_dict(self) -> dict[str, float]:
        return {
            "order_to_assignment": self.order_to_assignment,
            "first_mile": self.first_mile,
            "prep_time": self.prep_time,
            "last_mile": self.last_mile,
        }

    @property
    def dispatch_to_restaurant(self) -> float:
        """Elapsed time along the assignment + first-mile path."""
        return self.order_to_assignment + self.first_mile

    @property
    def wait_time(self) -> float:
        """Courier wait after arrival, when preparation outlasts dispatch + first mile."""
        return max(0.0, self.prep_time - self.dispatch_to_restaurant)

    @property
    def total_eta(self) -> float:
        """End-to-end ETA without double-counting parallel kitchen preparation."""
        return max(self.dispatch_to_restaurant, self.prep_time) + self.last_mile

    @property
    def total_eta_from_legs(self) -> float:
        """Equivalent additive decomposition using residual courier wait."""
        return (
            self.order_to_assignment
            + self.first_mile
            + self.wait_time
            + self.last_mile
        )


def compose_eta(
    order_to_assignment: float,
    first_mile: float,
    prep_time: float,
    last_mile: float,
) -> float:
    """Return ETA = max(O2A + FM, Prep Time) + LM."""
    return EtaComponents(order_to_assignment, first_mile, prep_time, last_mile).total_eta
