# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Se migró y adaptó la configuración de Google Cloud y Terraform desde `nasa-mars-tango-horizon` al proyecto **Wiel** (`nasa-tango-horizon`, `us-central1`) sin colisionar con `tango-horizon`, se agregó el cliente keyless de **Vertex AI** (Gemini 4 **Carbon**, **Neon** e **Hydrogen**) y los endpoints `/health` y `/api/health` conectados a **PostgreSQL** en `backend/` (integrados con los endpoints de IOL de `main`), se aprovisionó la infraestructura con Terraform y se desplegó `wiel-api` en Cloud Run conectado a Cloud SQL PostgreSQL 16 (`wiel-pg`) con verificación live de `/health`.

### Recursos provisionados y desplegados
- **Cloud Run**: `wiel-api` — `https://wiel-api-yuhr7hkc7q-uc.a.run.app` (`GET /health` y `GET /api/health` verificados con `200 OK` contra PostgreSQL 16.16 vía `cloudsql_socket`).
- **Cloud SQL PostgreSQL 16**: `wiel-pg` (`nasa-tango-horizon:us-central1:wiel-pg`), base `wiel`, usuario `wiel_app`, password en Secret Manager (`wiel-db-password`).
- **Artifact Registry**: `us-central1-docker.pkg.dev/nasa-tango-horizon/wiel`.
- **Service Accounts**: `wiel-sa@nasa-tango-horizon.iam.gserviceaccount.com` (Vertex AI + Cloud SQL + Secret Manager) y `wiel-cd@nasa-tango-horizon.iam.gserviceaccount.com` (CD sin llaves vía WIF `wiel-github-pool` para `agustindiazcano/dragonfly-iol`).
- **Vertex AI (keyless ADC)**: `https://aiplatform.googleapis.com/v1beta1/projects/nasa-tango-horizon/locations/global/endpoints/openapi` con `google/gemini-4-carbon`, `google/gemini-4-neon` y `google/gemini-4-hydrogen`.

## Decisiones
- Todos los recursos GCP de Wiel se prefijan con `wiel` para convivir limpiamente con `tango-horizon` dentro del proyecto `nasa-tango-horizon`.
- Conexión Cloud Run → Cloud SQL vía Unix socket `/cloudsql/nasa-tango-horizon:us-central1:wiel-pg` + `roles/cloudsql.client` y password inyectado desde Secret Manager (`wiel-db-password:latest`).
- `TrustedHostMiddleware` en `backend/app/main.py` habilita `*.run.app` y `*.a.run.app` además de `localhost`/`127.0.0.1`.
- Deploy automatizado en `deploy.sh` y `.github/workflows/deploy.yml` mediante Workload Identity Federation (sin secretos estáticos en el repo y sin tests según `AGENTS.md`).

## Próximos pasos
Ver `PENDING.md`: aplicar `backend/db/schema.sql` sobre Cloud SQL `wiel-pg`, conectar el frontend y avanzar con warm start e indicadores (Sync Point 1).
