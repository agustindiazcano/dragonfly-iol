# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Se implementó el motor puro de riesgo y costos para simulación en `backend/app/execution/risk.py` (avance parcial de la **Tarea 13**, rama `feat/execution-risk`):
- **Costos ida y vuelta sin duplicación** (`TradingCostModel`, `compute_leg_cost`, `compute_round_trip_cost`, `compute_breakeven_exit_price`, `estimate_net_expected_edge`): reutiliza `TradingCostBreakdown` de `backend/app/quant/regime.py`, soporta `commission_bps` y `slippage_bps` ida y vuelta o breakdowns `is_round_trip=True/False` sin multiplicar por 2 ni duplicar slippage sobre `commission`, dividiendo exactamente por 2 cada pata (`entry_cost + exit_cost == round_trip_cost`).
- **Stop loss, Take profit y Trailing stop causales** (`RiskConfig`, `open_position`, `evaluate_bar`, `close_position`, `simulate_position`): soporta `LONG` y `SHORT`, porcentajes en puntos porcentuales `(0, 100]` alineados con `BacktestConfig.ExitPercent`, trailing porcentual y por ATR (`atr * trailing_atr_multiplier`) con trinquete monotónico (*ratchet*), timestamps *timezone-aware*, evaluación estrictamente causal contra el pico previo antes de actualizar con el extremo de la vela, ejecución de gaps en `bar.open` y política determinista de colisión intra-vela (`CollisionPolicy.CONSERVATIVE` por defecto: salidas adversas `STOP_LOSS`/`TRAILING_STOP` antes que `TAKE_PROFIT`).
- **Validación**: `doctest` (25 casos), escenarios manuales con `python -B -c "..."` (costos ida y vuelta sin duplicación `from_bps` vs `is_round_trip=True/False`, stop loss, take profit, trailing stop causal + ATR ratchet, gaps de apertura y colisiones intra-vela), `ruff` y `mypy` sin errores.

### Recursos provisionados y desplegados
- **Cloud Run**: `wiel-api` — `https://wiel-api-yuhr7hkc7q-uc.a.run.app` (`GET /health` y `GET /api/health` verificados con `200 OK` contra PostgreSQL 16.16 vía `cloudsql_socket`).
- **Cloud SQL PostgreSQL 16**: `wiel-pg` (`nasa-tango-horizon:us-central1:wiel-pg`), base `wiel`, usuario `wiel_app`, password en Secret Manager (`wiel-db-password`).
- **Artifact Registry**: `us-central1-docker.pkg.dev/nasa-tango-horizon/wiel`.
- **Service Accounts**: `wiel-sa@nasa-tango-horizon.iam.gserviceaccount.com` (Vertex AI + Cloud SQL + Secret Manager) y `wiel-cd@nasa-tango-horizon.iam.gserviceaccount.com` (CD sin llaves vía WIF `wiel-github-pool` para `agustindiazcano/dragonfly-iol`).
- **Vertex AI (keyless ADC)**: `https://aiplatform.googleapis.com/v1beta1/projects/nasa-tango-horizon/locations/global/endpoints/openapi` con `google/gemini-4-carbon`, `google/gemini-4-neon` y `google/gemini-4-hydrogen`.

### Contexto de integraciones previas
- Se migró y adaptó Terraform/GCP en `nasa-tango-horizon` (`us-central1`) con cliente keyless de Vertex AI y `/health` + `/api/health` conectados a Cloud SQL PostgreSQL 16 (`wiel-pg`).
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
- Riesgo y simulación (`backend/app/execution/risk.py`): `CollisionPolicy.CONSERVATIVE` prioriza stops adversos sobre `TAKE_PROFIT` en colisiones intra-vela y ejecuta gaps al precio `bar.open`; no se creó `backend/app/execution/__init__.py` para evitar conflictos con `dsl.py` en paralelo.

## Próximos pasos
Ver `PENDING.md`: integrar `backend/app/execution/risk.py` en el backtester (Tarea 16) y en `execute_deterministic_order` / `execution_audit` (Tarea 20), aplicar `backend/db/schema.sql` sobre Cloud SQL `wiel-pg`, completar el consentimiento OAuth de IOL con cuenta demo y conectar el frontend.
