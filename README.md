# Delivery ETA Model — ML Algorithm

A staged, routing-aware and eventually probabilistic delivery-time prediction system.

The goal is to build a trustworthy delivery ETA platform, not just a distance-to-minutes regression model. The system progresses from auditable offline baselines to stage-aware prediction, live post-order updates, calibrated uncertainty and later dispatch integration.

## Business showcase MVP

A local/container-runnable business showcase is now available. It includes a responsive ETA control-room UI, a versioned scenario API, stage-aware ETA composition for pre-checkout/assigned/picked-up states, a benchmark evidence panel, and a read-only CSV audit for operator lifecycle-event exports.

**Important:** the scenario calculator uses operator-entered illustrative durations. It does not load the LightGBM/quantile model, connect to live order/GPS/routing feeds, or issue customer promises. The page and API explicitly expose this boundary.

Run it:

~~~bash
python -m pip install -e ".[app]"
uvicorn delivery_eta.api:app --host 127.0.0.1 --port 8000
~~~

Open http://127.0.0.1:8000. Use the Operational data readiness section to upload a pseudonymised event CSV and inspect stage coverage. A labelled synthetic walkthrough file lets an owner try the audit without using real order data. See the Business Showcase MVP runbook for the event contract, Docker, API examples, privacy boundary and business-pilot acceptance gates.

## Product surfaces

1. **Pre-checkout ETA** — an estimate shown on listing/cart screens before a courier is assigned. It must not depend on unavailable courier-specific or live-order features.
2. **Post-order ETA** — a continuously refreshed estimate using order state, assigned courier, GPS, restaurant progress and route information as those signals become available.

## Core ETA formulation

Kitchen preparation and courier dispatch/travel to the restaurant can happen in parallel:

**ETA = max(O2A + FM, Prep Time) + LM**

The equivalent additive form is O2A + FM + WT + LM, where WT = max(0, Prep Time - (O2A + FM)). Preparation must not be added independently on top of the parallel dispatch path.

## Current model-research status

**Repository bootstrap and public-data retrospective research milestone completed; Phase 0 overall remains open at the operator-data gate.** The repository includes a dependency-light Python toolkit for CSV profiling, timezone-aware temporal splitting, point-in-time availability checks, a baseline model, ETA composition and tests. A pinned public Zomato dataset was downloaded, audited and used for a retrospective total-time LightGBM and P75/P80 quantile experiment. This does not complete the planned stage-wise operator-data models.

LightGBM reduced MAE by 7.15% over the city-type/hour median baseline on the historical holdout. Aggregate P75/P80 quantile coverage was 76.33%/80.92% after a global residual calibration offset. A follow-up city-type calibration experiment did not improve aggregate coverage and was not promoted. These are research-only results, not production validation or customer-promise guarantees.

See Project Status, Implementation Roadmap, Benchmark Evidence, City Calibration Experiment and the MVP showcase runbook in the docs and reports folders.

## Local development

~~~bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
~~~

Install optional app dependencies to run the web/API showcase: python -m pip install -e ".[app]".

The public-data benchmark is reproducible through the GitHub Actions workflow. It downloads a pinned CSV, audits it, runs point and quantile experiments, and retains sanitized evidence plus model artifacts in a 90-day workflow artifact. Raw CSV and per-row prediction data are not committed.

## Guiding principles

- Use temporal validation and point-in-time-correct features; do not rely on random split metrics.
- Keep pre-checkout and post-order feature availability separate.
- Establish simple baselines before deep or graph models.
- Combine routing-engine estimates with learned corrections when reliable route data is available.
- Evaluate calibration, regional compliance and ETA smoothness in addition to MAE/RMSE.
- Run new models in shadow mode before exposing predictions to customers or dispatch.
- Keep raw GPS, customer addresses, credentials, datasets and model artifacts out of Git unless there is an explicit, reviewed reason to version a safe derived artifact.
- Prefer measured operational value over model complexity.
