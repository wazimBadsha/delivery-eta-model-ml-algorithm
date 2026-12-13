# Phase 0 — Data Contract and Audit Rules

This document defines the first-pass validation contract. It does not claim that the repository currently has access to production delivery events.

## 1. Source event envelope

Every ingested lifecycle event should expose the following logical fields. The exact transport representation is implementation-specific and must be agreed with each producer.

| Field | Requirement | Meaning |
|---|---|---|
| `event_id` | Required | Stable unique event identity for deduplication/idempotency |
| `event_type` | Required | Versioned lifecycle event name |
| `schema_version` | Required | Payload contract version |
| `occurred_at` | Required | Source event time with explicit timezone |
| `ingested_at` | Required | Platform ingestion time with explicit timezone |
| `order_id` | Required for order-scoped events | Stable order identifier |
| `restaurant_id` | Conditional | Restaurant identity where applicable |
| `courier_id` | Conditional | Courier identity where applicable |
| `zone_id` | Conditional | Operational zone identity |
| `source` | Required | Producer/system identity |
| `payload` | Required | Event-specific validated payload |

Do not assume ingestion time equals event time. Preserve both to identify late-arriving records and reconstruct what was knowable at prediction time.

## 2. Lifecycle milestones

The following names are provisional semantic milestones. Product and operations owners must approve the exact timestamp semantics before training labels are generated.

- `order_placed`
- `restaurant_confirmed`
- `courier_assigned`
- `courier_reassigned`
- `courier_arrived_at_restaurant`
- `food_ready`
- `order_picked_up`
- `courier_arrived_at_customer`
- `order_delivered`
- `order_cancelled`
- `delivery_failed`
- `courier_location_observed`

The distinction between food-ready, pickup-ready and physical courier handover must be retained if the source systems expose them separately.

## 3. Target construction

All durations must use one time unit and a documented pair of event timestamps.

| Target | Candidate interval | Notes |
|---|---|---|
| O2A | order placed → courier assigned | Reassignment requires explicit policy |
| FM | courier assigned → courier arrived at restaurant | Courier-specific; unavailable pre-checkout |
| Prep | agreed preparation start → food ready | Confirm the start event with restaurant operations |
| WT | `max(0, Prep - (O2A + FM))` | Residual wait under the parallel-stage formulation |
| LM | order picked up → customer handover/delivery | Batched route requires route-aware semantics |

The total promise is `max(O2A + FM, Prep) + LM`, equivalently `O2A + FM + WT + LM` when WT is computed as above. Do not add Prep separately to the additive form.

## 4. Prediction audit record

For each displayed or shadow prediction, retain a privacy-safe audit record with:

- `prediction_id`, `order_id` or approved pseudonymous reference, `prediction_surface`;
- prediction timestamp and order state;
- model version, feature schema/version and immutable feature snapshot reference;
- predicted stage durations and final ETA;
- selected percentile and policy version when probabilistic;
- route provider/version and fallback status;
- feature freshness summary and inference latency;
- later actual milestones and final delivery outcome.

Do not log raw customer addresses or full GPS trajectories in the prediction audit record.

## 5. Point-in-time correctness rules

1. A pre-checkout example cannot include the eventual assigned courier, actual GPS path or pickup status.
2. A post-order prediction can use only GPS observations ingested/available by that prediction time.
3. Reassignment invalidates courier-specific features from the previous courier.
4. Rolling restaurant stress and zone supply features must be computed from events available at the prediction time.
5. Source event time and ingestion time must both be retained; late event policy must be explicit.
6. Training rows must be reproducible from a versioned source snapshot and feature logic version.

## 6. Audit output and limitations

`delivery-eta profile` reports row/column counts, missingness, numeric summaries, optional duplicate counts, timestamp validity and target validity. It deliberately avoids printing raw row values. A passing CSV profile is not proof of point-in-time correctness; feature lineage and source event availability must still be established.

The exact duplicate checker is O(n) in the number of rows in memory. For very large files, run `--skip-duplicate-check` or move duplicate checks into a scalable data processing engine.
