# Delivery ETA Model — ML Algorithm

A staged, routing-aware and eventually probabilistic delivery-time prediction system.

The goal is to build a trustworthy delivery ETA platform, not just a distance-to-minutes regression model. The system progresses from auditable offline baselines to stage-aware prediction, live post-order updates, calibrated uncertainty and later dispatch integration.

## Business showcase and operational data foundation

The local/container-runnable business showcase includes a responsive ETA control-room UI, a versioned illustrative ETA scenario API, a benchmark evidence panel, a read-only CSV event audit, and an optional authenticated MongoDB-backed lifecycle-event ingestion endpoint.

**Important:** the scenario calculator still uses operator-entered illustrative durations. It does not load the LightGBM/quantile model, connect to live order/GPS/routing feeds, or issue customer promises. The new ingestion path is an operational data foundation only; it does not create training datasets or serve model predictions.

Run the app:

~~~bash
python -m pip install -e ".[app]"
uvicorn delivery_eta.api:app --host 127.0.0.1 --port 8000
~~~

Open http://127.0.0.1:8000. Use the Operational data readiness section to audit a pseudonymised CSV export. The API's `POST /api/v1/events/ingest` endpoint is disabled unless a MongoDB URI and a machine-ingestion token are configured. Source systems and event mappings must be registered from an operator-approved intake manifest before events are accepted.

See [Local Development](docs/DEVELOPMENT.md), [MongoDB Atlas configuration](docs/operations/MONGODB_CONFIGURATION.md), [Phase 0 data contract](docs/data/PHASE_0_DATA_CONTRACT.md) and [Project Status](docs/STATUS.md) for the setup, data boundary and outstanding gates.

The operator onboarding path also includes a local, manifest-bound snapshot check:
`delivery-eta audit-intake-snapshot <manifest.json> <snapshot.csv> --confirm-operator-approvals`.
It verifies the snapshot checksum, row count and source/event mappings before running the aggregate lifecycle audit. Raw rows remain local; optional Atlas persistence stores only the aggregate report. See [Local Development](docs/DEVELOPMENT.md) for the full command and exit-code contract.

## Product surfaces

1. **Pre-checkout ETA** — an estimate shown on listing/cart screens before a courier is assigned. It must not depend on unavailable courier-specific or live-order features.
2. **Post-order ETA** — a continuously refreshed estimate using order state, assigned courier, GPS, restaurant progress and route information as those signals become available.

## Core ETA formulation

Kitchen preparation and courier dispatch/travel to the restaurant can happen in parallel:

**ETA = O2A + max(FM, Prep) + WT + LM**

O2A is order creation to restaurant acceptance. FM is the elapsed first-mile leg from restaurant acceptance to courier arrival (including courier assignment delay and travel); Prep is restaurant acceptance to food readiness. FM and Prep run in parallel after acceptance. WT is the residual wait from the later of courier arrival and food readiness until pickup. LM is pickup to customer handover.

## Current model-research status

**Repository bootstrap and public-data retrospective research milestone completed; Phase 0 overall remains open at the operator-data gate.** The repository includes a dependency-light Python toolkit for CSV profiling, timezone-aware temporal splitting, point-in-time availability checks, a baseline model, ETA composition and tests. A pinned public Zomato dataset was downloaded, audited and used for a retrospective total-time LightGBM and P75/P80 quantile experiment. This does not complete the planned stage-wise operator-data models.

LightGBM reduced MAE by 7.15% over the city-type/hour median baseline on the historical holdout. Aggregate P75/P80 quantile coverage was 76.33%/80.92% after a global residual calibration offset. A follow-up city-type calibration experiment did not improve aggregate coverage and was not promoted. These are research-only results, not production validation or customer-promise guarantees.

## Local development

~~~bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
~~~

Install the optional showcase/MongoDB dependencies with `python -m pip install -e ".[app]"`.

The public-data benchmark is reproducible through the GitHub Actions workflow. It downloads a pinned CSV, audits it, runs point and quantile experiments, and retains sanitized evidence plus model artifacts in a 90-day workflow artifact. Raw CSV and per-row prediction data are not committed. The public-data CI does not connect to the operator database.

## Guiding principles

- Use temporal validation and point-in-time-correct features; do not rely on random split metrics.
- Keep pre-checkout and post-order feature availability separate.
- Establish simple baselines before deep or graph models.
- Combine routing-engine estimates with learned corrections when reliable route data is available.
- Evaluate calibration, regional compliance and ETA smoothness in addition to MAE/RMSE.
- Run new models in shadow mode before exposing predictions to customers or dispatch.
- Keep raw GPS, customer addresses, credentials, datasets and model artifacts out of Git unless there is an explicit, reviewed reason to version a safe derived artifact.
- Prefer measured operational value over model complexity.


## Phase 0–5 engineering foundations

The repository now contains synthetic/contract-tested engineering foundations across Phases 0–5. These include:

- **Phase 0:** synthetic operator onboarding, manifest/snapshot audit contracts, fail-fast runtime configuration and Atlas least-privilege Terraform definitions.
- **Phase 1:** point-in-time O2A/FM/Prep/WT/LM dataset construction, temporal label-availability embargoes, five separate ridge-model contracts and model-backed inference.
- **Phase 2:** an event ledger, lifecycle-state reduction, GPS freshness validation, routing interface/Haversine fallback and dynamic remaining-ETA composition.
- **Phase 3:** residual quantile calibration, pinball-loss/coverage evaluation and support-gated promise-window policy.
- **Phase 4:** constrained courier assignment and two-/three-order batching primitives.
- **Phase 5:** checksum-bound model registry, drift/service-health and retraining-decision utilities, resilience primitives, health/readiness endpoints and Docker packaging.

**Implementation boundary:** these modules are implemented and tested using synthetic data and contract-level tests. They are not proof of an operator-trained model or production integration. No approved real operator dataset has passed the project acceptance gate; no production-trained stage model, production shadow deployment or customer ETA promise is authorized. Atlas Terraform definitions have not been applied to provision the dedicated least-privilege runtime identity.

Run the synthetic intake flow:

```bash
delivery-eta-onboard --output-dir /tmp/delivery-eta-synthetic --orders 12
```

Train from a prepared point-in-time dataset JSON:

```bash
delivery-eta-train /secure/datasets/point-in-time.json \
  --validation-start 2026-10-20T00:00:00+00:00 \
  --test-start 2026-10-27T00:00:00+00:00 \
  --model-version stage-v1 --artifact artifacts/models/stage-v1.json \
  --report artifacts/reports/stage-v1.json
```

The five-stage serving route is enabled only when `DELIVERY_ETA_MODEL_BUNDLE_PATH` points to a valid bundle. It returns a point estimate and keeps customer-promise eligibility disabled until independent calibration and SLA gates are satisfied. See [Phase 0–5 Runbook](docs/operations/PHASE_0_TO_5_RUNBOOK.md).

**Boundary:** synthetic/contract runs are engineering evidence, not operator data. The Atlas Terraform is not applied, no least-privilege user has been created, and no real operator records have been ingested. See [Project Status](docs/STATUS.md).


## Sandbox Provider Validation

**Offline provider-contract result: 8/8 passed.**

| Environment | Result |
|---|---|
| Python | 3.13.5 |
| Tests passed | 8 |
| Tests failed | 0 |
| Exit code | 0 |
| Execution mode | Offline fake OpenAI Responses client |

Coverage includes five-stage ETA composition, strict JSON Schema request configuration, feature allowlisting, sensitive-feature exclusion, provider-error diagnostics/redaction, incomplete responses, invalid predictions and malformed JSON.

**Scope:** this validates the provider implementation against a simulated Responses client. It does not prove live OpenAI connectivity, live model quality, operator-data readiness or production ETA accuracy. The run used no API key and made no external provider request.

Evidence: [detailed sandbox validation report](reports/evidence/sandbox-openai-shadow-validation-2026-12-16.md), [machine-readable JSON](reports/evidence/sandbox-openai-shadow-validation-2026-12-16.json) and [raw test output](reports/evidence/sandbox-test-output-2026-12-16.txt).

### Live OpenAI shadow integration status

The GitHub UAT workflow executed `python scripts/run_openai_shadow_e2e.py` against the configured `uat` environment. The request reached OpenAI, but the provider rejected it with HTTP `429`, type `insufficient_quota` and code `credit_balance_exhausted`. The API surfaced this as its upstream-comparison `502`.

**Status: implemented, but live inference is blocked by the OpenAI API organization's exhausted credit balance.** No successful live prediction was obtained. Re-run the UAT workflow after the API billing balance is replenished.

[View the live UAT workflow and sanitized evidence](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49695751965).

The shadow adapter uses synthetic, explicitly allowlisted features and remains uncalibrated and ineligible for customer promises. This connectivity smoke test is not an ETA accuracy evaluation.

## Project case study and public showcase

- [Technical project case study](docs/showcase/PROJECT_CASE_STUDY.md)
- [Public showcase strategy and platform drafts](docs/showcase/PUBLIC_SHOWCASE_CAMPAIGN.md)

## Author

**Badhusha K**  
Senior Software Engineer | Distributed Systems | AI/ML Engineering

- [GitHub](https://github.com/wazimBadsha)
- [LinkedIn](https://www.linkedin.com/in/badhushak)
- [Medium](https://medium.com/@muhammadbadhusha)
- [X](https://x.com/badhusha0071)

## Provider configuration validation

The optional OpenAI shadow adapter validates its configured model identifier at construction time. Non-string, empty, whitespace-containing and oversized values are rejected with a controlled `ValueError` before any provider request. This is configuration-shape validation only; it does not verify that a model is enabled for an API project or that usable quota exists. See [provider configuration acceptance](docs/OPENAI_PROVIDER_CONFIGURATION_ACCEPTANCE.md).
