locals {
  application_collections = toset([
    "source_systems",
    "event_mappings",
    "ingestion_runs",
    "operational_events",
    "dataset_snapshots",
    "data_quality_reports",
    "model_experiments",
  ])

  collection_privileges = flatten([
    for collection in local.application_collections : [
      for action in ["FIND", "INSERT", "UPDATE"] : {
        action          = action
        database_name   = var.database_name
        collection_name = collection
      }
    ]
  ])
}

resource "mongodbatlas_custom_db_role" "delivery_eta_runtime" {
  project_id = var.atlas_project_id
  role_name  = "delivery_eta_runtime_v1"

  # Collection-level read/write only. No delete, drop, index or admin actions.
  dynamic "actions" {
    for_each = local.collection_privileges

    content {
      action = actions.value.action

      resources {
        database_name   = actions.value.database_name
        collection_name = actions.value.collection_name
      }
    }
  }

  # The API startup scaffold check calls list_collection_names().
  actions {
    action = "LIST_COLLECTIONS"

    resources {
      database_name = var.database_name
    }
  }
}

resource "mongodbatlas_database_user" "delivery_eta_runtime" {
  project_id          = var.atlas_project_id
  username            = var.runtime_username
  auth_database_name  = "admin"
  password_wo         = var.runtime_password
  password_wo_version = var.runtime_password_version

  # Atlas custom roles are assigned against the admin authentication database.
  roles {
    role_name     = mongodbatlas_custom_db_role.delivery_eta_runtime.role_name
    database_name = "admin"
  }

  scopes {
    name = var.cluster_name
    type = "CLUSTER"
  }
}
