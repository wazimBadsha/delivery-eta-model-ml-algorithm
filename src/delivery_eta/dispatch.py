"""Deterministic courier assignment and bounded multi-order batching optimization."""
from __future__ import annotations

from itertools import permutations
from typing import Any, Mapping, Sequence

from .live_operations import HaversineRouter, RoutingProvider


def assign_couriers(orders: Sequence[Mapping[str, Any]], couriers: Sequence[Mapping[str, Any]],
                    now_minutes: float, router: RoutingProvider | None = None,
                    max_food_freshness_minutes: float = 15.0) -> dict[str, Any]:
    """Greedy deterministic assignment; availability includes return-to-delivery travel when supplied."""
    router = router or HaversineRouter()
    available = {str(c["courier_id"]): dict(c) for c in couriers if c.get("available", True)}
    assignments, unassigned = [], []
    pending = sorted(orders, key=lambda row: (-float(row.get("priority", 0)), str(row["order_id"])))
    for order in pending:
        best = None
        for courier_id, courier in sorted(available.items()):
            if int(courier.get("capacity", 1)) <= 0:
                continue
            origin = (float(courier["latitude"]), float(courier["longitude"]))
            restaurant = (float(order["restaurant_latitude"]), float(order["restaurant_longitude"]))
            travel = router.route_minutes(origin, restaurant)
            arrival = max(now_minutes, float(courier.get("available_at_minutes", now_minutes))) + travel
            ready = float(order["prep_ready_at_minutes"])
            pickup = max(arrival, ready)
            food_freshness = max(0.0, pickup - ready)
            if food_freshness > max_food_freshness_minutes:
                continue
            score = (pickup, travel, courier_id)
            if best is None or score < best[0]:
                best = (score, courier_id, travel, arrival, pickup, food_freshness)
        if best is None:
            unassigned.append(str(order["order_id"]))
            continue
        _, courier_id, travel, arrival, pickup, freshness = best
        assignments.append({"order_id": str(order["order_id"]), "courier_id": courier_id,
                            "courier_to_pickup_minutes": round(travel, 2),
                            "courier_arrival_at_minutes": round(arrival, 2),
                            "pickup_at_minutes": round(pickup, 2),
                            "food_freshness_wait_minutes": round(freshness, 2)})
        courier = available[courier_id]
        courier["capacity"] = int(courier.get("capacity", 1)) - 1
        delivery_minutes = float(order.get("predicted_last_mile_minutes", 0))
        if delivery_minutes < 0:
            raise ValueError("predicted_last_mile_minutes must be non-negative.")
        courier["available_at_minutes"] = pickup + delivery_minutes
        if "customer_latitude" in order and "customer_longitude" in order:
            courier["latitude"] = float(order["customer_latitude"])
            courier["longitude"] = float(order["customer_longitude"])
        else:
            courier["latitude"] = float(order["restaurant_latitude"])
            courier["longitude"] = float(order["restaurant_longitude"])
    return {"assignments": assignments, "unassigned_order_ids": unassigned,
            "assignment_count": len(assignments)}


def optimize_order_batch(courier: Mapping[str, Any], orders: Sequence[Mapping[str, Any]],
                         router: RoutingProvider | None = None,
                         max_extra_detour_minutes: float = 8.0,
                         max_freshness_minutes: float = 35.0,
                         max_bundle_size: int = 3) -> dict[str, Any]:
    """Exhaustively optimize a small candidate bundle (2–3 orders) with pickup precedence."""
    if not 2 <= len(orders) <= max_bundle_size or max_bundle_size > 3:
        raise ValueError("batch optimizer accepts two or three orders per candidate.")
    router = router or HaversineRouter()
    start = (float(courier["latitude"]), float(courier["longitude"]))
    labels = []
    coordinates = {}
    baseline = {}
    for index, order in enumerate(orders):
        key = str(index)
        pickup_label, drop_label = f"{key}_pick", f"{key}_drop"
        pickup = (float(order["restaurant_latitude"]), float(order["restaurant_longitude"]))
        drop = (float(order["customer_latitude"]), float(order["customer_longitude"]))
        coordinates[pickup_label], coordinates[drop_label] = pickup, drop
        labels.extend((pickup_label, drop_label))
        baseline[key] = router.route_minutes(start, pickup) + router.route_minutes(pickup, drop)

    best = None
    for sequence in permutations(labels):
        seen_pickups, pickup_times, delivery_times = set(), {}, {}
        point, elapsed = start, 0.0
        valid = True
        for label in sequence:
            key, action = label.split("_", 1)
            if action == "drop" and key not in seen_pickups:
                valid = False
                break
            elapsed += router.route_minutes(point, coordinates[label])
            point = coordinates[label]
            if action == "pick":
                seen_pickups.add(key)
                pickup_times[key] = elapsed
            else:
                delivery_times[key] = elapsed
        if not valid:
            continue
        detours = {key: max(0.0, delivery_times[key] - baseline[key]) for key in baseline}
        freshness = {key: delivery_times[key] - pickup_times[key] for key in baseline}
        max_detour = max(detours.values())
        max_freshness = max(freshness.values())
        sla_ok = all(delivery_times[str(index)] <= float(order.get("sla_deadline_minutes", 60.0))
                     for index, order in enumerate(orders))
        score = (max_detour, elapsed, sequence)
        if best is None or score < best[0]:
            best = (score, sequence, pickup_times, delivery_times, detours, freshness,
                    elapsed, max_detour, max_freshness, sla_ok)
    if best is None:
        return {"feasible": False, "reason": "no_pickup_before_dropoff_route"}
    _, sequence, pickups, deliveries, detours, freshness, elapsed, max_detour, max_freshness, sla_ok = best
    feasible = (max_detour <= max_extra_detour_minutes
                and max_freshness <= max_freshness_minutes and sla_ok)
    return {"feasible": feasible, "reason": "accepted" if feasible else "batch_constraints_failed",
            "route": list(sequence), "pickup_times_minutes": pickups,
            "delivery_times_minutes": deliveries, "detour_minutes": detours,
            "freshness_minutes": freshness, "max_extra_detour_minutes": round(max_detour, 2),
            "max_freshness_minutes": round(max_freshness, 2), "sla_compliant": sla_ok,
            "unbatched_route_minutes": round(sum(baseline.values()), 2),
            "batched_route_minutes": round(elapsed, 2),
            "batch_size": len(orders)}


def optimize_two_order_batch(courier: Mapping[str, Any], first: Mapping[str, Any],
                             second: Mapping[str, Any], router: RoutingProvider | None = None,
                             max_extra_detour_minutes: float = 8.0,
                             max_freshness_minutes: float = 35.0,
                             sla_deadline_minutes: float = 60.0) -> dict[str, Any]:
    first_order = dict(first)
    second_order = dict(second)
    first_order.setdefault("sla_deadline_minutes", sla_deadline_minutes)
    second_order.setdefault("sla_deadline_minutes", sla_deadline_minutes)
    return optimize_order_batch(courier, [first_order, second_order], router,
                                max_extra_detour_minutes, max_freshness_minutes, 2)
