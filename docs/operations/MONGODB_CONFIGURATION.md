# MongoDB Atlas configuration and event ingestion

## Target environment

- Atlas project: `delivery-eta-ml-project`
- Cluster: `delivery-eta-mba`
- Provider/region: AWS / Mumbai (`AP_SOUTH_1`)
- Current tier: Free
- Application database: `delivery_eta`

The cluster connection was verified through the MongoDB Atlas connector. The application database and seven empty collections exist. Existing `sample_mflix` sample data was not modified.

## Collections

| Collection | Responsibility |
|---|---|
| `source_systems` | Approved source system/schema-version registry |
| `event_mappings` | Immutable source-event to canonical lifecycle mappings |
| `ingestion_runs` | Batch status and aggregate inserted/duplicate/conflict counts |
| `operational_events` | Normalized lifecycle events, event time and ingestion time |
| `dataset_snapshots` | Immutable operator snapshot metadata and provenance references |
| `data_quality_reports` | Aggregate ingestion/snapshot verification audit evidence |
| `model_experiments` | Model experiment metadata and evaluation references |

No raw operator/customer/courier data is stored by manifest registration. Event ingestion intentionally stores the minimal event envelope and no arbitrary source payload.

## Index and idempotency contract

The Atlas bootstrap created ordinary secondary query indexes. A later snapshot-audit lookup index, `snapshot_id_1_created_at_-1`, was added to `data_quality_reports` for audit history queries. The live database currently has 22 indexes in total (7 built-in `_id_` indexes plus 15 secondary indexes). Secondary indexes are not the idempotency guarantee.

The application uses MongoDB's built-in unique `_id` with a deterministic SHA-256 identity derived from the source-system identity and source event ID. This is the write-side idempotency constraint. A replay with the same identity and same content is counted as a duplicate. Reusing the same identity with different content is counted as a conflict; the existing record is not overwritten.

Event records preserve both source `event_time` and source `ingested_at`, normalized to UTC. Server receipt time is stored separately. Do not replace source ingestion time with API receipt time.

## Application setup

Install the app extra (includes PyMongo):

```bash
python -m pip install -e ".[app]"
```

Copy `.env.example` to `.env`, replace the placeholders, then export its values into your shell before running the API or CLI:

```bash
set -a
source .env
set +a
```

The application reads process environment variables; it does not automatically load `.env` files.

Configure these values:

| Variable | Purpose |
|---|---|
| `MONGODB_URI` | Atlas SRV URI for the restricted application database user |
| `MONGODB_DATABASE` | Application database; defaults to `delivery_eta` |
| `DELIVERY_ETA_INGESTION_TOKEN` | Machine-to-machine token; at least 32 characters |

Generate a unique high-entropy token and store it in a secret manager. Do not paste it into chat, commit it, or put it in a workflow file. The API does not enable ingestion unless both MongoDB and this token are configured.

The API creates one reusable PyMongo client per process, verifies connectivity at startup, checks that the expected collection scaffold exists, and closes the client at shutdown. It currently leaves PyMongo's connection-pool defaults in place; tune these only after measuring worker count, peak concurrent database operations and Atlas connection usage.

The root `.gitignore` excludes `.env`. Never commit a populated `.env`.

## Register an approved operator manifest

First validate the manifest:

```bash
delivery-eta validate-intake-manifest /secure/path/operator-export-manifest.json
```

After the data-owner, privacy, semantic and point-in-time approval references have been independently verified, register the metadata:

```bash
delivery-eta register-intake-manifest /secure/path/operator-export-manifest.json \
  --confirm-operator-approvals
```

This command requires `MONGODB_URI`. It registers source-system/schema metadata, approved event mappings, and the snapshot reference/checksum/row-count/window metadata. It does **not** upload the referenced snapshot, verify the referenced approvals, or certify training readiness. It stores no raw event rows. The snapshot remains `declared_pending_snapshot_audit` until the separate snapshot verification and event audit are completed.

The explicit CLI flag is an operator acknowledgement, not an approval system. A structurally valid manifest and a successful registration are not proof of data authorization, privacy controls, semantic correctness, representativeness or point-in-time validity.

## Manifest-bound operator snapshot audit

After the manifest has been structurally validated and its data-owner, privacy, semantic and point-in-time approvals have been independently verified, run the local snapshot audit:

```bash
delivery-eta audit-intake-snapshot \
  /secure/path/operator-export-manifest.json \
  /secure/path/operator-export.csv \
  --confirm-operator-approvals \
  --output reports/generated/operator-snapshot-audit.json
```

The command reads the CSV locally and verifies the exact bytes against the manifest SHA-256 and row count. It enforces a 16 MiB file bound, 50,000-row bound, UTF-8 CSV, strict header allowlist, source/schema matching, approved source-event mappings and the declared event-time window. Source-specific column names are supported through the manifest. The normalized event stream is held in memory and passed to the existing aggregate lifecycle audit.

A successful audit returns an opaque snapshot identity, checksum/row-count status, source contract summary and aggregate event-audit metrics. It does not return order IDs, source event IDs, local paths or row values. The raw snapshot is not uploaded to Atlas. Exit codes: `0` verified with passing lifecycle checks, `1` verified with lifecycle warnings, `2` rejected or incomplete.

To persist only the aggregate report, first register the manifest with `register-intake-manifest`, then use `--record-in-mongodb`. The repository requires a matching registered snapshot identity/checksum/row count and validates the report's version, status consistency and aggregate-only field structure before inserting into `data_quality_reports`. The report ID is deterministic from the opaque snapshot identity and report digest; identical retries are idempotent. Each distinct report remains append-only. The `snapshot_id_1_created_at_-1` index supports ordered history lookups.

This is evidence of content and structural checks only. It does not independently verify approval references, certify event semantics, prove representativeness, establish point-in-time feature lineage, or mark the snapshot training-ready. No operator snapshot has been supplied or audited yet; the Atlas application collections remain empty. Public-data CI does not connect to Atlas.

## Authenticated event ingestion API

Once the source/schema and event mappings are registered, the API accepts:

```http
POST /api/v1/events/ingest
Content-Type: application/json
X-Delivery-ETA-Ingestion-Token: <secret>
```

Example request shape (use pseudonymous identifiers only):

```json
{
  "source_system": "oms",
  "schema_version": "v3",
  "events": [
    {
      "event_id": "source-event-001",
      "order_id": "pseudonymous-order-001",
      "event_type": "ORDER_CREATED",
      "event_time": "2026-12-01T10:00:00+05:30",
      "ingested_at": "2026-12-01T10:00:02+05:30"
    }
  ]
}
```

The endpoint accepts 1–500 events per request. Each event must have timezone-aware source event and ingestion timestamps. Unknown JSON fields (including arbitrary payload fields) are rejected. Source event types must have approved mappings for the exact source system and schema version.

Responses contain aggregate counts and an ingestion-run ID only. Unregistered sources and missing mappings return `409`; invalid authentication returns `401`; disabled ingestion returns `503`. Identity conflicts return `409` with aggregate counts. A failed batch may have already persisted earlier events; retry is safe because event identity is deterministic, and the ingestion-run record records the outcome. The operation is per-event idempotent, not a multi-document ACID transaction.

The token is a temporary single shared machine credential for a controlled pilot boundary. It is not per-source authorization or a replacement for a mature identity system. Before exposing this endpoint beyond a trusted private integration, add per-source credentials or signed requests, rate limiting, network restrictions and rotation/incident procedures.

## Atlas access control and secrets

The Atlas users previously shared in chat currently have broad `atlasAdmin` roles. Do not use an Atlas administrator as the application runtime identity. Create a dedicated database user with only `readWrite` on `delivery_eta`, restricted to the intended cluster, and rotate the credentials that were disclosed in chat before using them.

Keep Atlas network access restricted to the required application egress addresses; do not use a permanent unrestricted `0.0.0.0/0` rule.

GitHub Actions does not currently have the application secret configured. The available GitHub connector cannot manage the Actions secrets API. When a workflow genuinely needs database access, configure `MONGODB_URI` as a repository/environment secret, `MONGODB_DATABASE` as a variable, and the ingestion token as a secret. Do not expose secrets to untrusted fork pull requests. Current public-dataset CI must remain independent of operator data.

## Current implementation boundary

Implemented in the repository: environment-backed configuration, reusable client lifecycle, collection-scaffold validation, approved manifest metadata registration, authenticated bounded event ingestion, deterministic idempotency, immutable-content conflict detection, local manifest-bound snapshot verification, canonical event-audit reuse and idempotent aggregate audit evidence persistence. Unit/API/CLI/repository tests cover these boundaries.

Not yet implemented: live Atlas application-user credentials in the deployed runtime, GitHub Actions secret wiring, source-system-specific authentication, raw snapshot upload to an approved durable object store, scalable bulk ingestion beyond the bounded local audit, transactional batch semantics, streaming/GPS feeds, point-in-time feature construction, stage models or model-backed ETA serving. The snapshot audit can inspect a locally available CSV but does not fetch the source export or independently verify approval references.

The Atlas cluster is Free tier. Review capacity, backup/restore, availability and cost before using it for a production pilot.
