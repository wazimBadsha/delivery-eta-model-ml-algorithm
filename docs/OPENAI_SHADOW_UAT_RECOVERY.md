# OpenAI Shadow UAT — Recovery and Acceptance Gate

**Purpose:** Safely resume the credentialed OpenAI shadow smoke test after a provider-side quota failure. This runbook covers API connectivity only. It does not validate ETA accuracy, operator semantics, calibration, or production readiness.

## Last verified external attempt

- Workflow: [OpenAI Shadow Model E2E run #49695751965](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49695751965)
- Observed: credential and model-variable presence checks passed; dependency installation passed; the request reached OpenAI; the provider returned HTTP 429 with `insufficient_quota` and `credit_balance_exhausted`; the FastAPI comparison route surfaced HTTP 502; no prediction was obtained.
- Evidence upload step completed. Treat the run as a failed live integration, not a successful smoke test.
- Repository CI remains a separate signal: [main CI run #49915815536](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/actions/runs/49915815536) passed on Python 3.11 and 3.12.

## Diagnose the exact 429 code before retrying

OpenAI uses HTTP 429 for different conditions. Do not treat every 429 as a transient rate-limit event.

| Provider code | Interpretation | Required response |
|---|---|---|
| `credit_balance_exhausted` | Prepaid API credit balance depleted | Project/organization billing owner restores usable credits; do not retry until confirmed |
| `project_spend_limit_exceeded` | Project hard spend limit reached | Authorized project owner reviews the project limit |
| `organization_spend_limit_exceeded` | Organization hard spend limit reached | Authorized organization owner reviews the limit |
| `organization_usage_limit_exceeded` | Organization usage allowance reached | Organization owner requests/reviews an approved usage limit |
| `rate_limit_exceeded` | Requests/tokens exceeded a rate window | Reduce request rate/token load; honor `Retry-After`; bounded backoff |
| `slow_down` | Traffic ramp is too abrupt | Reduce traffic and ramp gradually; honor `Retry-After` |

A generic `insufficient_quota` type is not sufficient to determine the remedy. Preserve the specific provider error code and HTTP status. Billing/spend exhaustion is not fixed by retry loops or a longer timeout. The SDK adapter currently disables automatic retries; keep that behavior for quota errors.

## Authorized recovery procedure

1. The OpenAI project/organization owner checks the same project used by the UAT Actions secret.
2. Restore prepaid credits or adjust the relevant approved usage/spend limit as indicated by the exact error code.
3. Confirm that the configured model identifier is enabled for that same organization/project and supported by the Responses API structured-output request.
4. Do not share API keys in issues, PR comments, logs or this repository. Rotate any credential that may have been exposed.
5. A maintainer manually dispatches `.github/workflows/openai-shadow-e2e.yml` after the owner confirms the billing/access change has taken effect.
6. Preserve the workflow run URL and sanitized artifact. A successful result proves only that the Responses API adapter and FastAPI shadow route completed the synthetic contract.

## Acceptance criteria for a successful connectivity smoke test

- [ ] UAT secret and model variable are present without exposing their values.
- [ ] Provider request returns successfully using the configured Responses API model.
- [ ] Structured output contains exactly O2A, FM, Prep, WT and LM.
- [ ] Every stage prediction is finite and within the API contract's 0–360 minute bound.
- [ ] API response identifies the external result as an uncalibrated shadow candidate.
- [ ] Local reference result remains independently available and unchanged.
- [ ] `customer_promise_eligible` remains `false`.
- [ ] Sanitized evidence is uploaded and the run is green.

## Explicit non-acceptance

Even a green live smoke test does **not** establish:

- ETA accuracy or superiority of OpenAI versus the local model;
- calibration, SLA compliance or customer-promise eligibility;
- validity of the synthetic feature values as operator data;
- approval to send identifiable or sensitive operational data to an external provider;
- production deployment, availability, cost suitability or operational ownership.

Real-world model validation remains blocked on an approved representative operator export, signed event semantics, point-in-time feature provenance, independent privacy/data-owner approval, and observed delivery outcomes. The public Zomato dataset and synthetic fixtures remain research/demo only.

## References

- [OpenAI API rate-limit and 429 troubleshooting](https://developers.openai.com/api/docs/guides/rate-limits)
- [OpenAI API error codes](https://developers.openai.com/api/docs/guides/error-codes)
- [Responses API migration and structured-output guidance](https://developers.openai.com/api/docs/guides/migrate-to-responses)
- [Repository issue #29 — restore quota and confirm model access](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/issues/29)
