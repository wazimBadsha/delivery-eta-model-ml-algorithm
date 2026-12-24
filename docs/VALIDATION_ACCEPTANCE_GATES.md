# Validation Acceptance Gates

This document separates three evidence classes that must not be conflated.

## Gate A — Repository and offline contract validation

Purpose: verify deterministic code behavior without external provider calls or operator data.

Required evidence:
- CI passes on every supported Python version.
- Unit, API, CLI and static workflow-policy tests pass.
- Synthetic onboarding and fixture-based tests remain explicitly labeled synthetic.
- No live OpenAI request is made by the standard CI workflow.
- Test artifacts contain no credentials or raw operator/customer data.

Passing Gate A proves repository behavior only. It does not prove provider connectivity, ETA accuracy or production readiness.

## Gate B — OpenAI shadow connectivity UAT

Purpose: verify the optional OpenAI Responses adapter through the FastAPI comparison route using an approved synthetic feature payload.

Preconditions:
- Project owner confirms usable API quota/billing and configured model access.
- Project owner authorizes the UAT environment and possible provider charges.
- The manual workflow's explicit cost/data confirmation is enabled.
- The workflow change in PR #34 is reviewed and merged before relying on its manual-only and step-scoped credential behavior. On the current `main` revision, the workflow still has a `push` trigger; PR #34 proposes removing it.

Acceptance:
- A real provider response is received and passes the adapter's strict response-schema and bounds validation.
- FastAPI comparison completes without changing the local reference prediction.
- OpenAI remains shadow-only and `customer_promise_eligible=false`.
- Sanitized evidence is retained; no secret, raw customer/operator data or sensitive prompt content is uploaded.

A successful Gate B proves connectivity and integration-contract behavior only. It is not a model-accuracy result and does not authorize customer-facing predictions.

Known prior evidence: live run [#49695751965](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49695751965) reached the provider and failed with HTTP 429 `insufficient_quota` / `credit_balance_exhausted`; no prediction was obtained. Recovery is tracked in [issue #29](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/issues/29).

## Gate C — Real-world ETA validation and production readiness

Preconditions (all independently approved):
- Representative operator event exports obtained through an approved channel.
- Immutable source manifest with verified checksum, row count and schema.
- Signed-off source event semantics, timezone rules, corrections, late-arrival and duplicate/replay behavior.
- Evidence that every feature was available at the prediction timestamp (not merely present in a retrospective export).
- Observed stage and total-delivery outcomes with label-availability timestamps.
- Privacy/data-owner approval and documented retention/access controls.
- Routing/GPS feed contracts, freshness semantics and authorized credentials where those features are used.
- Named deployment owner, runtime identity, secrets/network ownership, monitoring and rollback responsibility.

Acceptance:
- Chronological, leakage-safe train/validation/test partitions are derived from approved operator records.
- Stage-level and total ETA metrics, segment diagnostics, calibration/coverage and uncertainty are reported on a disjoint later holdout.
- Baselines and candidate models are compared on identical eligible records.
- Data quality, missingness, late-event, drift and feature-freshness behavior meet pre-agreed thresholds.
- Independent model, operations and data-owner review is recorded.
- Promotion remains disabled unless the repository's explicit promotion gates and approval process are satisfied.

No Gate C evidence may be inferred from the public Zomato dataset or synthetic event fixtures. Those sources remain retrospective research and demonstration/contract-test material respectively.

## Current checkpoint (2026-12-25)

- `main`: `b35fe685102282da9d63df240daefdbccaa8b1cb`.
- Main CI run [#51596935123](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/51596935123) passed the Python 3.11 and 3.12 test jobs.
- PR #34 proposes manual-only OpenAI UAT, explicit cost confirmation, step-scoped credentials and offline workflow-policy tests. Its head checks [run #51447518066](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/51447518066) passed on Python 3.11 and 3.12, but PR #34 remains open and unmerged.
- Current `main` still contains the prior push-triggered live workflow. Do not describe PR #34's proposed safeguards as already active on `main`.
- Gate B remains blocked by unconfirmed usable quota/model access and owner authorization.
- Gate C remains blocked by missing approved operator exports, source semantics, point-in-time feature provenance, routing/GPS inputs and deployment ownership.

No production model, live operator dataset, customer-promise eligibility or production integration is claimed by this document.
