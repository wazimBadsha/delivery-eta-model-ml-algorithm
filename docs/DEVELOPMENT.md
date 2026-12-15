# Local Development

## Requirements

- Python 3.11 or newer.
- No runtime third-party dependencies are required for the initial audit/baseline toolkit.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
```

## Run tests

```bash
python -m unittest discover -s tests -v
```

## Validate an operator export intake manifest

The manifest records provenance and operator approval references without containing the raw export. It is a structural gate only; a valid manifest does not prove data authorization, event semantics, representativeness or training readiness.

```bash
delivery-eta validate-intake-manifest /secure/path/operator-export-manifest.json \
  --output reports/generated/intake-manifest-audit.json
```

A structurally valid manifest exits with status `0`; invalid JSON or an invalid manifest exits with status `2`. Diagnostics contain error codes and counts only. Keep the raw export and manifest in the operator's approved access-controlled storage, not in Git.

## Profile a dataset

```bash
delivery-eta profile /path/to/orders.csv \
  --timestamp-column order_created_at \
  --target-column delivery_time_min \
  --output reports/generated/data-profile.json
```

CSV timestamp values must be ISO-8601. The profiler separately reports timezone-naive timestamps; they must be normalized using the source system's actual timezone before chronological splitting.

## Evaluate a zone-hour median baseline

The dataset must include a timezone-aware timestamp column, zone column, hour/cohort column and strictly positive target duration.

```bash
delivery-eta baseline /path/to/orders.csv \
  --timestamp-column order_created_at \
  --test-start 2026-01-01T00:00:00+00:00 \
  --zone-column zone_id \
  --hour-column order_hour \
  --target-column delivery_time_min
```

The cutoff must be selected before looking at test outcomes. Compare all future models on the same temporal holdout. The zone-hour baseline is a sanity benchmark, not evidence of production readiness.

## MongoDB environment configuration

Copy `.env.example` to `.env` and set the Atlas URI using a dedicated least-privilege database user. The real `.env` file is ignored by Git; never commit populated credentials.

For GitHub Actions, configure `MONGODB_URI` as a repository/environment secret and `MONGODB_DATABASE` as a repository variable in **Settings → Secrets and variables → Actions**. Do not add credentials to workflow files. See [MongoDB Atlas configuration](operations/MONGODB_CONFIGURATION.md).

This is configuration scaffolding only: the current application and CI workflows do not yet connect to MongoDB.

## Synthetic fixture

`tests/fixtures_synthetic_orders.csv` is a tiny synthetic file for CLI smoke testing only. It is not real operational data and must never be used to claim model performance.

## Dataset handling

Keep raw production data outside Git. Use access-controlled storage, document licensing and provenance, minimize retained customer/courier location data and commit only safe schemas or aggregated artifacts after review.
