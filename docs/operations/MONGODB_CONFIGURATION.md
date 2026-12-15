# MongoDB Atlas configuration

## Target

- Atlas project: `delivery-eta-ml-project`
- Cluster: `delivery-eta-mba`
- Application database: `delivery_eta`

The repository currently provides an environment template only. The application does **not yet** contain a MongoDB repository/connection adapter, and its existing audit and benchmark workflows do not require MongoDB. Do not interpret the presence of these variables as an implemented database integration.

## Local configuration

1. Copy `.env.example` to `.env`.
2. Set `MONGODB_URI` to the Atlas SRV connection string for a dedicated application database user. URL-encode the username/password components when required by MongoDB URI syntax.
3. Keep `MONGODB_DATABASE=delivery_eta` unless the deployment explicitly uses another database.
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

Do not expose secrets to workflows triggered by untrusted fork pull requests. Prefer environment-scoped secrets and approval gates for deployment workflows.

## Atlas access control

Use a dedicated database user scoped to the application database with the minimum role required (normally `readWrite` on `delivery_eta`). Do not use an Atlas administration account as the application runtime identity. Keep Atlas network access restricted to the required application/runner egress addresses; avoid a permanent unrestricted `0.0.0.0/0` rule.

The credentials shared during setup should be rotated before use because they were disclosed in a chat. Remove or disable any no-longer-needed credential after rotation.

## Current implementation boundary

No application database, collections, indexes, or MongoDB client integration are created by this configuration-only change. The first integration change should introduce a typed configuration/connection layer, least-privilege connectivity checks, bounded timeouts, clean shutdown, and tests without connecting the public-dataset CI jobs to production data.
