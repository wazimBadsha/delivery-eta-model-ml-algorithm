# MongoDB Atlas configuration

## Target environment

- Atlas project: `delivery-eta-ml-project`
- Cluster: `delivery-eta-mba`
- Provider/region: AWS / Mumbai (`AP_SOUTH_1`)
- Current tier: Free
- Application database: `delivery_eta`

The cluster connection was verified through the MongoDB Atlas connector. The `delivery_eta` database and its initial empty collection/index scaffold have been created. Existing `sample_mflix` sample data was not modified.

## Provisioned collections

| Collection | Responsibility |
|---|---|
| `source_systems` | Registry of approved source systems and their ownership/status metadata |
| `event_mappings` | Mapping from source event names to canonical lifecycle event types |
| `ingestion_runs` | Ingestion execution, watermark, status and provenance metadata |
| `operational_events` | Normalized lifecycle events with source event time and ingestion time |
| `dataset_snapshots` | Immutable analytical snapshot metadata and source lineage |
| `data_quality_reports` | Aggregate audit and readiness reports linked to ingestion runs |
| `model_experiments` | Model experiment metadata, evaluation references and promotion history |

The collections are empty. No operator/customer/courier data was inserted.

## Provisioned secondary indexes

- `source_systems`: `source_system_id`
- `event_mappings`: `(source_system_id, source_event_type)`, `canonical_event_type`
- `ingestion_runs`: `(source_system_id, started_at DESC)`, `(status, started_at DESC)`
- `operational_events`: `(source_system_id, source_event_id)`, `(order_id, event_time)`, `(canonical_event_type, event_time)`, `ingested_at`
- `dataset_snapshots`: `snapshot_id`, `(source_system_id, created_at DESC)`
- `data_quality_reports`: `(ingestion_run_id, created_at DESC)`
- `model_experiments`: `experiment_id`, `(model_family, stage, created_at DESC)`

These are ordinary query indexes; they are **not unique indexes**. Application ingestion must not assume they enforce idempotency. The application integration should add reviewed unique constraints (including a source-scoped event identity) and transactional/atomic upsert behavior where appropriate, with migration tests before ingestion is enabled.

## Local configuration

1. Copy `.env.example` to `.env`.
2. Set `MONGODB_URI` to the Atlas SRV connection string for a dedicated application database user. URL-encode username/password components when required by MongoDB URI syntax.
3. Keep `MONGODB_DATABASE=delivery_eta` unless a deployment explicitly uses another database.
4. Keep `.env` local. The root `.gitignore` excludes it.

Do not place credentials in source files, documentation, workflow YAML, commit messages, issues, or pull requests. Never commit a populated `.env`.

## GitHub Actions configuration

When a future workflow actually needs database connectivity, configure these through **Repository → Settings → Secrets and variables → Actions**:

| Name | GitHub setting | Value |
|---|---|---|
| `MONGODB_URI` | Repository secret | Full Atlas SRV URI for the restricted application user |
| `MONGODB_DATABASE` | Repository variable | `delivery_eta` |

Reference them only in the workflow job that needs the database:

```yaml
env:
  MONGODB_URI: ${{ secrets.MONGODB_URI }}
  MONGODB_DATABASE: ${{ vars.MONGODB_DATABASE }}
```

Do not expose secrets to workflows triggered by untrusted fork pull requests. Prefer environment-scoped secrets and approval gates for deployment workflows. The repository secret has **not** been configured through the current GitHub connector; its available endpoints do not expose the GitHub Actions secrets API.

## Atlas access control

Use a dedicated database user scoped to the application database with the minimum role required (normally `readWrite` on `delivery_eta`). Do not use an Atlas administration account as the application runtime identity. The currently listed user accounts have broad `atlasAdmin` privileges; they are unsuitable for application runtime use. Create a separately scoped application user before enabling application writes.

Keep Atlas network access restricted to the required application/runner egress addresses; avoid a permanent unrestricted `0.0.0.0/0` rule. Credentials shared in chat should be rotated before use.

## Implementation boundary

This Atlas bootstrap is infrastructure only. The repository has an environment template and connection documentation, but the application does not yet contain a MongoDB client/repository adapter, ingestion pipeline, persistence layer or CI connectivity. The next implementation should introduce typed configuration, least-privilege connectivity checks, bounded connection/query timeouts, clean shutdown, schema/index migrations, idempotent writes and tests. Public-dataset CI should remain independent of operator data.
