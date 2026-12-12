# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Se migró y adaptó la configuración de Google Cloud y Terraform desde `nasa-mars-tango-horizon` al proyecto **Wiel** (`nasa-tango-horizon`, `us-central1`) sin colisionar con `tango-horizon`, se inicializó el backend FastAPI en `backend/` con cliente keyless de **Vertex AI** (Gemini 4 **Carbon**, **Neon** e **Hydrogen**) y conexión a **PostgreSQL**, se aprovisionó la infraestructura con Terraform y se desplegó el servicio `wiel-api` en Cloud Run conectado a Cloud SQL PostgreSQL 16 (`wiel-pg`) con verificación live de `/health`.

### Recursos provisionados y desplegados
- **Cloud Run**: `wiel-api` — `https://wiel-api-yuhr7hkc7q-uc.a.run.app` (`GET /health` y `GET /api/health` verificados con `200 OK` contra PostgreSQL 16.16 vía `cloudsql_socket`).
- **Cloud SQL PostgreSQL 16**: `wiel-pg` (`nasa-tango-horizon:us-central1:wiel-pg`), base `wiel`, usuario `wiel_app`, password en Secret Manager (`wiel-db-password`).
- **Artifact Registry**: `us-central1-docker.pkg.dev/nasa-tango-horizon/wiel`.
- **Service Accounts**: `wiel-sa@nasa-tango-horizon.iam.gserviceaccount.com` (Vertex AI + Cloud SQL + Secret Manager) y `wiel-cd@nasa-tango-horizon.iam.gserviceaccount.com` (CD sin llaves vía WIF `wiel-github-pool` para `agustindiazcano/dragonfly-iol`).
- **Vertex AI (keyless ADC)**: `https://aiplatform.googleapis.com/v1beta1/projects/nasa-tango-horizon/locations/global/endpoints/openapi` con `google/gemini-4-carbon`, `google/gemini-4-neon` y `google/gemini-4-hydrogen`.

## Decisiones
- Todos los recursos GCP de Wiel se prefijan con `wiel` para convivir limpiamente con `tango-horizon` dentro del proyecto `nasa-tango-horizon`.
- Conexión Cloud Run → Cloud SQL vía Unix socket `/cloudsql/nasa-tango-horizon:us-central1:wiel-pg` + `roles/cloudsql.client` y password inyectado desde Secret Manager (`wiel-db-password:latest`).
- Deploy automatizado en `deploy.sh` y `.github/workflows/deploy.yml` mediante Workload Identity Federation (sin secretos estáticos en el repo y sin tests según `AGENTS.md`).
- Stack: Next.js + TS (`frontend/`), FastAPI (`backend/`), PostgreSQL 16, Vertex AI (Gemini 4 Carbon/Neon/Hydrogen), doble MCP (IOL + FastMCP).

## Próximos pasos
Ver `PENDING.md`: completar el contrato inicial (`backend/db/schema.sql` y `backend/app/schemas/contracts.py`), inicializar `frontend/` y avanzar con Fase 1 (ingesta, warm start e indicadores).
