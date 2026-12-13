# Project Status

**Current state:** Phase 0 engineering foundation is implemented. Phase 0 data validation is not complete because no real delivery dataset or operational event feed has been added to the working project.

## Completed and verified

- Project overview and phased implementation roadmap.
- Python 3.11+ package layout and installable CLI.
- CSV profiling for missingness, numeric ranges, malformed row widths, timestamp quality, target validity and optional duplicate detection.
- Timezone-aware chronological split helper.
- Point-in-time feature availability guard utility.
- Zone-hour median baseline with zone-level and global fallbacks.
- Correct parallel-stage ETA arithmetic and input validation.
- Unit tests and CI workflow for Python 3.11 and 3.12.
- GitHub Actions CI on the current main commit passed both Python versions, including tests and both CLI smoke checks.

## Not completed — do not imply otherwise

- No real public or private delivery dataset has been downloaded into this project or audited locally.
- No LightGBM/XGBoost model has been trained or evaluated on real orders.
- No model accuracy, calibration, compliance or business lift is established.
- No production event feed, GPS ingestion, routing service, online feature store, prediction API or dispatch integration exists.
- The current ETA composition helper is deterministic arithmetic; it is not a trained predictor.

## Next gating milestone

Acquire and version the provenance of an approved dataset outside Git, run the data profiler, establish the exact target interval, inspect timestamp quality and define a temporal holdout. The Zomato public dataset assessment is documented in [PUBLIC_DATASET_ASSESSMENT.md](data/PUBLIC_DATASET_ASSESSMENT.md).

A public-data experiment may validate a total-time prototype, but production stage models require operationally grounded stage labels and prediction-time feature availability.
