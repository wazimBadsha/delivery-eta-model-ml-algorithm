# Delivery ETA Model — ML Algorithm

A staged, routing-aware and eventually probabilistic delivery-time prediction system.

The goal is to build a trustworthy delivery ETA platform, not just a distance-to-minutes regression model. The system will progress from auditable offline baselines to stage-aware prediction, live post-order updates, calibrated uncertainty and (later) dispatch integration.

## Product surfaces

1. **Pre-checkout ETA** — an estimate shown on listing/cart screens before a courier is assigned. It must not depend on unavailable courier-specific or live-order features.
2. **Post-order ETA** — a continuously refreshed estimate using the order state, assigned courier, GPS, restaurant progress and route information as those signals become available.

## Core ETA formulation

Kitchen preparation and courier dispatch/travel to the restaurant can happen in parallel. Therefore, the total estimate is:

**ETA = max(O2A + FM, Prep Time) + LM**

Where:

- **O2A** — order-to-assignment delay.
- **FM** — courier first-mile travel to the restaurant.
- **Prep Time** — restaurant preparation duration.
- **LM** — last-mile travel and handover duration.

The equivalent decomposed form is O2A + FM + WT + LM, where WT = max(0, Prep Time - (O2A + FM)). Preparation must not be added independently on top of the parallel dispatch path.

## Current status

**Phase 0 engineering foundation implemented.** The repository contains documentation and a dependency-light Python toolkit for CSV profiling, timezone-aware temporal splitting, a point-in-time feature availability guard, a zone-hour median baseline, ETA composition and tests.

The public Zomato dataset cited in the research is a candidate retrospective benchmark, but has not yet been acquired and audited locally. It does not expose all required production stage timestamps. See [Project Status](docs/STATUS.md) and [Public Dataset Assessment](docs/data/PUBLIC_DATASET_ASSESSMENT.md).

No production dataset, trained model, production event feed or deployment environment is included yet. The synthetic fixture is only for smoke testing and must not be used to claim model performance.

## Roadmap and development

- [Implementation Roadmap](docs/IMPLEMENTATION_ROADMAP.md)
- [Project Status](docs/STATUS.md)
- [Public Dataset Assessment](docs/data/PUBLIC_DATASET_ASSESSMENT.md)
- [Local Development](docs/DEVELOPMENT.md)
- [Phase 0 Data Contract](docs/data/PHASE_0_DATA_CONTRACT.md)

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
```

Profile a dataset:

```bash
delivery-eta profile /path/to/orders.csv \
  --timestamp-column order_created_at \
  --target-column delivery_time_min
```

Evaluate the chronological zone-hour baseline:

```bash
delivery-eta baseline /path/to/orders.csv \
  --timestamp-column order_created_at \
  --test-start 2026-01-01T00:00:00+00:00 \
  --zone-column zone_id \
  --hour-column order_hour \
  --target-column delivery_time_min
```

## Guiding principles

- Use temporal validation and point-in-time-correct features; do not rely on random split metrics.
- Keep pre-checkout and post-order feature availability separate.
- Establish simple baselines before deep or graph models.
- Combine routing-engine estimates with learned corrections when reliable route data is available.
- Evaluate calibration, regional compliance and ETA smoothness in addition to MAE/RMSE.
- Run new models in shadow mode before exposing predictions to customers or dispatch.
- Keep raw GPS, customer addresses, credentials, datasets and model artifacts out of Git unless there is an explicit, reviewed reason to version a safe derived artifact.
- Prefer measured operational value over model complexity.

The technology stack beyond the initial Python tooling will be selected after representative data, deployment constraints and runtime requirements are inspected.
