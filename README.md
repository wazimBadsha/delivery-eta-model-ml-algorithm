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

**Planning / repository bootstrap.** The repository was empty when the initial implementation roadmap was prepared. The first commit establishes the plan; no production model, dataset, runtime, deployment environment or operational event feed is assumed to exist yet.

## Roadmap

See **[Implementation Roadmap](docs/IMPLEMENTATION_ROADMAP.md)** for:

- Phase-by-phase scope, deliverables and acceptance gates.
- Data contracts, feature design and modeling progression.
- Offline and online evaluation, calibration and customer-experience metrics.
- Target architecture, rollout strategy, risks and open decisions.

## Guiding principles

- Use temporal validation and point-in-time-correct features; do not rely on random train/test splits.
- Keep pre-checkout and post-order feature availability separate.
- Establish simple baselines before deep or graph models.
- Combine routing-engine estimates with learned corrections when reliable route data is available.
- Evaluate calibration, regional compliance and ETA smoothness in addition to MAE/RMSE.
- Run new models in shadow mode before exposing predictions to customers or dispatch.
- Keep raw GPS, customer addresses, credentials, datasets and model artifacts out of Git unless there is an explicit, reviewed reason to version a safe derived artifact.
- Prefer measured operational value over model complexity.

## Initial development policy

The technology stack, package layout, data store and serving framework will be selected during Phase 0 after the data sources, deployment constraints and expected traffic are inspected. The roadmap deliberately avoids locking in infrastructure that the empty repository and current evidence do not yet justify.

## Research basis

The roadmap is based on the attached Delivery ETA Model deep research report and its referenced work from Uber, DoorDash, Swiggy and published food-delivery prediction studies. See the source list at the end of the implementation roadmap.
