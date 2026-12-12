locals {
  required_apis = toset([
    "cloudresourcemanager.googleapis.com",
    "aiplatform.googleapis.com",
    "run.googleapis.com",
    "cloudbuild.googleapis.com",
    "artifactregistry.googleapis.com",
    "secretmanager.googleapis.com",
    "sqladmin.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "sts.googleapis.com",
  ])
}

# 1. Enable required Google Cloud APIs (Vertex AI, Cloud Run, Cloud SQL, Artifact Registry, Secret Manager)
resource "google_project_service" "apis" {
  for_each           = local.required_apis
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# 2. Dedicated Service Account for the Wiel Backend (Cloud Run + Vertex AI + Cloud SQL)
resource "google_service_account" "backend" {
  project      = var.project_id
  account_id   = "${var.service_name}-sa"
  display_name = "Wiel Backend Service Account"
  description  = "Identity for Wiel Cloud Run backend: keyless Vertex AI (Gemini 4 Neon/Carbon/Hydrogen), Cloud SQL PostgreSQL, and Secret Manager"
  depends_on   = [google_project_service.apis["iam.googleapis.com"]]
}

# 3. Least-privilege IAM roles for the Backend Service Account
resource "google_project_iam_member" "vertex_ai_user" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.backend.email}"
}

resource "google_project_iam_member" "cloudsql_client" {
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.backend.email}"
}

resource "google_project_iam_member" "log_writer" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${google_service_account.backend.email}"
}

resource "google_project_iam_member" "metric_writer" {
  project = var.project_id
  role    = "roles/monitoring.metricWriter"
  member  = "serviceAccount:${google_service_account.backend.email}"
}

# 4. Artifact Registry Docker repository for Wiel container images
resource "google_artifact_registry_repository" "repo" {
  project       = var.project_id
  location      = var.region
  repository_id = var.service_name
  description   = "Docker images for Wiel FastAPI backend"
  format        = "DOCKER"
  depends_on    = [google_project_service.apis["artifactregistry.googleapis.com"]]
}

# 5. Cloud SQL for PostgreSQL 16 (managed relational & time-series store)
resource "google_sql_database_instance" "postgres" {
  project             = var.project_id
  name                = "${var.service_name}-pg"
  database_version    = "POSTGRES_16"
  region              = var.region
  deletion_protection = false

  settings {
    tier              = var.db_tier
    edition           = "ENTERPRISE"
    availability_type = "ZONAL"
    disk_type         = "PD_SSD"
    disk_size         = 10
    disk_autoresize   = true

    ip_configuration {
      ipv4_enabled = true
    }

    backup_configuration {
      enabled = false
    }
  }

  depends_on = [google_project_service.apis["sqladmin.googleapis.com"]]
}

resource "google_sql_database" "app" {
  project  = var.project_id
  instance = google_sql_database_instance.postgres.name
  name     = var.db_name
}

resource "random_password" "db_password" {
  length           = 28
  special          = true
  override_special = "!#$%&*()-_=+[]{}<>:?"
}

resource "google_sql_user" "app" {
  project  = var.project_id
  instance = google_sql_database_instance.postgres.name
  name     = var.db_user
  password = random_password.db_password.result
}

# 6. Secret Manager secrets (PostgreSQL password + optional direct Gemini API key fallback)
resource "google_secret_manager_secret" "db_password" {
  project   = var.project_id
  secret_id = "${var.service_name}-db-password"
  replication {
    auto {}
  }
  depends_on = [google_project_service.apis["secretmanager.googleapis.com"]]
}

resource "google_secret_manager_secret_version" "db_password" {
  secret      = google_secret_manager_secret.db_password.id
  secret_data = random_password.db_password.result
}

resource "google_secret_manager_secret_iam_member" "db_password_access" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.db_password.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.backend.email}"
}

resource "google_secret_manager_secret" "gemini_api_key" {
  project   = var.project_id
  secret_id = "${var.service_name}-gemini-api-key"
  replication {
    auto {}
  }
  depends_on = [google_project_service.apis["secretmanager.googleapis.com"]]
}

resource "google_secret_manager_secret_iam_member" "gemini_secret_access" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.gemini_api_key.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.backend.email}"
}

# 7. Cloud Run v2 Service (enabled when var.deploy_cloud_run = true after image push)
resource "google_cloud_run_v2_service" "backend" {
  count    = var.deploy_cloud_run ? 1 : 0
  project  = var.project_id
  name     = var.cloud_run_service_name
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    service_account  = google_service_account.backend.email
    session_affinity = true
    timeout          = "900s"

    scaling {
      min_instance_count = 0
      max_instance_count = 2
    }

    volumes {
      name = "cloudsql"
      cloud_sql_instance {
        instances = [google_sql_database_instance.postgres.connection_name]
      }
    }

    containers {
      image = var.container_image

      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
      }

      volume_mounts {
        name       = "cloudsql"
        mount_path = "/cloudsql"
      }

      env {
        name  = "GCP_PROJECT_ID"
        value = var.project_id
      }
      env {
        name  = "GCP_REGION"
        value = var.region
      }
      env {
        name  = "VERTEX_LOCATION"
        value = var.vertex_location
      }
      env {
        name  = "VERTEX_ENABLED"
        value = "1"
      }
      env {
        name  = "LLM_PROVIDER"
        value = var.llm_provider
      }
      env {
        name  = "ALLOWED_ORIGINS"
        value = var.allowed_origins
      }
      env {
        name  = "VERTEX_MODEL_CARBON"
        value = "google/gemini-4-carbon"
      }
      env {
        name  = "VERTEX_MODEL_NEON"
        value = "google/gemini-4-neon"
      }
      env {
        name  = "VERTEX_MODEL_HYDROGEN"
        value = "google/gemini-4-hydrogen"
      }
      env {
        name  = "VERTEX_MODEL_LARGE"
        value = "google/gemini-4-carbon"
      }
      env {
        name  = "VERTEX_MODEL_MEDIUM"
        value = "google/gemini-4-neon"
      }
      env {
        name  = "VERTEX_MODEL_FAST"
        value = "google/gemini-4-hydrogen"
      }
      env {
        name  = "VERTEX_LIVE_LOCATION"
        value = var.vertex_location
      }
      env {
        name  = "VERTEX_LIVE_MODEL"
        value = "gemini-4-live"
      }
      env {
        name  = "GEMINI_LIVE_MODEL"
        value = "gemini-4-live"
      }
      env {
        name  = "AI_VOICE_MAX_DURATION_SEC"
        value = "600"
      }
      env {
        name  = "DB_HOST"
        value = "/cloudsql/${google_sql_database_instance.postgres.connection_name}"
      }
      env {
        name  = "DB_NAME"
        value = var.db_name
      }
      env {
        name  = "DB_USER"
        value = var.db_user
      }
      env {
        name = "DB_PASSWORD"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.db_password.secret_id
            version = "latest"
          }
        }
      }
    }
  }

  depends_on = [
    google_project_service.apis["run.googleapis.com"],
    google_project_iam_member.vertex_ai_user,
    google_project_iam_member.cloudsql_client,
    google_secret_manager_secret_iam_member.db_password_access,
    google_secret_manager_secret_version.db_password,
  ]
}

resource "google_cloud_run_v2_service_iam_member" "public_invoker" {
  count    = var.deploy_cloud_run ? 1 : 0
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.backend[0].name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# 8. Keyless GitHub Actions Continuous Deployment via Workload Identity Federation (WIF)
resource "google_service_account" "github_cd" {
  project      = var.project_id
  account_id   = "${var.service_name}-cd"
  display_name = "Wiel GitHub Actions CD Service Account"
  description  = "Keyless OIDC identity for GitHub Actions to build and deploy Wiel backend to Cloud Run on main push"
  depends_on   = [google_project_service.apis["iam.googleapis.com"]]
}

locals {
  github_cd_roles = toset([
    "roles/run.admin",
    "roles/cloudbuild.builds.editor",
    "roles/storage.admin",
    "roles/artifactregistry.writer",
    "roles/secretmanager.viewer",
    "roles/cloudsql.viewer",
    "roles/serviceusage.serviceUsageConsumer",
    "roles/iam.serviceAccountUser",
  ])
}

resource "google_project_iam_member" "github_cd_roles" {
  for_each = local.github_cd_roles
  project  = var.project_id
  role     = each.value
  member   = "serviceAccount:${google_service_account.github_cd.email}"
}

resource "google_service_account_iam_member" "github_cd_act_as_backend" {
  service_account_id = google_service_account.backend.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.github_cd.email}"
}

resource "google_iam_workload_identity_pool" "github" {
  project                   = var.project_id
  workload_identity_pool_id = "${var.service_name}-github-pool"
  display_name              = "Wiel GitHub Actions Pool"
  description               = "OIDC Workload Identity Pool for Wiel GitHub Actions CI/CD"
  depends_on = [
    google_project_service.apis["iam.googleapis.com"],
    google_project_service.apis["sts.googleapis.com"],
  ]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  project                            = var.project_id
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github-provider"
  display_name                       = "GitHub OIDC Provider"
  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.actor"      = "assertion.actor"
    "attribute.repository" = "assertion.repository"
    "attribute.ref"        = "assertion.ref"
  }
  attribute_condition = "assertion.repository == \"${var.github_repository}\""
  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account_iam_member" "github_wif_binding" {
  service_account_id = google_service_account.github_cd.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.github_repository}"
}
