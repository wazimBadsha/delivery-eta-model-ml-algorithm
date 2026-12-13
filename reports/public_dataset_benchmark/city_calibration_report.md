# City-Type Quantile Calibration Experiment

**Run:** [Public Dataset Benchmark, commit `4a24e9e`](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49108675563)  
**Dataset:** pinned `allenborochin/zomato_delivery_EDA` revision `f0dcc5c`  
**Evaluation:** same untouched future test window of 7,568 rows.

## Method

For each P75/P80 LightGBM quantile model:

1. Fit the model on the first 25,663 rows of the chronological training window.
2. Use a disjoint later 4,529-row calibration slice to estimate residual offsets.
3. Estimate city-type-specific offsets only where calibration support is at least 200 records.
4. Fall back to the global offset for low-support or unseen cohorts.
5. Evaluate both global and city-hierarchical adjustments on the untouched future test window.

This is a controlled experiment with no test-window tuning.

## Aggregate results

| Quantile | Strategy | Coverage | MAE (min) | Signed bias (min) |
|---|---|---:|---:|---:|
| P75 | Global | 76.335% | 7.534 | +5.374 |
| P75 | City-hierarchical | 76.229% | 7.529 | +5.363 |
| P80 | Global | 80.920% | 8.264 | +6.627 |
| P80 | City-hierarchical | 80.629% | 8.247 | +6.595 |

**Conclusion:** city-hierarchical calibration does not improve aggregate coverage. MAE changes are very small and do not justify promotion on their own.

## City-type diagnostics

| Quantile | City type | Calibration rows | Test rows | Global coverage | City-calibrated coverage |
|---|---|---:|---:|---:|---:|
| P75 | Metropolitian | 3,491 | 5,903 | 76.18% | 75.98% |
| P75 | Urban | 1,021 | 1,631 | 77.07% | 77.31% |
| P75 | Semi-Urban | 17 | 34 | 67.65% | 67.65% |
| P80 | Metropolitian | 3,491 | 5,903 | 80.65% | 80.09% |
| P80 | Urban | 1,021 | 1,631 | 82.04% | 82.71% |
| P80 | Semi-Urban | 17 | 34 | 73.53% | 73.53% |

Semi-Urban did not meet the 200-row calibration support floor, so the implementation correctly used the global offset. Its 34-row test cohort is too small to support a reliable calibration claim and remains materially under-covered for both quantiles.

## Decision

Retain hierarchical calibration as an evaluated option, not as the default. Keep global calibration as the current reference. Further calibration work should use larger representative operational data and explicit city/zone/time cohorts, with support thresholds and forward-in-time validation. Do not use either public-data quantile model for customer-facing delivery promises.
