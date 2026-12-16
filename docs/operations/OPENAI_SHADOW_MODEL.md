# OpenAI Shadow Model Adapter

## Purpose and release boundary

The model-provider contract separates ETA serving from any particular model runtime. The local five-stage artifact adapter remains the reference path for `POST /api/v1/eta/predict`. The optional OpenAI Responses adapter is exposed only through `POST /api/v1/eta/compare` as a shadow candidate.

The OpenAI adapter is a generative candidate, not a supervised ETA regressor. Structured Outputs constrains the response shape, but does not establish numerical accuracy, calibration, operational awareness or SLA compliance. It is therefore never eligible to issue a customer ETA or promise. Do not use its output for dispatch or customer messaging.

The adapter composes five stage outputs using:

`ETA = O2A + max(FM, Prep) + WT + LM`.

## Configuration

Install the application extra, which includes the official OpenAI Python SDK:

```bash
python -m pip install -e ".[app,test]"
```

Configure the API key using either `OPENAI_API_KEY` or a mounted secret file via `OPENAI_API_KEY_FILE`. Configure a separate random `DELIVERY_ETA_SHADOW_TOKEN` (at least 32 characters) or mount it using `DELIVERY_ETA_SHADOW_TOKEN_FILE`. Secret files must be regular files with permissions `0600` or stricter. Never commit credentials or paste them into chat, issue comments or logs.

Set the model and explicitly enable shadow mode only after approving the external feature payload:

```bash
export DELIVERY_ETA_OPENAI_MODEL="<model-enabled-for-your-OpenAI-project>"
export DELIVERY_ETA_SHADOW_TOKEN="<random-secret-with-at-least-32-characters>"
export DELIVERY_ETA_OPENAI_SHADOW_ENABLED=true
export DELIVERY_ETA_OPENAI_DATA_APPROVED=true
export DELIVERY_ETA_OPENAI_FEATURE_ALLOWLIST=order_hour,distance_km,zone
```

`DATA_APPROVED=true` is an explicit owner acknowledgement that the listed feature values may be sent to the OpenAI API. It does not replace privacy/legal review or an organization data-processing agreement. Only keys in the allowlist are transmitted; unapproved keys are excluded. Sensitive identifier, address, contact, GPS/coordinate and location field names are rejected from configuration. String values are restricted to short categorical tokens. Keep the allowlist minimal and use coarse/aggregated features.

The API comparison endpoint requires `X-Delivery-ETA-Shadow-Token`, uses an 8-second client timeout and disables automatic retries. A failed external call returns a generic gateway error and does not alter the local prediction route.

## API contract

- `POST /api/v1/eta/predict`: local five-stage bundle inference only.
- `POST /api/v1/eta/compare`: local reference plus OpenAI shadow candidate and ETA delta; requires `X-Delivery-ETA-Shadow-Token`.
- `GET /healthz`: reports whether the optional shadow provider is configured; it does not claim the provider is reachable.
- `GET /readyz`: readiness is based on the local model bundle and any required database; the optional shadow provider does not gate core serving.

Every response remains `customer_promise_eligible=false`. The comparison route explicitly reports that ground-truth outcome validation is unavailable. Do not interpret a small model-to-model delta as accuracy: compare both predictions to actual delivery outcomes on a later, disjoint, operator-approved holdout.

## Unit and live end-to-end tests

Offline provider tests use a fake Responses client and do not require credentials:

```bash
python -m unittest tests.test_model_providers tests.test_runtime_config tests.test_model_abstraction_e2e -v
```

A live synthetic connectivity test exercises an actual OpenAI Responses request through the FastAPI comparison endpoint. It uses synthetic features and a synthetic local reference model, not operator data. The workflow generates an ephemeral shadow token for the run; only the `OPENAI_API_KEY` Actions secret and `DELIVERY_ETA_OPENAI_MODEL` Actions variable are required.

The manual GitHub Actions workflow `.github/workflows/openai-shadow-e2e.yml` runs the same test and uploads sanitized evidence. This validates service connectivity and the API/model contract only; it does not validate real-world ETA accuracy.

## Real-world validation required before production

A production validation still requires:
1. An operator-approved, immutable real delivery-event snapshot and independently verified privacy, semantic and point-in-time approvals.
2. A reproducible feature pipeline built only from values available at the prediction timestamp.
3. Disjoint chronological train, calibration and untouched test partitions.
4. Ground-truth total and stage outcomes with explicit definitions for cancellations, censoring, reassignment, pickup and handover.
5. Overall and city/zone/hour/restaurant/traffic/support-segment MAE, RMSE, signed bias, quantile coverage, calibration error and sample support.
6. Model-to-model and model-to-baseline comparison on the same held-out orders, including paired error differences and confidence intervals.
7. Shadow deployment evidence across a representative live period, latency/error/cost measurements and rollback rehearsal.
8. Independent operator SLA, privacy and production release approval.

The current public Zomato benchmark remains retrospective research evidence. It does not provide independently labelled five-stage targets or current operator telemetry required to close these gates.
