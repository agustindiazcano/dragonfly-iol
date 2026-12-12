# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea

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
- El CLI local `backend/app/ingestion/snapshots.py` integra indicadores diarios de las tareas 7 y 8 y persiste también el régimen (tarea 10) con velas cerradas de PostgreSQL. El snapshot conserva BBW y ADR% en puntos porcentuales. Quedan pendientes el consumo en API/MCP y la exposición de la evaluación de comisiones.
- **Tarea 11 (avance parcial)**: se implementó el módulo puro `backend/app/quant/score.py` (usando solo biblioteca estándar + `app.schemas.contracts`), con los cinco componentes normalizados a `[-1, +1]` (`macd`, `adx`, `bollinger`, `rvol`, `macro_beta`), score ponderado (`ScoreWeights`, `ScoreComponents`, `ScoreResult`), diferenciación de estrategia (`TREND` / `MEAN_REVERSION` / `None`), reglas simuladas de apertura `LONG` (`score >= 0.60`, `adx >= 22`, sin veto `HIGH_RISK_EVENT`/FOMC/earnings `< 48 h`, sin `SIDEWAYS` no viable) y cierre (`score <= 0.10`, stop/trailing/take-profit/EOD), umbrales configurables compatibles con `BacktestConfig`, y manejo explícito de `None`/`NaN`/no finitos y causalidad temporal. Resta integrar con `quant/macro.py`, backtest y API/MCP.
- La tarea 15 (parcial) incorporó el evaluador puro y determinístico `backend/app/execution/dsl.py` para `CustomStrategyDSL` sin ejecución dinámica de código.
- La tarea 16 (parcial) incorporó el módulo puro `backend/app/backtest/metrics.py` para construir `BacktestReport`: `net_return_pct` y `max_drawdown_pct` en puntos porcentuales, `sharpe` anualizado con frecuencia explícita (sin asumir `252` para intradiario, `None` con < 2 retornos, equity previo `<= 0` o varianza cero), `win_rate` en `[0, 1]`, `profit_factor` (`None` sin pérdidas para cumplir `FiniteFloat >= 0`) y `total_commissions`. Faltan el simulador completo y el endpoint `POST /backtest/run`.

## Decisiones
- No asumir silenciosamente la escala de `beta_us_rates`: `rates_beta_unit` es obligatorio en `macro.py` para convertir explícitamente desde `decimal_per_bp` de `betas.py` a `per_pct_point` de la matriz 10.C.
- Riesgo y simulación (`backend/app/execution/risk.py`): `CollisionPolicy.CONSERVATIVE` prioriza stops adversos sobre `TAKE_PROFIT` en colisiones intra-vela y ejecuta gaps al precio `bar.open`; no se creó `backend/app/execution/__init__.py`.
- FastAPI registra `/iol/connect` y `/portfolio` solo en el entorno local (`K_SERVICE` en Cloud Run). Conexión Cloud Run → Cloud SQL vía Unix socket y deploy con WIF sin tests según `AGENTS.md`.

## Próximos pasos
Ver `PENDING.md`: integrar los seis módulos puros (`quant/score.py`, `quant/daytrading.py`, `quant/macro.py`, `execution/risk.py`, `execution/dsl.py` y `backtest/metrics.py`) en el backtester completo (`POST /backtest/run`), el ejecutor simulado (`execute_deterministic_order`) y FastMCP, además de aplicar `backend/db/schema.sql` sobre Cloud SQL `wiel-pg`.
