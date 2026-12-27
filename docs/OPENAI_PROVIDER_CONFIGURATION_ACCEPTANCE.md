# OpenAI Provider Configuration Acceptance

## Scope

The OpenAI shadow adapter accepts a model identifier from runtime configuration. The constructor must reject malformed values deterministically before creating a provider request.

## Acceptance criteria

- The model identifier must be a string.
- It must be non-empty and no longer than 128 characters.
- It must not contain whitespace.
- Invalid values raise a controlled `ValueError`; they must not leak `TypeError` or `AttributeError` from `len()` or character iteration.
- Validation happens during adapter construction, before `responses.create()` can be called.
- Valid identifiers retain existing behavior; this change does not add a model allowlist or claim that the configured model exists.

## Evidence boundary

These checks validate local configuration shape only. They do not prove model availability, API quota, billing status, live connectivity, response quality, operator-data approval or ETA accuracy. Live UAT remains subject to [issue #29](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/issues/29). Real-world validation remains subject to [issue #36](https://github.com/wazimBadSha/delivery-eta-model-ml-algorithm/issues/36).

The public Zomato dataset and synthetic event fixtures remain research/demo-only and are not operator validation evidence.
