# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Avance parcial de la **Tarea 15** en `backend/app/execution/dsl.py` (rama `feat/execution-dsl`): se implementó el evaluador puro y determinístico de estrategias `CustomStrategyDSL` sin ejecución dinámica de código, despachado exclusivamente mediante tabla inmutable de los 8 operadores (`gt`, `gte`, `lt`, `lte`, `eq`, `ne`, `crosses_above`, `crosses_below`) y el conjunto exacto de los 24 indicadores de `DSLIndicator` definidos en `backend/app/schemas/contracts.py`.

### Qué se implementó en `backend/app/execution/dsl.py`
- **Evaluación individual, de estrategia (AND) y serie causal**: `evaluate_condition`, `evaluate_strategy` y `evaluate_strategy_series`, además de `validate_strategy_dsl`, `get_required_indicators` y `strategy_requires_previous_bar`.
- **Trazabilidad auditable**: `ConditionEvaluation` (`ConditionReason`: `MATCHED`, `NOT_MATCHED`, `MISSING_PREVIOUS_BAR`, `MISSING_VALUE`, `INVALID_VALUE`) y `StrategyEvaluation` con evaluación completa de todas las condiciones sin cortocircuitar.
- **Entradas compatibles**: soporta `IndicatorSnapshot` (con precios/volumen OHLCV opcionales mediante `current_ohlcv`/`previous_ohlcv`, `ohlcv_bars` o `DSLBar`), `Mapping[str, float | None]` y objetos de barra (p. ej. `Candle`).
- **Seguridad y validación**: rechazo de `bool`, `None`, claves ausentes, `NaN`, `inf`, `-inf` y valores no numéricos sin emitir señal (`triggered=False`); verificación opcional de consistencia de símbolo (`check_symbol=True` por defecto) frente a `CustomStrategyDSL.symbol`.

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
- La tarea 16 (parcial) incorporó el módulo puro `backend/app/backtest/metrics.py` para construir `BacktestReport`: `net_return_pct` y `max_drawdown_pct` en puntos porcentuales, `sharpe` anualizado con frecuencia explícita (sin asumir `252` para intradiario, `None` con < 2 retornos, equity previo `<= 0` o varianza cero), `win_rate` en `[0, 1]`, `profit_factor` (`None` sin pérdidas para cumplir `FiniteFloat >= 0`) y `total_commissions`. Faltan el simulador completo y el endpoint `POST /backtest/run`.

## Decisiones
- `eq` y `ne` usan `math.isclose(..., rel_tol=0.0, abs_tol=abs_tol)` con `DEFAULT_EQ_ABS_TOL = 1e-9` configurable (pasar `abs_tol=0.0` exige igualdad flotante exacta).
- `crosses_above` exige `prev_left <= prev_right` y `curr_left > curr_right`; `crosses_below` exige `prev_left >= prev_right` y `curr_left < curr_right`; ambos funcionan tanto contra otro `DSLIndicator` como contra umbral constante `FiniteFloat`.
- Ante inconsistencia de `symbol` con `check_symbol=True`, la evaluación se rechaza explícitamente con `ValueError` (configurable con `check_symbol=False`).
- No se creó `backend/app/execution/__init__.py` para evitar colisiones con módulos hermanos de `backend/app/execution/` desarrollados en paralelo.

## Próximos pasos
Ver `PENDING.md`: integrar `backend/app/execution/dsl.py` y `backend/app/quant/daytrading.py` con el backtester (`CUSTOM_DSL`), el servidor FastMCP (`configure_custom_strategy`), `system_config` y la tabla `strategies`, junto con el resto de integraciones de Sync Point 1 y 2.
