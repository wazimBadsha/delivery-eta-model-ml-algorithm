# Atlas credential rotation runbook

1. Inventory active database users and remove application use of any administrator identity.
2. Apply `terraform/atlas` with an authorized Project Owner / Database Access Admin identity. Inject the new runtime password through the secret manager as `TF_VAR_runtime_password`; do not pass it in command-line flags or write it to tfvars.
3. Store the resulting URI in the deployment secret manager as `MONGODB_URI`; keep `DELIVERY_ETA_INGESTION_TOKEN` independent and at least 32 characters.
4. Deploy to a single controlled canary. Verify `/healthz`, `/readyz`, manifest registration, a test ingestion replay and conflict handling.
5. Confirm Atlas user roles and cluster scope by reading back the Atlas user definition. Confirm the application identity cannot access unrelated databases or perform delete/DDL operations.
6. After the canary succeeds, switch all instances, revoke superseded application credentials and rotate any administrator secrets previously disclosed in chat through the authorized Atlas console.
7. Record rotation timestamps and verification references without recording secret values. Never commit .env files, Terraform state or plans containing sensitive data.

Rollback: restore the last known valid runtime secret from the secret manager, redeploy, verify the app, then investigate before revoking any remaining identity. Rotate again after remediation.
