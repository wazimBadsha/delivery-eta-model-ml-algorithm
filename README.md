# Delivery ETA Model — ML Algorithm

A staged, routing-aware and eventually probabilistic delivery-time prediction system.

The goal is to build a trustworthy delivery ETA platform, not just a distance-to-minutes regression model. The system progresses from auditable offline baselines to stage-aware prediction, live post-order updates, calibrated uncertainty and later dispatch integration.

## Product surfaces

1. **Pre-checkout ETA** — an estimate shown on listing/cart screens before a courier is assigned. It must not depend on unavailable courier-specific or live-order features.
2. **Post-order ETA** — a continuously refreshed estimate using order state, assigned courier, GPS, restaurant progress and route information as those signals become available.

## Core ETA formulation

Kitchen preparation and courier dispatch/travel to the restaurant can happen in parallel:

**ETA = max(O2A + FM, Prep Time) + LM**

The equivalent additive form is O2A + FM + WT + LM, where WT = max(0, Prep Time - (O2A + FM)). Preparation must not be added independently on top of the parallel dispatch path.

## Current status

**Phase 0 engineering foundation and first public-data benchmark completed.** The repository includes a dependency-light Python toolkit for CSV profiling, timezone-aware temporal splitting, point-in-time availability checks, a baseline model, ETA composition and tests. A pinned public Zomato dataset has been downloaded, audited and used for a chronological LightGBM and P75/P80 quantile experiment.

LightGBM reduced MAE by 7.15% over the city-type/hour median baseline on the historical holdout. Aggregate P75/P80 quantile coverage was 76.33%/80.92% after a global residual calibration offset. A follow-up city-type calibration experiment did not improve aggregate coverage and was not promoted. These are research-only results, not production validation or customer-promise guarantees.

See [Project Status](docs/STATUS.md), [Implementation Roadmap](docs/IMPLEMENTATION_ROADMAP.md) and [Benchmark Evidence](reports/public_dataset_benchmark/README.md) and [City Calibration Experiment](reports/public_dataset_benchmark/city_calibration_report.md).

## Local development

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
```

The public-data benchmark is reproducible through the [GitHub Actions workflow](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/workflows/public-dataset-benchmark.yml). It downloads a pinned CSV, audits it, runs point and quantile experiments, and retains sanitized evidence plus model artifacts in a 90-day workflow artifact. Raw CSV and per-row prediction data are not committed.

## Guiding principles

- Use temporal validation and point-in-time-correct features; do not rely on random split metrics.
- Keep pre-checkout and post-order feature availability separate.
- Establish simple baselines before deep or graph models.
- Combine routing-engine estimates with learned corrections when reliable route data is available.
- Evaluate calibration, regional compliance and ETA smoothness in addition to MAE/RMSE.
- Run new models in shadow mode before exposing predictions to customers or dispatch.
- Keep raw GPS, customer addresses, credentials, datasets and model artifacts out of Git unless there is an explicit, reviewed reason to version a safe derived artifact.
- Prefer measured operational value over model complexity.
