# Project Status

**Current state:** Phase 0 engineering foundation implemented; public-data experiment is being executed as a separate research benchmark.

## Completed and verified

- Project overview and phased implementation roadmap.
- Python 3.11+ package layout and installable CLI.
- CSV profiling for missingness, numeric ranges, malformed row widths, timestamp quality, target validity and optional duplicate detection.
- Timezone-aware chronological split helper.
- Point-in-time feature availability guard utility.
- Zone-hour median baseline with zone-level and global fallbacks.
- Correct parallel-stage ETA arithmetic and input validation.
- Unit tests and CI workflow for Python 3.11 and 3.12.
- GitHub Actions CI passed both supported Python versions, including tests and CLI smoke checks.

## Public-data benchmark scope

The first public dataset experiment is a **single-target, order-time retrospective ETA benchmark** using the pinned Zomato cleaned CSV documented in [PUBLIC_DATASET_ASSESSMENT.md](data/PUBLIC_DATASET_ASSESSMENT.md). It compares a city-type/hour median baseline with LightGBM on a chronological holdout. It excludes post-order courier/pickup fields, weather/traffic without feature-availability proof, batching outcomes and the target-derived `delivery_speed` field.

This dataset does not contain stage-level operational timestamps. Results cannot validate O2A/FM/Prep/WT/LM production models, live GPS, current traffic, dispatch optimization, calibration or business lift.

## Evidence and data handling

- Dataset revision and byte-level SHA-256 are recorded in the benchmark outputs.
- Raw dataset and per-order identifiers/locations are not committed to Git.
- The GitHub Actions run stores sanitized reports, aggregate diagnostics and a model pipeline artifact for 90 days.
- A sanitized benchmark summary may be committed after the run has completed and its metrics/evidence have been inspected.

## Not completed

- No production order lifecycle data feed, GPS stream or dispatch event history.
- No stage-wise model labels for O2A, FM, food-ready, WT or LM.
- No production serving API, routing adapter, online feature store or dispatch integration.
- No verified production compliance, calibration, conversion lift or customer-visible ETA results.

## Next gate

Review the real public-data run, its SHA-256, data-quality counts, temporal cutoff, feature exclusions, slice metrics and LightGBM-vs-baseline results. Only promote to further offline modeling if the evaluation is valid and the model has adequate performance by major slices. Keep public benchmark evidence distinct from production evidence.
