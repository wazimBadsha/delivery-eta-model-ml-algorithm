# Public Dataset Assessment — Zomato Delivery Operations

## Source identified

- Dataset: [Vraj14/zomato_delivery_EDA on Hugging Face](https://huggingface.co/datasets/Vraj14/zomato_delivery_EDA)
- Dataset card and viewer currently show an MIT license and one train split with approximately 39k rows.
- Repository file listing shows `zomato_cleaned.csv` at approximately 6.66 MB.
- The dataset is a cleaned derivative of the Kaggle Zomato delivery operations dataset. Retain attribution to the dataset publisher and the upstream source when using it.

This is a source assessment, not a claim that the CSV has been downloaded or independently inspected in this project. No dataset bytes are committed to Git.

## Fields shown by the current dataset viewer

`ID`, `Delivery_person_ID`, `Delivery_person_Age`, `Delivery_person_Ratings`, `Restaurant_latitude`, `Restaurant_longitude`, `Delivery_location_latitude`, `Delivery_location_longitude`, `Order_Date`, `Time_Orderd`, `Time_Order_picked`, `Weather_conditions`, `Road_traffic_density`, `Vehicle_condition`, `Type_of_order`, `Type_of_vehicle`, `multiple_deliveries`, `Festival`, `City`, `Time_taken (min)`, `distance_km`, and `delivery_speed`.

The published card identifies `Time_taken (min)` as the target variable. Its exact timestamp anchors must be checked against the upstream data documentation/notebook before representing this target as order-to-door ETA.

## Suitability

This dataset is a reasonable candidate for a first retrospective tabular experiment after the data has been acquired, its license/provenance retained and the target semantics checked. It contains useful contextual fields for weather, traffic, coordinates, vehicle, order type, city and multi-delivery status.

It does **not** provide the operational event history required for the planned production decomposition. In particular, the published field list does not include independent timestamps for courier assignment, courier arrival at restaurant, food-ready, restaurant pickup handover, customer arrival and delivery completion. It therefore cannot supply trustworthy independent labels for O2A, FM, Prep/WT and LM.

## Leakage and availability review required before modeling

- `delivery_speed` is defined from the target time in the dataset card. It is target-derived and must be excluded from every prediction feature set.
- `Time_Order_picked` occurs after order placement. It must not be used for a pre-checkout prediction.
- Courier identity, age, rating, vehicle condition and multi-delivery count may not be known at pre-checkout. Treat them as unavailable unless a particular prediction timestamp proves otherwise.
- Weather and traffic must be verified as observed/available at the prediction time, not simply recorded retrospectively.
- The viewer includes null values and examples where order-time fields appear as fractional-day numbers instead of `HH:MM`; parsing and missing-value semantics need explicit validation.
- The dataset covers a limited historical period and is not a substitute for current live traffic or launch-city GPS traces.

## Recommended use

1. Acquire the CSV into ignored local storage, not Git.
2. Record the exact upstream revision/date and verify the license and file checksum.
3. Run `delivery-eta profile` and inspect data quality before cleaning.
4. Verify `Time_taken (min)` start/end semantics from the upstream notebook/source.
5. Build a leakage-reviewed **single-target retrospective baseline** only if the target definition is clear.
6. Use an event-time split after validating date/time construction; do not randomly shuffle rows.
7. Keep public-data prototype results clearly separate from claims about production ETA accuracy.

For the complete stage-wise production system, obtain order lifecycle, dispatch assignment/reassignment, restaurant preparation, GPS, pickup and handover event data with source event and ingestion timestamps.
