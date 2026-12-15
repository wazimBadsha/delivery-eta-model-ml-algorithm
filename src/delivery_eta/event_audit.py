"""Read-only audit of a pseudonymised delivery lifecycle event export.

Raw rows are processed in memory and never persisted. The returned report contains
aggregates only; order and event identifiers are intentionally not returned.
"""
from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

MAX_EVENT_ROWS = 50_000
REQUIRED_COLUMNS = (
    "order_id", "event_id", "event_type", "event_time",
    "ingested_at", "source_system", "schema_version",
)
ALLOWED_EVENT_TYPES = (
    "order_created", "restaurant_accepted", "courier_assigned",
    "courier_arrived_restaurant", "food_ready", "order_picked_up",
    "delivered", "courier_reassigned", "cancelled",
)
STAGE_PAIRS = {
    "order_to_assignment": ("order_created", "courier_assigned"),
    "first_mile": ("courier_assigned", "courier_arrived_restaurant"),
    "prep_elapsed_from_order": ("order_created", "food_ready"),
    "restaurant_acceptance": ("order_created", "restaurant_accepted"),
    "kitchen_preparation": ("restaurant_accepted", "food_ready"),
    "last_mile": ("order_picked_up", "delivered"),
    "end_to_end": ("order_created", "delivered"),
}
DELIVERED_REQUIRED_EVENTS = (
    "order_created",
    "courier_assigned",
    "courier_arrived_restaurant",
    "food_ready",
    "order_picked_up",
    "delivered",
)


class EventAuditInputError(ValueError):
    """Raised when the uploaded file cannot be interpreted as the event contract."""


def _parse_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must include a timezone offset")
    return parsed.astimezone(timezone.utc)


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return round(ordered[lower] + (ordered[upper] - ordered[lower]) * fraction, 2)


def _stage_summary(values: list[float]) -> dict[str, float | int | None]:
    return {
        "support": len(values),
        "p50_minutes": _percentile(values, 0.50),
        "p75_minutes": _percentile(values, 0.75),
        "p90_minutes": _percentile(values, 0.90),
        "mean_minutes": round(sum(values) / len(values), 2) if values else None,
    }


def audit_operational_event_csv(content: bytes) -> dict[str, Any]:
    """Validate a delivery event CSV and return aggregate stage-support diagnostics."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise EventAuditInputError("CSV must be UTF-8 encoded.") from exc

    try:
        reader = csv.DictReader(io.StringIO(text, newline=""))
        headers = reader.fieldnames
    except csv.Error as exc:
        raise EventAuditInputError("CSV header could not be parsed.") from exc

    if not headers:
        raise EventAuditInputError("CSV must include a header row.")
    if len(headers) != len(set(headers)):
        raise EventAuditInputError("CSV contains duplicate column names.")

    missing_columns = sorted(set(REQUIRED_COLUMNS) - set(headers))
    if missing_columns:
        raise EventAuditInputError(
            "CSV is missing required columns: " + ", ".join(missing_columns)
        )
    unexpected_columns = sorted(set(headers) - set(REQUIRED_COLUMNS))
    if unexpected_columns:
        raise EventAuditInputError(
            "CSV contains unsupported columns. Remove fields outside the minimal event contract: "
            + ", ".join(unexpected_columns)
        )

    valid_rows = 0
    invalid_rows = 0
    duplicate_event_ids = 0
    duplicate_event_id_cross_order = 0
    future_or_clock_skewed_events = 0
    event_lags: list[float] = []
    event_counts: Counter[str] = Counter()
    # Track every non-empty ID occurrence before row validation. A malformed first
    # occurrence must not make a later reuse look unique.
    seen_event_ids: dict[str, str] = {}
    events_by_order: dict[str, dict[str, list[datetime]]] = defaultdict(
        lambda: defaultdict(list)
    )
    row_error_counts: Counter[str] = Counter()
    input_rows = 0

    def record_error(reasons: list[str]) -> None:
        nonlocal invalid_rows
        invalid_rows += 1
        row_error_counts.update(set(reasons))

    try:
        for row in reader:
            if not row or all(value in (None, "") for value in row.values()):
                continue
            input_rows += 1
            if input_rows > MAX_EVENT_ROWS:
                raise EventAuditInputError(
                    f"CSV exceeds the {MAX_EVENT_ROWS:,}-row limit."
                )

            reasons: list[str] = []
            if None in row:
                reasons.append("row_has_more_values_than_headers")

            values = {
                column: (row.get(column) or "").strip()
                for column in REQUIRED_COLUMNS
            }
            for column, value in values.items():
                if not value:
                    reasons.append(f"missing_{column}")

            for identifier in ("order_id", "event_id"):
                if len(values[identifier]) > 256:
                    reasons.append(f"{identifier}_exceeds_256_characters")
            for field in ("source_system", "schema_version"):
                if len(values[field]) > 128:
                    reasons.append(f"{field}_exceeds_128_characters")

            event_type = values["event_type"]
            if event_type and event_type not in ALLOWED_EVENT_TYPES:
                reasons.append("unsupported_event_type")

            event_time: datetime | None = None
            ingested_at: datetime | None = None
            if values["event_time"]:
                try:
                    event_time = _parse_timestamp(values["event_time"])
                except ValueError:
                    reasons.append("invalid_or_timezone_naive_event_time")
            if values["ingested_at"]:
                try:
                    ingested_at = _parse_timestamp(values["ingested_at"])
                except ValueError:
                    reasons.append("invalid_or_timezone_naive_ingested_at")

            event_id = values["event_id"]
            order_id = values["order_id"]
            if event_id:
                if event_id in seen_event_ids:
                    duplicate_event_ids += 1
                    if seen_event_ids[event_id] != order_id:
                        duplicate_event_id_cross_order += 1
                    reasons.append("duplicate_event_id")
                else:
                    seen_event_ids[event_id] = order_id

            if reasons:
                record_error(reasons)
                continue

            assert event_time is not None and ingested_at is not None
            lag_minutes = (ingested_at - event_time).total_seconds() / 60.0
            event_lags.append(lag_minutes)
            if lag_minutes < 0:
                future_or_clock_skewed_events += 1

            events_by_order[order_id][event_type].append(event_time)
            event_counts[event_type] += 1
            valid_rows += 1
    except csv.Error as exc:
        raise EventAuditInputError("CSV contains malformed quoting or delimiters.") from exc

    order_count = len(events_by_order)
    stage_values: dict[str, list[float]] = {name: [] for name in STAGE_PAIRS}
    stage_values["courier_wait"] = []
    chronology_violations = 0
    ambiguous_stage_orders: Counter[str] = Counter()
    complete_delivery_orders = 0
    cancelled_orders = 0
    delivered_and_cancelled_orders = 0
    delivered_orders = 0
    delivered_orders_missing_required_events = 0

    for by_type in events_by_order.values():
        is_delivered = "delivered" in by_type
        is_cancelled = "cancelled" in by_type
        if is_cancelled:
            cancelled_orders += 1
        if is_delivered:
            delivered_orders += 1
        if is_delivered and is_cancelled:
            delivered_and_cancelled_orders += 1
            chronology_violations += 1

        unique_times: dict[str, datetime] = {}
        for event_type, timestamps in by_type.items():
            if len(timestamps) == 1:
                unique_times[event_type] = timestamps[0]

        if is_delivered:
            if any(event not in unique_times for event in DELIVERED_REQUIRED_EVENTS):
                delivered_orders_missing_required_events += 1

        order_stage_values: dict[str, float] = {}
        for stage_name, (start_event, end_event) in STAGE_PAIRS.items():
            start = unique_times.get(start_event)
            end = unique_times.get(end_event)
            if start is None or end is None:
                if len(by_type.get(start_event, [])) > 1 or len(by_type.get(end_event, [])) > 1:
                    ambiguous_stage_orders[stage_name] += 1
                continue
            duration = (end - start).total_seconds() / 60.0
            if duration < 0:
                chronology_violations += 1
                continue
            order_stage_values[stage_name] = duration
            stage_values[stage_name].append(duration)

        arrival = unique_times.get("courier_arrived_restaurant")
        food_ready = unique_times.get("food_ready")
        picked_up = unique_times.get("order_picked_up")
        if arrival is not None and food_ready is not None and picked_up is not None:
            wait_start = max(arrival, food_ready)
            wait_minutes = (picked_up - wait_start).total_seconds() / 60.0
            if wait_minutes < 0:
                chronology_violations += 1
            else:
                order_stage_values["courier_wait"] = wait_minutes
                stage_values["courier_wait"].append(wait_minutes)

        primary_stages = (
            "order_to_assignment", "first_mile", "prep_elapsed_from_order",
            "courier_wait", "last_mile",
        )
        if all(stage in order_stage_values for stage in primary_stages):
            complete_delivery_orders += 1

    missing_event_by_order = {
        event_type: sum(
            1 for by_type in events_by_order.values() if event_type not in by_type
        )
        for event_type in (
            "order_created", "restaurant_accepted", "courier_assigned",
            "courier_arrived_restaurant", "food_ready", "order_picked_up", "delivered",
        )
    }

    if valid_rows == 0:
        quality_status = "blocked"
    elif (
        invalid_rows
        or chronology_violations
        or future_or_clock_skewed_events
        or delivered_orders_missing_required_events
    ):
        quality_status = "warnings"
    else:
        quality_status = "pass"

    return {
        "quality_status": quality_status,
        "training_readiness": "requires_event_semantics_signoff_and_slice_support",
        "privacy": {
            "raw_rows_persisted": False,
            "identifiers_returned": False,
            "processing": "in_memory_aggregate_only",
        },
        "input": {
            "rows_seen": input_rows,
            "valid_rows": valid_rows,
            "invalid_rows": invalid_rows,
            "distinct_orders": order_count,
        },
        "integrity": {
            "duplicate_event_ids": duplicate_event_ids,
            "duplicate_event_id_cross_order": duplicate_event_id_cross_order,
            "chronology_violations": chronology_violations,
            "future_or_clock_skewed_events": future_or_clock_skewed_events,
            "delivered_orders_missing_required_events": delivered_orders_missing_required_events,
            "row_error_counts": dict(sorted(row_error_counts.items())),
            "ingestion_lag_minutes": {
                "p50": _percentile(event_lags, 0.50),
                "p95": _percentile(event_lags, 0.95),
            },
            "event_counts": {name: event_counts.get(name, 0) for name in ALLOWED_EVENT_TYPES},
        },
        "order_lifecycle": {
            "delivered_orders": delivered_orders,
            "complete_stage_timelines": complete_delivery_orders,
            "cancelled_orders": cancelled_orders,
            "delivered_and_cancelled_orders": delivered_and_cancelled_orders,
            "orders_missing_event": missing_event_by_order,
            "ambiguous_stage_orders": {
                name: ambiguous_stage_orders.get(name, 0) for name in STAGE_PAIRS
            },
        },
        "stage_metrics": {
            name: _stage_summary(values) for name, values in stage_values.items()
        },
        "limitations": [
            "The audit checks structural and timestamp consistency, not the business meaning of each source event.",
            "The operator must approve event-to-stage mappings and timestamp semantics before stage training.",
            "Observed stage support is not evidence of representative coverage or production model readiness.",
            "No raw event row, order identifier, event identifier, courier identifier, or customer field is returned or persisted.",
        ],
    }
