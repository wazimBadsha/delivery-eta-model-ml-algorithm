# Phase 0 — Data Contract and Audit Rules

This document defines a first-pass validation contract. It does not claim that the repository currently has access to production delivery events. The operator must approve the semantics and source mappings before training labels are generated.

## 0. Operator export intake manifest

Before an operator snapshot is considered for audit or dataset construction, provide a UTF-8 JSON manifest and validate it with:

```bash
delivery-eta validate-intake-manifest /secure/path/operator-export-manifest.json
```

The provisional manifest contract is intentionally narrow:

- `manifest_version`: currently `1.0`.
- `export`: opaque operator/export/snapshot references, SHA-256 checksum, positive row count, timezone-aware source window and export timestamp, IANA source timezone, pseudonymisation declaration and explicit no-direct-identifiers attestation.
- `source_systems`: unique source-system names, schema versions, source column names for event identity/type/time/ingestion time, and references to idempotency and late-arrival policies.
- `event_mappings`: source-system/source-event to canonical event mapping, semantic definition, approving role, timezone-aware approval timestamp and opaque approval reference.
- `approvals`: opaque references for data-owner, privacy, semantic and point-in-time reviews.

The manifest must contain no direct customer/courier identifiers, contact details, addresses, raw event payloads, credentials or personally identifying approver names. Approval references must be opaque ticket/document identifiers, not copies of approval content.

The command validates only the manifest's structure and internal consistency. A `structurally_valid` result is **not** permission to upload/process the snapshot, proof that the declared privacy controls were independently verified, operator semantic sign-off, representativeness, point-in-time correctness, or training readiness. The operator must separately provide approvals and the data owner must verify the referenced immutable snapshot and checksum in its controlled storage environment. The validator never reads or uploads the data snapshot and emits error codes/counts rather than supplied values.

## 1. Source event envelope

Every ingested lifecycle event should expose these logical fields:

| Field | Requirement | Meaning |
|---|---|---|
| `event_id` | Required | Stable unique event identity for deduplication/idempotency |
| `event_type` | Required | Versioned lifecycle event name |
| `schema_version` | Required | Payload contract version |
| `event_time` | Required | Source event time with explicit timezone |
| `ingested_at` | Required | Platform ingestion time with explicit timezone |
| `order_id` | Required for order-scoped events | Stable pseudonymous order identity |
| `restaurant_id` | Conditional | Restaurant identity where applicable |
| `courier_id` | Conditional | Courier identity where applicable |
| `zone_id` | Conditional | Operational zone identity |
| `source_system` | Required | Producer/system identity |
| `payload` | Conditional | Validated event-specific fields, stored only in approved controlled systems |

Do not assume ingestion time equals event time. Preserve both to identify late-arriving records and reconstruct what was knowable at prediction time.

## 2. Lifecycle milestones

The current CSV audit vocabulary is intentionally limited to:

- `order_created`
- `restaurant_accepted`
- `courier_assigned`
- `courier_reassigned`
- `courier_arrived_restaurant`
- `food_ready`
- `order_picked_up`
- `delivered`
- `cancelled`

A production integration will likely need additional distinctions (such as customer handover, customer-unavailable, delivery-failed, courier-arrived-customer and GPS observations). Extend the contract only after agreeing source semantics.

The distinction between food-ready, pickup-ready and physical courier handover must be retained if the source systems expose them separately.

## 3. Target construction candidates

All durations use minutes and a documented pair of event timestamps.

| Target | Candidate interval | Notes |
|---|---|---|
| O2A | order created → courier assigned | Reassignment policy must be agreed |
| FM | courier assigned → courier arrived at restaurant | Courier-specific; unavailable pre-checkout |
| Prep elapsed | order created → food ready | Proxy elapsed time, not necessarily kitchen prep duration |
| Kitchen prep | restaurant accepted → food ready | Only valid if acceptance is the agreed preparation start |
| WT | max(0, max(courier arrival, food ready) → pickup) | Residual courier wait; validate with business owner |
| LM | order picked up → delivered/handover | Batched-route and handover semantics must be agreed |

The total promise composition remains:

`ETA = max(O2A + FM, Prep elapsed) + LM`

The equivalent additive form is `O2A + FM + WT + LM` only when WT is computed as the residual wait under the agreed event semantics. Do not add Prep separately on top of O2A + FM + WT.

**Critical distinction:** order-created → food-ready is not automatically the kitchen preparation duration. The audit can report elapsed intervals, but cannot certify business meaning.

## 4. Prediction audit record

For every displayed or shadow prediction, retain a privacy-safe audit record with:

- `prediction_id`, approved pseudonymous order reference and prediction surface;
- prediction timestamp and order state;
- model version, feature schema/version and immutable feature snapshot reference;
- predicted stage durations and final ETA;
- selected percentile and policy version when probabilistic;
- route provider/version and fallback status;
- feature freshness summary and inference latency;
- later actual milestones and final delivery outcome.

Do not log raw customer addresses or full GPS trajectories in the prediction audit record.

## 5. Point-in-time correctness

1. A pre-checkout example cannot include the eventual assigned courier, actual GPS path or pickup status.
2. A post-order prediction can use only GPS observations ingested/available by that prediction time.
3. Reassignment invalidates courier-specific features from the previous courier.
4. Rolling restaurant stress and zone supply features must be computed from events available at the prediction time.
5. Source event time and ingestion time must both be retained; late-event and clock-skew policies must be explicit.
6. Training rows must be reproducible from a versioned source snapshot and feature-logic version.
7. Missing, duplicate, repeated and out-of-order lifecycle events must be surfaced, not silently coerced into labels.
8. Delivered, cancelled and censored orders must be treated explicitly; never silently discard them without recording selection policy.

## 6. Audit output and limitations

`delivery-eta profile` reports aggregate data quality without exposing raw row values. The event CSV audit enforces a narrow schema, explicit timezone offsets, bounded row/byte limits and aggregate-only diagnostics. It reports duplicate IDs, cross-order collisions, timestamp lag, lifecycle completeness, chronology and stage support.

A `pass` means the selected structural/lifecycle checks found no warnings under this provisional contract. It does not prove representativeness, point-in-time feature correctness, business-semantic approval or training readiness. Training readiness always remains gated on operator sign-off and supported cohorts.

The exact duplicate checker is O(n) in memory. For larger files, use an approved scalable ingestion process with idempotent storage and bounded resource use.
