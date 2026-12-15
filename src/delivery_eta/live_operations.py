"""Idempotent event reduction, GPS freshness checks, routing adapters and live ETA updates."""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Protocol

LIFECYCLE = {"order_created", "restaurant_accepted", "courier_assigned",
             "courier_arrived_restaurant", "food_ready", "order_picked_up",
             "delivered", "cancelled", "courier_reassigned"}
MILESTONE_ORDER = ["order_created", "restaurant_accepted", "courier_assigned",
                   "courier_arrived_restaurant", "food_ready", "order_picked_up", "delivered"]


def _utc(value: Any) -> datetime:
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamps must be timezone-aware.")
    return parsed.astimezone(timezone.utc)


def _identity(source: str, event_id: str) -> str:
    return hashlib.sha256(json.dumps([source.casefold(), event_id], separators=(",", ":")).encode()).hexdigest()


@dataclass
class EventLedger:
    """In-memory reference ledger; production deployments must inject durable persistence."""

    events: dict[str, dict[str, Any]] = field(default_factory=dict)

    def ingest(self, source_system: str, event: Mapping[str, Any]) -> dict[str, Any]:
        event_id = str(event.get("event_id", "")).strip()
        order_id = str(event.get("order_id", "")).strip()
        event_type = str(event.get("event_type", "")).strip()
        if not source_system or not event_id or not order_id or event_type not in LIFECYCLE:
            raise ValueError("event identity, source, order and an approved lifecycle type are required.")
        event_time = _utc(event.get("event_time"))
        ingested_at = _utc(event.get("ingested_at"))
        canonical = {"source_system": source_system, "event_id": event_id, "order_id": order_id,
                     "event_type": event_type, "event_time": event_time.isoformat(),
                     "ingested_at": ingested_at.isoformat()}
        key = _identity(source_system, event_id)
        digest = hashlib.sha256(json.dumps(canonical, sort_keys=True).encode()).hexdigest()
        existing = self.events.get(key)
        if existing:
            if existing["digest"] != digest:
                raise ValueError("event identity reused with changed content.")
            return {"status": "duplicate", "event_key": key}
        self.events[key] = {"event_key": key, "digest": digest, **canonical}
        return {"status": "inserted", "event_key": key}

    def timeline(self, order_id: str) -> list[dict[str, Any]]:
        rows = [row for row in self.events.values() if row["order_id"] == order_id]
        return sorted(rows, key=lambda row: (_utc(row["event_time"]), row["event_key"]))


def reduce_order_state(events: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Reduce a possibly out-of-order event list using event-time ordering and transition guards."""
    ordered = sorted(events, key=lambda row: (_utc(row["event_time"]), str(row.get("event_id", ""))))
    seen: dict[str, datetime] = {}
    for row in ordered:
        kind = str(row.get("event_type", ""))
        at = _utc(row.get("event_time"))
        if kind not in LIFECYCLE:
            raise ValueError("unsupported lifecycle event.")
        if kind in seen and kind not in {"courier_reassigned", "courier_assigned"}:
            raise ValueError(f"duplicate lifecycle milestone: {kind}.")
        seen[kind] = at
    if "cancelled" in seen and "delivered" in seen:
        raise ValueError("an order cannot be both cancelled and delivered.")
    if "order_created" not in seen:
        raise ValueError("order_created is required before lifecycle transitions.")
    prerequisites = {
        "restaurant_accepted": ("order_created",),
        "courier_assigned": ("order_created",),
        "courier_reassigned": ("courier_assigned",),
        "courier_arrived_restaurant": ("courier_assigned",),
        "food_ready": ("restaurant_accepted",),
        "order_picked_up": ("courier_arrived_restaurant", "food_ready"),
        "delivered": ("order_picked_up",),
    }
    for kind, dependencies in prerequisites.items():
        if kind in seen:
            missing = [dependency for dependency in dependencies if dependency not in seen]
            if missing:
                raise ValueError(f"{kind} missing prerequisite lifecycle milestones.")
            if any(seen[kind] < seen[dependency] for dependency in dependencies):
                raise ValueError(f"{kind} precedes a prerequisite lifecycle milestone.")
    if "cancelled" in seen and "delivered" not in seen:
        state = "cancelled"
    elif "delivered" in seen:
        state = "delivered"
    elif "order_picked_up" in seen:
        state = "en_route"
    elif "courier_arrived_restaurant" in seen:
        state = "courier_at_restaurant"
    elif "food_ready" in seen:
        state = "food_ready"
    elif "courier_assigned" in seen:
        state = "courier_assigned"
    elif "restaurant_accepted" in seen:
        state = "restaurant_accepted"
    else:
        state = "created"
    return {"state": state, "event_count": len(ordered),
            "last_event_time": ordered[-1]["event_time"] if ordered else None}


def validate_gps(latitude: float, longitude: float, recorded_at: Any, now: Any,
                 max_age_seconds: int = 120) -> dict[str, Any]:
    if (isinstance(latitude, bool) or isinstance(longitude, bool)
            or not isinstance(latitude, (int, float)) or not isinstance(longitude, (int, float))):
        raise ValueError("GPS coordinates must be numeric.")
    if not math.isfinite(latitude) or not math.isfinite(longitude):
        raise ValueError("GPS coordinates must be finite.")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("GPS coordinate is out of range.")
    if max_age_seconds < 1:
        raise ValueError("max_age_seconds must be positive.")
    age = (_utc(now) - _utc(recorded_at)).total_seconds()
    if age < -30:
        raise ValueError("GPS timestamp is too far in the future.")
    return {"latitude": float(latitude), "longitude": float(longitude),
            "age_seconds": max(0.0, age), "stale": age > max_age_seconds}


def haversine_km(origin: tuple[float, float], destination: tuple[float, float]) -> float:
    for lat, lon in (origin, destination):
        if not math.isfinite(lat) or not math.isfinite(lon) or not -90 <= lat <= 90 or not -180 <= lon <= 180:
            raise ValueError("coordinates out of range.")
    radius = 6371.0088
    lat1, lat2 = math.radians(origin[0]), math.radians(destination[0])
    dlat = lat2 - lat1
    dlon = math.radians(destination[1] - origin[1])
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return radius * 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a)))


class RoutingProvider(Protocol):
    def route_minutes(self, origin: tuple[float, float], destination: tuple[float, float]) -> float: ...


@dataclass(frozen=True)
class HaversineRouter:
    average_speed_kmh: float = 22.0
    road_detour_factor: float = 1.35

    def route_minutes(self, origin: tuple[float, float], destination: tuple[float, float]) -> float:
        if self.average_speed_kmh <= 0 or self.road_detour_factor < 1:
            raise ValueError("routing fallback parameters are invalid.")
        return haversine_km(origin, destination) * self.road_detour_factor / self.average_speed_kmh * 60


def compose_remaining_eta(stage_minutes: Mapping[str, float], current_state: str) -> float:
    """Compose remaining time under O2A + max(FM, Prep) + WT + LM.

    Stage estimates are *remaining* durations at the supplied lifecycle state.
    O2A is order creation to restaurant acceptance; FM is acceptance to courier
    arrival (including assignment delay); Prep is acceptance to food readiness.
    """
    required = {
        "order_created": ("O2A", "FM", "Prep", "WT", "LM"),
        "restaurant_accepted": ("FM", "Prep", "WT", "LM"),
        "courier_assigned": ("FM", "Prep", "WT", "LM"),
        "courier_arrived_restaurant": ("Prep", "WT", "LM"),
        "food_ready": ("FM", "WT", "LM"),
        "order_picked_up": ("LM",),
        "en_route": ("LM",),
    }
    if current_state not in required:
        raise ValueError("unsupported current lifecycle state.")
    missing = set(required[current_state]) - set(stage_minutes)
    if missing:
        raise ValueError("missing remaining stage predictions: " + ",".join(sorted(missing)))
    selected = {}
    for key in required[current_state]:
        value = stage_minutes[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise ValueError(f"stage prediction {key} must be finite and non-negative.")
        selected[key] = float(value)
    if current_state == "order_created":
        return selected["O2A"] + max(selected["FM"], selected["Prep"]) + selected["WT"] + selected["LM"]
    if current_state in {"restaurant_accepted", "courier_assigned"}:
        return max(selected["FM"], selected["Prep"]) + selected["WT"] + selected["LM"]
    if current_state == "courier_arrived_restaurant":
        return selected["Prep"] + selected["WT"] + selected["LM"]
    if current_state == "food_ready":
        return selected["FM"] + selected["WT"] + selected["LM"]
    return selected["LM"]


def dynamic_eta_update(
    stage_minutes: Mapping[str, float],
    current_state: str,
    now: Any,
    gps: Mapping[str, Any] | None = None,
    *,
    restaurant_coordinates: tuple[float, float] | None = None,
    customer_coordinates: tuple[float, float] | None = None,
    router: RoutingProvider | None = None,
    max_gps_age_seconds: int = 120,
) -> dict[str, Any]:
    """Recompute remaining ETA; use a fresh courier GPS fix to refresh the active route leg.

    GPS payload fields are latitude, longitude and recorded_at. Coordinates are never
    returned in the result. Stale/invalid fixes leave the model stage estimates intact.
    """
    remaining_stages = dict(stage_minutes)
    gps_used = False
    gps_age_seconds = None
    route_minutes = None
    if gps is not None:
        try:
            fix = validate_gps(
                gps.get("latitude"),
                gps.get("longitude"),
                gps.get("recorded_at"),
                now,
                max_age_seconds=max_gps_age_seconds,
            )
        except (TypeError, ValueError):
            fix = None
        if fix is not None:
            gps_age_seconds = round(fix["age_seconds"], 2)
            if not fix["stale"]:
                destination = None
                target_stage = None
                if current_state in {"restaurant_accepted", "courier_assigned", "food_ready"}:
                    destination = restaurant_coordinates
                    target_stage = "FM"
                elif current_state in {"order_picked_up", "en_route"}:
                    destination = customer_coordinates
                    target_stage = "LM"
                if destination is not None and target_stage in remaining_stages:
                    active_router = router or HaversineRouter()
                    route_minutes = active_router.route_minutes(
                        (fix["latitude"], fix["longitude"]),
                        (float(destination[0]), float(destination[1])),
                    )
                    if not math.isfinite(route_minutes) or route_minutes < 0:
                        raise ValueError("routing provider returned an invalid duration.")
                    remaining_stages[target_stage] = route_minutes
                    gps_used = True
    remaining = compose_remaining_eta(remaining_stages, current_state)
    eta_at = _utc(now) + timedelta(minutes=remaining)
    return {
        "remaining_minutes": round(remaining, 2),
        "eta_at": eta_at.isoformat(),
        "current_state": current_state,
        "gps_used": gps_used,
        "gps_age_seconds": gps_age_seconds,
        "route_minutes_from_gps": round(route_minutes, 2) if route_minutes is not None else None,
        "estimate_status": "dynamic_stage_composition_not_customer_promise",
    }
