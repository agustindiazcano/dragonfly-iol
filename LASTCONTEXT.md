# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea

La terminal muestra las primeras cotizaciones disponibles mientras se completa la consulta. Las pestañas comparten el lote y conservan el último precio si falla la actualización.

Se conectó la terminal local al MCP de IOL. Cotizaciones T+1, puntas, opciones de GGAL, velas, saldos, tenencias y actividad provienen de consultas de lectura. Se retiraron los datos ficticios, las fuentes alternativas de la terminal y la ejecución manual y automática. Los indicadores y las alertas son locales.

Se verificaron en Chrome las dos carteras, las cotizaciones, el libro de GGAL, el histórico y los movimientos. El backend restringe las llamadas a una lista de consultas. Las rutas locales permanecen fuera de Cloud Run. Los permisos otorgados a IOL se muestran en la cartera y se administran en IOL.

El siguiente paso para una versión compartida es aislar las sesiones de cada usuario. Mantener deshabilitada la ejecución de órdenes.

## Infraestructura integrada
Se migró y adaptó la configuración de Google Cloud y Terraform desde `nasa-mars-tango-horizon` al proyecto **Wiel** (`nasa-tango-horizon`, `us-central1`) sin colisionar con `tango-horizon`, se agregó el cliente keyless de **Vertex AI** (Gemini 4 **Carbon**, **Neon** e **Hydrogen**) y los endpoints `/health` y `/api/health` conectados a **PostgreSQL** en `backend/` (integrados con los endpoints de IOL de `main`), se aprovisionó la infraestructura con Terraform y se desplegó `wiel-api` en Cloud Run conectado a Cloud SQL PostgreSQL 16 (`wiel-pg`) con verificación live de `/health`.

### Recursos provisionados y desplegados
- **Cloud Run**: `wiel-api` — `https://wiel-api-yuhr7hkc7q-uc.a.run.app` (`GET /health` y `GET /api/health` verificados con `200 OK` contra PostgreSQL 16.16 vía `cloudsql_socket`).
- **Cloud SQL PostgreSQL 16**: `wiel-pg` (`nasa-tango-horizon:us-central1:wiel-pg`), base `wiel`, usuario `wiel_app`, password en Secret Manager (`wiel-db-password`).
- **Artifact Registry**: `us-central1-docker.pkg.dev/nasa-tango-horizon/wiel`.
- **Service Accounts**: `wiel-sa@nasa-tango-horizon.iam.gserviceaccount.com` (Vertex AI + Cloud SQL + Secret Manager) y `wiel-cd@nasa-tango-horizon.iam.gserviceaccount.com` (CD sin llaves vía WIF `wiel-github-pool` para `agustindiazcano/dragonfly-iol`).
- **Vertex AI (keyless ADC)**: `https://aiplatform.googleapis.com/v1beta1/projects/nasa-tango-horizon/locations/global/endpoints/openapi` con `google/gemini-4-carbon`, `google/gemini-4-neon` y `google/gemini-4-hydrogen`.

### Contexto de integraciones previas
- Cuenta IOL en la terminal de Balta consulta posiciones, efectivo T0 y valuación mediante el MCP oficial de IOL con OAuth de solo lectura. El conector IOL API v2 usa sandbox por defecto y renovación anticipada.
- PostgreSQL persiste OHLCV mediante psycopg 3. La CLI local de warm start carga velas diarias de 180 d?as e intradiarias por rango expl?cito desde Yahoo Finance y Binance Spot, incluidos los benchmarks `^TNX`, `^GSPC` y `BTCUSDT`.
- La tarea 7 incorporó EMA, MACD, DEA, histograma, bandas de Bollinger con BBW (`backend/app/quant/trend.py`), ADX/+DI/-DI/Choppiness (`backend/app/quant/direction.py`) y RVOL/ADR% (`backend/app/quant/activity.py`).
- La tarea 8 incorporó beta, correlación y R² móviles en `backend/app/quant/betas.py` para tasas de EE. UU., S&P 500 y BTC.
- La tarea 9 persiste el Top 10/20 por mercado y activa el seguimiento en la misma transacción PostgreSQL desde `backend/app/ingestion/rankings.py`. Validado localmente con PostgreSQL 16.
- La tarea 10 incorporó la clasificación de mercado lateral y evaluación de costos en `backend/app/quant/regime.py` (dividir por 100 `trend.bb_width`, incluido el historial y los umbrales BBW, y `activity.adr_pct` antes de pasarlos a `regime`, que usa fracciones decimales. Mapear `INDETERMINATE` a `null` en el snapshot).
- Los seis contratos Pydantic v2 de C1 viven en `backend/app/schemas/contracts.py` y sus mocks en `backend/mocks/`.
- El CLI local `backend/app/ingestion/snapshots.py` integra indicadores diarios de las tareas 7 y 8 y persiste también el régimen (tarea 10) con velas cerradas de PostgreSQL. El snapshot conserva BBW y ADR% en puntos porcentuales. Quedan pendientes el consumo en API/MCP y la exposición de la evaluación de comisiones.

## Decisiones
- FastAPI registra `/iol/connect` y `/portfolio` solo en el entorno local. Cloud Run inyecta `K_SERVICE` y conserva las rutas de health con un mensaje genérico si falla PostgreSQL. Docker Compose publica FastAPI y PostgreSQL en `127.0.0.1`.
- Todos los recursos GCP de Wiel se prefijan con `wiel` para convivir limpiamente con `tango-horizon` dentro del proyecto `nasa-tango-horizon`.
- Conexión Cloud Run → Cloud SQL vía Unix socket `/cloudsql/nasa-tango-horizon:us-central1:wiel-pg` + `roles/cloudsql.client` y password inyectado desde Secret Manager (`wiel-db-password:latest`).
- `TrustedHostMiddleware` en `backend/app/main.py` habilita `*.run.app` y `*.a.run.app` además de `localhost`/`127.0.0.1`.
- Deploy automatizado en `deploy.sh` y `.github/workflows/deploy.yml` mediante Workload Identity Federation (sin secretos estáticos en el repo y sin tests según `AGENTS.md`).
- Stack: Next.js + TS (`frontend/`), FastAPI (`backend/`), PostgreSQL 16 con psycopg 3 y esquema en `backend/db/schema.sql`, MCP de InvertirOnline, paper trading y `dry_run` por defecto.

## Próximos pasos
Ver `PENDING.md`: aplicar `backend/db/schema.sql` sobre Cloud SQL `wiel-pg`, completar el consentimiento OAuth de IOL con cuenta demo, conectar el frontend y avanzar con warm start e integración de indicadores (Sync Point 1).
