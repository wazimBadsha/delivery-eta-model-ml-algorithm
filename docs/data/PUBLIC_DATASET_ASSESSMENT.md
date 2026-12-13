# Public Dataset Assessment — Zomato Delivery Operations

## Source and provenance

Two public Hugging Face dataset pages surfaced during the research:

- [Vraj14/zomato_delivery_EDA](https://huggingface.co/datasets/Vraj14/zomato_delivery_EDA) — an earlier referenced dataset card with a 39k-row training split and MIT metadata.
- [allenborochin/zomato_delivery_EDA](https://huggingface.co/datasets/allenborochin/zomato_delivery_EDA) — selected for the executable benchmark because its CSV file and upload revision are directly inspectable.

The benchmark pins the file revision **`f0dcc5c`** and downloads `zomato_cleaned.csv` from:

`https://huggingface.co/datasets/allenborochin/zomato_delivery_EDA/resolve/f0dcc5c/zomato_cleaned.csv`

The selected dataset card declares an MIT license and attributes the upstream source to Kaggle's `saurabhbadole/zomato-delivery-operations-analytics-dataset`. This MIT declaration is the Hugging Face publication's metadata; it should not be treated as independent verification of every upstream right. Preserve attribution and verify upstream terms before redistribution.

**The CSV is downloaded only inside the ephemeral GitHub Actions runner. Raw data is not committed to this repository.** The experiment artifact records the exact byte size and SHA-256 checksum for the downloaded file.

## Dataset card facts

The selected card describes the cleaned derivative as 38,964 rows by 22 columns, with `Time_taken (min)` as the target. Its fields include courier attributes, restaurant/customer coordinates, order date/time, pickup time, weather, traffic, vehicle/order categories, multiple deliveries, city type, an engineered distance and a `delivery_speed` category.

The same card says the cleaning process removed missing critical weather/traffic/batching values, duplicate rows, zero-coordinate rows and deliveries with distance over 25 km. It reports that courier age/rating missing values were retained. The benchmark independently profiles the pinned CSV rather than assuming the card's counts remain exact.

## What the data can and cannot support

This is a useful retrospective total-time tabular benchmark. It is **not** a stage-labelled operational event dataset. The published columns do not expose independent timestamps for courier assignment, courier arrival at restaurant, food-ready, restaurant pickup handover, customer arrival and delivery completion. Therefore they cannot provide trustworthy independent labels for O2A, FM, Prep/WT and LM.

The card names `Time_taken (min)` as the target but does not fully specify the timestamp interval behind it. Experiment metrics must be interpreted conditional on that target semantics; do not describe them as a verified order-to-door or remaining-time measurement without upstream confirmation.

## Strict pre-checkout feature policy

The experiment treats the task as an order-time/pre-checkout estimate and deliberately excludes:

- `Delivery_person_ID`, age and ratings, plus vehicle condition/type: courier-specific/dispatch information that is not guaranteed to exist at listing/cart prediction time.
- `Time_Order_picked`: a post-order event.
- `multiple_deliveries`: a dispatch/batching outcome that may not be known at checkout.
- `Weather_conditions` and `Road_traffic_density`: the dataset has no feature-availability timestamp proving these retrospective values were observed when the estimate would have been made.
- `delivery_speed`: target-derived class based on `Time_taken (min)`, direct leakage.
- Publisher-supplied `distance_km`: recomputed from coordinate columns for a reproducible geospatial feature.

The permitted candidate features are order date/time derived calendar fields, coarse rounded restaurant/customer coordinates, independently recomputed Haversine distance, city type, order type and festival flag. These are a proxy feature set for research, not proven production feature lineage.

## Data-quality edge cases

The dataset card preview contains `Time_Orderd` values represented both as `HH:MM` strings and fractional-day numerics (for example, `0.458333333`). The benchmark parser supports both representations and records parse counts. It constructs local timestamps using `Asia/Kolkata`, a documented assumption based on the all-India scope. Missing or invalid dates/times, invalid coordinates and non-positive/non-numeric targets are excluded and counted in the evidence output.

## Reproducible benchmark

The executable workflow is `.github/workflows/public-dataset-benchmark.yml`. It downloads the pinned source revision, profiles the CSV, builds a chronological 80/20 holdout, compares a city-type/hour median baseline with a LightGBM regression pipeline, writes anonymized predictions and aggregated diagnostics, and stores evidence plus the trained preprocessing/model pipeline as a GitHub Actions artifact for 90 days.

Only sanitized aggregated results and provenance are eligible for permanent repository evidence. Raw CSV data and per-order data remain outside Git.
