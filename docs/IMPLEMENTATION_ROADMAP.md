## Verified implementation snapshot — 16 December 2026

This snapshot supersedes the original "Initial repository state" as a description of the repository's current state. The historical planning assumptions below are retained as the original plan, not as a current progress report.

### Current delivery state (verified against `main`)

| Workstream | Evidence-backed state | Not yet demonstrated |
|---|---|---|
| Repository bootstrap | Python package/CLI, tests, CI for Python 3.11/3.12, Docker build | Production deployment/operations |
| Public-data research | Pinned public dataset audit, temporal holdout, zone-hour baseline, total-time LightGBM and P75/P80 experiments, reports | Stage-wise operator-valid labels or production generalisation |
| Showcase | UI, illustrative stage arithmetic, benchmark endpoint, read-only CSV audit, synthetic walkthrough | Model-backed inference, live events/GPS/routing |
| Event audit | Versioned narrow CSV contract, timezone checks, duplicate/cross-order detection, lifecycle warnings, aggregate-only report, tests | Operator-approved semantics, real-data representativeness |
| Phase 0 data foundation | Engineering scaffold, provisional contract, intake-manifest validator, MongoDB lifecycle ingestion and manifest-bound local snapshot audit with aggregate evidence persistence | Representative operator export, independently verified approvals, a real snapshot-audit result, event semantic sign-off, point-in-time feature lineage and leakage-verified stage datasets |
| Phase 1 stage modelling | Retrospective total-time research baseline exists | O2A/FM/Prep/WT/LM training datasets and separate stage models |
| Phase 2 real-time routing | Design only | Routing adapter, GPS/event ingestion, state machine, online features, shadow inference |
| Phase 3 probabilistic production | P75/P80 research experiment only | Production calibration, segment support gates, promise policy and monitoring |
| Phase 4 dispatch | Design only | Assignment/batching optimization and controlled experiments |
| Phase 5 production hardening | CI/container foundation only | Registry, retraining/promotion, SLOs, drift, privacy operations and rollout controls |

### Phase gates and progress interpretation

- **Bootstrap/research milestone:** completed and evidenced.
- **Business showcase MVP:** implemented and present on `main`; illustrative only.
- **Phase 0 overall:** **in progress / blocked at operator-data gate**. The repository now contains a bounded, manifest-bound snapshot verifier and optional aggregate-only audit evidence persistence, but no genuine operator snapshot has been supplied or audited. It is incorrect to mark Phase 0 fully complete merely because repository bootstrap, MongoDB integration and public-data benchmarking are implemented.
- **Phase 1:** **not started for the intended stage-wise operator-data models**. The total-time LightGBM experiment is a research prototype, not completion of stage-wise ETA modelling.
- **Phases 2–5:** design/planned; no production implementation evidenced on `main`.

No percentage-complete figure is published because the roadmap has no weighted, measurable task denominator. Report completed deliverables and open acceptance gates instead.

### Source-of-truth rule

For current progress, use merged code on `main`, tests and CI evidence, benchmark artifacts, and explicit phase acceptance criteria. Open PRs and feature branches are not delivered work. A PR marked conflicted is not evidence of missing functionality until its changed paths are compared with `main`. Synthetic fixtures and public retrospective data are never counted as operator data.

---

# Delivery ETA Model — Implementation Roadmap

**Status:** Living implementation roadmap — verified snapshot dated 16 December 2026; historical planning baseline retained below.  
**Repository:** https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm  
**Initial repository state:** Empty repository; no application code, training data, model artifacts, CI pipeline or deployment environment was present when this roadmap was created.  
**Planning horizon:** Approximately 28 weeks for the first complete progression, followed by continuous hardening. This is an indicative sequencing estimate drawn from the research plan, not a delivery commitment. Actual dates depend on data access, team capacity, deployment constraints and integration ownership.

---

## 1. Executive direction

Build a reliable, explainable and production-oriented delivery ETA system in controlled increments:

1. Establish trustworthy event data and offline evaluation.
2. Deliver a strong, decomposed gradient-boosted baseline.
3. Add route-aware and real-time post-order predictions.
4. Move from point estimates to calibrated probabilistic ETAs.
5. Integrate ETA uncertainty into dispatch and batching decisions.
6. Harden, monitor and expand the system across cities and operating conditions.

The core product outcome is a credible delivery promise across two different customer moments:

- **Pre-checkout ETA:** estimate before an order is placed, when the courier is not yet known and only restaurant, order, zone, temporal and supply signals are available.
- **Post-order ETA:** re-estimate after checkout as assignment, courier, restaurant, GPS and route information becomes available.

These are related prediction surfaces, not one interchangeable model invocation. A model must never depend on features that do not exist at the time the prediction is requested.

## 2. Product and modeling objective

An ETA is both a customer trust promise and a demand/conversion input. Underestimation creates late deliveries and support load; overestimation can suppress conversion. A national average can hide poor performance for a city, zone, meal period or weather cohort.

The system must optimize a balanced set of outcomes:

- Typical prediction error.
- Directional bias and delivery-promise compliance.
- Calibration by city and operational micro-segment.
- Stability of customer-visible ETA revisions.
- Operational usefulness for dispatch.
- Inference latency and infrastructure cost.

Accuracy alone is not the release criterion.

### 2.1 Correct stage decomposition

The fundamental formulation is:

**ETA = max(O2A + FM, Prep Time) + LM**

Where:

- **O2A — Order to Assignment:** order placement to courier assignment.
- **FM — First Mile:** assigned courier travel to the restaurant.
- **Prep Time:** order placement/confirmation to food readiness, measured using the agreed event definition.
- **WT — Wait Time:** residual courier wait after arrival, calculated as max(0, Prep Time - (O2A + FM)).
- **LM — Last Mile:** restaurant departure to customer handover, including route and handover friction.

The equivalent additive form is:

**ETA = O2A + FM + WT + LM**

These formulations reconcile only when WT is the residual above. Do not add Prep Time as another independent leg on top of O2A + FM + WT. Doing so double-counts work that occurs in parallel.

The event definitions and timestamps must be finalized in Phase 0, especially whether restaurant-ready means preparation complete, pickup-ready or courier handover.

### 2.2 Separate prediction surfaces

| Surface | Available signals | Important exclusions |
|---|---|---|
| Pre-checkout | Restaurant, basket/item mix, restaurant history/stress, zone supply-demand, time, day, weather/traffic where available, historical and cached route signals | Assigned courier identity, live courier GPS for this order, actual pickup progress |
| Post-order | All relevant order-stage features plus assigned courier, current order state, GPS trajectory, restaurant status, route progress and reassignment/batching events | Stale features from a previous courier or a previous order state |

The pre-checkout estimator should use zone-level supply and first-mile distributions. The post-order estimator can progressively replace aggregate estimates with order-specific observations.

## 3. Scope boundaries and non-goals

### First release scope

- A reproducible offline training and evaluation workflow.
- Timestamped event and prediction contracts.
- Stage-wise prediction for O2A, FM, WT/Prep and LM.
- A zone-hour historical baseline, interpretable linear baseline and LightGBM candidate.
- Temporal validation and slice-based evaluation.
- A documented inference contract with explicit fallbacks.
- A controlled shadow deployment path before customer exposure.

### Deliberately deferred

- Transformer or attention architectures before the feature and baseline system is proven.
- Graph structure learning before the network has sufficient dense spatial interaction data.
- Full mixed-integer dispatch optimization in the initial model release.
- Paid real-time traffic data before an open-data/routing baseline demonstrates a measurable gap.
- Claims of production accuracy before representative operational data has been acquired and evaluated.

Public datasets can validate the pipeline and model-development approach. They are not a substitute for production GPS, assignment, restaurant-ready, dispatch and cancellation data.

## 4. Target architecture

The architecture will evolve by phase. Do not deploy every component at once.

### 4.1 Logical data and prediction flow

1. **Operational producers:** ordering, restaurant operations, courier/dispatch, GPS and delivery lifecycle.
2. **Event backbone:** durable ordered events with stable IDs, event time, ingestion time and schema version.
3. **Stream processing:** rolling restaurant stress, zone supply-demand, courier speed and route-progress features.
4. **Online feature store:** low-latency, point-in-time-aware feature retrieval for inference.
5. **Offline store:** versioned training and evaluation data with reproducible snapshots.
6. **Routing adapter:** OSRM/OpenStreetMap or an approved routing provider; cache frequent origin/destination pairs and expose a deterministic fallback.
7. **Training pipeline:** dataset construction, validation, stage models, evaluation and artifact packaging.
8. **Model registry/artifact store:** immutable model versions, feature schema, training window and metrics.
9. **ETA prediction service:** surface-aware inference, stage composition, uncertainty/percentile policy and fallbacks.
10. **Observability:** prediction logs, model/feature drift, calibration, compliance, latency, revision smoothness and cost.

### 4.2 Proposed deployment progression

| Stage | Runtime architecture |
|---|---|
| Offline baseline | Versioned files/warehouse extract, Python training workflow, reproducible evaluation |
| Initial serving | Stateless inference API, model artifact loading, cached/static features, explicit fallback response |
| Real-time | Event broker, stream processor, online feature store, order state machine and event-driven inference |
| Probabilistic | Distribution parameters returned by model; policy layer selects customer percentile by segment |
| Dispatch-aware | H3 candidate generation, ETA/uncertainty scoring, assignment policy and geo-based experiments |

Kafka, Flink/Spark, Redis, OSRM and a model-serving framework are reference options from the research. Final technology choices require a Phase 0 review of data sources, hosting, expected throughput, operational expertise and cost. Do not add infrastructure solely because it appears in a reference architecture.

## 5. Phased implementation roadmap

Phases intentionally overlap where the data contracts and evaluation foundation allow parallel work. A later phase cannot pass its gate simply because its calendar window has arrived.

### Phase 0 — Repository bootstrap and data foundation

**Indicative window:** Weeks 1–4  
**Priority:** Critical path

**Objective:** Establish the problem contract, event semantics, reliable training data and evaluation controls before optimizing a model.

**Workstreams**

1. Repository and engineering baseline
   - Define the language/runtime and package structure after data and deployment constraints are inspected.
   - Add formatting, linting, type checks, unit-test conventions and CI.
   - Add configuration and secrets-management conventions.
   - Add a data/artifact policy: no raw customer addresses, raw GPS exports, secrets or large datasets committed to Git by default.
   - Establish environment reproducibility and dependency pinning.

2. Business and event definitions
   - Agree the exact start/end event for each of O2A, FM, Prep Time, WT and LM.
   - Define cancellation, reassignment, failed delivery, customer-unavailable and batching semantics.
   - Version event schemas and define required/optional fields.
   - Preserve both source event time and ingestion time; define late and duplicate event handling.
   - Record the ETA shown to a customer, prediction timestamp, model version and feature snapshot identifier.

3. Training-data foundation
   - Profile data completeness, timestamp order, duplicates, missingness, outliers and coordinate validity.
   - Build point-in-time-correct examples so a training row only contains information available at its prediction timestamp.
   - Detect target leakage from post-order features in pre-checkout training.
   - Separate delivered, cancelled and otherwise censored orders; document selection bias rather than silently dropping it.
   - Define temporal train/validation/test windows.

4. Evaluation baseline
   - Publish a zone-hour historical median baseline.
   - Create slice definitions for city, zone, hour/meal period, distance, weather, traffic, restaurant tenure, order complexity and multi-delivery status.
   - Define metric calculations and a repeatable evaluation report.

**Deliverables**

- Event/data contract document and versioned schemas.
- Data quality and leakage audit.
- Reproducible dataset-building pipeline.
- Temporal split definition and evaluation harness.
- Zone-hour baseline and initial metric report.
- CI and repository conventions.

**Acceptance gate**

- Stage timestamp definitions are unambiguous and testable.
- Dataset rows can be reconstructed from an immutable source snapshot.
- No future information leaks into a prediction row.
- Duplicate, out-of-order and missing lifecycle events have documented handling.
- Temporal evaluation is reproducible.
- Baseline and per-segment metrics are published, even if data quality is not yet adequate for promotion.

**Exit decision:** If representative stage timestamps or operational features are unavailable, continue with a clearly labeled public-data prototype and do not describe it as production-ready.

### Phase 1 — Offline baseline ETA models

**Indicative window:** Weeks 3–8  
**Depends on:** Phase 0 event definitions and a usable training dataset

**Objective:** Prove that a decomposed tabular model beats simple historical and linear baselines on future time periods.

**Workstreams**

1. Build a baseline ladder:
   - Zone-hour historical median.
   - Linear regression using distance and available temporal/environmental signals.
   - LightGBM stage models as the primary tabular candidate.
   - XGBoost or CatBoost as controlled challengers only when they add useful evidence.

2. Train stage-wise models:
   - O2A using zone supply-demand, time and historical assignment behavior.
   - FM using route/distance, zone, time and available supply/courier features.
   - Prep Time using restaurant, order composition, kitchen stress and temporal features.
   - LM using route/distance, zone, time, vehicle and available delivery context.
   - Derive WT and total ETA with the agreed parallel-stage formulation.

3. Engineer feature families:
   - Geospatial: Haversine, route distance/time when available, origin/destination cells and circuity.
   - Temporal: hour, day, weekend, holiday/festival and meal peak.
   - Restaurant/order: type, item count/variety, item complexity and recent kitchen stress.
   - Supply/courier: zone supply-demand, courier availability, vehicle and experience where available.
   - Environmental: weather and traffic, including interaction features.

4. Handle high-cardinality and cold-start entities:
   - Start with robust categorical handling.
   - Introduce entity embeddings only when data volume and evaluation justify them.
   - Use hierarchical fallback: restaurant → restaurant type/zone → city; zone → neighboring/market aggregate; courier → vehicle/zone aggregate.

5. Add route baseline:
   - Evaluate OSRM against available observed trips for the launch geography.
   - Cache common routes.
   - retain Haversine plus historical zone-speed fallback if the routing dependency fails.

**Deliverables**

- Reproducible baseline training jobs.
- Stage-wise model artifacts and feature lists.
- Temporal validation report comparing all baseline candidates.
- Explainability report and feature sanity checks.
- Inference contract and a local/API prediction path.
- Cold-start and route-service fallback behavior.

**Acceptance gate**

- LightGBM or the selected challenger beats the zone-hour baseline on the agreed temporal holdout.
- Improvement is not isolated to the aggregate metric; key city/zone/time slices are inspected.
- Prediction components are non-negative and mathematically reconcile to total ETA.
- Pre-checkout inference excludes unavailable courier-specific features.
- Model artifact, preprocessing, feature schema and evaluation report are versioned together.
- Routing failure does not make ETA inference unavailable.

**Exit decision:** Promote only a model with demonstrated temporal improvement and acceptable slice behavior. Do not select a model solely from a random split or a single leaderboard score.

### Phase 2 — Routing-aware real-time post-order ETA

**Indicative window:** Weeks 7–14  
**Depends on:** Phase 0 event contracts and Phase 1 baseline serving contract

**Objective:** Convert a one-time estimate into an event-driven post-order prediction that responds to actual progress without creating misleading ETA jumps.

**Workstreams**

1. Event ingestion and online features
   - Ingest order lifecycle, restaurant progress, assignment/reassignment and GPS events.
   - Compute rolling restaurant stress and zone supply-demand.
   - Smooth noisy GPS observations before deriving speed and cumulative distance.
   - Apply event-time windows and late-event handling.
   - Use an online store only for features that need low-latency serving.

2. Post-order state machine
   - Model explicit lifecycle states such as ordered, assigned, picked up, on the way, arrived and delivered.
   - Trigger prediction on material lifecycle events and on controlled refresh intervals.
   - Use state-specific features and models.
   - Reset or recompute first-mile state after courier reassignment.
   - Replace first-mile assumptions with route progress after pickup.
   - Treat batched deliveries as a route sequence, not a direct origin-to-customer trip.

3. ETA update policy
   - Keep raw model prediction separate from the customer-visible ETA.
   - Add hysteresis and minimum revision intervals for small fluctuations.
   - Track revision count, maximum upward revision and inaccurate bump rate.
   - Do not smooth away genuine deterioration or suppress material delay notifications.
   - Preserve prediction history for audit and model evaluation.

4. Fault tolerance
   - Routing unavailable → Haversine plus historical zone-speed fallback.
   - Online features unavailable → versioned safe defaults and baseline model.
   - GPS noisy/stale → last trustworthy position plus uncertainty/freshness marker.
   - Unknown/cold-start entity → hierarchical fallback.
   - Duplicate/out-of-order events → idempotent state updates.

5. Shadow deployment
   - Compute live predictions without displaying them or changing dispatch.
   - Compare new output with the current displayed ETA and actual delivery outcome.
   - Verify latency, feature freshness, calibration proxies and bump behavior.
   - Maintain traceable model and feature versions for each prediction.

**Deliverables**

- Post-order state machine and event consumers.
- Online feature definitions and freshness rules.
- Routing adapter with caching and fallback.
- Prediction refresh and smoothing policy.
- Shadow-mode dashboards and incident/fallback runbooks.

**Acceptance gate**

- Event replay produces deterministic state transitions.
- Repeated events do not double-apply state changes.
- Stale courier data cannot leak across reassignment.
- p95/p99 inference latency meets the agreed service objective.
- Shadow predictions improve or maintain agreed metrics without unacceptable segment regressions.
- Inaccurate bump rate and ETA revision behavior are measured and reviewed.

**Exit decision:** No customer-visible rollout until shadow evaluation, fallback tests and operational ownership are approved.

### Phase 3 — Probabilistic ETA and segment calibration

**Indicative window:** Weeks 12–20  
**Depends on:** Stable Phase 1/2 data, point predictions and shadow logging

**Objective:** Predict a delivery-time distribution and choose a customer promise percentile through policy, rather than retraining a point model for every compliance target.

**Workstreams**

1. Establish a distribution baseline
   - Compare lognormal and Gamma fit on strictly positive delivery times.
   - Evaluate fit by city, time slot, distance and relevant operational cohorts.
   - Keep a point-model baseline for a fair comparison.

2. Train probabilistic model
   - Predict distribution parameters for the agreed target.
   - Use Negative Log-Likelihood as the training objective.
   - Guard against invalid scale parameters, NaNs and variance inflation.
   - Apply empirically justified sigma bounds and gradient handling; record the rationale and sensitivity tests.
   - Compare the single lognormal model with a Gamma alternative and more complex mixtures only when justified.

3. Calibration and percentile policy
   - Evaluate calibration curves and Probability Integral Transform plots.
   - Measure empirical coverage for P50, P75, P80 and P90.
   - Build percentile-selection policy by micro-segment.
   - Keep distribution training separate from the business policy that selects the displayed percentile.
   - Monitor the Difference of Means / signed bias alongside compliance.

4. Rollout controls
   - Run shadow predictions and compare the full compliance-versus-bias curve.
   - Use reverse shadow/counterfactual logging after promotion to continue evaluating alternatives.
   - Version percentile policy independently from model parameters.

**Deliverables**

- Probabilistic training and evaluation pipeline.
- Distribution fit and calibration report.
- Segment-level percentile policy and versioning.
- NLL, calibration, coverage, CRPS where implemented, and bias dashboards.
- Shadow comparison and rollout recommendation.

**Acceptance gate**

- Distribution outputs are positive, finite and numerically stable.
- Calibration is checked globally and by city/time cohort.
- Chosen percentiles achieve their intended empirical coverage within an agreed tolerance on holdout and shadow data.
- No segment is promoted based only on global calibration.
- The probabilistic model improves the compliance-versus-overprediction trade-off at the target operating points.
- Percentile-policy changes are auditable and reversible.

**Exit decision:** Customer-visible percentile selection is enabled only for segments with enough evidence; sparse cohorts retain a conservative hierarchical fallback.

### Phase 4 — ETA-aware dispatch integration

**Indicative window:** Weeks 18–28  
**Depends on:** Stable stage predictions, useful uncertainty estimates and dispatch integration access

**Objective:** Use ETA and uncertainty as decision inputs to improve courier assignment and batching, without optimizing the customer promise in isolation.

**Workstreams**

1. Candidate generation
   - Use H3 or another spatial index to find eligible nearby couriers.
   - Identify nearby open orders and plausible batching opportunities.
   - Apply hard feasibility constraints before scoring.

2. Candidate scoring
   - Estimate O2A, FM, Prep Time/WT and LM for each order-courier pair.
   - Include courier acceptance probability when data supports it.
   - Include route/batching cost and uncertainty.
   - Penalize assignments that look efficient on average but have unacceptable tail risk.

3. Assignment policy
   - Start with a transparent greedy or beam-search baseline.
   - Add a bounded holdback rule only when expected batch or supply improvement exceeds its delay cost.
   - Record candidate set, score components, decision and outcome for evaluation.
   - Keep a safe existing-dispatch fallback.

4. Experimentation
   - Evaluate marketplace changes with geo-based randomization or switchback designs where operational spillover exists.
   - Avoid relying solely on user-level A/B tests when treatment and control share the same finite courier fleet.
   - Track delivery outcomes, courier utilization, acceptance, cancellations and customer experience together.

**Deliverables**

- Spatial candidate generation.
- Order-courier ETA scoring.
- Baseline assignment/batching policy.
- Decision audit logs and safe fallback.
- Experiment design and operational impact report.

**Acceptance gate**

- Candidate generation is bounded and operationally feasible.
- Dispatch decisions are reproducible from logged inputs and policy version.
- ETA quality does not deteriorate beyond agreed guardrails.
- Geo/switchback evaluation demonstrates benefit without unacceptable marketplace side effects.
- Rollback to the existing dispatch policy is tested.

**Exit decision:** Keep advanced mixed-integer optimization and graph-based dispatch deferred until measured volume and complexity justify them.

### Phase 5 — Production hardening, expansion and continuous improvement

**Indicative window:** Ongoing after the first live rollout

**Objective:** Maintain reliable performance across seasons, cities, changing supply, new restaurants and operational incidents.

**Workstreams**

- Monitor feature freshness, schema drift, prediction drift and actual error by slice.
- Monitor calibration, compliance, signed bias, bump rate, revisions, latency and cost per 1,000 predictions.
- Schedule retraining and define evidence-based drift-triggered retraining thresholds.
- Run data quality and model evaluation gates before artifact promotion.
- Use hierarchical fallback for new cities, zones, restaurants and couriers.
- Keep model, preprocessing, feature schema, route data version and percentile policy traceable.
- Review GPS/address retention and access controls.
- Perform load, resilience, failover and disaster-recovery testing.
- Expand geography only after local road coverage, data completeness and calibration are proven.
- Add graph models or deeper architectures only when a measurable residual problem remains.

**Deliverables**

- SLOs, dashboards, alerts and on-call runbooks.
- Model registry and retraining/promotion workflow.
- Drift and calibration governance.
- Cost and capacity report.
- City/zone launch checklist.
- Periodic model and privacy review.

**Acceptance gate**

- All live predictions are traceable to model, feature and policy versions.
- Alert thresholds and operational owners are documented.
- Fallback and rollback paths are exercised.
- New-city promotion requires local temporal evaluation and calibration evidence.
- Cost, latency and model quality remain inside agreed operational limits.

## 6. Data contract and logging requirements

### 6.1 Minimum event envelope

Every operational event should carry, as applicable:

- Event ID and event type.
- Schema version.
- Order ID and relevant restaurant/courier/zone identifiers.
- Source event timestamp and ingestion timestamp.
- Producer/source identifier.
- Idempotency key or stable event identity.
- Relevant state transition and validated payload.
- Location fields only where operationally required and with access/retention controls.

GPS events additionally require observation time, coordinate accuracy/freshness and a consistent coordinate reference. Do not treat a low-quality or stale ping as a trustworthy location update.

### 6.2 Required lifecycle events

At minimum, define and instrument:

- Order placed.
- Restaurant accepted/confirmed.
- Courier assigned.
- Courier reassigned.
- Courier arrived at restaurant.
- Food ready / pickup-ready.
- Order picked up.
- Courier arrived at customer.
- Delivered / handover completed.
- Cancelled, failed or customer unavailable.
- Courier GPS observation.

The canonical timestamps and business meaning of each event must be agreed with the operations owner.

### 6.3 Prediction audit record

For every prediction, log:

- Order/reference identifier and prediction surface.
- Order state and prediction timestamp.
- Raw predicted stage values and composed total.
- Distribution parameters and selected percentile when probabilistic.
- Customer-visible ETA and policy version.
- Model version, feature schema/version and feature snapshot identifier.
- Route provider/route version and fallback reason.
- Feature freshness and inference latency.
- Later actual stage outcomes and delivery outcome.

This log is essential for measuring the model that was actually shown, rather than evaluating an offline prediction that was never used.

### 6.4 Point-in-time correctness

Training data must reconstruct the information available at the historical prediction timestamp. For example:

- Cart predictions cannot use the eventual assigned courier.
- A last-mile prediction cannot use GPS pings received after that prediction.
- Restaurant stress must be calculated from events available at that time.
- Reassignments must not leak previous-courier features into a new assignment.
- Late-arriving events must be handled using documented event-time rules.

## 7. Feature strategy

| Feature family | Candidate signals | Primary use |
|---|---|---|
| Geospatial | Haversine distance, OSRM route distance/time, origin/destination H3 cells, bearing, circuity | First mile and last mile |
| Temporal | Hour, weekday, weekend, meal peak, holiday/festival | All stages |
| Restaurant/order | Restaurant category, item count/variety, item complexity, order size, rolling orders placed/prepared | Prep and wait |
| Courier/supply | Zone availability, supply-demand gap, courier rating/experience/vehicle, distance to available courier | Assignment and first mile |
| Real-time/environment | Weather, traffic, GPS speed, cumulative distance, restaurant state, recent zone completion rate | Post-order refresh |
| Interaction | Weather × traffic, distance × batching, hour × restaurant stress, courier × distance | Non-linear effects |

Use only features available at each prediction surface. High-cardinality restaurant, zone and city entities require cold-start fallbacks. Avoid one-hot expansion without evidence that it generalizes.

## 8. Evaluation and release scorecard

No phase should be promoted using one aggregate regression metric alone.

### 8.1 Offline prediction metrics

- **MAE:** typical absolute error in minutes.
- **RMSE:** emphasizes large misses.
- **MAPE:** use cautiously when actual times can be small.
- **Signed error / Difference of Means:** reveals systematic over- or under-prediction.
- **Quantile loss:** evaluates a specific quantile prediction.
- **NLL:** evaluates probabilistic distribution fit.
- **CRPS:** distributional forecast quality when implemented.
- **Coverage/calibration:** whether predicted percentile or interval matches observed frequency.

All metrics must be computed on temporal holdout data and reported by important slices.

### 8.2 Customer and operational metrics

- Delivery compliance by city/zone/time micro-segment.
- Difference of Means by micro-segment.
- Inaccurate ETA bump rate.
- ETA revisions per order and maximum upward revision.
- Share of orders whose ETA increases after courier departure.
- Cart conversion by displayed ETA bucket.
- Post-order cancellation and customer-care contact rate.
- Severe-delay refund/cost rate.
- Courier utilization, acceptance and batching efficiency.

Compliance should be defined explicitly, including the use of any buffer. A target tolerance such as ±0.5 percentage points by micro-segment is a candidate operating objective from the research, not an assumed business commitment.

### 8.3 Online service metrics

- Prediction API availability and error rate.
- p50/p95/p99 inference latency.
- Feature freshness and missing-feature rate.
- Routing cache hit rate and fallback frequency.
- Event lag, duplicate rate and state-replay correctness.
- Cost per 1,000 predictions and cost by geography.

## 9. Reliability, privacy and security requirements

- Do not put raw GPS streams, exact customer addresses, production exports, credentials or model binaries in Git by default.
- Minimize location retention; derive H3/zone features where exact coordinates are not necessary.
- Restrict access to raw location data and audit access.
- Separate offline training permissions from online serving permissions.
- Validate all API and event payloads; reject invalid timestamps, coordinates and identifiers.
- Use idempotent event processing and deterministic state transitions.
- Define timeouts, bounded retries and circuit breakers for routing and online feature stores.
- Every external dependency must have a safe fallback.
- Store model artifacts in a controlled artifact store and promote immutable versions.
- Log model and feature versions without logging sensitive payloads unnecessarily.

## 10. Repository structure proposal

The repository is currently empty. The following is a target organization, not a claim about existing files. Final names and framework-specific structure will be confirmed in Phase 0.

- README.md — project purpose, status and contributor entry point.
- docs/IMPLEMENTATION_ROADMAP.md — this roadmap.
- docs/architecture/ — system context, data flow and state-machine decisions.
- docs/data/ — event schemas, feature definitions and data quality rules.
- docs/adr/ — architecture decision records.
- src/ — production code, separated by domain/service responsibility.
- tests/ — unit, contract, integration and replay tests.
- configs/ — non-secret configuration examples.
- notebooks/ — exploratory analysis only; production logic must move into tested modules.
- scripts/ — reproducible data and model workflow entry points.
- .github/workflows/ — CI and safe validation automation.

Raw datasets and generated model artifacts should live in approved external storage or a deliberate Git LFS/artifact strategy, not be committed casually.

## 11. Initial execution backlog

The first implementation work should be executed in this order:

1. Confirm intended prediction use case, launch geography and stakeholder owners.
2. Inventory available datasets and operational event sources; record access and licensing constraints.
3. Define lifecycle event semantics and the target timestamp for every stage.
4. Profile a representative dataset and publish a data quality report.
5. Agree temporal train/validation/test boundaries and slice definitions.
6. Establish repository tooling, tests, CI, config and artifact policy.
7. Build the data preparation and zone-hour baseline pipeline.
8. Add point-in-time correctness tests and leakage checks.
9. Build a linear baseline and LightGBM stage models.
10. Publish a reproducible baseline report before selecting a serving or streaming architecture.

Do not begin by training a complex neural network on an unverified CSV. Data correctness and the evaluation harness are the first engineering deliverables.

## 12. Key risks and mitigations

| Risk | Why it matters | Mitigation |
|---|---|---|
| Missing operational timestamps | Stage targets cannot be learned reliably | Audit data first; publish data gaps; do not fabricate stage labels |
| Selection bias | Delivered orders omit cancelled/censored outcomes and reflect prior dispatch policy | Log shown ETA, candidate assignments and cancellation reasons; document bias and use sensitivity analysis |
| Temporal leakage | Inflated offline performance will fail in production | Point-in-time datasets, temporal holdout and automated leakage tests |
| Spatial/seasonal drift | New roads, weather, festivals and supply patterns alter travel behavior | Slice/drift monitoring, local calibration and retraining gates |
| Cold-start entities | New restaurants/zones/couriers have sparse history | Hierarchical fallback and minimum-support thresholds |
| GPS noise/staleness | Unstable speed and ETA estimates | Accuracy/freshness checks, smoothing and stale-data fallback |
| Marketplace spillover | User-level experiments can affect shared courier supply | Geo-based or switchback experiments for dispatch/promise changes |
| Routing dependency/cost | External routing can add latency, cost and failure modes | Cache, self-host/approved provider review and Haversine fallback |
| Overly conservative ETA | High compliance can reduce conversion | Optimize compliance jointly with Difference of Means and conversion guardrails |
| ETA volatility | Frequent jumps damage trust | Revision policy, bump monitoring and transparent handling of genuine delays |

## 13. Decisions to make during Phase 0

These are open decisions, not assumptions:

1. **Launch geography:** which city/zone is the first representative operating environment?
2. **Data availability:** are order, restaurant, assignment, GPS and handover events accessible, or is the first milestone a public-data prototype?
3. **Prediction contract:** which customer surfaces and refresh triggers are in the first release?
4. **Business target:** what compliance definition, buffer and conversion guardrails should be used?
5. **Serving environment:** cloud/provider, expected request volume, latency target and availability objective?
6. **Routing:** self-hosted OSRM or commercial provider; what map refresh and traffic data are available?
7. **Operational ownership:** who owns event quality, restaurant readiness, dispatch integration and model promotion?
8. **Privacy/retention:** approved retention and access policy for courier GPS and customer location data?

## 14. Research basis

This roadmap follows the supplied Delivery ETA Model deep research report. The principal technical references are:

1. Uber, *DeepETA: How Uber Predicts Arrival Times Using Deep Learning* — https://www.uber.com/cr/en/blog/deepeta-how-uber-predicts-arrival-times
2. Uber AI, *DeepETA: A Deep Learning Architecture for ETA Prediction* — https://arxiv.org/abs/2206.02127
3. Swiggy Bytes, *Solving Regional Consistency of Delivery ETA with a Deep Probabilistic Framework* — https://medium.com/swiggy-bytes/solving-regional-consistency-of-delivery-eta-with-a-deep-probabilistic-framework-8d82d6abdf41
4. Swiggy Bytes, *How ML Powers — When is my order coming? — Part II* — https://bytes.swiggy.com/how-ml-powers-when-is-my-order-coming-part-ii-eae83575e3a9
5. DoorDash, *Improving ETAs with Multi-Task Models, Deep Learning, and Probabilistic Forecasts* — https://arxiv.org/abs/2105.15008
6. DoorDash, *Using Gamma Distribution to Improve Long-Tail Event Predictions* — https://arxiv.org/abs/2107.03930
7. Garg et al., *Food Delivery Time Prediction in Indian Cities Using Machine Learning Models* — https://arxiv.org/abs/2503.15177
8. Hugging Face, *Zomato Delivery Operations — EDA & Dataset* — https://huggingface.co/datasets/Vraj14/zomato_delivery_EDA
9. Uber, *H3: Uber's Hexagonal Hierarchical Spatial Index* — https://www.uber.com/ca/en/blog/h3
10. GSL-QR, *Delivery Time Prediction Using Large-Scale Graph Structure Learning Based on Quantile Regression* — https://arxiv.org/abs/2304.01027

Public datasets and published benchmark scores in the research report are starting points for experimentation, not guarantees of performance on a new launch geography.

---

## 15. Definition of project success

The project is successful when the ETA shown to a customer is traceable, well-calibrated for its operating segment, stable enough to be trusted, responsive to real operational changes and economical to serve. The dispatch system should also be able to consume ETA uncertainty without compromising marketplace health.

The correct sequence is deliberate: **data foundation → decomposed baseline → real-time routing-aware ETA → calibrated probabilistic ETA → dispatch integration → continuous hardening.**
