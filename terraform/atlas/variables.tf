variable "atlas_project_id" {
  description = "MongoDB Atlas project ID."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-fA-F]{24}$", var.atlas_project_id))
    error_message = "atlas_project_id must be a 24-character hexadecimal ID."
  }
}

variable "cluster_name" {
  description = "The single Atlas cluster this runtime user can access."
  type        = string
  default     = "delivery-eta-mba"
}

variable "database_name" {
  description = "Application database that contains the seven Delivery ETA collections."
  type        = string
  default     = "delivery_eta"

  validation {
    condition     = can(regex("^[A-Za-z0-9_-]{1,63}$", var.database_name))
    error_message = "database_name contains unsupported characters."
  }
}

variable "runtime_username" {
  description = "Dedicated machine identity; do not reuse an Atlas administrator."
  type        = string
  default     = "delivery_eta_runtime"
}

variable "runtime_password" {
  description = "Password supplied by a secret manager and passed through the provider write-only field."
  type        = string
  sensitive   = true
  ephemeral   = true
}

variable "runtime_password_version" {
  description = "Increment whenever runtime_password is rotated."
  type        = number
  default     = 1

  validation {
    condition     = var.runtime_password_version >= 1 && floor(var.runtime_password_version) == var.runtime_password_version
    error_message = "runtime_password_version must be a positive integer."
  }
}
