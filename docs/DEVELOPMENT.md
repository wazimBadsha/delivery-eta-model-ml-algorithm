# Local Development

## Requirements

- Python 3.11 or newer.
- The core audit/baseline toolkit has no runtime third-party dependencies.
- The FastAPI showcase and MongoDB integration use the optional `app` extra.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[app]"
```

## Run tests

```bash
python -m unittest discover -s tests -v
```

Tests use fakes for MongoDB repository behavior and do not require a live Atlas cluster or production credentials.

## Validate an operator export intake manifest

The manifest records provenance and operator approval references without containing the raw export. It is a structural gate only; a valid manifest does not prove data authorization, event semantics, representativeness or training readiness.

```bash
delivery-eta validate-intake-manifest /secure/path/operator-export-manifest.json \
  --output reports/generated/intake-manifest-audit.json
```

A structurally valid manifest exits with status `0`; invalid JSON or an invalid manifest exits with status `2`. Diagnostics contain error codes and counts only. Keep the raw export and manifest in the operator's approved access-controlled storage, not in Git.

## Register approved source and event metadata

After the manifest's data-owner, privacy, semantic and point-in-time approval references have been independently verified, configure the MongoDB environment and run:

```bash
delivery-eta register-intake-manifest /secure/path/operator-export-manifest.json \
  --confirm-operator-approvals
```

This command writes source-system/schema metadata, approved event mappings and snapshot metadata references to Atlas. It does not upload the raw snapshot or certify that the declared approvals and privacy controls are valid. The explicit flag is an operator acknowledgement, not an approval system. See [MongoDB Atlas configuration](operations/MONGODB_CONFIGURATION.md).


## Verify an operator snapshot against its manifest

After the operator has independently confirmed data-owner, privacy, semantic and point-in-time approvals, run the bounded local audit:

```bash
delivery-eta audit-intake-snapshot \
  /secure/path/operator-export-manifest.json \
  /secure/path/operator-export.csv \
  --confirm-operator-approvals \
  --output reports/generated/operator-snapshot-audit.json
```

The command reads the snapshot locally; it does not upload raw rows to MongoDB, GitHub or another service. It verifies the snapshot SHA-256 and non-empty CSV row count against the manifest, applies the manifest's source/schema-specific column mappings, rejects unapproved columns and unmapped source events, and passes the in-memory canonical event stream to the existing aggregate lifecycle audit. The local read is bounded to 16 MiB and 50,000 data rows. The report contains an opaque snapshot identity, checksum/row-count evidence, aggregate contract diagnostics and aggregate lifecycle metrics; it does not return source event IDs, order IDs or local paths.

Exit codes: `0` means the snapshot content and source contract matched and the lifecycle audit passed; `1` means content and source mapping were verified but the lifecycle audit reported warnings; `2` means rejected or not verifiable. A passing audit is not data authorization, semantic sign-off, representative coverage or training readiness. The command-line acknowledgement records the operator's assertion; it does not verify approval references independently.

To save only the aggregate report in Atlas, first register the manifest with `register-intake-manifest`, then add `--record-in-mongodb` to the snapshot-audit command. The persistence boundary checks the registered snapshot identity, checksum and row count and accepts only the versioned aggregate report shape. Repeated report content is idempotent. Raw snapshot rows, source identifiers and file paths are not persisted. MongoDB writes are excluded from public-data CI.

## Ingest lifecycle events

The FastAPI app enables `POST /api/v1/events/ingest` only when `MONGODB_URI` and `DELIVERY_ETA_INGESTION_TOKEN` are configured. The endpoint requires the `X-Delivery-ETA-Ingestion-Token` header and accepts 1–500 minimal lifecycle events per request. It rejects unknown payload fields and source event types without an approved mapping for the exact source/schema version.

Each event carries a source event time and source ingestion time with explicit timezone offsets. The API normalizes both to UTC, persists aggregate ingestion-run status, deduplicates by deterministic source-scoped event identity, and reports changed-content reuse as a conflict. It does not overwrite an earlier event. A failed batch may contain previously committed events; retry is safe at the event identity level.

## MongoDB environment configuration

Copy `.env.example` to `.env`, replace the placeholders, then export the values into your current shell before running the API or CLI:

```bash
set -a
source .env
set +a
```

The application reads process environment variables; it does not automatically load `.env` files.


- `MONGODB_URI`: Atlas SRV connection string for a dedicated user with only `readWrite` on `delivery_eta`.
- `MONGODB_DATABASE=delivery_eta`.
- `DELIVERY_ETA_INGESTION_TOKEN`: unique random token with at least 32 characters.

The actual `.env` file is ignored by Git; never commit populated credentials. The credentials shared during setup must be rotated, and the Atlas administrator users must not be used by the application.

For GitHub Actions, configure `MONGODB_URI` and `DELIVERY_ETA_INGESTION_TOKEN` as repository/environment secrets and `MONGODB_DATABASE` as a variable in **Settings → Secrets and variables → Actions**. Do not place credentials in workflow files or expose them to untrusted fork pull requests. The current public-dataset CI does not connect to Atlas.

## Profile a dataset

```bash
delivery-eta profile /path/to/orders.csv \
  --timestamp-column order_created_at \
  --target-column delivery_time_min \
  --output reports/generated/data-profile.json
```

CSV timestamp values must be ISO-8601. The profiler separately reports timezone-naive timestamps; they must be normalized using the source system's actual timezone before chronological splitting.

## Evaluate a zone-hour median baseline

The dataset must include a timezone-aware timestamp column, zone column, hour/cohort column and strictly positive target duration.

```bash
delivery-eta baseline /path/to/orders.csv \
  --timestamp-column order_created_at \
  --test-start 2026-01-01T00:00:00+00:00 \
  --zone-column zone_id \
  --hour-column order_hour \
  --target-column delivery_time_min
```

The cutoff must be selected before looking at test outcomes. Compare all future models on the same temporal holdout. The zone-hour baseline is a sanity benchmark, not evidence of production readiness.

## Synthetic operator onboarding contract

Generate a deterministic synthetic manifest and event snapshot and send it through the same verifier used for operator snapshots:

```bash
delivery-eta-onboard --output-dir /tmp/delivery-eta-synthetic --orders 12
```

The report explicitly records `real_operator_records_ingested=0` and keeps training readiness unestablished.

## Train the five stage models

Prepare a JSON file containing `snapshot_sha256`, `data_classification`, `orders`, and canonical `events`. Each order must provide `features` and a per-feature `feature_available_at` timestamp. Event rows contain `event_time` and, for operator-approved data, `ingested_at`. Stage prediction features are filtered at the time the trigger event became available. Training and validation splits also embargo target labels until their target-event ingestion timestamps are available at the corresponding fit cutoff. Synthetic fixtures may omit `ingested_at` and use `event_time` as a zero-latency proxy; operator-approved data may not.

```bash
delivery-eta-train /secure/datasets/point-in-time.json \
  --validation-start 2026-10-20T00:00:00+00:00 \
  --test-start 2026-10-27T00:00:00+00:00 \
  --model-version stage-v1 \
  --artifact artifacts/models/stage-v1.json \
  --report artifacts/reports/stage-v1.json
```

This writes five independent stage models and a per-stage MAE/RMSE/MAPE/bias report. Synthetic data can validate serialization and inference, but never qualifies a model for production promotion.

## Model-backed serving

Set `DELIVERY_ETA_MODEL_BUNDLE_PATH` to a validated five-stage bundle before starting the API. `GET /readyz` reports not-ready until the model is loaded and any environment-required database is connected. `POST /api/v1/eta/predict` requires feature sets for O2A, FM, Prep, WT and LM and returns a point estimate; it does not issue a customer promise.

## Synthetic fixture

`tests/fixtures_synthetic_orders.csv` is a tiny synthetic file for CLI smoke testing only. It is not real operational data and must never be used to claim model performance.

## Dataset handling

Keep raw production data outside Git. Use access-controlled storage, document licensing and provenance, minimize retained customer/courier location data and commit only safe schemas or aggregated artifacts after review.


## Provider abstraction and OpenAI shadow comparison

The ETA inference contract is provider-neutral. The local five-stage model bundle remains the reference for `POST /api/v1/eta/predict`. An optional OpenAI Responses adapter is configured only for shadow comparison at `POST /api/v1/eta/compare`; it never replaces local inference or enables a customer promise. See [OpenAI shadow model adapter](operations/OPENAI_SHADOW_MODEL.md) for the external-data allowlist, separate endpoint token, approval gate, timeout, setup and live E2E workflow.

Default CI validates the provider contract using fakes and does not require OpenAI credentials. A separate manual workflow invokes the real OpenAI API using the `OPENAI_API_KEY` Actions secret and `DELIVERY_ETA_OPENAI_MODEL` Actions variable, then uploads sanitized integration evidence. The live E2E smoke uses synthetic features only and validates connectivity/integration; real-world accuracy remains blocked on operator-approved, labelled outcomes.
