variable "project_id" {
  description = "Google Cloud Project ID"
  type        = string
  default     = "nasa-tango-horizon"
}

variable "region" {
  description = "Primary Google Cloud region for Cloud Run, Cloud SQL, and Artifact Registry"
  type        = string
  default     = "us-central1"
}

variable "vertex_location" {
  description = "Vertex AI location for Gemini OpenAI-compatible inference (global recommended for Gemini 4)"
  type        = string
  default     = "global"
}

variable "service_name" {
  description = "Base resource name prefix for Service Accounts, Artifact Registry, and Cloud SQL"
  type        = string
  default     = "wiel"
}

variable "cloud_run_service_name" {
  description = "Cloud Run service name for the FastAPI backend"
  type        = string
  default     = "wiel-api"
}

variable "llm_provider" {
  description = "Primary LLM provider: vertex or gemini"
  type        = string
  default     = "vertex"
}

variable "allowed_origins" {
  description = "Comma-separated list of allowed CORS origins"
  type        = string
  default     = "http://localhost:3000,http://localhost:8080,http://127.0.0.1:3000,https://agustindiazcano.github.io"
}

variable "db_tier" {
  description = "Cloud SQL PostgreSQL machine tier"
  type        = string
  default     = "db-f1-micro"
}

variable "db_name" {
  description = "PostgreSQL database name"
  type        = string
  default     = "wiel"
}

variable "db_user" {
  description = "PostgreSQL application user"
  type        = string
  default     = "wiel_app"
}

variable "deploy_cloud_run" {
  description = "Set to true once the container image has been built and pushed to Artifact Registry"
  type        = bool
  default     = false
}

variable "container_image" {
  description = "Container image URI in Artifact Registry for the Cloud Run service"
  type        = string
  default     = "us-central1-docker.pkg.dev/nasa-tango-horizon/wiel/wiel-api:latest"
}

variable "github_repository" {
  description = "GitHub repository (owner/repo) allowed to deploy to Cloud Run via Workload Identity Federation"
  type        = string
  default     = "agustindiazcano/dragonfly-iol"
}

variable "enable_bot_scheduler" {
  description = "Crea el job de Cloud Scheduler que dispara el bot en la nube (PAPER). Aplicar solo con aprobación humana."
  type        = bool
  default     = false
}

variable "bot_scheduler_paused" {
  description = "true = job creado en pausa (apagado global del bot sin borrarlo)"
  type        = bool
  default     = true
}

variable "bot_tick_schedule" {
  description = "Cron del tick (zona Buenos Aires). Por defecto cada minuto, lunes a viernes de 10:00 a 17:59 (cubre BYMA y NYSE/NASDAQ)."
  type        = string
  default     = "* 10-17 * * 1-5"
}

variable "cloud_run_url" {
  description = "URL del servicio Cloud Run (p. ej. https://wiel-api-xxxx-uc.a.run.app). Es también la audiencia del token OIDC."
  type        = string
  default     = "https://wiel-api-yuhr7hkc7q-uc.a.run.app"
}
