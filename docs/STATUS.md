# Project Status

**Current state:** Phase 0 engineering foundation and the first public-data retrospective benchmark are implemented and verified. The benchmark is a research milestone, not completion of the production ETA platform.

## Completed and verified

- Project overview, phased implementation roadmap, Phase 0 data contract and local-development guide.
- Python 3.11+ package, installable CLI and unit tests.
- CSV profiling, timezone-aware chronological split helper, point-in-time availability guard, zone-hour baseline, fallback logic, ETA arithmetic and regression metrics.
- GitHub Actions CI passed on Python 3.11 and 3.12.
- Pinned public dataset downloaded on a hosted runner, byte checksum recorded and quality audit completed.
- Chronological baseline vs LightGBM experiment completed.
- P75/P80 LightGBM quantile experiment completed with a separate later calibration window.
- Sanitized reports, dataset profile, metrics, slice diagnostics, feature importance and checksum committed under `reports/public_dataset_benchmark/`.
- Hosted model pipelines and per-row prediction diagnostics retained in the GitHub Actions artifact for 90 days; raw CSV is not committed.

## Public dataset benchmark result

Dataset: `allenborochin/zomato_delivery_EDA`, file revision `f0dcc5c`, 38,964 rows, SHA-256 `a76ed049cd698b189797b180ffce60dcdad7b45b99729cd171b5562ec585eb0c`.

After validating order timestamps, 37,760 records were retained and 1,204 records were excluded due to missing/invalid order-time fields. The chronological holdout contains 30,192 training and 7,568 test rows.

- City-type/hour median baseline: MAE 6.536 min; RMSE 8.236 min.
- LightGBM L1 baseline: MAE 6.069 min; RMSE 7.623 min; 7.15% lower MAE than the historical baseline.
- LightGBM point estimate coverage: 51.12%; not suitable as a conservative delivery promise.
- P75 quantile prototype: adjusted aggregate coverage 76.33%; MAE 7.534 min.
- P80 quantile prototype: adjusted aggregate coverage 80.92%; MAE 8.264 min.

P75/P80 offsets are calibrated globally on a disjoint late training slice. Coverage is not consistent by every city-type/hour slice; Semi-Urban has only 34 test examples and performs below nominal quantile coverage. This is not enough evidence for customer-facing use.

Full aggregate evidence is in [reports/public_dataset_benchmark](../reports/public_dataset_benchmark/README.md), including the [city calibration experiment](../reports/public_dataset_benchmark/city_calibration_report.md). The latest hosted benchmark run is [Public Dataset Benchmark](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49108675563); latest CI is [here](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49108675562).

## Not completed — do not imply otherwise

- The dataset target `Time_taken (min)` is not fully defined by its source card. The reported error is conditional on that target; it must not be assumed to be a precise remaining-time target.
- No separately labelled O2A, FM, food-ready, WT, pickup-to-customer LM or handover stage targets.
- No independent source/ingestion timestamps proving historical availability of weather, traffic or courier attributes.
- No production order lifecycle feed, GPS stream, routing service, online feature store, prediction API or dispatch integration.
- No production calibration, live compliance, customer conversion lift or Bengaluru-specific traffic validation.
- Quantile models are single-target retrospective research prototypes with global or experimental city-type additive residual offsets, not a deployed parametric distribution model. The city-type variant was not promoted because it did not improve aggregate coverage.

## Next gate

Secure representative operational event data with lifecycle timestamps and event-time/ingestion-time provenance. Verify target semantics with the owning system. Then create stage-specific datasets, validate point-in-time feature availability and compare stage-wise LightGBM and quantile baselines using forward-in-time holdouts and adequately supported city/zone/time slices. Until then, retain the public benchmark as research evidence only.
