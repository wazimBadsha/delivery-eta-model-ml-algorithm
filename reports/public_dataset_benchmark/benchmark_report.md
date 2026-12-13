# Public Dataset Benchmark — Zomato Delivery Operations

**Outcome:** Hosted benchmark completed successfully on 2026-12-13.  
**Classification:** Retrospective research benchmark only; not production validation.

## Provenance and integrity

- Dataset: `allenborochin/zomato_delivery_EDA`
- Pinned file: `zomato_cleaned.csv`, revision `f0dcc5c`
- SHA-256: `a76ed049cd698b189797b180ffce60dcdad7b45b99729cd171b5562ec585eb0c`
- File size: 6,662,704 bytes
- Upstream attribution listed by dataset card: Kaggle `saurabhbadole/zomato-delivery-operations-analytics-dataset`
- Dataset-card license metadata: MIT; upstream redistribution terms should be checked independently.
- Hosted run: https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49108205520
- Hosted artifact ID: `16673787456`, 90-day retention.

## Data audit

| Check | Result |
|---|---:|
| Source rows | 38,964 |
| Source columns | 22 |
| Duplicate rows detected | 0 |
| Valid order timestamps | 37,760 |
| Valid coordinate rows | 38,964 |
| Valid positive target rows | 38,964 |
| Retained for temporal experiment | 37,760 |
| Excluded due to missing/invalid order time | 1,204 |
| Time span | 2022-02-11 08:10 to 2022-04-06 23:55 IST |

Order-time values appeared in both `HH:MM` and fractional-day numeric representations. The parser handled both and recorded: 34,619 HH:MM, 3,141 fractional-day, 369 invalid and 835 missing. The timezone interpretation is Asia/Kolkata based on the dataset's Indian-city scope.

The target `Time_taken (min)` has median 26 minutes, mean 26.625 minutes, minimum 10 and maximum 54 in retained rows. The exact source event interval represented by this target is not fully defined by the dataset card.

## Leakage policy

The order-time model excludes courier ID/attributes, vehicle condition/type, pickup timestamp, multiple-delivery outcome, weather, traffic and the target-derived `delivery_speed` class. Weather and traffic are excluded because their availability at order time is not established by source timestamps. Haversine distance is recomputed from the provided coordinates instead of trusting the pre-engineered distance column.

Candidate feature set: order hour/minute/weekday/month/weekend, independently recomputed Haversine distance, rounded restaurant/customer coordinates, the published city-type category, order type and festival flag.

## Point-estimate model comparison

Chronological split: 30,192 training rows and 7,568 later test rows. Test begins at 2022-03-29 20:50 IST. The test window was not used to fit the model or choose features.

| Model | MAE (min) | RMSE (min) | Median AE (min) | Signed bias (min) | R² | P(actual ≤ ETA) |
|---|---:|---:|---:|---:|---:|---:|
| City-type × hour median | 6.536 | 8.236 | 5.000 | -0.557 | 0.2264 | 52.854% |
| LightGBM, L1 objective | **6.069** | **7.623** | 5.066 | +0.131 | 0.3374 | 51.123% |

LightGBM reduces MAE by **7.15%** relative to the historical city-type/hour baseline. Its point-estimate coverage is only 51.12%; this is a median-like error-optimized estimate, not a safe customer promise percentile.

### Slice diagnostics

| City-type cohort | Test rows | Baseline MAE | LightGBM MAE |
|---|---:|---:|---:|
| Metropolitian | 5,903 | 6.568 | 6.030 |
| Urban | 1,631 | 6.502 | 6.237 |
| Semi-Urban | 34 | 2.735 | 4.728 |

LightGBM is better on the two large city-type cohorts but worse on Semi-Urban, which has only 34 test examples. This small cohort must not be treated as a stable estimate; it is nevertheless a reason not to promote the model globally without further data and slice-specific safeguards. Some individual hours also show no improvement or slight regression; detailed diagnostics are in `slice_metrics.csv`.

## Quantile ETA experiment

The P75/P80 LightGBM quantile models were fitted on 25,663 early training rows; a later, non-overlapping 4,529-row calibration slice was used to estimate a single global additive residual offset. Evaluation then used the same untouched 7,568-row future test window.

| Quantile | Calibration offset (min) | Raw coverage | Adjusted coverage | Adjusted MAE (min) | Adjusted bias (min) | Adjusted pinball loss |
|---|---:|---:|---:|---:|---:|---:|
| P75 | +0.247 | 75.383% | 76.335% | 7.534 | +5.374 | 2.424 |
| P80 | +0.299 | 79.704% | 80.920% | 8.264 | +6.627 | 2.144 |

The global calibration adjustment nudges test coverage toward the target levels, but it does not solve segment calibration. For example, Semi-Urban has 34 test rows: adjusted P75 coverage is 67.65%, and adjusted P80 coverage is 73.53%. Hour-level coverage also varies. The model outputs are quantile estimates with a global residual offset, not a full parametric predictive distribution.

## Main conclusions

1. The pinned source was successfully downloaded and audited; byte-level SHA-256 is recorded.
2. LightGBM improves total-time MAE by 7.15% over a simple city-type/hour median on this chronological holdout.
3. Point estimates do not provide customer-promise coverage.
4. P75/P80 outputs reach 76.33%/80.92% empirical coverage on the aggregate test window, but calibration remains imperfect by city-type/hour.
5. The dataset does not provide independent stage targets for O2A, FM, Prep, WT and LM and therefore cannot validate the decomposed production model.
6. The two-month-old public data is not a live Bengaluru, current-traffic or dispatch benchmark.

## Environment

- Python 3.11.18
- pandas 2.2.3
- NumPy 2.3.5
- scikit-learn 1.8.0
- LightGBM 4.6.0

## Release decision

**Research prototype only — no customer-facing promotion.** Continue offline work by investigating stronger city/time-slice features and calibrated quantiles, but require representative operational data, verified target semantics, point-in-time feature provenance and adequate segment support before production use.


## Follow-up experiment: city-type quantile calibration

A support-aware calibration variant estimated separate City-type residual offsets only when the disjoint calibration cohort contained at least 200 records; otherwise it used the global offset. This did **not** improve aggregate coverage:

| Quantile | Global coverage | City-hierarchical coverage |
|---|---:|---:|
| P75 | 76.335% | 76.229% |
| P80 | 80.920% | 80.629% |

Semi-Urban had only 17 calibration rows and 34 test rows, so it fell back to the global offset and remained under-covered. City-specific offsets slightly shifted coverage between Metropolitian and Urban but did not deliver an aggregate improvement. See [city calibration report](city_calibration_report.md), [metrics](city_calibration_metrics.json) and [slice comparison](city_calibration_comparison.csv). This variant is not promoted.
