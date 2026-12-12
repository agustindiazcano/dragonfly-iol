# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea

Se implementó y montó el servidor **FastMCP remoto por Streamable HTTP en `/mcp`** (`backend/app/mcp_server/http_server.py` y `http_engine.py`, montado en `backend/app/main.py` con `lifespan` de `session_manager.run()`, `stateless_http=True` y `json_response=True`, preservando intacto el servidor `stdio` local de PR #40 en `server.py`).
- Expone 7 herramientas determinísticas de solo lectura o simulación `dry_run=True` (`analyze_asset`, `get_macro_betas`, `get_top_volume`, `run_configurable_backtest`, `evaluate_strategy_dsl`, `simulate_deterministic_order`, `get_system_capabilities`) conectadas a `app/quant/`, `app/execution/` y `app/backtest/` con lectura de PostgreSQL y fallback en vivo a Yahoo Finance y Binance Spot.
- Validado en vivo con el cliente oficial `mcp` (`streamable_http_client` + `ClientSession`) sobre `POST /mcp` (`200 OK` sin redirecciones `307`, protocolo `2025-11-25`) y documentado en `README.md` con conexión en **1 comando / 1 URL** para Claude Code, Claude Desktop, ChatGPT, Gemini CLI y Antigravity.

## Contexto anterior

- Se implementaron los cálculos puros de la tarea 17 en [strategies.py](backend/app/quant/strategies.py). Momentum usa el cuartil superior del Top 20 histórico y reversión exige Z < −2, Hurst < 0,45 y semivida AR(1) válida. Volatilidad objetivo y Quarter-Kelly devuelven fracciones de capital sin apalancamiento. Se verificaron manualmente los pesos, el corte temporal y casos sin datos utilizables. Queda conectar estos cálculos al simulador con los [criterios de integración](backend/app/quant/strategies.md).

### Avance Agente 4 · Integración quant/analysis.py
Se creó `backend/app/quant/analysis.py` integrando sin duplicar fórmulas `app.quant.regime`, `app.quant.macro` y `app.quant.score` sobre `IndicatorSnapshot`, devolviendo los contratos existentes (`IndicatorSnapshot`, `ScoreResult`, `list[BetaRecommendation]`) y los modelos Pydantic v2 de composición para API y MCP (`MacroAnalysisContext`, `SidewaysAssessment`, `MacroContextReport`, `AssetAnalysisReport`).
- **Unidades explícitas**: conversión de `IndicatorSnapshot.bb_width` (puntos porcentuales -> fracción decimal vía `percent_to_fraction`) y de `bbw_history`/`bbw_p20_threshold`/`expected_range` según `bbw_unit: Literal["percent", "fraction"] = "percent"`; `rates_beta_unit: RatesBetaUnit = "decimal_per_bp"` explícito al delegar `beta_us_rates` en `quant/macro.py`; derivación explícita de correlación firmada `copysign(sqrt(r2), beta)` cuando `MacroAnalysisContext` no provee correlaciones explícitas.
- **Causalidad y vetos**: validación estricta de `AwareDatetime` (`snapshot.timestamp <= as_of`, `prev_snapshot.timestamp < snapshot.timestamp`), delegación de ventana `(0, 48h]` de FOMC/*earnings* en `quant/macro.py` y propagación de veto (`regime="HIGH_RISK_EVENT"`, `event_veto_active=True`, bloqueo de entradas largas, sin doble penalización de `macro_beta`).
- **Funciones públicas**: `detect_sideways_from_snapshot`, `build_macro_context_report`, `compute_weighted_score_from_snapshot`, `analyze_asset_snapshot` y `derive_signed_correlation`. Validado manualmente con escenarios `TRENDING`, `SIDEWAYS` bloqueado por comisiones (`NO_OPERAR`), `^TNX` (`decimal_per_bp`) + FOMC en 24 h, violaciones causales (`ValueError`) y serialización JSON.

### Contexto de tarea anterior
Se conectó la terminal local al MCP de IOL. Cotizaciones T+1, puntas, opciones de GGAL, velas, saldos, tenencias y actividad provienen de consultas de lectura. Se retiraron los datos ficticios, las fuentes alternativas de la terminal y la ejecución manual y automática. Los indicadores y las alertas son locales.

Se verificaron en Chrome las dos carteras, las cotizaciones, el libro de GGAL, el histórico y los movimientos. El backend restringe las llamadas a una lista de consultas. Las rutas locales permanecen fuera de Cloud Run. Los permisos otorgados a IOL se muestran en la cartera y se administran en IOL.

Además se integraron los seis módulos puros del motor determinístico, riesgo, DSL y métricas de backtest (avances parciales de las **tareas 11 a 16**):
- **Tarea 13 (`backend/app/execution/risk.py`)**: motor puro de costos ida y vuelta sin duplicación (reutilizando `TradingCostBreakdown` de `quant/regime.py`), stop loss, take profit y trailing stop causales (porcentual y ATR con trinquete monotónico), ejecución de gaps en `bar.open` y política determinista de colisión intra-vela (`CollisionPolicy.CONSERVATIVE` por defecto).
- **Tarea 14 (`backend/app/quant/macro.py`)**: matriz 10.C para `^TNX`, `^GSPC` y `BTCUSDT` con filtro `|correlation| >= 0.35`, ventana causal `(0, 48h]` para FOMC/earnings, conversión explícita de `^TNX` desde `decimal_per_bp` de `quant/betas.py` y cálculo de `macro_beta` en `[-1, 1]`.

### Contexto de integraciones previas
- **Cloud Run / Cloud SQL / Vertex AI**: `wiel-api` desplegado en Cloud Run conectado a Cloud SQL PostgreSQL 16 (`wiel-pg`, proyecto `nasa-tango-horizon`, `us-central1`) vía Terraform y WIF, con cliente keyless de Vertex AI (`google/gemini-4-carbon`, `google/gemini-4-neon`, `google/gemini-4-hydrogen`).
- Cuenta IOL consulta posiciones, efectivo T0 y valuación mediante el MCP oficial de IOL con OAuth de solo lectura. El conector IOL API v2 usa sandbox por defecto y renovación anticipada.
- PostgreSQL persiste OHLCV mediante psycopg 3. La CLI local de warm start (`backend/app/ingestion/warm_start.py`) carga velas diarias de 180 días e intradiarias por rango explícito desde Yahoo Finance y Binance Spot, incluidos los benchmarks `^TNX`, `^GSPC` y `BTCUSDT`.
- La tarea 12 (parcial) incorporó el módulo puro `backend/app/quant/daytrading.py` con filtros de sesión timezone-aware, blackout inicial, EOD Flat con prioridad de cierre, Top 10/20 y actividad vía `quant/activity.py`.
- La tarea 7 incorporó EMA, MACD, DEA, histograma, bandas de Bollinger con BBW (`backend/app/quant/trend.py`), ADX/+DI/-DI/Choppiness (`backend/app/quant/direction.py`) y RVOL/ADR% (`backend/app/quant/activity.py`).
- La tarea 8 incorporó beta, correlación y R² móviles en `backend/app/quant/betas.py` para tasas de EE. UU., S&P 500 y BTC.
- La tarea 9 persiste el Top 10/20 por mercado y activa el seguimiento en la misma transacción PostgreSQL desde `backend/app/ingestion/rankings.py`. Validado localmente con PostgreSQL 16.
- La tarea 10 incorporó la clasificación de mercado lateral y evaluación de costos en `backend/app/quant/regime.py` (dividir por 100 `trend.bb_width`, incluido el historial y los umbrales BBW, y `activity.adr_pct` antes de pasarlos a `regime`, que usa fracciones decimales. Mapear `INDETERMINATE` a `null` en el snapshot).
- Los seis contratos Pydantic v2 de C1 viven en `backend/app/schemas/contracts.py` y sus mocks en `backend/mocks/`.
- El CLI local `backend/app/ingestion/snapshots.py` integra indicadores diarios de las tareas 7 y 8 y persiste también el régimen (tarea 10) con velas cerradas de PostgreSQL. El snapshot conserva BBW y ADR% en puntos porcentuales. Queda pendiente exponer la evaluación de comisiones.
- **C4 · Consultas históricas de solo lectura.** Se implementaron los GET de indicadores y ranking por volumen en `backend/app/api/quant.py`, con [contrato para UI y MCP](backend/app/api/quant.md). Las consultas de `app.quant.readings` usan sesiones anteriores a una fecha UTC exclusiva y conservan las betas y el régimen persistidos. Se verificaron sobre PostgreSQL 16 local con datos sintéticos. Falta coordinar el registro con Lucas, conectar FastMCP y validar la ingesta real.
- **Tarea 11 (avance parcial)**: se implementó el módulo puro `backend/app/quant/score.py` (usando solo biblioteca estándar + `app.schemas.contracts`), con los cinco componentes normalizados a `[-1, +1]` (`macd`, `adx`, `bollinger`, `rvol`, `macro_beta`), score ponderado (`ScoreWeights`, `ScoreComponents`, `ScoreResult`), diferenciación de estrategia (`TREND` / `MEAN_REVERSION` / `None`), reglas simuladas de apertura `LONG` (`score >= 0.60`, `adx >= 22`, sin veto `HIGH_RISK_EVENT`/FOMC/earnings `< 48 h`, sin `SIDEWAYS` no viable) y cierre (`score <= 0.10`, stop/trailing/take-profit/EOD), umbrales configurables compatibles con `BacktestConfig`, y manejo explícito de `None`/`NaN`/no finitos y causalidad temporal. Resta integrar con `quant/macro.py`, backtest y API/MCP.
- La tarea 15 (parcial) incorporó el evaluador puro y determinístico `backend/app/execution/dsl.py` para `CustomStrategyDSL` sin ejecución dinámica de código.
- La tarea 16 (parcial) incorporó el módulo puro `backend/app/backtest/metrics.py` para construir `BacktestReport`: `net_return_pct` y `max_drawdown_pct` en puntos porcentuales, `sharpe` anualizado con frecuencia explícita (sin asumir `252` para intradiario, `None` con < 2 retornos, equity previo `<= 0` o varianza cero), `win_rate` en `[0, 1]`, `profit_factor` (`None` sin pérdidas para cumplir `FiniteFloat >= 0`) y `total_commissions`. Se agregó [simulación diaria](backend/app/backtest/README.md) en `app.backtest.runner.run_backtest` y el router independiente `app.api.backtest.router` para `POST /backtest/run` (`BacktestConfig` → `BacktestReport`). Señal al cierre, ejecución en la próxima apertura, riesgo y costos con datos de PostgreSQL. Validación manual con PostgreSQL 16 y dos símbolos sintéticos. Pendiente acordar con Lucas el registro y consumo en la terminal, integrar macro (actualmente neutro), intradía y demás modos.

## Coordinación de la demo

Se revisaron los pendientes de datos contra el código de ingestión. El [plan de integración de la demo](docs/integracion-demo.md) separa las lecturas históricas del bot en vivo y propone el contrato del backtest diario. Falta confirmarlo con Lucas antes de registrar rutas y conectar la terminal.

## Decisiones
- No asumir silenciosamente la escala de `beta_us_rates`: `rates_beta_unit` es obligatorio en `macro.py` para convertir explícitamente desde `decimal_per_bp` de `betas.py` a `per_pct_point` de la matriz 10.C.
- Riesgo y simulación (`backend/app/execution/risk.py`): `CollisionPolicy.CONSERVATIVE` prioriza stops adversos sobre `TAKE_PROFIT` en colisiones intra-vela y ejecuta gaps al precio `bar.open`; no se creó `backend/app/execution/__init__.py`.
- FastAPI registra `/iol/connect` y `/portfolio` solo en el entorno local (`K_SERVICE` en Cloud Run). Conexión Cloud Run → Cloud SQL vía Unix socket y deploy con WIF sin tests según `AGENTS.md`.

## Próximos pasos
Ver `PENDING.md`: integrar los seis módulos puros (`quant/score.py`, `quant/daytrading.py`, `quant/macro.py`, `execution/risk.py`, `execution/dsl.py` y `backtest/metrics.py`) en el backtester completo (`POST /backtest/run`), el ejecutor simulado (`execute_deterministic_order`) y FastMCP, además de aplicar `backend/db/schema.sql` sobre Cloud SQL `wiel-pg`.

### Avance Agente 3 · Repositorio execution_audit
- **Realizado**: se creó `backend/app/execution/audit.py` con modelos Pydantic v2 (`ExecutionAuditEntry`, `AuditRecordResult`, `AuditPage`), helpers de sanitización y clave PAPER (`sanitize_audit_metadata`, `format_paper_idempotency_key`), `PostgresExecutionAuditRepository` (psycopg 3, `connection.transaction()`, `pg_advisory_xact_lock(hashtextextended(%s, 0))` para idempotencia segura por `(mode, iol_order_id)` sin modificar `schema.sql`, y consulta paginada parametrizada ordenada por `timestamp DESC, id DESC`) e `InMemoryExecutionAuditRepository` con la misma interfaz.
- **Decisiones**: se garantizó exclusión estricta de datos sensibles (`extra="forbid"`, `to_public_dict()` limitado a las 11 columnas de `execution_audit`, rechazo de patrones `Bearer`, `password`, `secret`, `token`, `api_key`, `authorization`, JWTs y saltos de línea). No se creó `backend/app/execution/__init__.py` ni se modificó `backend/db/schema.sql`.
- **Validación**: se validaron en Python (`PYTHONPATH=backend`) los modelos/rechazo de secretos, la idempotencia/paginación en `InMemoryExecutionAuditRepository` y las consultas/transacciones de `PostgresExecutionAuditRepository` con conexión simulada; queda pendiente probar contra PostgreSQL en vivo al no haber instancia local en `127.0.0.1:5432`.

### Avance Agente 2 · Ejecución determinística paper
- Se implementó `backend/app/execution/paper.py` (rama `feat/execution-paper`) con `execute_deterministic_order` exclusivamente para simulación (`mode="PAPER"`, `dry_run=True`), sin llamadas a IOL ni secretos.
- **Seguridad:** `LiveExecutionNotAllowedError(ValueError)` se lanza siempre que `dry_run is not True` (incluyendo `dry_run=False` por `kwargs` o `PaperOrderRequest`).
- **Riesgo y costos:** reutiliza `TradingCostModel.from_bps`, `compute_leg_cost`, `compute_round_trip_cost` y `estimate_net_expected_edge` de `backend/app/execution/risk.py`; valida `max_order_notional`, `daily_notional_used + notional <= max_daily_notional` y `net_expected_edge >= min_net_expected_edge`, devolviendo `status="REJECTED"` con `reasons` explicativas y auditando `action="REJECTED"` si hay repositorio.
- **Idempotencia y coordinación con Agente 3 (`execution/audit.py`):** se definió `AuditRepositoryProtocol` (duck-typed, sin importar `app.execution.audit`) y `build_paper_idempotency_key` (siempre con prefijo `paper:`), enviando payloads validados por `PaperAuditPayload` con `mode="PAPER"` y `iol_order_id=idempotency_key`. No se creó `backend/app/execution/__init__.py`.
- **Validación manual:** verificados en Python los escenarios de orden simulada válida, rechazo duro de `dry_run=False`/`dry_run=1`, rechazo por límite por orden y diario, rechazo por `net_expected_edge` insuficiente y deduplicación (`DUPLICATE`) tanto en `idempotency_store` como con un fake `AuditRepositoryProtocol`.

### Avance Agente 5 · Persistencia DSL y toggle daytrading
- **Qué se hizo:** se creó `backend/app/execution/settings.py` con persistencia y lectura de estrategias `CustomStrategyDSL` sobre `strategies` y del toggle `daytrading_enabled` / claves editables sobre `system_config`, exponiendo `LiveModeNotAllowedError`, `StoredStrategy`, `DaytradingToggleState`, `CustomStrategyCreateRequest`, el protocolo `SettingsStore`, `PostgresSettingsRepository` e `InMemorySettingsRepository`.
- **Decisiones:**
  - Bloqueo estricto anti-LIVE: `execution_mode` queda fuera de `EDITABLE_SYSTEM_CONFIG_KEYS`, cualquier intento de modificarlo o leer `execution_mode != "PAPER"` lanza `LiveModeNotAllowedError`.
  - Validación estricta de tipos: `daytrading_enabled` y `active` exigen `bool` estricto (rechazan `"true"`, `1`, `0`, `None`); los DSL se validan con `validate_strategy_dsl` / `CustomStrategyDSL` sin ejecución dinámica de código.
  - En `PostgresSettingsRepository.set_daytrading_enabled`, la verificación de `execution_mode == "PAPER"` ocurre dentro de `with conn.transaction():` antes del `INSERT ... ON CONFLICT (key) DO UPDATE`.
  - No se creó `backend/app/execution/__init__.py` ni se tocaron archivos fuera de alcance.
- **Validación:** se validaron manualmente todos los flujos con `InMemorySettingsRepository` y con un doble de conexión/cursor para `PostgresSettingsRepository`. No había PostgreSQL local corriendo en `127.0.0.1:5432`, por lo que la conexión real a Postgres no fue probada todavía.
- **Próximos pasos:** conectar `SettingsStore` desde el servidor FastMCP (Agente 1) y verificar `PostgresSettingsRepository` contra PostgreSQL real.

### Avance Agente 1 · FastMCP local
- Se implementó el servidor FastMCP local (`stdio`, sin HTTP expuesto) en `backend/app/mcp_server/server.py`, junto a `backend/app/mcp_server/__init__.py`, `backend/app/mcp_server/README.md` y `backend/requirements-mcp.txt` separado de `backend/requirements.txt`.
- Se definieron cuatro `Protocol` inyectables (`QuantDataProvider`, `BacktestRunner`, `SettingsProvider`, `PaperOrderExecutor`) y sus implementaciones por defecto (`PostgresQuantDataProvider`, `PendingBacktestRunner`, `PostgresSettingsProvider`, `PendingPaperOrderExecutor`), además de la fábrica `create_mcp_server(...) -> FastMCP`.
- Se expusieron las 10 tools (`get_asset_indicators`, `get_macro_context`, `detect_sideways_and_suggest`, `compute_weighted_score`, `rank_assets_by_volume`, `run_configurable_backtest`, `configure_custom_strategy`, `set_daytrading_mode`, `get_daytrading_mode`, `execute_deterministic_order`), validando contratos Pydantic v2 y rechazando `dry_run=False` de forma incondicional.
- Validación manual ejecutada con Python en el worktree usando adaptadores en memoria sobre `backend/mocks/*.json` y contratos válidos (sin conexión a PostgreSQL ni simulador completo de backtest, declarados como pendientes).

### Avance Agente 6 · Demo local reproducible
- Se implementó `backend/demo/` (`__init__.py`, `synthetic_data.py`, `run_demo.py`, `README.md`) como demo local reproducible 100 % offline con datos sintéticos determinísticos (`is_synthetic=True`, aviso `[DATOS SINTÉTICOS]`, tickers `SYN_TREND`, `SYN_SIDEWAYS`, `SYN_TECH_FOMC`), sin IOL, red/nube ni PostgreSQL.
- Validación manual ejecutada con `PYTHONPATH=backend python -m demo.run_demo` (texto y `--format json`, más `--scenario trend|sideways|fomc`) usando exclusivamente los módulos reales del backend:
  - **Escenario 1 (`SYN_TREND`)**: `TRENDING`, `score=0.6710` -> `OPEN_LONG`, trade simulado con `risk.py` cerrado por `TRAILING_STOP` (`PnL neto=+$5,472.67`, retorno neto `+5.4727%`, Sharpe `6.5415`, MaxDD `2.5896%`, `BacktestReport` válido) + BONUS `CustomStrategyDSL` (`triggered=True`, 4/4).
  - **Escenario 2 (`SYN_SIDEWAYS`)**: `ADX=2.00 < 20`, `CHOP=83.86 > 61.8`, `BBW=2.44% < p20 (5.01%)` y `< 3× costo (4.81%)` -> `SIDEWAYS`, `NOT_VIABLE`, `NO_OPERAR`, entrada vetada (`HOLD`, 0 trades).
  - **Escenario 3 (`SYN_TECH_FOMC`)**: `beta_us_rates=-0.008034 dec/bp` convertido explícitamente a `-0.8034/pp` (`|r|=0.9799 >= 0.35`, `R²=0.9603`) + FOMC en `24.0 h` -> `BetaRecommendation` para `^TNX`, `macro_beta=-0.65`, `HIGH_RISK_EVENT` y veto `HOLD` (0 trades).
- Dependencias pendientes de integración: `quant/analysis.py`, `execution/paper.py`, `execution/audit.py`, `execution/settings.py`, `mcp_server/server.py` y el backtester completo (`POST /backtest/run`).

