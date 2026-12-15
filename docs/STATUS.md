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


## MongoDB operational data foundation v1 (PR #12; merged and CI verified)

PR #12 is merged into `main` as `e300a6402257fbc3097f2ced5cf72d037e2f1242`. Its post-merge GitHub Actions run passed on Python 3.11 and 3.12. The Atlas project `delivery-eta-ml-project` contains the `delivery_eta` database and seven application collections: `source_systems`, `event_mappings`, `ingestion_runs`, `operational_events`, `dataset_snapshots`, `data_quality_reports` and `model_experiments`. The database currently has 22 indexes (7 built-in `_id_` indexes plus 15 secondary indexes) and **zero documents**. No operator/customer/courier event rows have been inserted; existing `sample_mflix` data was not modified.

The merged application integration provides:

- Environment-backed MongoDB configuration, with lazy PyMongo import so the analytical toolkit remains dependency-light.
- One reusable `MongoClient` per API process, startup ping and required collection-scaffold check, and client close on shutdown.
- Idempotent source/schema and approved event-mapping registration from the validated intake manifest.
- Explicit `register-intake-manifest` CLI command. This records metadata only; it does not upload the snapshot or independently verify approval references/checksum.
- Authenticated `POST /api/v1/events/ingest`, bounded 1–500 minimal event envelopes, approved mapping enforcement and aggregate ingestion-run counts.
- Source event time and ingestion time preserved separately and normalized to UTC.
- Deterministic source-scoped event identity in MongoDB `_id`; identical replay is a duplicate, changed-content reuse is a conflict and does not overwrite the original.
- Unit/API/CLI tests covering metadata immutability, re-registration, BSON datetime readback, source/mapping gates, replay handling, content conflicts and API authentication/validation.

**Verified evidence:** [PR #12](https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm/pull/12) merged. [Post-merge CI](https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm/actions/runs/49652843771) passed Python 3.11 and 3.12, including tests, profiler, temporal baseline, benchmark packaging and Docker build.

## MongoDB-backed operator snapshot audit v1 (issue #13; feature branch; CI pending)

The next Phase 0 engineering slice is on `feat/operator-snapshot-verification-v1` and tracked in [issue #13](https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm/issues/13). It adds:

- Local manifest-bound snapshot verification using exact SHA-256 bytes and declared non-empty row count.
- Bounded UTF-8 CSV read (16 MiB / 50,000 rows), strict data-minimizing column allowlist and manifest-specific source/schema field mappings.
- Rejection of unknown source/schema/event mappings, unsupported columns, event timestamps outside the declared snapshot window and source-field mapping collisions.
- In-memory conversion to source-scoped opaque event identities, then reuse of the existing canonical aggregate lifecycle event audit.
- Aggregate-only report with an opaque snapshot ID; it does not return row identifiers, source identifiers or the local path.
- Optional explicit persistence of the versioned aggregate report to `data_quality_reports`, only after the manifest has been registered. The Mongo repository validates report shape, checksum/row-count/status consistency and aggregate-only fields; deterministic report IDs make retries idempotent.
- Atlas index `data_quality_reports.snapshot_id_1_created_at_-1` for snapshot audit history lookups.

**Verification state:** implementation and regression tests are on the feature branch; PR CI is pending. No local test execution is claimed because a local repository checkout/runtime was not available in this Chat Mode session. The Atlas index was created and read back successfully. No snapshot-audit document was inserted.

**Data gate remains open:** no representative operator export or its independent approval evidence has been supplied or audited. A structurally valid manifest and a successful snapshot content audit are not authorization, business semantic sign-off, representativeness, point-in-time feature lineage or training readiness. Phase 0 remains in progress until the real operator export and approval gates are independently satisfied.

The Atlas cluster remains Free tier in AWS Mumbai. Existing Atlas database users have broad `atlasAdmin` privileges and are not suitable runtime identities. A dedicated database user with only `readWrite` on `delivery_eta` has not yet been provisioned; credentials disclosed earlier must be rotated. GitHub Actions application secrets are not configured. See [MongoDB Atlas configuration](operations/MONGODB_CONFIGURATION.md).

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
