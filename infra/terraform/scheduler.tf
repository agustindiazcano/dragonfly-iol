# Bot en la nube (modo tick): Cloud Scheduler llama cada minuto a POST /internal/bot/tick.
# NO se aplica solo: enable_bot_scheduler = false por defecto. Ver infra/terraform/README-bot-cloud.md.

resource "google_project_service" "scheduler" {
  count              = var.enable_bot_scheduler ? 1 : 0
  project            = var.project_id
  service            = "cloudscheduler.googleapis.com"
  disable_on_destroy = false
}

# Identidad que firma el token OIDC del Scheduler. No tiene ningún otro permiso.
resource "google_service_account" "bot_scheduler" {
  count        = var.enable_bot_scheduler ? 1 : 0
  project      = var.project_id
  account_id   = "${var.service_name}-scheduler"
  display_name = "Wiel Bot Scheduler"
  description  = "Cloud Scheduler: llama a /internal/bot/tick con un token OIDC. Sin roles de proyecto."
  depends_on   = [google_project_service.apis["iam.googleapis.com"]]
}

resource "google_cloud_scheduler_job" "bot_tick" {
  count            = var.enable_bot_scheduler ? 1 : 0
  project          = var.project_id
  region           = var.region
  name             = "${var.service_name}-bot-tick"
  description      = "Un ciclo del bot simulado (PAPER) por minuto, lunes a viernes en horario de mercado"
  schedule         = var.bot_tick_schedule
  time_zone        = "America/Argentina/Buenos_Aires"
  attempt_deadline = "60s"
  paused           = var.bot_scheduler_paused # true = apagado global sin borrar nada

  retry_config {
    retry_count = 0 # el siguiente minuto reintenta solo; el tick es idempotente
  }

  http_target {
    http_method = "POST"
    uri         = "${trimsuffix(var.cloud_run_url, "/")}/internal/bot/tick"

    oidc_token {
      service_account_email = google_service_account.bot_scheduler[0].email
      audience              = trimsuffix(var.cloud_run_url, "/")
    }
  }

  depends_on = [google_project_service.scheduler]
}
