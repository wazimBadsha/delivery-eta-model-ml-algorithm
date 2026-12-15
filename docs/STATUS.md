# Project Status

**Current state:** Phase 0 engineering foundation, public-data retrospective benchmark, and a local/container-runnable business showcase MVP are implemented. Phase 0 is **not closed**: the operator-data gate is open. The benchmark remains research evidence only; the showcase is not production ETA serving.

## Verified completed work

- Python 3.11+ package, CLI, dependency-light toolkit and unit tests.
- CSV profiling, timezone-aware chronological split helper, point-in-time availability guard, zone-hour baseline, fallback logic, ETA arithmetic and regression metrics.
- CI passed on Python 3.11 and 3.12, including unit/API tests, CLI checks, benchmark-summary packaging and Docker image build.
- Pinned public dataset downloaded on a hosted runner, byte checksum recorded and data-quality audit completed.
- Chronological zone/hour baseline vs LightGBM experiment completed.
- P75/P80 LightGBM quantile experiment completed with a disjoint later calibration window.
- Sanitized reports, data profile, metrics, slice diagnostics, feature importance and checksum committed under `reports/public_dataset_benchmark/`.
- A responsive showcase UI, illustrative stage calculator, read-only benchmark endpoint, read-only operational-event CSV audit, synthetic-only walkthrough, operator intake-manifest validator, and Docker packaging are implemented.


## MongoDB operational data foundation v1 (feature branch; CI pending)

The Atlas infrastructure is provisioned in the `delivery-eta-ml-project` project. The `delivery_eta` database contains seven empty collections: `source_systems`, `event_mappings`, `ingestion_runs`, `operational_events`, `dataset_snapshots`, `data_quality_reports` and `model_experiments`. Fourteen secondary query indexes were created. No operator/customer/courier event rows have been inserted and the existing `sample_mflix` sample database was not modified.

The feature branch `feat/mongodb-event-ingestion-v1` introduces the first application integration slice:

- Environment-backed MongoDB configuration, with lazy PyMongo import so the core analytical toolkit remains dependency-light.
- One reusable `MongoClient` per API process, startup ping and collection-scaffold check, and client close on shutdown.
- Idempotent metadata registration from the existing structurally validated operator intake manifest. Source schema registrations and approved canonical event mappings are immutable; conflicts require a new schema version.
- Explicit CLI command `register-intake-manifest` with an operator acknowledgement flag. This records metadata only; it does not upload the snapshot or independently verify the referenced approvals/checksum.
- Authenticated `POST /api/v1/events/ingest`, with a machine token, 1–500 event bound, strict minimal event envelope, aware source `event_time` and source `ingested_at`, canonical event mapping enforcement, aggregate ingestion-run counts and privacy-safe response.
- Deterministic source-scoped event identity stored as MongoDB `_id`. Same-content replays are duplicates; changed-content reuse is reported as a conflict and does not overwrite the original event. This guarantee relies on MongoDB's built-in unique `_id`, not the pre-existing non-unique secondary indexes.
- Unit/API tests for registry immutability, BSON date readback, cross-export mapping reuse, source/mapping gates, idempotency, content conflicts and API authentication/validation.

**Verification state:** implementation is on a feature branch and awaits GitHub Actions CI. No local test execution is claimed in this Chat Mode session because a local checkout/runtime was unavailable. No live Atlas application credential has been configured, no event data has been written and GitHub Actions secrets have not been set.

The Atlas cluster remains Free tier in AWS Mumbai. Existing Atlas database users have broad `atlasAdmin` privileges and are not suitable runtime identities. Create a dedicated database user with only `readWrite` on `delivery_eta` and rotate the credentials disclosed in chat before connecting the application. See [MongoDB Atlas configuration](operations/MONGODB_CONFIGURATION.md).

## Public dataset benchmark (research-only)

Dataset: `allenborochin/zomato_delivery_EDA`, file revision `f0dcc5c`, 38,964 source rows, SHA-256 `a76ed049cd698b189797b180ffce60dcdad7b45b99729cd171b5562ec585eb0c`.

After timestamp validation, 37,760 records were retained and 1,204 were excluded due to missing/invalid order timestamps. The chronological holdout contains 30,192 training and 7,568 test rows.

- City-type/hour median baseline: MAE 6.536 min; RMSE 8.236 min.
- LightGBM L1 baseline: MAE 6.069 min; RMSE 7.623 min; 7.15% lower MAE than the historical baseline.
- LightGBM point estimate coverage: 51.12%.
- P75 quantile prototype: adjusted aggregate coverage 76.33%; MAE 7.534 min.
- P80 quantile prototype: adjusted aggregate coverage 80.92%; MAE 8.264 min.

P75/P80 offsets are calibrated globally on a disjoint late training slice. Coverage varies by city-type/hour; the Semi-Urban cohort has only 34 test examples and is below nominal coverage. These results are not production compliance or customer-promise guarantees.

Evidence: [benchmark reports](../reports/public_dataset_benchmark/README.md), [city calibration experiment](../reports/public_dataset_benchmark/city_calibration_report.md), [benchmark workflow](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49108675563), and [latest CI run](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49114839831).

## Showcase boundary

The scenario API calculates operator-entered illustrative values for pre-checkout, after assignment and after pickup. It explicitly returns `model_status=not_connected`, `estimate_type=illustrative_scenario` and `customer_promise_eligible=false`. It does not load the trained benchmark models or connect to live order, courier, restaurant, GPS, route or dispatch systems.

The event CSV audit is a structural diagnostic only. It does not certify event semantics, representativeness, point-in-time feature availability or training readiness. Raw rows are processed in memory and the response is aggregate-only. The synthetic walkthrough is test/demo data and must never be treated as operator data or model evidence.

## Current blockers and open gates

1. No representative, access-controlled operator event export is currently present in the repository or verified as available.
2. The dedicated least-privilege Atlas application user has not been provisioned; the credentials disclosed in chat must be rotated. No application runtime has connected to Atlas using a restricted application identity.
3. GitHub Actions repository/environment secrets are not configured; the available GitHub connector cannot manage the Actions secrets API.
4. The manifest acknowledgement is not an authorization workflow. Data-owner, privacy, semantic and point-in-time approvals and referenced snapshot checksum/row count must be verified independently before registration or ingestion.
5. Event semantics still require operator sign-off, especially food-ready vs pickup-ready vs handover, reassignments, cancellations, customer-unavailable outcomes and batching.
6. Historical feature availability and event-time/ingestion-time provenance are not independently established for production inputs.
7. No raw snapshot transfer/verification, scalable bulk ingestion, per-source identity, point-in-time feature dataset, stage-specific model, model-backed serving, online feature store, live routing/GPS integration, shadow deployment, dispatch integration or cloud deployment exists.
8. No production calibration, customer compliance, conversion lift or Bengaluru-specific traffic validation exists.

## Next milestone — Operational Data Foundation v1

The next implementation gate is to obtain a representative, pseudonymised and access-controlled event export from one pilot operator, then:

1. Map source event types to the versioned lifecycle contract and agree exact stage semantics.
2. Run the read-only event audit and resolve structural, duplicate, chronology and support warnings.
3. Verify source event time, ingestion time, schema provenance, late-arrival and idempotency rules.
4. Establish privacy-safe immutable source snapshots outside Git.
5. Implement deterministic, point-in-time stage-dataset construction with feature-availability lineage.
6. Add leakage, temporal split, cancellation/censoring and reassignment regression checks.
7. Publish data-quality, stage-support and readiness evidence before any stage-model training.

**Exit criterion:** an operator-approved, reproducible dataset snapshot supports the agreed stage targets and prediction-time features with no unresolved critical leakage or lifecycle-semantic issues.

## Subsequent roadmap

- **Phase 1:** stage-wise zone/hour and linear baselines, LightGBM candidates, temporal slice evaluation, explainability, model packaging and local inference contract.
- **Phase 2:** routing adapter, event-driven post-order state, GPS freshness/reassignment handling, ETA revision/smoothing and shadow-mode observability.
- **Phase 3:** calibrated probabilistic outputs, segment support rules, percentile policy and auditable rollout/rollback.
- **Phase 4:** bounded spatial candidate generation, ETA/uncertainty scoring, dispatch/batching experiments and safe fallback.
- **Phase 5:** SLOs, alerts, model registry, retraining/promotion workflow, drift governance, cost/capacity review, privacy controls and multi-city rollout.

Do not skip gates because a calendar window has passed. Do not promote a model using synthetic data, public-data proxies or a global metric alone.
