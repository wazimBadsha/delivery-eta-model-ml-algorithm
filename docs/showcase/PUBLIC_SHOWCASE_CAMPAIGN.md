# Public Showcase Strategy — Delivery ETA ML Algorithm

**Campaign status:** Drafts only — not published or scheduled.  
**Primary project:** [delivery-eta-model-ml-algorithm](https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm)  
**Campaign objective:** demonstrate evidence-led senior engineering across ML, data quality, backend architecture and responsible AI integration.

## 1. Positioning

### Core narrative

**A delivery ETA is a lifecycle and data-availability problem—not just a distance-to-minutes regression.**

The project illustrates how an ETA platform can be decomposed into operational stages, validated with chronological evidence, and integrated through controlled shadow inference without pretending synthetic tests are production proof.

### Target audiences

- Senior/Staff/Lead software engineering and AI engineering hiring teams.
- Applied ML and ML platform engineers.
- Last-mile, commerce, logistics and delivery product teams.
- Backend/distributed-systems engineers interested in production ML boundaries.

### Professional positioning

Use the project to demonstrate engineering judgement across:
- Stage-aware modeling and ETA composition.
- Point-in-time data correctness and temporal validation.
- API/data-ingestion architecture and operational safeguards.
- Provider-neutral inference and safe shadow-mode integration.
- Reproducible CI and transparent failure reporting.

Do not imply the project is deployed for a delivery operator, trained on operator data, calibrated for customers or running live dispatch.

## 2. Canonical story

Delivery timelines contain parallel work. Kitchen preparation and courier dispatch/travel can progress at the same time, so the project decomposes ETA into:

`ETA = O2A + max(FM, Prep) + WT + LM`

The repository combines public-data retrospective research with synthetic/contract-tested stage-model and operational foundations. It emphasizes feature availability at prediction time, label availability at model-fit cutoffs, bounded feature sharing and shadow-only external inference.

The public-data benchmark achieved a 7.15% MAE reduction over a city-type/hour median baseline on one historical holdout. Its aggregate adjusted P75/P80 coverage was 76.335%/80.920%, but segment calibration is imperfect and the data has no independent five-stage labels. These results are research-only.

The engineering test suite passed 151 tests on each of Python 3.11 and 3.12 in GitHub Actions, with Terraform validation and Docker builds passing. Separately, 8 offline provider-contract tests passed using a fake OpenAI Responses client. The live UAT OpenAI attempt reached the provider but failed with HTTP 429 `credit_balance_exhausted`; no live prediction was obtained.

## 3. Evidence and claim ledger

Factual claims below are bound to inspected repository evidence. For source files, GitHub's file view does not expose a stable publication date for each blob; the exact source commit is therefore recorded where known, and the retrieval date is 2026-12-16. Do not treat repository-authored evidence as independent third-party validation.

| Claim ID | Claim allowed in public copy | SourceRecord IDs | Status / limitation |
|---|---|---|---|
| CL-01 | The ETA composition is O2A + max(FM, Prep) + WT + LM | SRC-01, SRC-04 | Supported as the repository's modeling formulation; operator semantics still require sign-off |
| CL-02 | Public-data LightGBM reduced MAE by 7.15% vs city-type/hour median baseline | SRC-02, SRC-03 | Supported for one historical chronological holdout only |
| CL-03 | Adjusted P75/P80 aggregate coverage was 76.335%/80.920% | SRC-02, SRC-03 | Supported for one holdout; not segment-level or production calibration |
| CL-04 | Stage dataset logic separates event time and ingestion availability and applies label embargoes | SRC-04, SRC-05 | Code/test contracts verified with synthetic fixtures; real source semantics not yet signed off |
| CL-05 | OpenAI shadow adapter allowlists coarse features and validates structured predictions | SRC-06, SRC-07 | Implementation and fake-provider contract tests inspected; live inference blocked by credits |
| CL-06 | Main CI passed 151 tests on Python 3.11 and 151 on Python 3.12, plus Terraform and Docker checks | SRC-08 | GitHub Actions evidence for README commit on 2026-12-16 |
| CL-07 | Live UAT provider request returned 429 `credit_balance_exhausted` | SRC-09, SRC-10 | Failure evidence; no successful live prediction |

### SourceRecords

**SRC-01 — Project README**  
URL: https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm/blob/main/README.md  
Publisher: GitHub repository maintained by the project owner.  
Publication/updated date: commit `9f07e30910b1fc204c3184a7093a61a0de154070`, 2026-12-16.  
Retrieved: 2026-12-16.  
Scope: project goals, ETA formulation, public-data benchmark summary, engineering modules and explicit implementation boundaries.  
Limitations: maintainer-authored project description; not independent evidence of production performance.

**SRC-02 — Public dataset benchmark report**  
URL: https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm/blob/main/reports/public_dataset_benchmark/benchmark_report.md  
Publisher: GitHub repository / benchmark evidence.  
Publication date: exact file commit date not exposed in the inspected file metadata; report records hosted benchmark completion on 2026-12-13.  
Retrieved: 2026-12-16.  
Scope: pinned dataset provenance, row audit, chronological split, point estimate metrics, quantile experiment and release limitations.  
Limitations: retrospective public dataset; exact target event interval is incompletely defined; no stage labels or operator validation.

**SRC-03 — Quantile experiment report**  
URL: https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm/blob/main/reports/public_dataset_benchmark/quantile_report.md  
Publisher: GitHub repository / benchmark evidence.  
Publication date: exact file commit date not exposed in the inspected file metadata.  
Retrieved: 2026-12-16.  
Scope: disjoint calibration slice and adjusted P75/P80 coverage.  
Limitations: global additive offset, one future holdout, imperfect segment coverage; not a customer-promise guarantee.

**SRC-04 — Stage dataset construction and training code**  
URL: https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm/blob/main/src/delivery_eta/stage_training.py  
Publisher: GitHub repository source code.  
Publication date: exact file commit date not exposed in the inspected file metadata.  
Retrieved: 2026-12-16.  
Scope: stage dataset construction, prediction-time feature availability, event ingestion availability, temporal split and ridge-stage model contracts.  
Limitations: code behavior does not prove production data quality or real operator event semantics.

**SRC-05 — Synthetic phase contract tests**  
URL: https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm/blob/main/tests/test_platform_phases.py  
Publisher: GitHub repository test suite.  
Publication date: exact file commit date not exposed in the inspected file metadata.  
Retrieved: 2026-12-16.  
Scope: synthetic onboarding, point-in-time feature filtering, ingestion-time availability, temporal embargo, five-stage model serialization, calibration/dispatch/monitoring contracts.  
Limitations: fixtures are synthetic; tests are not operator-data validation.

**SRC-06 — OpenAI shadow adapter implementation**  
URL: https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm/blob/main/src/delivery_eta/model_providers.py  
Publisher: GitHub repository source code.  
Publication date: exact file commit date not exposed in the inspected file metadata.  
Retrieved: 2026-12-16.  
Scope: feature allowlist, strict structured output, prediction bounds, shadow-only metadata and sanitized provider diagnostics.  
Limitations: implementation presence is not a successful live inference.

**SRC-07 — OpenAI provider contract tests**  
URL: https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm/blob/main/tests/test_model_providers.py  
Publisher: GitHub repository test suite.  
Publication date: exact file commit date not exposed in the inspected file metadata.  
Retrieved: 2026-12-16.  
Scope: fake Responses client tests for schema, allowlisting, composed output, provider errors and incomplete responses.  
Limitations: fake client; does not call OpenAI.

**SRC-08 — Main CI run #88**  
URL: https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm/actions/runs/49698878016  
Publisher: GitHub Actions.  
Publication date: run created 2026-12-16.  
Retrieved: 2026-12-16.  
Scope: 151 tests passed on each of Python 3.11 and 3.12, Terraform validation and Docker builds.  
Limitations: software/contract CI is not a model accuracy or production integration result.

**SRC-09 — Live UAT OpenAI shadow workflow**  
URL: https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm/actions/runs/49695751965  
Publisher: GitHub Actions UAT workflow.  
Publication date: run created 2026-12-16.  
Retrieved: 2026-12-16.  
Scope: execution of `python scripts/run_openai_shadow_e2e.py` using synthetic allowlisted features; environment/credential checks passed; provider returned HTTP 429.  
Limitations: no live prediction; API organization credit balance exhausted.

**SRC-10 — Sanitized live UAT evidence report**  
URL: https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm/blob/main/reports/evidence/sandbox-openai-shadow-validation-2026-12-16.md  
Publisher: GitHub repository evidence report.  
Publication date: commit merged 2026-12-16.  
Retrieved: 2026-12-16.  
Scope: sandbox contract results, repository CI and recorded live UAT provider failure.  
Limitations: generated from project and GitHub workflow evidence; does not independently validate the provider's billing account.

**Evidence sufficiency note:** project claims are supported by their primary repository artifacts and tests. Independent third-party sources were not identified for project-specific implementation/performance claims and are not implied. External algorithm-ranking or market-trend claims are intentionally omitted.

## 4. Platform variants

Each version is adapted to platform norms while preserving the claim ledger above. These are drafts only.

### LinkedIn — technical project showcase

**Audience:** engineering leaders, applied AI/ML teams, logistics/commerce platform teams.  
**Objective:** demonstrate systems thinking, evidence discipline and senior engineering judgement.

> A delivery ETA is not just a distance-to-minutes regression.
>
> Kitchen preparation and courier dispatch can happen in parallel. A useful ETA system needs to model the delivery lifecycle, respect when each signal becomes available, and avoid training on labels that would not yet have existed at prediction time.
>
> This repository explores that problem through:
>
> - A five-stage ETA formulation: O2A + max(FM, Prep) + WT + LM.
> - Chronological public-data benchmarking with explicit leakage controls.
> - Point-in-time feature availability and label-availability embargoes.
> - Synthetic/contract-tested event ingestion, stage-model and operational foundations.
> - A provider-neutral local inference path and an allowlisted OpenAI shadow adapter.
>
> The public Zomato retrospective benchmark reduced MAE by 7.15% against a city-type/hour median baseline on one historical holdout. Adjusted P75/P80 aggregate coverage reached 76.335%/80.920%, but segment calibration remains imperfect and the dataset does not contain independent five-stage labels.
>
> Engineering CI passed 151 tests on Python 3.11 and 151 on Python 3.12, with Terraform validation and Docker builds passing. Separately, 8 offline provider-contract tests passed with a fake Responses client.
>
> One important boundary: the live UAT OpenAI request currently returns 429 `credit_balance_exhausted`. No successful live inference or production ETA validation is claimed.
>
> The project is an evolving engineering foundation—not a production delivery promise.
>
> Repository and evidence: https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm
>
> Feedback welcome on stage definitions, point-in-time event semantics and what evidence should be required before a delivery ETA model is trusted.

### X — concise thread

**Audience:** engineering and ML practitioners.  
**Objective:** explain one technical insight and direct readers to inspectable evidence.

**Post 1**  
A delivery ETA is not just distance ÷ speed. Kitchen prep and courier dispatch happen in parallel. This repo models the lifecycle as O2A + max(FM, Prep) + WT + LM.

**Post 2**  
The hard part is time correctness: a feature must exist when the prediction is made, and a training label must be available at the fit cutoff. Event time and ingestion time are not interchangeable.

**Post 3**  
A pinned public Zomato retrospective benchmark improved MAE by 7.15% over a city-type/hour median baseline on one chronological holdout. It has no independent five-stage labels, so it cannot validate the decomposed operator model.

**Post 4**  
The engineering foundation includes synthetic event/data contracts, five stage-model contracts, temporal embargoes, a local inference path and a feature-allowlisted OpenAI shadow adapter.

**Post 5**  
Transparency matters: 151 tests passed on Python 3.11 and 151 on 3.12. The live UAT OpenAI request is currently blocked by 429 `credit_balance_exhausted`; no production accuracy or successful live inference is claimed.

**Post 6**  
Code, benchmark details and limitations: https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm

### Reddit — community-first discussion

**Audience:** ML engineering, logistics engineering or software architecture communities.  
**Objective:** invite technical discussion, not drive promotion in the opening interaction.

**Initial post (no repository link):**

> **How do you model overlapping kitchen preparation and courier dispatch in delivery ETAs?**
>
> I’m interested in how teams define the boundary between:
>
> - order-created → restaurant-accepted,
> - restaurant-accepted → courier-arrived,
> - restaurant-accepted → food-ready,
> - residual wait after both courier arrival and food readiness,
> - pickup → customer handover.
>
> The modeling question I keep coming back to is whether the first-mile and preparation stages should be represented as parallel paths, with the ETA composed as O2A + max(FM, Prep) + WT + LM.
>
> How do you handle late-arriving lifecycle events and prevent a historical training row from using a signal that was ingested after the prediction timestamp?
>
> I’d especially value examples of event semantics, label availability and chronological evaluation pitfalls.

**Optional disclosure comment (only where community rules permit and after engaging with replies):**

> Disclosure: this question comes from an experimental public repository exploring stage-aware delivery ETA, event-time/ingestion-time correctness and synthetic inference contracts. It is not an operator deployment or a production accuracy claim. The code and limitations are here: https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm

### Instagram — Reel concept

**Audience:** software engineering, AI/ML and product engineering viewers.  
**Objective:** make the stage decomposition intuitive in under 30 seconds.

**Rain-First opening (0–1.2 seconds):** rain hitting a delivery bag or rain-streaked street, with a bold overlay: **“ETA ≠ distance ÷ speed”**. No logo and no face. Use illustrative footage only; do not imply this is project telemetry or that weather is a currently approved model feature.

| Time | Visual | On-screen text / narration |
|---|---|---|
| 0–1.2s | Rain-first visual, tight crop | “ETA ≠ distance ÷ speed” |
| 1.2–5s | Split timeline: kitchen prep / courier dispatch | “Two things can happen in parallel.” |
| 5–10s | Animated five-stage timeline | “O2A + max(FM, Prep) + WT + LM” |
| 10–16s | Timeline with event/ingestion clocks | “Use a signal only after it is available.” |
| 16–22s | Benchmark metric card | “7.15% lower MAE on one historical holdout.” |
| 22–27s | Evidence/guardrail card | “Research prototype. No production ETA promises.” |
| 27–30s | Repository title and code screen | “Explore the code and limitations.” |

**Caption**

Delivery ETA is a lifecycle problem.

Kitchen prep and courier dispatch can overlap. Late events can create leakage. Aggregate benchmark metrics can hide weak segments.

This project explores a five-stage ETA composition, chronological evaluation, point-in-time feature checks and shadow-only inference.

The public-data result is retrospective; stage contracts use synthetic data; live OpenAI inference is currently blocked by API quota. No production ETA promise is claimed.

Code and evidence: https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm

**Hashtags:** #MachineLearning #MLOps #SoftwareEngineering #LogisticsTech #AIEngineering

## 5. Preservation, change log and platform gates

| Variant | Preserved facts | Platform-specific adaptation | Gate |
|---|---|---|---|
| LinkedIn | Formula, benchmark caveats, test counts, UAT quota block | Full technical narrative and architecture trade-offs | Draft |
| X | Formula, 7.15% retrospective result, test counts, UAT limitation | Six concise posts, one idea per post | Draft |
| Reddit | Stage boundaries, event availability, temporal leakage | Community question first; no promotional link in opening post | Draft |
| Instagram | Formula, benchmark caveat, synthetic/live boundary | Rain-first visual hook, 30-second visual sequence, no face/logo | Draft |

**Preservation checks**
- No source claim was upgraded from retrospective/synthetic to production.
- No public-data total-time result was presented as five-stage model accuracy.
- No live OpenAI success was claimed.
- No private data, credentials, operator names or customer information were included.
- No personal anecdote or unverified ownership detail was added.

**Change log:** one canonical project story was adapted to four audiences. LinkedIn retains the full technical explanation; X compresses it into a thread; Reddit leads with an architecture question and withholds self-promotion from the initial interaction; Instagram translates the lifecycle into a visual timeline.

## 6. Content Ledger and approval state

| Draft ID | Platform | SourceRecord IDs | voiceProfileId | Approval ID | Publication state |
|---|---|---|---|---|---|
| DRAFT-LI-2026-12-16 | LinkedIn | SRC-01 to SRC-10 | NOT FOUND | NOT APPROVED | Draft |
| DRAFT-X-2026-12-16 | X | SRC-01 to SRC-10 | NOT FOUND | NOT APPROVED | Draft |
| DRAFT-REDDIT-2026-12-16 | Reddit | SRC-01 to SRC-10 | NOT FOUND | NOT APPROVED | Draft |
| DRAFT-IG-2026-12-16 | Instagram | SRC-01 to SRC-10 | NOT FOUND | NOT APPROVED | Draft |

A reusable approved voice profile and content-bound approval record were not available in the inspected project context. Recent publication history for the connected social accounts was also not available, so the seven-day duplicate check is **NOT VERIFIED**. Do not claim publication or schedule these drafts from this document.

**Provider status:** local drafting/evidence workflow; no verified HumanWrite-X execution is represented here.  
**Approval status:** pending explicit review of each platform version.  
**Publication status:** none.  
**Limitations:** this campaign contains project-specific evidence only; it makes no external social-algorithm, market-trend or platform-ranking claims.
