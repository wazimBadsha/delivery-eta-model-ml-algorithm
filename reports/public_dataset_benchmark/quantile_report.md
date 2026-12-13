# Quantile ETA Experiment

P75/P80 LightGBM quantile models were fitted on the earlier part of the training window. A later, non-overlapping 4,529-row calibration slice supplied one global additive residual offset; both were evaluated on the untouched future 7,568-row test window.

| Quantile | Calibration offset (min) | Raw coverage | Adjusted coverage | Adjusted MAE (min) | Adjusted bias (min) | Adjusted pinball loss |
|---|---:|---:|---:|---:|---:|---:|
| P75 | +0.247 | 75.383% | 76.335% | 7.534 | +5.374 | 2.424 |
| P80 | +0.299 | 79.704% | 80.920% | 8.264 | +6.627 | 2.144 |

City-type diagnostics: P75/P80 adjusted coverage is 76.18%/80.65% in Metropolitian (n=5,903), 77.07%/82.04% in Urban (n=1,631), and 67.65%/73.53% in Semi-Urban (n=34). Hour-based coverage varies.

The global offset slightly moves aggregate coverage toward the target quantile, but does not establish segment-level calibration. These are empirical results on one historical holdout, not customer-promise guarantees or production validation.
