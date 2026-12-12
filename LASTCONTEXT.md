# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea

El bot multiactivo registra operaciones virtuales en Wiel. La integración con IOL permanece limitada a consultas. El monitor en FastAPI usa 61 históricos del MCP para dos rankings de 10, cinco estrategias y gestión de salidas. Se verificó en Chrome el panel y en el backend el límite de diez posiciones por mercado, el ajuste de pisos y el cierre por retroceso. La configuración y el historial virtual se guardan fuera de Git. El README explica los tres modos, los límites y la diferencia con el laboratorio individual.

Los avisos de Telegram y Dots son opcionales. Falta verificar la entrega externa con la vinculación del usuario. La prioridad es mantener simulación local, ampliar cobertura y coordinar el backtest conjunto.

## Trabajo anterior

Se implementó el simulador por activo con tres modos y backtest en el navegador. Se verificaron ejecuciones virtuales, la propuesta en el chat y la reproducción de 163 velas de GGAL. Las órdenes del simulador nunca se envían a IOL.

La terminal muestra las primeras cotizaciones disponibles mientras se completa la consulta. Las pestañas comparten el lote y conservan el último precio si falla la actualización.

Se implementaron los cálculos puros de la tarea 17 en [strategies.py](backend/app/quant/strategies.py). Momentum usa el cuartil superior del Top 20 histórico y reversión exige Z < −2, Hurst < 0,45 y semivida AR(1) válida. Volatilidad objetivo y Quarter-Kelly devuelven fracciones de capital sin apalancamiento. Se verificaron manualmente los pesos, el corte temporal y casos sin datos utilizables. Queda conectar estos cálculos al simulador con los [criterios de integración](backend/app/quant/strategies.md).

## Contexto anterior
Se conectó la terminal local al MCP de IOL. Cotizaciones T+1, puntas, opciones de GGAL, velas, saldos, tenencias y actividad provienen de consultas de lectura. Se retiraron los datos ficticios, las fuentes alternativas de la terminal y la ejecución manual y automática. Los indicadores y las alertas son locales.

Se verificaron en Chrome las dos carteras, las cotizaciones, el libro de GGAL, el histórico y los movimientos. El backend restringe las llamadas a una lista de consultas. Las rutas locales permanecen fuera de Cloud Run. Los permisos otorgados a IOL se muestran en la cartera y se administran en IOL.

El siguiente paso para una versión compartida es aislar las sesiones de cada usuario. Mantener deshabilitada la ejecución de órdenes.

## Infraestructura integrada
Se migró y adaptó la configuración de Google Cloud y Terraform desde `nasa-mars-tango-horizon` al proyecto **Wiel** (`nasa-tango-horizon`, `us-central1`) sin colisionar con `tango-horizon`, se agregó el cliente keyless de **Vertex AI** (Gemini 4 **Carbon**, **Neon** e **Hydrogen**) y los endpoints `/health` y `/api/health` conectados a **PostgreSQL** en `backend/` (integrados con los endpoints de IOL de `main`), se aprovisionó la infraestructura con Terraform y se desplegó `wiel-api` en Cloud Run conectado a Cloud SQL PostgreSQL 16 (`wiel-pg`) con verificación live de `/health`.
Se implementó el módulo puro `backend/app/quant/macro.py` (avance parcial de la tarea 14, matriz de la Sección 10.C de `PLANIFICACION.md`) para generar recomendaciones `list[BetaRecommendation]`, evaluar causalmente la ventana de 48 horas de FOMC y *earnings*, y calcular la contribución `macro_beta` en `[-1, 1]` para la futura integración con `quant/score.py`.

### Alcance implementado (`backend/app/quant/macro.py`)
- **Matriz 10.C para `^TNX`, `^GSPC` y `BTCUSDT`** con filtro de correlación `|correlation| >= 0.35` (configurable), validación de `None`/`NaN`/no finitos y cotas `correlation in [-1, 1]`, `r2 in [0, 1]`:
  - `^TNX`: `beta_rates < -0.5` con FOMC en `(0, 48h]` o `^TNX` al alza (`tnx_change_bps > 0`) → reducir tamaño al 50 %, ajustar trailing stop o esperar el dato; `beta_rates > +0.5` con `^TNX` al alza → priorizar en ranking y bonus de score `+0.15`.
  - `^GSPC`: `beta_spx > 1.3` con S&P bajista (`spx_adx > 25` y `spx_minus_di > spx_plus_di`) → bloquear longs y Volatility Targeting estricto; `|beta_spx| < 0.3` → diversificador (priorizado cuando `portfolio_beta > 1.2`, con `require_correlation_for_diversifier=True` por defecto y opción explícita para activos ortogonales con `|corr| < 0.35`).
  - `BTCUSDT`: `beta_btc > 0.6` y caída intradiaria de BTC `> 3 %` (`btc_intraday_return_pct < -3.0`) → alerta de contagio, estrechar trailing stop y prohibir nuevos longs hasta estabilización.
- **Puente explícito de unidades con `quant/betas.py`**: `betas.py` produce `beta_us_rates` en `decimal_per_bp` (retornos decimales del activo por variación en bps de `^TNX`), escala 100 veces menor que `per_pct_point` (`±0.5` del plan). Se exige declarar `rates_beta_unit` (`"decimal_per_bp"`, `"per_pct_point"`, `"percent_per_bp"` o `"bps_per_bp"`) en `evaluate_macro_rules`/`evaluate_macro_recommendations`/`compute_macro_beta_score`, y `evaluate_macro_from_betas_snapshot` fija `"decimal_per_bp"` explícitamente como adaptador de `MacroBetasSnapshot`.
- **Causalidad temporal**: `evaluate_event_window` exige `as_of` y eventos con zona horaria (`AwareDatetime`), normaliza a UTC y solo considera inminentes eventos futuros en `(0, 48h]`.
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
