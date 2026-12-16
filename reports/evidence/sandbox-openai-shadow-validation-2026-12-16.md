# OpenAI Shadow Provider — Sandbox Validation Evidence

**Date:** 2026-12-16 07:34 IST  
**Repository:** `wazimBadSha/delivery-eta-model-ml-algorithm`  
**Source commit tested:** `9e24d547b6d1a0a9a8ff98c4983e6af7cb90aa03` (`main`)  
**Sandbox runtime:** Python 3.13.5  
**Result:** 8 passed, 0 failed (offline provider contract harness)

## Scope and method

The current production `src/delivery_eta/model_providers.py` was fetched from the repository at the source commit above and exercised in this isolated sandbox. The harness supplied only the `STAGES` constant from `stage_training` and used a fake OpenAI Responses client. No API key was loaded, no external provider request was made, and no real operator data was used.

Command:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

Exit code: `0`.

## Sandbox test results

| Test | Result | Evidence |
|---|---:|---|
| Five-stage prediction response is composed using `O2A + max(FM, Prep) + WT + LM` | PASS | Five 10-minute stages compose to 40 minutes; remains uncalibrated and not customer-promise eligible |
| Strict structured-output schema and request configuration | PASS | `json_schema`, strict mode, reasoning effort `none`, output budget 512 tokens |
| External feature allowlist | PASS | `order_hour`, `distance_km`, `zone` are sent; customer ID, precise latitude and arbitrary text are excluded |
| Missing allowlisted features rejected before request | PASS | No Responses API call is issued |
| Quota error metadata is preserved without leaking message/body | PASS | Synthetic 429 / `credit_balance_exhausted` / `insufficient_quota` metadata retained; secret-like marker and raw body absent |
| Incomplete provider response diagnostics | PASS | `incomplete`, `max_output_tokens`, response ID preserved |
| Invalid numeric stage prediction rejected | PASS | Value above 360 minutes rejected |
| Malformed structured output rejected | PASS | Invalid JSON rejected |

Full captured output is in `sandbox-test-output-2026-12-16.txt`; machine-readable results are in `sandbox-openai-shadow-validation-2026-12-16.json`.

## Independent repository CI evidence

The complete repository CI for this source commit also completed successfully:

- Python 3.11: 151 tests passed; Terraform validation and Docker build passed.
- Python 3.12: 151 tests passed; Terraform validation and Docker build passed.

Run: https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm/actions/runs/49695751854

## Live UAT OpenAI smoke result (separate from sandbox tests)

The actual `python scripts/run_openai_shadow_e2e.py` workflow step executed in GitHub Actions UAT at the same source commit. The request reached OpenAI but was rejected with:

- FastAPI comparison status: `502` (our API's upstream-error wrapper)
- OpenAI provider status: `429`
- Provider type: `insufficient_quota`
- Provider code: `credit_balance_exhausted`
- Request ID: `req_ac51e84e2bb44efab0d796017e15ad28`

Workflow: https://github.com/wazimBadsha/delivery-eta-model-ml-algorithm/actions/runs/49695751965

The sanitized UAT artifact is attached to that run. The run did **not** produce a live OpenAI prediction. This is an API organization billing/credit blocker, not a passing live integration test.

## Limitations and release decision

- The offline sandbox tests validate provider request construction, feature filtering, output validation, safe diagnostics and failure handling. They do not validate OpenAI network connectivity or model output quality.
- The full `scripts/run_openai_shadow_e2e.py` was not run locally in the sandbox because the sandbox could not resolve `github.com` to clone the complete repository, and no API credentials were injected into this isolated test environment. The real script was executed by the linked UAT workflow instead.
- No real operator dataset, observed delivery labels, calibration, ETA accuracy assessment or customer-promise qualification was performed.

**Decision:** Offline provider contract validation is PASS. Repository CI is PASS. Live OpenAI shadow integration is **BLOCKED** until the API organization has a usable credit balance and the UAT workflow is rerun successfully. This evidence does not approve production deployment or customer ETA promises.
