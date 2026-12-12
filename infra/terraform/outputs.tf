output "project_id" {
  description = "Configured Google Cloud Project ID"
  value       = var.project_id
}

output "region" {
  description = "Configured Google Cloud Region"
  value       = var.region
}

output "service_account_email" {
  description = "Dedicated Service Account email for Cloud Run, Vertex AI, and Cloud SQL"
  value       = google_service_account.backend.email
}

output "artifact_registry_repository" {
  description = "Artifact Registry Docker repository URI"
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.repo.repository_id}"
}

output "vertex_openai_base_url" {
  description = "Vertex AI OpenAI-compatible Chat Completions endpoint URL"
  value       = var.vertex_location == "global" ? "https://aiplatform.googleapis.com/v1beta1/projects/${var.project_id}/locations/global/endpoints/openapi" : "https://${var.vertex_location}-aiplatform.googleapis.com/v1beta1/projects/${var.project_id}/locations/${var.vertex_location}/endpoints/openapi"
}

output "cloud_sql_instance_name" {
  description = "Cloud SQL PostgreSQL instance name"
  value       = google_sql_database_instance.postgres.name
}

output "cloud_sql_connection_name" {
  description = "Cloud SQL connection name (project:region:instance)"
  value       = google_sql_database_instance.postgres.connection_name
}

output "cloud_sql_database" {
  description = "PostgreSQL database name"
  value       = google_sql_database.app.name
}

output "cloud_sql_user" {
  description = "PostgreSQL application user"
  value       = google_sql_user.app.name
}

output "db_password_secret_id" {
  description = "Secret Manager secret ID storing the Cloud SQL password"
  value       = google_secret_manager_secret.db_password.secret_id
}

output "cloud_run_url" {
  description = "Deployed Cloud Run backend URL (when deploy_cloud_run = true)"
  value       = var.deploy_cloud_run ? google_cloud_run_v2_service.backend[0].uri : null
}

output "github_wif_provider" {
  description = "Workload Identity Provider resource name for GitHub Actions"
  value       = google_iam_workload_identity_pool_provider.github.name
}

output "github_cd_service_account_email" {
  description = "Service Account email for GitHub Actions Continuous Deployment"
  value       = google_service_account.github_cd.email
}

output "bot_scheduler_service_account_email" {
  description = "Service account del Scheduler del bot (va en BOT_TICK_SA_EMAIL de Cloud Run)"
  value       = var.enable_bot_scheduler ? google_service_account.bot_scheduler[0].email : null
}
