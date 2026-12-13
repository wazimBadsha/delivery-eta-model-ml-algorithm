# Business Showcase MVP

**Status:** Local/container-runnable demonstration build. **Not production ETA serving.**

This MVP gives a business owner a tangible product surface to review without presenting retrospective benchmark scores as live operational performance.

## What is included

- Responsive delivery ETA control-room page at the root route.
- Evidence panel backed by the committed benchmark summary API.
- Interactive scenario calculator for pre-checkout, post-assignment and picked-up states.
- Versioned FastAPI interface at the ETA preview endpoint.
- Health endpoint and generated API reference.
- Docker packaging and automated API/service tests.

## What the calculator does — and does not do

It composes operator-entered stage-duration examples using the agreed lifecycle arithmetic:

- **Pre-checkout:** **ETA = max(O2A + FM, Prep) + LM**
- **After assignment:** **remaining ETA = max(FM remaining, Prep remaining) + LM**
- **After pickup:** **remaining ETA = LM remaining**

The parallel paths are deliberately not added together. The post-assignment path does not count order-to-assignment again, and the picked-up path uses only the remaining last mile.

**No trained model is loaded or called by this MVP.** Inputs are illustrative operator assumptions, not predictions. The API response marks the model as not connected, the estimate type as an illustrative scenario and customer-promise eligibility as false for every request. No order, courier, restaurant, GPS or customer data is stored.

The benchmark panel reports the actual retrospective public-dataset evidence and its caveats. Its P75/P80 coverage figures are aggregate empirical coverage on one historical holdout, not production compliance guarantees.

## Run locally

Python 3.11+:

~~~bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[app]"
uvicorn delivery_eta.api:app --host 127.0.0.1 --port 8000
~~~

Open the local app at http://127.0.0.1:8000. API reference is at http://127.0.0.1:8000/api/docs.

## Run with Docker

~~~bash
docker build -t delivery-eta-showcase .
docker run --rm -p 8000:8000 delivery-eta-showcase
~~~

Then open http://localhost:8000.

## API examples

Pre-checkout scenario:

~~~bash
curl -X POST http://localhost:8000/api/v1/eta/preview \
  -H 'Content-Type: application/json' \
  -d '{
    "surface": "pre_checkout",
    "order_to_assignment_minutes": 4,
    "first_mile_minutes": 8,
    "prep_time_minutes": 18,
    "last_mile_minutes": 12
  }'
~~~

Expected estimate: 30 minutes (max(4 + 8, 18) + 12). The response is an illustrative calculation and explicitly says that it is not customer-promise eligible.

Post-assignment scenario:

~~~bash
curl -X POST http://localhost:8000/api/v1/eta/preview \
  -H 'Content-Type: application/json' \
  -d '{
    "surface": "post_assignment",
    "first_mile_remaining_minutes": 5,
    "prep_remaining_minutes": 12,
    "last_mile_minutes": 10
  }'
~~~

Expected remaining ETA: 22 minutes (max(5, 12) + 10). O2A has already completed and is not counted again.

## Verified benchmark snapshot

Source records: 38,964; timestamp-valid experiment rows: 37,760; excluded invalid/missing order timestamps: 1,204; train/test: 30,192/7,568.

| Model | MAE | RMSE | Empirical point coverage |
|---|---:|---:|---:|
| City-type/hour median | 6.536 min | 8.236 min | 52.85% |
| LightGBM L1 | 6.069 min | 7.623 min | 51.12% |

LightGBM improved MAE by 7.15% on this historical future holdout. P75/P80 globally calibrated models achieved 76.33%/80.92% aggregate test coverage. The Semi-Urban cohort had only 17 calibration records and 34 test records; P80 coverage was 73.53%. City-specific calibration did not improve aggregate coverage and was not promoted.

See the benchmark report, quantile report, and city calibration report under reports/public_dataset_benchmark.

## Business pilot acceptance gates

This showcase becomes an operational MVP only after the operator supplies and validates:

1. **Lifecycle event feed:** stable order ID, event type, event time, ingestion time, schema version and idempotency/event identity for order-created, assigned, courier-arrived, food-ready, picked-up, delivered, reassigned and cancellation events.
2. **Stage semantics:** written agreement on the start/end definitions for O2A, FM, kitchen preparation, courier wait, LM and handover. Resolve whether food-ready means kitchen complete, pickup-ready or courier handover.
3. **Point-in-time features:** restaurant, zone and courier features with availability timestamps. Pre-checkout must never see courier identity/GPS or any post-order values; reassignment must invalidate the previous courier's features.
4. **Routing and telemetry:** route ETA/distance with freshness metadata, courier GPS quality/freshness and safe routing fallback.
5. **Training and evaluation:** stage-specific targets, immutable snapshots, forward-in-time holdouts, baseline comparisons, calibration curves and supported city/zone/hour slices.
6. **Shadow-mode pilot:** log every prediction, displayed ETA, model/feature version and actual outcome. Review MAE, signed bias, P75/P80/P90 coverage, late-promise rate, ETA revision smoothness, p95/p99 latency and fallback rates.
7. **Release controls:** operator-approved thresholds, rollback, monitoring, access control and privacy/security review before customer display.

## Deployment boundary

The repository contains a Dockerfile but no cloud project, credentials, domain, managed database, order-event connector or routing-provider configuration. Hosting is therefore not provisioned by this commit. Do not expose the demo as a production promise service or send sensitive customer/order data to it.

## Next implementation milestone

Integrate one operator's staging event export behind the documented data contract. Start with a read-only ingestion and event-quality report, then implement point-in-time stage dataset construction. Do not train stage models until the event definitions and timestamp provenance pass review.

## Operational event CSV audit

The showcase can audit one operator's exported lifecycle events without pretending that a public retrospective dataset contains stage labels. Open the Operational data readiness section and upload a pseudonymised CSV, or call the API directly:

~~~bash
curl -X POST http://localhost:8000/api/v1/events/audit \
  -H 'Content-Type: text/csv' \
  --data-binary @operational_events.csv
~~~

The contract requires these headers:

~~~csv
order_id,event_id,event_type,event_time,ingested_at,source_system,schema_version
~~~

event_time and ingested_at must be ISO-8601 timestamps with an explicit timezone offset. Supported event types are:

- order_created
- restaurant_accepted
- courier_assigned
- courier_arrived_restaurant
- food_ready
- order_picked_up
- delivered
- courier_reassigned
- cancelled

A header-only CSV template is included at ../templates/operational_events_template.csv. A separate synthetic-only walkthrough file at ../examples/synthetic_operational_events.csv contains 30 generated orders and 210 generated events; it is explicitly not operator data or a model benchmark. Upload limits are 5 MB and 50,000 non-empty rows.

The audit returns aggregate-only diagnostics: valid/invalid row counts, distinct order count, event counts, duplicate event IDs, cross-order ID collisions, event-time/ingestion-time lag, timestamp chronology violations, lifecycle completeness, ambiguous stage support, and P50/P75/P90 stage durations. It checks structural consistency; it does not validate source business semantics or certify that the data is representative.

Stage intervals are reported only when both endpoint events are present exactly once and ordered in time. The audit uses order-created to first courier assignment for O2A, assignment to courier arrival for first mile, order-created to food-ready for preparation elapsed, max(courier arrival, food-ready) to pickup for courier wait, and pickup to delivery for last mile. Restaurant acceptance and kitchen-preparation sub-intervals are reported separately. These mappings must be reviewed and signed off by the operator before using them as training targets.

**Privacy:** raw rows are processed in memory, not written to disk, and are not returned. Responses do not include order/event identifiers or source row values. Use pseudonymous IDs and never upload names, phone numbers, addresses, payment information, free-text notes or precise GPS coordinates. The service is still a demonstration deployment: use a trusted environment and approved transfer channel for any business data.

An audit marked pass means only that no structural or chronology warnings were found in the uploaded rows. It is not a training-readiness or production-ETA approval. Event semantics, point-in-time feature availability, data retention policy and minimum cohort support still require operator agreement.
