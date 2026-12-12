# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Se implementó el módulo puro y determinístico de filtros para modo daytrading en `backend/app/quant/daytrading.py` (avance parcial de la **tarea 12** en rama `feat/quant-daytrading`), sin acceso a base de datos, red, reloj del sistema ni órdenes reales.

### Alcance implementado (`backend/app/quant/daytrading.py`)
- **Ventanas de sesión arbitrarias (`evaluate_session_window`)**: evalúa `timestamp`, `session_open` y `session_close` como `datetime` timezone-aware obligatorios (rechaza *naive* con `ValueError` y exige `session_close > session_open`), comparando instantes absolutos en UTC sin asumir duración fija (soporta BYMA, NYSE, medias sesiones, feriados y distintas zonas horarias entre argumentos).
- **Blackout inicial y EOD Flat**: bloquea nuevas aperturas durante los primeros `opening_blackout_minutes=15` y fuerza el cierre / bloquea entradas desde `eod_flat_minutes=15` antes de `session_close`. En sesiones muy cortas (`opening_blackout + eod_flat >= duración`), no hay ventana activa de entrada y `EOD_FLAT` tiene prioridad sobre el blackout de apertura.
- **Filtro Top 10/20 por volumen (`evaluate_top_volume_filter`)**: normaliza símbolos (`strip().upper()`) y valida pertenencia al Top `top_volume_limit` (default `20`, configurable a `10`/`20`) recibiendo `ranked_symbols` (strings, dicts, objetos con `.symbol`/`.rank` o `VolumeRankingResult`) o el booleano `is_in_top_volume`.
- **Filtro de actividad (`quant/activity.py`)**: reutiliza explícitamente `evaluate_daytrading_activity`, `bps_to_pct` y `DaytradingActivityEvaluation` para validar `RVOL >= 1.3` y `ADR% >= 4 × comisión ida y vuelta`, convirtiendo `commission_bps` (puntos básicos ida y vuelta) a puntos porcentuales.
- **Prioridad al cierre y modo desactivado (`evaluate_daytrading`)**: cuando `daytrading_enabled=True` y `has_open_position=True`, ante `EOD_FLAT` / `CLOSED` (`FORCE_CLOSE_EOD`) o `PRE_SESSION` (`CLOSE`) prioriza el cierre incluso si fallan filtros de entrada o faltan indicadores (`rvol`, `adr_pct`, Top N, `commission_bps`). Cuando `daytrading_enabled=False`, retorna `DaytradingDecision.DISABLED` con `allow_entry=True` y `force_close=False` sin bloquear por blackout/EOD/TopN/actividad.

### Contexto de integraciones previas
- **Cloud Run / Cloud SQL / Vertex AI**: `wiel-api` desplegado en Cloud Run conectado a Cloud SQL PostgreSQL 16 (`wiel-pg`, proyecto `nasa-tango-horizon`, `us-central1`) vía Terraform y WIF, con cliente keyless de Vertex AI (`google/gemini-4-carbon`, `google/gemini-4-neon`, `google/gemini-4-hydrogen`).
- Cuenta IOL consulta posiciones, efectivo T0 y valuación mediante el MCP oficial de IOL con OAuth de solo lectura. El conector IOL API v2 usa sandbox por defecto y renovación anticipada.
- PostgreSQL persiste OHLCV mediante psycopg 3. La CLI local de warm start (`backend/app/ingestion/warm_start.py`) carga velas diarias de 180 días e intradiarias por rango explícito desde Yahoo Finance y Binance Spot, incluidos los benchmarks `^TNX`, `^GSPC` y `BTCUSDT`.
- La tarea 7 incorporó EMA, MACD, DEA, histograma, bandas de Bollinger con BBW (`backend/app/quant/trend.py`), ADX/+DI/-DI/Choppiness (`backend/app/quant/direction.py`) y RVOL/ADR% (`backend/app/quant/activity.py`).
- La tarea 8 incorporó beta, correlación y R² móviles en `backend/app/quant/betas.py` para tasas de EE. UU., S&P 500 y BTC.
- La tarea 9 persiste el Top 10/20 por mercado y activa el seguimiento en la misma transacción PostgreSQL desde `backend/app/ingestion/rankings.py`. Validado localmente con PostgreSQL 16.
- La tarea 10 incorporó la clasificación de mercado lateral y evaluación de costos en `backend/app/quant/regime.py` (dividir por 100 `trend.bb_width`, incluido el historial y los umbrales BBW, y `activity.adr_pct` antes de pasarlos a `regime`, que usa fracciones decimales. Mapear `INDETERMINATE` a `null` en el snapshot).
- Los seis contratos Pydantic v2 de C1 viven en `backend/app/schemas/contracts.py` y sus mocks en `backend/mocks/`.
- El CLI local `backend/app/ingestion/snapshots.py` integra indicadores diarios de las tareas 7 y 8 y persiste también el régimen (tarea 10) con velas cerradas de PostgreSQL. El snapshot conserva BBW y ADR% en puntos porcentuales. Quedan pendientes el consumo en API/MCP y la exposición de la evaluación de comisiones.
- La tarea 16 (parcial) incorporó el módulo puro `backend/app/backtest/metrics.py` para construir `BacktestReport`: `net_return_pct` y `max_drawdown_pct` en puntos porcentuales, `sharpe` anualizado con frecuencia explícita (sin asumir `252` para intradiario, `None` con < 2 retornos, equity previo `<= 0` o varianza cero), `win_rate` en `[0, 1]`, `profit_factor` (`None` sin pérdidas para cumplir `FiniteFloat >= 0`) y `total_commissions`. Faltan el simulador completo y el endpoint `POST /backtest/run`.

## Decisiones
- `backend/app/quant/daytrading.py` permanece 100 % puro (solo biblioteca estándar + import relativo de `.activity`, sin crear `__init__.py` ni dependencias nuevas).
- Unidades alineadas con `BacktestConfig`, `IndicatorSnapshot` y `activity.py`: `commission_bps` en bps ida y vuelta, `adr_pct` en puntos porcentuales (`2.5` = `2.5 %`), `rvol` adimensional `>= 0` y timestamps estrictamente timezone-aware.
- En sesiones ultracortas con solapamiento entre blackout inicial y EOD Flat, `EOD_FLAT` prevalece para asegurar cierres puntuales y deshabilitar aperturas.
- Sin tests unitarios ni en CI según `AGENTS.md`; validación ejecutada por CLI con `python -B -c` y `doctest`.

## Próximos pasos
Ver `PENDING.md`: integrar `backend/app/quant/daytrading.py` con el motor de score (tarea 11), comisiones/trailing/SL (tarea 13), backtester configurable (tarea 16) y lectura de `system_config` vía API/MCP (tarea 19), aplicar `backend/db/schema.sql` sobre Cloud SQL `wiel-pg`, completar el consentimiento OAuth de IOL y avanzar con Sync Point 1.
