"""Reusable retry/backoff and circuit-breaker primitives for external dependencies."""
from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Any, Callable, TypeVar

T = TypeVar("T")


class CircuitOpenError(RuntimeError):
    pass


@dataclass
class CircuitBreaker:
    failure_threshold: int = 5
    recovery_seconds: float = 30.0
    clock: Callable[[], float] = time.monotonic
    failures: int = 0
    opened_at: float | None = None

    def call(self, operation: Callable[[], T]) -> T:
        now = self.clock()
        if self.opened_at is not None:
            if now - self.opened_at < self.recovery_seconds:
                raise CircuitOpenError("dependency circuit is open.")
            self.opened_at = None
            self.failures = 0
        try:
            result = operation()
        except Exception:
            self.failures += 1
            if self.failures >= self.failure_threshold:
                self.opened_at = self.clock()
            raise
        self.failures = 0
        return result


def retry_with_backoff(operation: Callable[[], T], attempts: int = 3,
                       base_delay_seconds: float = 0.1, max_delay_seconds: float = 2.0,
                       sleep: Callable[[float], Any] = time.sleep,
                       random_source: Callable[[], float] = random.random,
                       retryable: Callable[[Exception], bool] | None = None) -> T:
    if attempts < 1 or base_delay_seconds < 0 or max_delay_seconds < base_delay_seconds:
        raise ValueError("retry parameters are invalid.")
    for attempt in range(attempts):
        try:
            return operation()
        except Exception as exc:
            if attempt + 1 >= attempts or (retryable is not None and not retryable(exc)):
                raise
            delay = min(max_delay_seconds, base_delay_seconds * (2 ** attempt))
            sleep(delay * (0.5 + random_source()))
    raise RuntimeError("unreachable retry state.")
