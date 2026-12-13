# Public Dataset Benchmark Evidence

This directory contains the sanitized, aggregate evidence from the pinned public Zomato dataset experiment.

## Provenance

- Source repository: https://huggingface.co/datasets/allenborochin/zomato_delivery_EDA
- File: `zomato_cleaned.csv`
- Revision: `f0dcc5c`
- SHA-256: `a76ed049cd698b189797b180ffce60dcdad7b45b99729cd171b5562ec585eb0c`
- Downloaded file size: 6,662,704 bytes
- GitHub Actions run: https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49108205520
- Full 90-day run artifact: `public-dataset-benchmark-9a423f69d8b230d144435790dac4d532cda633fe`

## Files retained in Git

- `benchmark_report.md` — human-readable data audit, model comparison, quantile experiment and caveats.
- `dataset_profile.json` — aggregate row counts, missingness, parse quality, distributions and provenance.
- `benchmark_metrics.json` — point baseline and LightGBM test metrics.
- `quantile_metrics.json` — P75/P80 quantile fit, calibration offset and future-holdout metrics.
- `slice_metrics.csv` — city-type and hour error diagnostics.
- `quantile_slice_metrics.csv` — city-type and hour coverage/bias diagnostics.
- `feature_importance_top30.csv` — aggregate feature-importance summary.
- `environment.json` — runtime and library versions.
- `download_sha256.txt` — checksum from the downloaded source file.

## Excluded from Git

The raw public CSV, per-order prediction files and serialized model pipelines are not committed. They are retained in the associated GitHub Actions artifact for 90 days. No row-level customer/courier record is included in these committed summaries.

## Interpretation

This is a retrospective, public-data research benchmark only. The dataset does not establish the event semantics or provide the separate timestamp labels needed to train O2A, FM, Prep/WT and LM independently. Quantile coverage is aggregate empirical coverage on one chronological holdout, not a production or segment-level guarantee.


- `city_calibration_report.md` — support-aware calibration method and decision.
- `city_calibration_metrics.json` — global vs city-hierarchical aggregate metrics, offsets and support.
- `city_calibration_comparison.csv` — city-type coverage and bias comparisons.
