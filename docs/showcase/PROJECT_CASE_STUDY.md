# Delivery ETA ML Algorithm — Technical Project Case Study

## Overview

This repository explores a trustworthy delivery ETA platform built around delivery lifecycle stages, temporal data availability and operational evidence—not a single distance-to-minutes regression.

The central composition is:

`ETA = O2A + max(FM, Prep) + WT + LM`

- **O2A:** order creation to restaurant acceptance.
- **FM:** restaurant acceptance to courier arrival.
- **Prep:** restaurant acceptance to food readiness.
- **WT:** residual wait after both courier arrival and food readiness until pickup.
- **LM:** pickup to customer handover.

Courier travel and kitchen preparation can progress in parallel. Treating them as one sequential duration can misrepresent the operational process.

## Why the problem is harder than regression

A useful ETA system must answer more than “how far away is the courier?” It must respect when each signal became available, how the order lifecycle changed, which stage is being predicted, and whether historical labels were actually observable at the model-fit cutoff.

The implementation therefore separates event time from ingestion/availability time. It also separates the public-data total-time research experiment from the later five-stage operator-data contracts.

## What is implemented

| Area | Implementation | Evidence boundary |
|---|---|---|
| Public-data research | Pinned Zomato dataset audit, chronological holdout, city/hour median baseline, LightGBM point and quantile experiments | Historical total-time retrospective only |
| Operator data foundation | Intake manifest/snapshot checks, event audit, authenticated lifecycle-event ingestion contracts and Atlas persistence integration | No approved operator snapshot has passed acceptance; no operator documents ingested in the last verified status |
| Stage modeling | Point-in-time O2A/FM/Prep/WT/LM dataset construction, five ridge model contracts, temporal split and label-availability embargo | Synthetic/contract-tested; not trained or validated on operator data |
| Inference | Local five-stage model-bundle contract and optional OpenAI Responses shadow comparison | Shadow candidate is uncalibrated and never eligible for customer promises |
| Operations foundations | Event ledger, lifecycle state reduction, GPS freshness checks, routing abstraction, ETA composition, dispatch/batching, registry, drift and resilience primitives | Integration foundations; live provider/fleet operations are not complete |
| Delivery checks | Python test suite, Terraform validation and Docker image build in GitHub Actions | Repository engineering evidence, not model-accuracy evidence |

## Public-data experiment: what the numbers say

The retrospective benchmark used the pinned `allenborochin/zomato_delivery_EDA` dataset revision `f0dcc5c`.

- 38,964 source rows were audited.
- 37,760 rows were retained for the chronological experiment.
- 1,204 rows were excluded because order timestamps were missing or invalid.
- The split contained 30,192 training rows and 7,568 later test rows.
- A LightGBM L1 model reached 6.069-minute MAE versus 6.536 minutes for the city-type/hour median baseline: a 7.15% MAE reduction on that historical holdout.
- Adjusted P75/P80 aggregate coverage was 76.335%/80.920% after a global residual offset.

These metrics have important caveats:

1. The source target is total delivery time; its exact event boundaries are not fully defined by the dataset card.
2. It does not contain independent O2A, FM, Prep, WT and LM labels.
3. The Semi-Urban test cohort has only 34 records and is under-covered by the adjusted P75/P80 estimates.
4. The data is historical and does not validate current Bengaluru traffic, a live operator or dispatch integration.
5. Aggregate coverage is not proof of segment calibration or customer-promise reliability.

See the [benchmark report](../reports/public_dataset_benchmark/benchmark_report.md) and [quantile report](../reports/public_dataset_benchmark/quantile_report.md).

## Engineering decisions and trade-offs

### 1. Stage-aware rather than one opaque ETA target

Separating O2A, first-mile, prep, wait and last-mile supports state-specific estimates and makes operational assumptions inspectable. The model contracts remain separate by stage.

### 2. Point-in-time correctness

Feature visibility is checked at prediction time. Event time is kept separate from ingestion time, and training/validation labels are embargoed until they would have been available at the relevant fit cutoff. This reduces temporal leakage risk, but the real operator event semantics still need independent verification.

### 3. Baselines before complexity

A city-type/hour median baseline provides a simple reference before the LightGBM research candidate. The public-data experiment does not justify a complex stage model because the source lacks stage labels.

### 4. Shadow before promotion

The local model remains the reference path. The optional OpenAI adapter receives only explicitly allowlisted coarse features and returns a structured, uncalibrated shadow candidate. It does not replace local inference or create customer promises.

### 5. Preserve failure evidence

A live UAT attempt reached OpenAI but returned HTTP 429 with `insufficient_quota` / `credit_balance_exhausted`. The API wrapped the provider failure as HTTP 502. Safe provider diagnostics were added so subsequent failures retain status/error identifiers without exposing raw provider messages or credentials.

The live inference attempt did **not** succeed. The UAT organization needs usable API credits before the workflow can be rerun successfully.

## Verification evidence

- [Latest README CI run #88](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49698878016): 151 tests passed on Python 3.11 and 151 on Python 3.12; Terraform validation and Docker builds passed.
- [Sandbox provider validation report](../reports/evidence/sandbox-openai-shadow-validation-2026-12-16.md): 8/8 offline provider-contract checks passed with a fake Responses client.
- [Live UAT OpenAI smoke run](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49695751965): provider returned 429 quota exhaustion; no live prediction was obtained.

## Current status

**Engineering foundations are implemented and contract-tested. Production ETA validation is not complete.**

Outstanding gates include a representative, approved operator export; independent privacy/semantic/point-in-time review; validation of ingestion-time semantics; operator-trained stage models; segment-level accuracy and calibration; real routing/GPS/dispatch integrations; an operational shadow deployment; and independent approval before any customer-facing promise.

No real operator dataset, calibrated production model or customer-promise capability is claimed by this case study.

## Repository and author

- Repository: [delivery-eta-model-ml-algorithm](https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm)
- Author: **Badhusha K** — Senior Software Engineer | Distributed Systems | AI/ML Engineering
- [GitHub](https://github.com/wazimBadsha) · [LinkedIn](https://www.linkedin.com/in/badhushak) · [Medium](https://medium.com/@muhammadbadhusha) · [X](https://x.com/badhusha0071)
