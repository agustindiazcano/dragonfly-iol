# LASTCONTEXT

## Voz en Vertex AI

Se corrigió el destino del WebSocket de voz tras reproducir un rechazo 1008 del modelo anterior en el proyecto. Con gemini-3.8-live en us-central1 se obtuvo audio y fin de turno con las seis herramientas de lectura. El chat permanece en global y devolvió una respuesta SSE desde Cloud Run. Falta el ensayo con micrófono físico en el navegador.

## Publicación de la terminal en GitHub Pages

Se habilitó Pages con GitHub Actions para la ruta /dragonfly-iol/. La exportación estática de Next.js incluye la terminal, Trading System y MCP. Chat y voz apuntan a Cloud Run, con el origen público configurado en el despliegue y en Terraform. La demo distingue Data912 de precios de ejemplo. La cuenta IOL y el monitor se mantienen en local. Se verificó la compilación estática con TypeScript.

## Integración de Gemini, voz y MCP

Se combinaron #30, #42 y #44 con el monitor, las propuestas PAPER y las rutas históricas locales. FastAPI inicia el gestor de sesiones MCP y recupera el monitor solo en local. El transporte HTTP funciona sin instalar el servidor stdio opcional. La terminal conserva el acceso a /mcp sin vinculación y usa el puerto local 8000 por defecto. Se verificaron la compilación de Next.js, el estado de IA y las siete herramientas anunciadas por MCP. Pendiente una conversación real de texto y voz con credenciales autorizadas.

## Integración de la demo

El [reparto de nueve tareas](docs/reparto-demo.md) está completo en los PR #45 a #53. El PR #55 integra el motor intradiario. Se verificó la paridad de los informes intradiarios HTTP y MCP con los cambios de #55 a #58 y datos sintéticos en PostgreSQL local. Falta ensayar con históricos de mercado y confirmar con Lucas y Balta el consumo desde la interfaz. La demo offline sigue disponible con python -m demo.run_demo desde backend.

## Aprendizaje de entradas

El monitor suma al árbol de mercado y al ajuste por estrategia dos señales del historial local realizado. El activo aporta hasta ±8 puntos y su combinación con la estrategia hasta ±6. Se muestra el desglose en Trading System y se guarda la explicación en cada entrada automática. No se mezclan los eventos de Wiel con ejecuciones de IOL. Se verificó la compilación de Next y el recálculo de prioridades sobre 200 eventos. Falta habilitar la ejecución externa exclusivamente en paper y conciliar cierres.

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Carga local intradiaria · Agente 2


La [demo intradiaria](backend/app/ingestion/intraday_demo.md) genera velas sintéticas del activo SYN_INTRADAY en una base exclusiva, agrega 5m a 15m y calcula indicadores con el materializador de #50. Se verificaron en PostgreSQL 16.16 dos cargas idénticas de 1512 y 504 pares vela/snapshot, el aislamiento de una fila diaria y la exclusión de una vela abierta por intervalo a las 19:59 UTC. La rueda del 6 de marzo de 2026 tiene RVOL 2 y ADR 3,3695 %. Queda verificar cobertura de datos reales y C5.

## Snapshots intradiarios 5m/15m (tarea A del reparto)

Se completó [`intraday_snapshots.py`](backend/app/ingestion/intraday_snapshots.md): velas cerradas por `as_of`, RVOL por franja contra sesiones previas, calentamiento causal y upsert idempotente solo en `5m`/`15m` (nunca toca `1d`). Se ajustó la firma acordada `materialize_intraday_snapshots(conn, *, symbol, timeframe, start, end) -> int` (UTC `[start, end)`); el resumen completo queda en `materialize_intraday_snapshots_summary`. Validación manual en memoria y con conexión simulada: idempotencia, `1d` intacto, ventana igual al recorte causal. La validación posterior con PostgreSQL se detalla en la carga local intradiaria.

## Integración del backtest diario (16 y 17)

Se conectaron las [señales y tamaños diarios](backend/app/backtest/README.md) al simulador. TOP_10_VOLUME requiere market y un ranking completo estrictamente anterior a cada sesión. Momentum reparte caja entre las entradas del cuartil superior. Reversión conserva la semivida de entrada. Volatilidad objetivo usa cierres previos y Quarter-Kelly aprende de resultados cerrados por símbolo, con referencias sin efecto patrimonial cuando la cantidad es cero.

Con PostgreSQL 16 local, 2.400 velas sintéticas y 12 símbolos se verificaron los cuatro modos, tres tamaños, rotación del Top 10 y exclusión de rankings del mismo día. El resultado de cada corrida cuadró con el PnL neto. Con los módulos de #55 y #56, el router devolvió 200 para 5m y 15m (69 y 23 puntos, una operación cada uno). Quedan históricos de mercado, macro y 1h.

## Tarea previa · Backtest diario (16)

Se separó el flujo diario de `run_backtest` y se integró [CUSTOM_DSL](backend/app/backtest/README.md) para un símbolo con FIXED. La regla dispara entradas en la próxima apertura con el trailing de la estrategia. La salida depende del riesgo o del fin del período. Se conserva el contrato público.

En FastAPI con PostgreSQL 16 local y cinco velas sintéticas, el cruce del día 2 abrió el día 3 a 105 y cerró el día 5 a 108. Con 50 puntos básicos de comisión total el retorno neto fue 2,3441 %. Se verificaron trailing, veto por evento, datos insuficientes y símbolo incompatible. El informe de WEIGHTED_SCORE con dos operaciones coincidió con el de `a4462da`. Queda integrar intradía, universo histórico, estrategias quant y tamaños al recibir los módulos correspondientes. Falta acordar el mercado de TOP_10_VOLUME y el registro local con Lucas.

## Señales de backtest (tarea D)

Se completó [signals.py](backend/app/backtest/signals.py) en `feat/backtest-signals`: se agregó la fachada `evaluate_signal(*, mode, symbol, closes_by_symbol, universe, as_of, in_position, bars_held, time_stop_bars)` sobre los adaptadores existentes, que devuelve `SignalDecision` (HOLD, OPEN_LONG o CLOSE, plazo de salida en barras, `usable`). Usa `quant/strategies.py` solo con cierres `<= as_of`. Se verificó a mano el cuartil superior, la semivida y el time-stop, la ausencia de lookahead y la falta de historial (detalle en [signals.md](backend/app/backtest/signals.md)). No está conectado a `runner.py`: queda para el integrador, junto con el universo histórico.

## Sesión intradiaria del backtest

Se completó [session.py](backend/app/backtest/session.py) y se agregó `evaluate_session(*, bars, snapshots, session_open, session_close, rank, commission_bps)`, que devuelve una decisión por vela con horarios UTC y costo ida y vuelta. Se corrigió que una vela fuera del horario regular figurara como ejecutable (nuevo campo `executable`). Con datos sintéticos de BCBA y NYSE (EST y EDT) se verificaron el bloqueo de 15 minutos, RVOL 1,29 y 1,30, ADR 1,99 y 2,00 con 50 bps, Top 20/21/sin ranking, cierre EOD y una serie que termina a las 16:30. Firma, unidades y ejemplo en [session.md](backend/app/backtest/session.md). Falta integrarlo en `runner.py`; no se tocó.

## Monitor local

Se agregó al simulador de Wiel una sesión intradiaria de tres horas, prioridad por resultados recientes y árbol de decisión. La rotación opcional puede completar cupos bajo el umbral. El bot local recupera posiciones y stops, intenta renovar OAuth y guarda velas e indicadores para retomar después de un corte. El PnL total se conserva con la hora del último cálculo válido.

Trading System expone modos de un clic, pausa de compras y pausa general, estrategia por símbolo, PnL por mercado y de cada posición, ejecuciones y resultados por estrategia. Se incorporó el logo de IOL desde su sitio oficial. Se comprobó en la simulación la recuperación del estado y se recalcularon indicadores de las posiciones abiertas. El próximo paso es contrastar el modo rápido en un backtest conjunto con costos.

### Avance tarea B · universo histórico de backtest
Se completó `backend/app/backtest/universe.py` con `resolve_universe(conn, *, market, session_date, window_days, top_n) -> list[VolumeRank]`, sobre `quant.readings.read_rankings` y solo con `ranking_date < session_date`. `resolve_session_universe` informa `MISSING`, `STALE` o `PARTIAL`. Se verificó manualmente que un ranking futuro no cambia el resultado. No se tocaron runner, MCP ni esquema. Falta probar con PostgreSQL real y que lo consuma el integrador. Ver [universe.md](backend/app/backtest/universe.md).

## Contexto previo

El bot multiactivo registra operaciones virtuales en Wiel. La integración con IOL permanece limitada a consultas. El monitor en FastAPI usa 61 históricos del MCP para dos rankings de 10, cinco estrategias y gestión de salidas. Se verificó en Chrome el panel y en el backend el límite de diez posiciones por mercado, el ajuste de pisos y el cierre por retroceso. La configuración y el historial virtual se guardan fuera de Git. El README explica los tres modos, los límites y la diferencia con el laboratorio individual.

Los avisos de Telegram y Dots son opcionales. Falta verificar la entrega externa con la vinculación del usuario. La prioridad es mantener simulación local, ampliar cobertura y coordinar el backtest conjunto.

## Trabajo anterior

Se implementó el simulador por activo con tres modos y backtest en el navegador. Se verificaron ejecuciones virtuales, la propuesta en el chat y la reproducción de 163 velas de GGAL. Las órdenes del simulador nunca se envían a IOL.

La terminal muestra las primeras cotizaciones disponibles mientras se completa la consulta. Las pestañas comparten el lote y conservan el último precio si falla la actualización.

Se implementó y montó el servidor **FastMCP remoto por Streamable HTTP en `/mcp`** (`backend/app/mcp_server/http_server.py` y `http_engine.py`, montado en `backend/app/main.py` con `lifespan` de `session_manager.run()`, `stateless_http=True` y `json_response=True`, preservando intacto el servidor `stdio` local de PR #40 en `server.py`).
- Expone 7 herramientas determinísticas de solo lectura o simulación `dry_run=True` (`analyze_asset`, `get_macro_betas`, `get_top_volume`, `run_configurable_backtest`, `evaluate_strategy_dsl`, `simulate_deterministic_order`, `get_system_capabilities`) conectadas a `app/quant/`, `app/execution/` y `app/backtest/` con lectura de PostgreSQL y fallback en vivo a Yahoo Finance y Binance Spot.
- Validado en vivo con el cliente oficial `mcp` (`streamable_http_client` + `ClientSession`) sobre `POST /mcp` (`200 OK` sin redirecciones `307`, protocolo `2025-11-25`) y documentado en `README.md` con conexión en **1 comando / 1 URL** para Claude Code, Claude Desktop, ChatGPT, Gemini CLI y Antigravity.

Se agregó la landing pública `/mcp` en el frontend (`frontend/src/app/mcp/page.tsx` y `frontend/src/components/mcp/McpLanding.tsx`) con estética Liquid Glass para conectar el servidor FastMCP de Wiel en 1 clic desde **Claude Code, Gemini CLI, Antigravity, ChatGPT y Claude Desktop**. Incluye selector de entorno (Cloud Run / Local), copia directa de URL y comandos/JSON, catálogo de las 7 tools determinísticas con prompts de ejemplo copiables, enlace en `Header.tsx`, acceso directo desde la pantalla de vinculación de `TerminalContext.tsx` y bypass en `Providers.tsx` para que `/mcp` funcione sin requerir vinculación previa de IOL. Verificado con `tsc --noEmit` y `next build` (`○ /mcp`).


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
## Última tarea
Se implementó el **asistente financiero conversacional de Wiel con Gemini IA (texto en streaming + voz bidireccional en tiempo real)** en la rama `feat/gemini-ai-voice`:
- **Chat streaming (`backend/app/ai/chat.py`, `backend/app/ai/sessions.py`)**: `POST /api/ai/chat` (SSE), `GET /api/ai/status` y `GET/DELETE /api/ai/sessions/{session_id}` reutilizando Vertex AI (ADC keyless) con fallback opcional a Gemini API, sesiones aisladas por `(user_id, session_id)` con TTL, cancelación y límites de uso/rate-limit.
- **Voz bidireccional (`backend/app/ai/live.py`)**: relay WebSocket `WS /api/ai/live` hacia **Gemini Live API** (`gemini-4-live` en Vertex AI `global` y fallback Gemini Developer API) con validación de `Origin`, límite de duración (`600s`), `contextWindowCompression`, barge-in (`interrupted`), transcripciones compartidas con el chat y sin persistencia de audio.
- **Inteligencia financiera solo lectura (`backend/app/ai/tools.py`)**: 6 herramientas de solo lectura (`get_quotes`, `get_technical_indicators`, `get_volume_ranking`, `get_betas_and_regime`, `get_backtest_results`, `get_portfolio_composition` condicionada a autorización explícita local) sin modificar `ingestion/`, `quant/`, `execution/`, `backtest/` ni `iol_auth.py`.
- **Frontend (`AgentDrawer.tsx`, `VoiceControls.tsx`, `ChatMessageBubble.tsx`, `aiClient.ts`, `useGeminiVoice.ts`, `TerminalContext.tsx`, `/api/ai/*`)**: reemplazo del chat simulado por SSE real, captura PCM 16kHz + VAD/barge-in + reproducción progresiva PCM 24kHz, selector de voz, historial compartido texto↔voz y fallback seguro a texto si falla la voz.
- **Infra y arquitectura (`docs/ai-voice-architecture.md`, `infra/terraform/main.tf`, `deploy.sh`)**: documentación de modelos verificados, IAM, costos y limitaciones; Cloud Run `timeout` subido a `900s`, `--session-affinity` y variables `VERTEX_LIVE_MODEL` / `ALLOWED_ORIGINS` alineadas.

### Contexto de integraciones previas
- Se integraron los seis módulos puros del motor determinístico, riesgo, DSL y métricas de backtest (avances parciales de las **tareas 11 a 16**): `backend/app/execution/risk.py` (costos ida y vuelta, SL/TP/trailing stop y `CollisionPolicy.CONSERVATIVE`) y `backend/app/quant/macro.py` (matriz 10.C con filtro `|correlation| >= 0.35` y ventana causal `(0, 48h]` para FOMC/earnings).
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

Se revisaron los pendientes de datos contra el código de ingestión. El [plan de integración de la demo](docs/integracion-demo.md) separa las lecturas históricas del bot en vivo y propone el contrato del backtest diario. La entrada `app.local:app` suma los GET quant y el POST de backtest a la aplicación existente cuando no hay `K_SERVICE`. Se documentó el [arranque local](README.md#ver-la-cuenta-iol-desde-la-terminal-local) y se mantuvo la entrada de despliegue. Queda acordar con Lucas y Balta el consumo desde la terminal.

Se verificó Uvicorn con PostgreSQL 16.16 local. Cinco sesiones sintéticas permitieron recuperar indicadores, aplicar el corte exclusivo del ranking y obtener dos operaciones en el informe diario. Se comprobaron Swagger, OpenAPI, CORS para la terminal, 404 por historial insuficiente, 422 por parámetros incompatibles y 503 sin base. Con `K_SERVICE` simulado las rutas quedaron fuera de OpenAPI. No hubo consultas a IOL.

## Motor intradiario

Se integraron las sesiones con el ranking histórico, señales, costos, stops y métricas en [run_intraday](backend/app/backtest/intraday.md). En PostgreSQL 16 local, los dos intervalos cerraron a las 19:45 UTC sobre SYN_INTRADAY y los costos altos bloquearon las entradas. La integración del simulador diario incorpora el despacho común. Queda verificar datos de mercado y calendarios especiales.

## Decisiones
- No asumir silenciosamente la escala de `beta_us_rates`: `rates_beta_unit` es obligatorio en `macro.py` para convertir explícitamente desde `decimal_per_bp` de `betas.py` a `per_pct_point` de la matriz 10.C.
- Riesgo y simulación (`backend/app/execution/risk.py`): `CollisionPolicy.CONSERVATIVE` prioriza stops adversos sobre `TAKE_PROFIT` en colisiones intra-vela y ejecuta gaps al precio `bar.open`; no se creó `backend/app/execution/__init__.py`.
- FastAPI registra `/iol/connect` y `/portfolio` solo en el entorno local (`K_SERVICE` en Cloud Run). Conexión Cloud Run → Cloud SQL vía Unix socket y deploy con WIF sin tests según `AGENTS.md`.
- El asistente Gemini IA + Voz usa exclusivamente herramientas de solo lectura (allowlist cerrada, sin ejecución de órdenes), no almacena audio ni loguea secretos, y mantiene la consulta de cartera IOL bloqueada salvo opt-in explícito en entorno local.

## Próximos pasos
Ver `PENDING.md`: integrar los seis módulos puros (`quant/score.py`, `quant/daytrading.py`, `quant/macro.py`, `execution/risk.py`, `execution/dsl.py` y `backtest/metrics.py`) en el backtester completo (`POST /backtest/run`), el ejecutor simulado (`execute_deterministic_order`) y FastMCP, además de aplicar `backend/db/schema.sql` sobre Cloud SQL `wiel-pg`.

### Avance Agente 3 · Repositorio execution_audit
- **Realizado**: se creó `backend/app/execution/audit.py` con modelos Pydantic v2 (`ExecutionAuditEntry`, `AuditRecordResult`, `AuditPage`), helpers de sanitización y clave PAPER (`sanitize_audit_metadata`, `format_paper_idempotency_key`), `PostgresExecutionAuditRepository` (psycopg 3, `connection.transaction()`, `pg_advisory_xact_lock(hashtextextended(%s, 0))` para idempotencia segura por `(mode, iol_order_id)` sin modificar `schema.sql`, y consulta paginada parametrizada ordenada por `timestamp DESC, id DESC`) e `InMemoryExecutionAuditRepository` con la misma interfaz.
- **Decisiones**: se garantizó exclusión estricta de datos sensibles (`extra="forbid"`, `to_public_dict()` limitado a las 11 columnas de `execution_audit`, rechazo de patrones `Bearer`, `password`, `secret`, `token`, `api_key`, `authorization`, JWTs y saltos de línea). No se creó `backend/app/execution/__init__.py` ni se modificó `backend/db/schema.sql`.
- **Validación**: se validaron en Python (`PYTHONPATH=backend`) los modelos/rechazo de secretos, la idempotencia/paginación en `InMemoryExecutionAuditRepository` y las consultas/transacciones de `PostgresExecutionAuditRepository` con conexión simulada; queda pendiente probar contra PostgreSQL en vivo al no haber instancia local en `127.0.0.1:5432`.

### Avance Agente 2 · Ejecución determinística paper

#### Integración de simulación y auditoría en MCP local

Se inyectó [PaperOrderAdapter](backend/app/mcp_server/paper_adapter.md) en FastMCP 4.0.10 para una validación manual sobre PostgreSQL 16.16 local con el esquema del repo. Para el símbolo sintético SYN, 2 unidades a 100 dieron SIMULATED y el reintento devolvió DUPLICATE con referencia al único registro. Con un límite de 1000, 11 unidades a 100 dieron REJECTED en otra fila. El bloqueo de dry_run=False, los campos ausentes y el símbolo inexistente dejaron intacta la auditoría. Falta activar el adaptador por defecto desde el PR del servidor stdio.

#### Motor de simulación previo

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
- `create_mcp_server` conserva los cuatro adaptadores inyectables. Para `run_configurable_backtest` usa por defecto `PostgresBacktestRunner`, que delega en `app.backtest.runner.run_backtest` y evita exponer detalles de conexión. La herramienta conserva `status`, `validated_config` y `report`.
- Validación manual con cliente FastMCP por stdio y PostgreSQL 16.16 aislado. Cinco sesiones sintéticas, dos operaciones y el mismo informe que el runner directo. Verificados el rechazo de 5m, daytrading e historial insuficiente y el mensaje del adaptador sin conexión.
- Con el módulo del PR #45 el servidor cargó `PaperOrderAdapter()`, rechazó `dry_run=False` y devolvió `SIMULATED` y `DUPLICATE` al repetir la clave, con una sola fila en auditoría. Si falta el módulo, la ejecución simulada responde `pending_dependency`. Queda verificar C5 con datos de mercado e intradía. No se tocó IOL ni el servidor HTTP.

### Avance Agente 6 / Agente F · Demo local reproducible offline (`analysis` + `paper` + `audit`)
- Se actualizó `backend/demo/run_demo.py` y `backend/demo/README.md` (rama `feat/demo-offline`) manteniendo ejecución 100 % offline (`mode="PAPER"`, `dry_run=True`, `is_synthetic=True`, aviso `[DATOS SINTÉTICOS]`, tickers `SYN_TREND`, `SYN_SIDEWAYS`, `SYN_TECH_FOMC`), sin IOL, red/nube ni PostgreSQL.
- **Integraciones realizadas**:
  - `app.quant.analysis.analyze_asset_snapshot` + `MacroAnalysisContext` reemplazan las llamadas sueltas redundantes a `regime`/`macro`/`score`, declarando explícitamente `bbw_unit="percent"` y `rates_beta_unit="decimal_per_bp"` y evitando doble penalización en `macro_beta`.
  - `app.execution.paper.execute_deterministic_order` (`dry_run=True`, `mode="PAPER"`) + `app.execution.audit.InMemoryExecutionAuditRepository` simulan y auditan en memoria la apertura en `SYN_TREND` (verificando idempotencia `SIMULATED` -> reenvío `DUPLICATE`) y registran los vetos `VETO_HOLD` (`qty=0.0`, 0 órdenes ejecutadas) en `SYN_SIDEWAYS` y `SYN_TECH_FOMC`.
- **Validación manual** con `$env:PYTHONPATH="backend"` (`python -m demo.run_demo`, `--format json`, `--scenario trend|sideways|fomc`):
  - **Escenario 1 (`SYN_TREND`)**: `TRENDING`, `score=0.671` -> `OPEN_LONG`, orden paper `SIMULATED` (`qty=638.0807`, `audit_id=1`, `paper:c43a61f9f25a3f7e24521a1d`), reenvío `DUPLICATE` (`duplicate_of_audit_id=1`), 1 registro en auditoría, trade simulado cerrado por `TRAILING_STOP` (`PnL neto=+$5,472.67`, retorno neto `+5.4727%`, Sharpe `6.5415`, MaxDD `2.5896%`) + BONUS `CustomStrategyDSL` (`triggered=True`, 4/4).
  - **Escenario 2 (`SYN_SIDEWAYS`)**: `SIDEWAYS`, `NOT_VIABLE` (`BBW=2.4391% < 4.8108%`), `NO_OPERAR`, `HOLD`, `SKIPPED_BY_VETO` (0 órdenes ejecutadas) y veto `VETO_HOLD` auditado en memoria.
  - **Escenario 3 (`SYN_TECH_FOMC`)**: `beta_raw=-0.008034 dec/bp` -> `-0.8034/pp` (`r=-0.9799`, `R²=0.9603`), FOMC en `24.0 h` -> `BetaRecommendation` para `^TNX`, `macro_beta=-0.65`, `score=-0.3948`, `HIGH_RISK_EVENT`, `HOLD`, `SKIPPED_BY_VETO` (0 órdenes ejecutadas) y veto `VETO_HOLD` auditado en memoria.
- **Pendiente**: conectar C6 completo con `execution/settings.py`, `mcp_server/server.py` y `POST /backtest/run`.


## Avance Agente E · sizing del backtest
Se revisó y completó `backend/app/backtest/sizing.py` (módulo puro) y se agregó la fachada `position_size(...)` con la firma acordada y [sizing.md](backend/app/backtest/sizing.md). Validación manual: tamaño cero sin datos suficientes, sin ventaja o sin caja; costos respetados. Próximo paso: integrarlo en `runner.py` desde `feat/backtest-integracion`.
