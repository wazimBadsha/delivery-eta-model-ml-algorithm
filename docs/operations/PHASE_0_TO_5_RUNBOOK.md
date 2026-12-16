# Delivery ETA platform: Phase 0–5 engineering runbook

This repository contains an auditable offline-to-online platform foundation. The implementation is deliberately separated from operator authorization, actual customer/courier data, provider credentials and production rollout.

## Phase 0 — secure onboarding

### Synthetic contract smoke test

Generate a deterministic dataset that follows the exact manifest and snapshot audit path:

```bash
delivery-eta-onboard --output-dir /tmp/delivery-eta-synthetic --orders 12
```

The command emits a manifest, CSV and aggregate audit result. The source is marked `SYNTHETIC_ONLY`; its approval references are intentionally non-approvals. The output must never be registered as a real operator snapshot or used to claim training readiness.

### Real operator snapshot

Obtain the exact pseudonymised export and immutable manifest from an approved operator channel. Independently verify the four approval references (data owner, privacy, event semantics and point-in-time availability), confirm the export contains no direct identifiers, and confirm retention/access restrictions.

```bash
delivery-eta validate-intake-manifest /secure/operator/manifest.json
delivery-eta register-intake-manifest /secure/operator/manifest.json --confirm-operator-approvals
delivery-eta audit-intake-snapshot /secure/operator/manifest.json /secure/operator/events.csv \
  --confirm-operator-approvals --record-in-mongodb \
  --output /secure/audit/operator-snapshot-report.json
```

The command flag is an operator acknowledgement, not an approval service. The snapshot auditor verifies exact bytes, row count, allowed columns, source/schema mappings, approved event mappings, time window and lifecycle consistency. Only aggregate evidence can be recorded in Atlas; raw rows are not uploaded. A passing audit does not establish representativeness or model readiness.

### Atlas least privilege

The Terraform stack under `terraform/atlas` provisions a custom role with `FIND`, `INSERT`, and `UPDATE` scoped to the seven application collections plus `LIST_COLLECTIONS` on the application database, then binds that role to a cluster-scoped runtime user. The password is a Terraform ephemeral input consumed by the provider's write-only field.

Do not put the password in a .tfvars file. Set Atlas API credentials and `TF_VAR_runtime_password` through a secret manager. Use a remote, encrypted Terraform state backend in any shared environment. Apply and rotate only with an authorized Atlas Project Owner / Database Access Admin identity. The old administrator credentials are not changed by this stack.

Runtime configuration accepts either `MONGODB_URI` / `DELIVERY_ETA_INGESTION_TOKEN` or their corresponding `_FILE` mounts. Secret files must be regular files with 0600-or-stricter permissions. Set `DELIVERY_ETA_REQUIRE_MONGODB=true` in environments where database availability is mandatory. The app fails fast when required settings are missing or invalid.

## Phase 1 — point-in-time stage datasets and models

Input JSON must contain:
- `snapshot_sha256`: the checksum of the verified source snapshot.
- `orders`: one order row per order with `order_id`, `created_at`, `features`, and a matching `feature_available_at` timestamp for every feature.
- `events`: canonical lifecycle events with `order_id`, `event_type`, timezone-aware `event_time`, and timezone-aware `ingested_at`. Operator-approved training requires `ingested_at` on every lifecycle event and an `order_created` event for every order.
- `data_classification`: `synthetic_contract_only` or `operator_approved`. For operator data, include at least four distinct, independently verified opaque approval references.

Train, evaluate and write all five stage regressors:

```bash
delivery-eta-train /secure/datasets/point-in-time.json \
  --validation-start 2026-10-20T00:00:00+00:00 \
  --test-start 2026-10-27T00:00:00+00:00 \
  --model-version stage-v1 \
  --artifact artifacts/models/stage-v1.json \
  --report artifacts/reports/stage-v1.json
```

Each stage is trained separately with a ridge regression model. A stage prediction time is based on when its trigger event became available (`max(event_time, ingested_at))); WT becomes predictable only after both courier arrival and food-ready events are available. Features are filtered against this availability time. Target durations use source `event_time`, while each label's availability uses the target event's `max(event_time, ingested_at)`. Training labels must be available by `validation_start`; validation labels must be available by `test_start`. Labels already known at prediction time and labels arriving after the relevant fit cutoff are embargoed and reported as excluded support. Synthetic fixtures without `ingested_at` use `event_time` as a zero-latency test proxy; operator-approved training cannot use that fallback. Metrics include MAE, RMSE, MAPE and signed bias on train, validation and test. The artifact is bound to the source snapshot SHA-256. Runtime loading performs a bounded single read and rejects duplicate JSON keys, non-finite constants, invalid lineage metadata, inconsistent feature partitions/scaling metadata and malformed coefficient vectors before serving starts.

The end-to-end total composes to `O2A + max(FM, Prep) + WT + LM`, where O2A is order creation to restaurant acceptance, FM is acceptance to courier arrival (including assignment delay), Prep is acceptance to food-ready, WT is wait after both arrival and ready until pickup, and LM is pickup to delivery. A model loaded by `DELIVERY_ETA_MODEL_BUNDLE_PATH` enables `POST /api/v1/eta/predict`. The response is a model point estimate, not a calibrated customer promise. `/readyz` returns ready only when a model bundle is loaded and any required database is connected.

The training report also exposes delivered/cancelled/non-terminal snapshot coverage, event rows outside the order extract and per-stage label support; cancelled orders are excluded from stage training and selection bias must be reviewed. Contradictory delivered-and-cancelled terminal states are rejected.

Synthetic training is useful for exercising interfaces and CI only. It is never eligible for production promotion. The model registry rejects promotion unless the registered release evidence explicitly records operator-approved data, verified snapshot lineage, verified calibration, operational sign-off and at least four independent approval references. These fields are a release-contract gate, not an approval workflow; their evidence must be verified independently.

## Phase 2 — live lifecycle, GPS and routing

The authenticated `POST /api/v1/events/ingest` endpoint persists approved source-mapped events through the Mongo event store with deterministic event identity. The live-operation reference module covers event-time ordering for late arrivals, state reduction, coordinate bounds, GPS staleness, a routing-provider protocol and a deterministic Haversine fallback.

The current GPS ledger and default routing fallback are reference/contract components. They do not subscribe to a real courier telemetry provider or replace a production route-time API. Production deployments must connect the adapter to a durable, source-authorized telemetry store, enforce per-source identity, and wire a routing provider with timeout, retry and circuit-breaker policy. A Haversine route is a degraded fallback, not a traffic-aware route estimate.

## Phase 3 — uncertainty and promise policy

`probabilistic.py` supports residual quantile calibration on a disjoint calibration sample, pinball loss, empirical coverage, calibration error and quantile monotonicity. The promise-window policy requires a P50 lower bound, a calibrated quantile at or above the requested on-time SLA, a minimum calibration sample and a bounded upper-window padding. It never substitutes a lower quantile when the requested SLA quantile is unavailable. The model serving endpoint keeps `customer_promise_eligible=false` until a calibrated model and operator-approved SLA policy are explicitly connected.

## Phase 4 — assignment and batching

`dispatch.py` supplies a deterministic greedy courier assignment baseline and a bounded exhaustive candidate optimizer for two- or three-order bundles. It evaluates pickup precedence, per-order detour, freshness and SLA constraints. The deterministic fallback can be compared with unbatched route-time baselines in scenario tests.

This is an offline candidate optimizer, not a production fleet optimizer. Real deployment requires current courier availability, capacity/shift state, reliable restaurant readiness, route matrices, live traffic and calibrated per-order ETA uncertainty. Candidate generation must remain spatially bounded as order volume grows.

## Phase 5 — serving, registry, monitoring and operations

The FastAPI app exposes liveness (`/healthz`), model/database readiness (`/readyz`) and model inference (`POST /api/v1/eta/predict`). The existing Docker image remains the portable app package.

`FileModelRegistry` stores version, artifact SHA-256 and source-snapshot lineage, promotion history and rollback state using atomic file replacement. It is a single-host reference registry; multi-replica production requires a transactional shared registry and immutable object storage.

`monitoring.py` calculates PSI, request error rate, p95 latency, ETA MAE and a retraining decision. `resilience.py` provides reusable retry/backoff and circuit-breaker primitives. They are not connected to a hosted alerting service or scheduler in this repository. Retraining triggers must be reviewed before training and promotion.

## Operational go-live gate

Before exposing customer ETAs or dispatch decisions, require all of the following: approved and representative operator snapshots; verified semantic and point-in-time lineage; stage-specific minimum support; held-out and segment-level model evaluation; independent quantile calibration; agreed SLA/promise policy; shadow deployment; routing/GPS source authorization; access control and secret rotation; monitoring/alert routing; rollback drills; privacy/retention review; cost/capacity review; and explicit operational sign-off.
