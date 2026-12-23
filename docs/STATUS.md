# Project Status

**Current state:** The Phase 0 intake/audit foundation, public-data retrospective benchmark, local/container-runnable showcase, synthetic/contract implementations across the Phase 0–5 platform, provider-neutral local/OpenAI shadow inference adapter, runtime model-artifact hardening and label-availability-aware temporal validation are merged into `main`. Phase 0 is **not closed**: the real operator-data gate is open. Stage-model and provider integration tests use synthetic or fake-provider data; no production-trained model or customer promise is authorized.

## Verified completed work

- Python 3.11+ package, CLI, dependency-light toolkit and unit tests.
- CSV profiling, timezone-aware chronological split helper, point-in-time availability guard, zone-hour baseline, fallback logic, ETA arithmetic and regression metrics.
- CI passed on Python 3.11 and 3.12, including unit/API tests, CLI checks, benchmark-summary packaging and Docker image build.
- Pinned public dataset downloaded on a hosted runner, byte checksum recorded and data-quality audit completed.
- Chronological zone/hour baseline vs LightGBM experiment completed.
- P75/P80 LightGBM quantile experiment completed with a disjoint later calibration window.
- Sanitized reports, data profile, metrics, slice diagnostics, feature importance and checksum committed under `reports/public_dataset_benchmark/`.
- A responsive showcase UI, illustrative stage calculator, read-only benchmark endpoint, read-only operational-event CSV audit, synthetic-only walkthrough, operator intake-manifest validator, and Docker packaging are implemented.
- Stage-model artifacts are strictly validated at runtime; inference payload size/range checks and operator approval-reference shape checks are in place.
- Stage training separates source milestone time from event availability time and embargoes labels not yet available at the temporal fit cutoffs.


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

## MongoDB-backed operator snapshot audit v1 (issue #13; PR #14 merged)

PR #14 is merged into `main` as `7553fafc1cef67336b1f91ee970fc3218787761d`. Its pull-request CI run and the push-triggered CI run on the merge commit passed on Python 3.11 and 3.12. The complete job set includes unit/API contract tests, profiler, temporal baseline, benchmark packaging and Docker build. Issue #13 is closed.

The merged implementation performs local manifest-bound checksum and row-count verification, bounded source/schema mapping validation, canonical lifecycle audit reuse and optional aggregate-only immutable/idempotent evidence persistence. It does not upload raw CSV rows. Atlas remains at seven collections, 22 indexes and zero application documents.

## Phase 0–5 engineering implementation (PR #15; CI verified on Python 3.11 and 3.12)

Merged PR #15 introduced these code surfaces:

- Phase 0B: deterministic synthetic-only manifest/snapshot generation through the real PR #14 audit path; fail-fast environment or mounted-secret configuration; Terraform for a dedicated cluster-scoped custom role/user with collection-only `FIND`, `INSERT`, `UPDATE`.
- Phase 1: point-in-time feature filtering at each stage prediction time; chronological train/validation/test splits; five separately trained O2A/FM/Prep/WT/LM ridge models; snapshot-bound artifact serialization; MAE/RMSE/MAPE/bias evaluation; model-backed inference endpoint.
- Phase 2: source-scoped idempotent event ledger, out-of-order event-time reduction, lifecycle guardrails, GPS coordinate/freshness validation, routing-provider interface, Haversine fallback and dynamic remaining-stage ETA composition.
- Phase 3: disjoint residual-quantile calibration, pinball loss, empirical coverage/calibration error, quantile monotonicity and a minimum-support/padding-gated promise-window policy.
- Phase 4: deterministic courier assignment and bounded two-/three-order candidate batching with pickup precedence, per-order detour, freshness and SLA checks.
- Phase 5: checksum-bound file registry with promotion/rollback history, PSI and service health metrics, retraining decision thresholds, retry/backoff/circuit-breaker primitives, `/healthz`, `/readyz`, Docker packaging and operations runbook.

PR #15 is merged in commit `78d2d2577d75593ed66df98703523a160d10949c`. Its post-merge CI run (`49675373899`) passed on Python 3.11 and 3.12: 115 unit/API tests per version, synthetic onboarding, profiler/baseline/benchmark packaging, Terraform formatting/validation and Docker build. The implemented code is classified as **IMPLEMENTED & TESTED (SYNTHETIC/CONTRACT)**. This does not close real-operator onboarding or authorize production predictions. The local inference route returns a point estimate and always leaves `customer_promise_eligible=false`.

## Provider-neutral inference and OpenAI shadow adapter (PR #17; merged)

PR #17 merged into `main` as `c183c144a03462e639869a40537000af60e6a7fa`. The provider-neutral contract keeps the local five-stage model bundle as the reference implementation for `POST /api/v1/eta/predict`; the optional OpenAI Responses adapter is isolated behind `POST /api/v1/eta/compare` and a separate shadow token.

The adapter requests strict JSON Schema output, validates all five stage predictions and their numeric bounds, and forwards only explicitly allowlisted coarse scalar features. External inference requires explicit feature-data approval, an OpenAI credential, a configured model and the separate endpoint token. The SDK client uses an eight-second timeout, disables automatic retries and is closed during API shutdown. Provider failures do not replace or alter the local prediction path. Both routes retain `customer_promise_eligible=false`.

The `workflow_dispatch` workflow `.github/workflows/openai-shadow-e2e.yml` exercises the real Responses API through the FastAPI comparison route using synthetic features and a synthetic local reference model. It validates API connectivity and integration contracts only; it does not measure ETA accuracy or authorize rollout. The UAT environment is configured with the masked `OPENAI_API_KEY` secret and `DELIVERY_ETA_OPENAI_MODEL` variable (`gpt-6-luna`). The live run [#49695751965](https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm/actions/runs/49695751965) reached OpenAI but was rejected with HTTP 429 `insufficient_quota` / `credit_balance_exhausted`; no live prediction was obtained. The diagnostic fix is merged, and the workflow remains synthetic-only and non-promoting.

**PR #17 merge verification:** CI run [#66](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49686506939) for merge commit `c183c144a03462e639869a40537000af60e6a7fa` passed 134 unit/API tests on each of Python 3.11 and 3.12, synthetic onboarding, dataset profiler, temporal baseline, benchmark packaging, Terraform formatting/validation and Docker build.

## Runtime model-artifact and inference hardening (PR #19; merged)

PR #19 merged into `main` as `53920ed0c11230c2ba3353d19a9b21552f889c6c`. The runtime bundle loader now performs one bounded read (64 MiB maximum), rejects duplicate JSON keys and non-finite constants, and validates exact bundle/model fields, snapshot SHA-256 lineage, feature partitions, scaling metadata and coefficient-vector structure. The local serving adapter validates model version and snapshot lineage. Stage inference requests are bounded to 512 features per stage and finite numeric magnitudes no greater than 1e9.

The pull-request CI run [#69](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49688005296) passed 146 unit/API tests on each of Python 3.11 and 3.12, plus the synthetic onboarding, profiler/baseline, Terraform and Docker gates. Post-merge CI run #70 passed on the merge commit.

## Operator approval-reference input gate (PR #20; merged)

PR #20 merged into `main` as `b04d901381525f157bfeb76c540a4e7879027966`. Operator-approved training now requires an array-like collection of at least four non-empty, distinct approval references after whitespace normalization. Scalar strings and duplicate references are rejected. This validates the input shape only; it does not authenticate approvers, verify authorization or replace the independent approval process. Training readiness remains subject to independent data and model review, and promotion remains disabled.

The pull-request CI run [#72](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49688480296) passed 148 unit/API tests on each Python version. Post-merge CI run #73 passed on the resulting main commit.

## Label-availability-aware temporal validation (PR #21; merged)

PR #21 merged into `main` as `84b35d9bfab0786edd50777761acc51277f7306c`. Stage durations continue to use source `event_time`, but each trigger's prediction timestamp now reflects availability using `max(event_time, ingested_at)`. The WT prediction trigger waits until both courier-arrival and food-ready events are available. Each target row records `label_available_at`.

Temporal splitting now enforces:
- Training labels must be available by `validation_start`.
- Validation labels must be available by `test_start`.
- Labels already available at their prediction time are excluded.
- Label-embargo and pre-known-label exclusions are reported per stage.

Operator-approved training requires `ingested_at` on every lifecycle event and an ingested `order_created` event for each order. Synthetic fixtures may omit `ingested_at` and use `event_time` as a zero-latency test proxy. This is a contract/evaluation correction, not evidence that real operator data has passed validation.

The pull-request CI run [#76](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49689651004) passed 151 unit/API tests on each of Python 3.11 and 3.12. Post-merge CI run [#77](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49689866359) passed on the merge commit.

**Latest implementation merge (PR #21):** `84b35d9bfab0786edd50777761acc51277f7306c`.

### Live external status and blockers

- Atlas live state verified through the connected Atlas integration: project `delivery-eta-ml-project`; Free cluster `delivery-eta-mba` in AWS Mumbai; seven collections; 22 indexes; zero documents in all seven application collections.
- Only the two existing broad `atlasAdmin` users are present. The new custom role/user Terraform has **not** been applied. The Atlas connector does not provide the required custom-role creation workflow. Applying the stack requires authorized Atlas Project Owner / Database Access Admin credentials.
- One access-list entry is `106.51.162.220/32`; no permanent unrestricted CIDR was added.
- No approved real operator event export/manifest was found or supplied in this task. Real operator record count ingested remains zero.
- `MONGODB_URI`, `DELIVERY_ETA_INGESTION_TOKEN`, deployment model bundle, production egress/network restrictions and routing/GPS provider credentials are not configured in a deployed runtime.
- The file-backed registry is single-host only; it rejects production promotion unless operator-approved data, verified snapshot, calibration, operational sign-off and at least four distinct approval references are recorded. Those references still require independent verification. Monitoring and retraining decisions are primitives, not a hosted alerting/scheduler integration. The OpenAI shadow adapter and comparison endpoint are implemented, but the credentialed live E2E workflow has not been run and no production shadow deployment/evaluation exists. Live GPS persistence, route-provider integration and fleet-scale optimization still require real provider/system integration.

See [Phase 0–5 runbook](operations/PHASE_0_TO_5_RUNBOOK.md), [Atlas Terraform](../../terraform/atlas/README.md) and [credential rotation runbook](operations/ATLAS_CREDENTIAL_ROTATION.md).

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

1. No representative, access-controlled operator event export and its immutable manifest have been supplied to the project or verified as available.
2. The dedicated least-privilege Atlas application user has not been provisioned; credentials disclosed earlier must be rotated. No application runtime has connected using a restricted application identity.
3. The UAT GitHub Environment now supplies the masked `OPENAI_API_KEY` secret and `DELIVERY_ETA_OPENAI_MODEL` variable. The live smoke request reached OpenAI but failed with HTTP 429 `insufficient_quota` / `credit_balance_exhausted`; the API organization needs usable credits before the live integration can pass. The connected GitHub controls do not expose Actions secret values, so their contents cannot be read back here.
4. Manifest approval references are not an approval workflow. Data-owner, privacy, semantic and point-in-time approvals must be independently verified. The new local snapshot audit verifies bytes, row count and structural/source mappings; it does not prove authorization or the truth of those approvals.
5. Event semantics still require operator sign-off, especially food-ready vs pickup-ready vs physical handover, reassignments, cancellations, customer-unavailable outcomes and batching.
6. Historical feature availability, event-time/ingestion-time provenance and late-arrival/idempotency rules must still be confirmed against the real operator source systems. The code now preserves event availability for stage triggers and label cutoffs, but those semantics have not yet been verified against an operator export.
7. The snapshot audit only reads a bounded local CSV; no approved durable raw-snapshot object-store workflow, scalable bulk ingestion or operator-derived point-in-time feature dataset exists. The stage-training, five-stage serving and OpenAI shadow-comparison contracts are implemented with synthetic/fake-provider validation, but no operator-trained and validated model bundle, online feature store, live routing/GPS integration, production shadow deployment, dispatch integration or cloud deployment exists.
8. No production calibration, customer compliance, conversion lift or Bengaluru-specific traffic validation exists.

## Next milestone — Real operator data acceptance and stage-model evaluation

The snapshot-verification code path was merged into `main` in PR #14, but the operator-data acceptance gate still requires a genuine export. Once one is made available through an approved channel:

1. Independently verify the data-owner, privacy, semantic and point-in-time approval references.
2. Validate the immutable manifest and run `audit-intake-snapshot` against the exact local CSV; resolve checksum, row-count, column, mapping, chronology and lifecycle warnings.
3. Record only the aggregate audit report in Atlas after the manifest is registered; retain the raw snapshot in the operator-approved storage system, outside Git and MongoDB.
4. Agree event semantics, late-arrival, duplicate, reassignment, cancellation and batching policies with the operator.
5. Build deterministic stage datasets using the merged event-availability prediction timestamps and label-availability embargoes; inspect per-stage excluded-label counts and retained support.
6. Verify cancellation/censoring, reassignment, late-arrival, event-time/ingestion-time and feature-availability semantics against the operator's source definitions.
7. Train stage baselines only after support and point-in-time checks pass; compare on identical chronological holdouts and publish segment-level MAE/RMSE/bias and calibration evidence.

**Exit criterion:** an operator-approved, reproducible dataset snapshot supports the agreed stage targets and prediction-time features with no unresolved critical leakage or lifecycle-semantic issues. The snapshot-audit result alone is not the exit criterion.

## Subsequent roadmap

- **Phase 1:** stage-wise zone/hour and linear baselines, LightGBM candidates, operator-data-backed temporal evaluation, explainability, model packaging and local inference contract. The synthetic/contract implementation and label-availability-aware split logic are merged; real operator data and validation remain outstanding.
- **Phase 2:** routing adapter, event-driven post-order state, GPS freshness/reassignment handling, ETA revision/smoothing and shadow-mode observability.
- **Phase 3:** calibrated probabilistic outputs, segment support rules, percentile policy and auditable rollout/rollback.
- **Phase 4:** bounded spatial candidate generation, ETA/uncertainty scoring, dispatch/batching experiments and safe fallback.
- **Phase 5:** SLOs, alerts, model registry, retraining/promotion workflow, drift governance, cost/capacity review, privacy controls and multi-city rollout.

Do not skip gates because a calendar window has passed. Do not promote a model using synthetic data, public-data proxies or a global metric alone.


## Verified checkpoint — 18 December 2026 (PR #28 post-merge)

The current `main` commit is `c8a25c5ff32855a27662d7e172ccf43e3fedf52d` (PR #28 merge). The post-merge CI workflow [#49915815536](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49915815536) completed successfully: both Python 3.11 and 3.12 jobs passed unit/API tests, synthetic onboarding, profiler, temporal baseline, benchmark packaging, Terraform validation and Docker build. This is repository CI evidence only.

**Correction to the earlier OpenAI status wording:** the credentialed workflow has in fact been run. Its last verified attempt remains [OpenAI Shadow Model E2E run #49695751965](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49695751965), which reached the provider and failed with HTTP 429 `insufficient_quota` / `credit_balance_exhausted`; no model prediction was returned. Do not describe the live workflow as “not yet run.” It is “attempted; blocked by provider quota.” Repository CI success does not change this external result.

The provider-quota recovery procedure and separate smoke-test acceptance criteria are documented in [OpenAI Shadow UAT recovery runbook](OPENAI_SHADOW_UAT_RECOVERY.md). Issue [#29](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/issues/29) remains the owner-facing blocker. Current official OpenAI guidance distinguishes credit exhaustion and spend/usage limits from transient rate limiting; a quota/spend failure must not be retried as if it were a transient rate-limit event.

The PR #28 merge advances documentation only. It does not satisfy the OpenAI quota gate, real operator-data acceptance, model accuracy validation, Atlas least-privilege provisioning, live routing/GPS integration or production deployment ownership. No production model or customer promise is authorized.

## Verified checkpoint — 19 December 2026 (automated repository inspection)

The repository current main is 578d3c38689d9e43d79fc046e86d87076c291980, the merge commit for PR #30. PR #30 is merged; PR #28 and the provider/validation milestones are also merged. The latest observed main push CI is [run #50330529794](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/50330529794), completed successfully. PR #30 CI [run #50167635625](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/50167635625) also completed successfully. The earlier live OpenAI attempt remains blocked by quota as documented above; issue [#29](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/issues/29) remains open.

A code review identified a defensive validation gap in the OpenAI shadow adapter: malformed non-string feature keys could reach frozenset membership before type validation and raise an unclassified TypeError; the constructor also relied on dict.fromkeys before validating allowlist element types. A dedicated follow-up change validates allowlist shape and feature-key types before membership checks. It does not change accepted feature values, provider behavior for valid requests, or any production/data gates. CI is the required execution evidence for this patch; no local test result is claimed.

GitHub reports main as unprotected with no required status-check enforcement. This milestone does not change repository protections. Human review and green PR checks remain required by project practice before merge.
## Verified checkpoint — 21 December 2026 (scheduled inspection)

- `main` remains at `d6a2da634875ace4f537777c7a38478a0876347e` (PR #31 merge). Open draft PR #32 is a separate documentation-only change and remains unmerged. Its PR CI run [#50544713636](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/50544713636) completed successfully; this does not change the main commit.
- Latest main repository CI remains [#50398239711](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/50398239711), completed successfully. The separate OpenAI Shadow Model E2E push run [#50398239591](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/50398239591) failed; the live quota blocker in issue [#29](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/issues/29) remains unresolved.
- The credentialed live-provider workflow is an explicitly authorized UAT smoke test, not a required repository build. Automatic execution on relevant `main` pushes can create repeated provider failures while quota/model access is blocked. This follow-up proposes restricting it to manual `workflow_dispatch`; standard CI continues to validate offline provider/API contracts.
- This trigger change does not fix quota, prove live connectivity, or change the adapter. Manual dispatch remains gated on project-owner confirmation of usable credits, model access and UAT authorization.
- Real operator export, immutable manifest, approved event semantics, prediction-time feature provenance, independent privacy/data-owner approval, routing/GPS feeds and deployment ownership remain outstanding. Public Zomato data and synthetic fixtures remain research/demo only.


## Follow-up hardening proposal — explicit live-UAT cost confirmation

A stacked follow-up to PR #33 adds a required boolean `confirm_provider_cost` dispatch input, defaulting to false, and fails before checkout/dependency installation/provider invocation unless the maintainer explicitly confirms the synthetic-only payload and possible API charges. This is an accidental-invocation guard, not proof of billing quota, model access, data approval or production authorization. The live workflow must still only run after the project owner confirms those external prerequisites. PR #33 CI run [#50685620601](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/50685620601) passed on Python 3.11 and 3.12 for the standard CI workflow; it does not execute the live OpenAI workflow.


## OpenAI UAT workflow secret scoping hardening — 23 December 2026

The live-provider workflow keeps the manual dispatch confirmation as its first step. The OpenAI API key and configured model are now exposed only to the credential-presence check and the single step that executes the synthetic FastAPI shadow smoke test; they are not placed in job-wide environment variables and are not inherited by checkout, runtime setup, dependency installation or artifact-upload steps. This narrows accidental exposure within the job but does not replace GitHub Environment approval, secret rotation, quota/model-access confirmation or UAT authorization. The workflow still uses synthetic-only feature values, and a successful run would prove connectivity/contract behavior only.


## Verified checkpoint — 24 December 2026 (workflow safety contract)

- `main` remains at `d6a2da634875ace4f537777c7a38478a0876347e` (PR #31 merge). Open draft PRs #32, #33 and #34 remain unmerged; no review submissions were present on PR #34 at this inspection.
- PR #34 head `d34b187e496b963ee95b6101dbbed332c3efd680` has standard CI run [#51181855458](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/51181855458) completed successfully. Both Python 3.11 and 3.12 jobs passed unit/API tests, synthetic onboarding, profiler, temporal baseline, benchmark packaging, Terraform validation and Docker build. This run did not dispatch the live OpenAI workflow.
- The proposed PR #34 workflow is manual-dispatch-only, requires `confirm_provider_cost=true` (default false), checks the guard before checkout, and scopes the OpenAI credential to the credential-check and provider-invocation steps. These are proposed branch changes and are not yet present on `main`.
- Added offline static policy tests for the workflow contract: manual-only trigger, explicit cost confirmation, guard ordering, step-scoped credentials, and synthetic allowlist/artifact boundaries. These tests do not call OpenAI or access secrets. They require PR CI to execute before the change can be considered validated.
- No human review or merge is recorded. The live provider quota/model-access blocker in [issue #29](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/issues/29) remains unresolved. No live UAT was dispatched.
- Representative operator export/manifest, approved event semantics, point-in-time feature provenance, independent privacy/data-owner approval, least-privilege Atlas runtime identity, routing/GPS feeds and deployment ownership remain outstanding. Public Zomato data and synthetic fixtures remain research/demo only.
