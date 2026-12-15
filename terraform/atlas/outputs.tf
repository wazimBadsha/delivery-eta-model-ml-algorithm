output "runtime_username" {
  description = "Provisioned runtime database username (not a credential)."
  value       = mongodbatlas_database_user.delivery_eta_runtime.username
}

output "custom_role_name" {
  description = "Collection-scoped custom role assigned to the runtime user."
  value       = mongodbatlas_custom_db_role.delivery_eta_runtime.role_name
}

output "database_name" {
  description = "Database to use in MONGODB_DATABASE."
  value       = var.database_name
}
