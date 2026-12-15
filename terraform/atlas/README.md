# Atlas least-privilege runtime identity

This Terraform stack provisions a project-level custom role and a cluster-scoped database user. It does **not** change the Atlas access list, rotate existing administrator credentials, configure application secrets, or insert operational data.

## Permissions

The custom role grants only:

- `FIND`, `INSERT`, and `UPDATE` on each of the seven application collections in `delivery_eta`.
- `LIST_COLLECTIONS` on the `delivery_eta` database for the application's startup scaffold check.

It does not grant delete, drop, index/DDL, database administration, cluster administration, or access to other databases. The custom role is project-level in Atlas, while the user scope limits which cluster the identity can access.

## Apply

Use Terraform 1.11+ and MongoDB Atlas provider 2.20.x. Provide Atlas provider authentication through `MONGODB_ATLAS_PUBLIC_KEY` and `MONGODB_ATLAS_PRIVATE_KEY`. Inject the runtime password from a secret manager as the `TF_VAR_runtime_password` environment variable. Do not save it in a .tfvars file or pass it as a command-line argument.

```bash
cd terraform/atlas
export TF_VAR_runtime_password="$(your-secret-manager-command)"
terraform init
terraform validate
terraform plan -var="atlas_project_id=$ATLAS_PROJECT_ID"
terraform apply -var="atlas_project_id=$ATLAS_PROJECT_ID"
unset TF_VAR_runtime_password
```

The password uses the provider's write-only `password_wo` attribute and an ephemeral Terraform variable. It is not written to Terraform state or plan files. Protect the Terraform state backend regardless; never upload state, plan output, or variable files to Git.

For rotation, create the new value in the secret manager, increment `runtime_password_version`, apply, update the application's `MONGODB_URI`, verify connectivity, and revoke any superseded runtime credential. Existing `atlasAdmin` users remain untouched until an Atlas administrator performs an independently authorized rotation.

## Post-apply verification

1. Confirm the custom role has the exact seven collection grants and one database-level `LIST_COLLECTIONS` grant.
2. Confirm the user shows only `delivery_eta_runtime_v1` and scope `delivery-eta-mba`.
3. Confirm no `atlasAdmin`, `readWriteAnyDatabase`, `dbAdminAnyDatabase`, or broader inherited role is assigned.
4. Configure `MONGODB_URI` and `DELIVERY_ETA_INGESTION_TOKEN` in the deployment secret manager. The ingestion token must be separate from the database password.
5. Keep Atlas network access restricted to known application egress addresses; no permanent `0.0.0.0/0` entry is allowed.

**Live status:** this stack is code only until applied with Atlas Project Owner / Database Access Admin credentials. No user is created by committing this Terraform.
