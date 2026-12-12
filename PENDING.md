# PENDING

- [x] Renderizar Markdown seguro en los mensajes del agente (P9).
- [ ] 🟢 Probar el Markdown con respuestas reales del modelo en tema NERV y en voz real.

- [x] Separar cartera, actividad y stops en el agente y limpiar la transcripción provisional al terminar el turno.
- [ ] Comprobar el rendimiento por voz con la cuenta vinculada del usuario en producción.

- [x] Adaptar las herramientas del plan del bot al formato de parámetros de Gemini Live para recuperar el botón Hablar.

- [x] Unificar la marca Wiel en la terminal, el recorrido, la página MCP y la documentación.

- [x] Consultar primero el MCP IOL del usuario para cotizaciones por voz y texto.
- [ ] Verificar voz con OAuth de usuario en Cloud Run y continuidad del vínculo entre instancias.

- [x] Retirar el banner de historial simulado de ambos temas de la terminal.

- [x] Panel del agente a pantalla completa en altura, barra de voz compacta y transcripción dentro del chat.

## Panel del bot (frontend)
- [x] Panel «Bot · plan de inversión» en Trading System: formulario del plan, validación en vivo, encender/apagar con confirmación (ALL_IN exige tilde) y estado. Solo PAPER.
- [ ] 🟡 Probar contra el backend real cuando se mergee `feat/bot-plan-api` (P1): formato de `missing_fields`, 409 de `/api/bot/start` y estado.
- [ ] 🟢 Editor de `strategy.params` por estrategia (hoy se envía `{}`).
- [ ] 🟢 Corregir en main: cargar `/trading-system` directo sin cotizaciones en caché renderiza `Monitor` fuera de `TerminalProvider` y falla.

## Monitor y cartera IOL

- [x] Subir el motor de cortos locales, el ranking intradiario y la separación entre el historial de Wiel y la cartera de IOL.
- [ ] Contrastar señales de cortos con un backtest que incluya costos de préstamo y deslizamiento.
- [ ] Verificar soporte explícito para venta en corto y entorno de simulación del broker antes de integrar ejecución externa.

## Acceso al panel de riesgo

- [x] Acceso directo a riesgo en Trading System y aviso para servidores sin soporte.
- [ ] Reiniciar el backend local anterior al PR #66 al coordinar la interrupción de la sesión.

## Control de riesgo del monitor

- [x] Margen aislado 2× y opciones GGAL opcionales con presupuesto compartido y bloqueo persistente de entradas.
- [ ] Incorporar costos financieros, liquidez por nivel y ejercicio físico al modelo si se amplía la simulación.

- [x] Publicar en el README la demo, el acceso a IOL, las funciones, los MCP y el árbol de carpetas.

## Cuentas de usuario
- [x] Registro, login, sesión persistente y estado del simulador y la estrategia guardado por usuario en Cloud SQL.
- [x] Monitor local del bot e historial de chats sincronizados con la cuenta. Chat y voz de Gemini siguen abiertos por decisión del equipo.
- [x] Verificación de email y recuperación de contraseña implementadas.
- [ ] 🔴 Configurar el SMTP (variable `SMTP_USER` y secreto `wiel-smtp-password`) y probar el envío real. Hasta entonces esos emails devuelven 503.
- [ ] Probar en el sitio el cambio entre cuentas, la restauración del monitor y el historial en otro equipo.

## Agente y bot en el sitio público
- [x] Bot simulado en la nube por usuario (modo tick con Cloud Scheduler, estado en Cloud SQL, solo PAPER); el agente lo prende y apaga con confirmación. Ver `backend/app/api/bot.md` y `infra/terraform/README-bot-cloud.md`.
- [ ] 🔴 Aplicar la infraestructura del bot en la nube (persona): `terraform apply` del job de Scheduler en pausa, prueba con `gcloud scheduler jobs run` y reanudar. Checklist en `infra/terraform/README-bot-cloud.md`.
- [ ] 🟡 Probar el bot en la nube con una cuenta IOL real (lecturas `get_price_history`, `get_intraday_prices`, `get_asset_quote` con permiso de solo lectura) y revisar `/api/bot/cloud-check`.
- [ ] 🟢 Bot en la nube: fallback a fuentes públicas sin conexión IOL, reparto con precio en vivo, calendario de feriados y escalado con muchos usuarios.
- [ ] 🟡 Perfil de inversor y recomendaciones de qué invertir (con aviso de que no es asesoramiento).

## Conexión IOL por usuario
- [ ] 🔴 Probar con una cuenta real de IOL: autenticar desde el front, ver la verificación en el chat y consultar saldo y operaciones abiertas.
- [ ] 🔴 Órdenes reales desde el chat: con el listado de herramientas de `/api/iol/me/check` (permiso del usuario), enlazar abrir y cerrar operaciones con confirmación explícita en pantalla.
- [ ] Hacer que el MCP HTTP público de Wiel y la terminal local usen la cuenta IOL conectada del usuario.

## Órdenes puntuales del chat (PAPER)
- [x] `propose_order` / `confirm_order`: compra o venta puntual simulada con confirmación exigida por el servidor («confirmar» escrito o dicho). Ver `docs/ordenes-chat.md`.
- [ ] 🟡 Persistir propuestas, libro de caja y confirmaciones por usuario en Cloud SQL (con P7) con `orders.set_store()`; hoy están en memoria por instancia.
- [ ] 🟢 Botón Confirmar/Cancelar en el chat para estas propuestas (hoy solo se escribe «confirmar»).
- [ ] 🟢 Calendario de feriados para el chequeo de mercado abierto y reflejar las órdenes del chat en la caja del monitor.

## Chat y simulación
- [ ] Vincular IOL por usuario también en el sitio público: requiere guardar de forma segura los tokens de IOL por cuenta y aislar las consultas. Hoy solo funciona en la terminal local.
- [x] Chat multiturno de texto y voz con historial local, chats nuevos y recarga de cuenta al abrir o cambiar de sesión.
- [ ] Probar en Pages el cambio entre chats con micrófono y la cartera guardada cifrada.
- [x] Texto en Flash con filtro independiente, biblioteca de IOL y MCP, cartera autorizada local, controles simulados con confirmación y pausa del monitor.
- [ ] Probar con la cuenta del titular, Telegram y Dots en entorno local. Para ofrecer cuentas en Pages falta autenticación individual y aislamiento por usuario.
- [ ] Cargar los datos de mercado faltantes en la base desplegada. Para resultados realizados o de un período se necesita conciliar movimientos, comisiones y flujos.

## Verificación de Gemini

- [x] Verificar el chat SSE de Cloud Run y una respuesta de audio directa de Vertex AI en us-central1.
- [ ] Probar el micrófono y la reproducción en un navegador desde Pages.

## Despliegue de la terminal

- [x] Habilitar Pages y configurar las rutas de Next.js y el origen permitido en Cloud Run.
- [ ] Validar una conversación real de Gemini y voz desde Pages con micrófono y cuota autorizada.

## Seguimiento del bot

- [x] Aprendizaje local por activo, estrategia y combinación, con desglose de prioridad.
- [ ] Identificar inequívocamente el entorno paper en la cuenta conectada y conciliar órdenes, costos y cierres de CEDEARs sin mezclar resultados locales.

Tareas pendientes de Wiel. Se actualiza al terminar cada tarea.

📄 **Planificación completa: [`PLANIFICACION.md`](PLANIFICACION.md)** (Parte I: visión y datos · Parte II: plan quant, secciones 8 a 14 · Parte III: roles y ejecución en paralelo, secciones 15 a 18).

Prioridad: 🔴 bloqueante · 🟡 siguiente · 🟢 más adelante · ⚪ backlog

## Integración local de la demo

- [x] Las [nueve tareas del reparto](docs/reparto-demo.md) entraron en main en los PR #45 a #53.
- [x] Verificar juntos #55 a #58 con FastAPI, FastMCP y PostgreSQL local sobre datos sintéticos.
- [ ] Ensayar C5 con históricos de mercado y la consulta autorizada de cartera.
- [ ] Confirmar con Lucas y Balta el consumo desde la terminal y la equivalencia de costos, estrategias y asignación por activo.

## Coordinación (Persona A: Data/Quant · Persona B: API/MCP/UI)
_Ver `PLANIFICACION.md`, secciones 15 a 18._
| # | Prioridad | Tarea | Responsable |
|---|---|---|---|
| C1 | ✅ | Contrato inicial: `docker-compose.yml`, `backend/db/schema.sql` y `backend/app/schemas/contracts.py` implementados | A + B |
| C1-P | ✅ | Contratos Pydantic para indicadores, score, recomendaciones macro, backtest y DSL implementados en su rama | A + B |
| C2 | 🔴 | Crear ramas `feat/quant-engine` (A) y `feat/api-mcp-ui` (B), cada una con su worktree | A + B |
| C3 | ✅ | Ejemplos JSON de los seis contratos en `backend/mocks/`, disponibles hasta el Sync Point 1 | B |
| C4 | 🟡 | Sync Point 1 (parcial): [GET históricos de indicadores y rankings](backend/app/api/quant.md) registrados en `app.local:app`. Comparar API y MCP con datos de mercado | A + B |
| C5 | 🟢 | Sync Point 2 (fin día 2): flujo completo por MCP en `dry_run` (Top 10, betas y régimen, backtest, orden simulada) | A + B |
| C6 | 🟢 | Día 3: demo con 2 o 3 escenarios reproducibles (tendencia, lateral bloqueado por comisiones, beta negativo ante FOMC) | A + B |

Propiedad: **A** = `backend/app/ingestion/`, `quant/`, `backtest/`, `backend/db/schema.sql`. **B** = `backend/app/api/`, `mcp_server/`, `execution/`, `frontend/`. Si el tiempo aprieta, se recorta el dashboard antes que el flujo Dual MCP.

La tarea 6 está completada. Los adaptadores de respaldo quedan disponibles para el warm start.

## Fase 1 · Base y datos

La tarea 9 ya cuenta con persistencia local del Top 10/20 y alta automática en seguimiento desde el CLI.

_Ver `PLANIFICACION.md`, secciones 8, 9 y 14._
| # | Prioridad | Tarea | Depende de |
|---|---|---|---|
| 2 | ✅ | Inicializar FastAPI en `backend/` con Docker Compose + PostgreSQL (`/health` desplegado en Cloud Run + Cloud SQL y cliente Vertex AI) | — |
| 3 | 🔴 | Esquema SQL: assets, ohlcv_candles, indicators_snapshot, volume_rankings, strategies, system_config, execution_audit (con defaults, `daytrading_enabled=true`). Implementado y mergeado. Pendiente aplicar a Cloud SQL. | 2 |
| 4 | 🟡 | OAuth2 de IOL v2 implementado. Falta validar en sandbox. | 2 |
| 5 | 🟡 | Confirmar con soporte de IOL si hay WebSocket oficial y su autenticación | — |
| 6 | ✅ | Adaptadores de respaldo implementados para Yahoo Finance, Binance, FRED y calendario FOMC. | — |
| 7 | 🟡 | Carga local de velas e indicadores diarios en PostgreSQL implementada. Snapshots 5m/15m en [`ingestion/intraday_snapshots.py`](backend/app/ingestion/intraday_snapshots.md) validados con [carga sintética reproducible](backend/app/ingestion/intraday_demo.md) y PostgreSQL 16.16. Falta validar cobertura y calidad con históricos reales y completar el recorrido C5. | 3, 4, 6 |
| 8 | ✅ | Betas móviles y R² contra tasas, S&P 500 y BTC integrados en los snapshots diarios de PostgreSQL. | 7 |
| 9 | ✅ | Ranking histórico Top 10/20 y seguimiento persistidos por mercado en ingestion/rankings.py. El ranking en vivo corresponde al bot. | 7 |

Ver [orden de integración y propuesta de contrato para la demo](docs/integracion-demo.md). Los routers históricos se registran en `app.local:app`. Falta confirmar con Lucas y Balta el consumo desde la terminal, las comisiones y el tamaño de posición.

🟡 **Avance parcial (tareas #7 y #12 siguen pendientes):** se implementó el módulo puro `backend/app/quant/activity.py` (RVOL diario e intradiario por franja horaria, ADR% en puntos porcentuales y evaluación del filtro RVOL/ADR% para daytrading).

## Fase 2 · Motor y backtest
_Ver `PLANIFICACION.md`, secciones 10 a 13._
| # | Prioridad | Tarea | Depende de |
|---|---|---|---|
| 10 | 🟡 | Detector de mercado lateral (ADX, Choppiness, BBW) + viabilidad por comisiones _(clasificación disponible en snapshots diarios de PostgreSQL y fachada unificada `backend/app/quant/analysis.py`; resta exponer en endpoints API/MCP)_ | 7 |
| 11 | 🟡 | Score ponderado con reglas de apertura y cierre automáticas _(avance: `backend/app/quant/score.py` integrado con `quant/macro.py` y `quant/regime.py` en `backend/app/quant/analysis.py`; falta exponer en API/MCP y conectar con backtest)_ | 7, 8, 10 |
| 12 | 🟡 | Modo daytrading: filtro de 15 min iniciales, EOD Flat, RVOL ≥ 1.3, ADR% ≥ 4× comisión _(avance parcial: módulo puro `backend/app/quant/daytrading.py` implementado; falta integrar con score, backtest, `system_config` y MCP)_ | 11 |
| 13 | 🟡 | Motor de comisiones, trailing stop y stop loss / take profit _(avance: módulo puro `backend/app/execution/risk.py` implementado; falta integrar en backtest y ejecución de órdenes)_ | 11 |
| 14 | 🟢 | Reglas de recomendación por beta (tasas, SPX, BTC) _(avance: `backend/app/quant/macro.py` integrado con `quant/score.py` y `quant/regime.py` vía `backend/app/quant/analysis.py`; pendiente conectar con pipeline de indicadores y API/MCP)_ | 8 |
| 15 | 🟢 | Evaluador de reglas DSL en `backend/app/execution/dsl.py` integrado al backtest diario con cruces y condiciones sobre indicadores y OHLCV. Falta validar el recorrido con estrategias persistidas y FastMCP. | 11 |
| 16 | 🟡 | [Backtest diario](backend/app/backtest/README.md) con PostgreSQL, WEIGHTED_SCORE o CUSTOM_DSL, riesgo y métricas en router independiente `POST /backtest/run`. Registro local en `app.local:app`. Confirmar consumo con Lucas y Balta. Faltan intradía, 1h, mercado para Top 10 histórico, macro, estrategias quant y tamaños alternativos, UI y validación por MCP. | 13 |
| 17 | 🟢 | Estrategias quant: Cross-Sectional Momentum, Z-Score Mean Reversion, Volatility Targeting, Quarter-Kelly | 16 |
| 17a | ✅ | [Señales causales](backend/app/backtest/signals.md) con universo por sesión, cuartil superior y plazo de reversión congelado al abrir. | 17 |

**Actualización de las tareas 16 y 17.** El [simulador diario](backend/app/backtest/README.md) ya integra el Top 10 histórico por mercado, Momentum, reversión a la media, volatilidad objetivo y Quarter-Kelly. Las corridas 5m y 15m con daytrading delegan en el motor de #55. Restan 1h, macro histórica, datos de mercado y terminal.

### Avance Agente 4 · Integración quant/analysis.py
- Implementado `backend/app/quant/analysis.py` integrando `quant/regime.py`, `quant/macro.py` y `quant/score.py` sin duplicar fórmulas, con unidades explícitas (`bbw_unit`, `rates_beta_unit="decimal_per_bp"`, correlación firmada desde `r2`/`beta`), causalidad estricta (`as_of`, `prev_snapshot`), propagación de vetos por eventos `(0, 48h]` y modelos Pydantic v2 (`MacroAnalysisContext`, `SidewaysAssessment`, `MacroContextReport`, `AssetAnalysisReport`) listos para API y MCP.

## Fase 3 · Doble MCP y UI
_Ver `PLANIFICACION.md`, secciones 9 y 14._
| # | Prioridad | Tarea | Depende de |
|---|---|---|---|
| 18 | ✅ | Cliente de solo lectura del MCP oficial de IOL y pestaña de cartera y saldos | — |
| 18a | ✅ | Validar en Chrome la cartera autorizada de ambos países | 18 |
| 18b | ✅ | Terminal local con cotizaciones, puntas, opciones, velas y actividad del MCP. Ejecución deshabilitada | 18 |
| 18d | ✅ | Mostrar cotizaciones a medida que llegan y compartir la consulta entre pestañas | 18b |
| 18e | ✅ | Simulación por activo con modos manual, propuesta confirmada en el agente y automático. Backtest local sobre velas de IOL | 18b |
| 18g | ✅ | Bot virtual multiactivo en Wiel, cinco estrategias, dos rankings, controles, cierres y registro local | 18e |
| 18h | ✅ | Panel de stops y estados de IOL, alertas configurables, vinculación opcional de Telegram y exportación local para Dots | 18g |
| 18j | ✅ | Sesión rápida, árbol de prioridad, rotación opcional, PnL por mercado y total persistente, estrategias por activo y recuperación tras cortes | 18g |
| 18k | 🟡 | Contrastar con un backtest conjunto el costo de rotación y las cinco estrategias intradiarias | 18j |
| 18i | 🟡 | Validar entrega al celular tras vinculación personal, ampliar el universo cuando haya catálogo MCP y reproducir las cinco estrategias en el motor de backtest conjunto | 18h |
| 18f | ⚪ | Fuera del alcance actual por decisión de Lucas. Mantener el registro local y no enviar órdenes al broker | 13, 20 |
| 18c | 🟡 | Definir autenticación por usuario y aislamiento de credenciales antes de habilitar las consultas de IOL en la nube | 18b |
| 19 | ✅ | FastMCP propio con las tools determinísticas (stdio local en `app/mcp_server/server.py` + Streamable HTTP remoto en `/mcp` en `app/mcp_server/http_server.py`, listo para 1 comando en Claude/ChatGPT/Gemini/Antigravity) | 16 |
| 20 | 🟢 | `execute_deterministic_order` con `dry_run=True` por defecto (paper por defecto, live con toggle explícito) | 13, 19 |
| 21 | 🟢 | Dashboard mínimo: Top 10, régimen, score, trailing stops y auditoría de órdenes | 1, 11 |
| 22 | 🟢 | Gráficos con Lightweight Charts e indicadores calculados por el backend | 21 |
| 22c | ✅ | Landing `/mcp` en el frontend para conectar Wiel MCP en 1 clic desde Claude Code, Gemini CLI, Antigravity, ChatGPT y Claude Desktop | 19 |
| 22a | ✅ | Asistente financiero conversacional Gemini IA + Voz bidireccional (SSE `/api/ai/chat`, WebSocket Gemini Live `/api/ai/live`, 6 tools de solo lectura y UI de voz en `AgentDrawer`) | 2 |
| 22b | 🟡 | Validar en vivo contra Vertex AI / Gemini Live con credenciales ADC autorizadas en GCP (`nasa-tango-horizon`) y confirmar cuotas de `gemini-4-live` / `google/gemini-4-neon` | 22a |

## Infra
| # | Prioridad | Tarea | Depende de |
|---|---|---|---|
| 23 | ✅ | Terraform para Google Cloud en `infra/terraform/` (Cloud SQL PostgreSQL 16, Cloud Run, Artifact Registry, Secret Manager, Vertex AI, WIF) | 2 |
| 24 | ✅ | GitHub Actions para build y deploy en `.github/workflows/deploy.yml` (sin tests, OIDC WIF) | 23 |

### Integración de Lucas

- [x] Compatibilizar chat, voz y página MCP con monitor, simulación y rutas locales.
- [ ] Ensayar texto y voz con un usuario autorizado y verificar las cuotas de Gemini (22b).

### Backtest intradiario · tarea 16

- [x] [Motor de 5m y 15m](backend/app/backtest/intraday.md) con ranking anterior, FIXED, score o DSL y cierre EOD.
- [ ] Verificar en históricos de mercado el calendario y las ruedas acortadas. Conectar los modos quant y tamaños variables a intradía.

## Fase 4 · Opcional
| # | Prioridad | Tarea | Depende de |
|---|---|---|---|
| 25 | ⚪ | Meta-labeling: Triple Barrier + LightGBM para estimar P(éxito) | 17 |
| 26 | ⚪ | Detección de regímenes con HMM (`hmmlearn`) | 7 |
| 27 | ⚪ | Sentimiento de noticias (FinBERT / Finnhub) como filtro de veto | 11 |
| 28 | ⚪ | Evaluar APIs oficiales de BYMA, Primary/Matriz y Matba Rofex | — |

### Avance Agente 3 · Repositorio execution_audit
- **Implementado (`backend/app/execution/audit.py`)**: contratos Pydantic v2 (`ExecutionAuditEntry` con `extra="forbid"`, `AuditRecordResult`, `AuditPage`), validación y exclusión de datos sensibles (`sanitize_audit_metadata`, `to_public_dict()`, rechazo de secretos/tokens/JWT/saltos de línea), helper `format_paper_idempotency_key`, repositorio PostgreSQL transaccional y paginado (`PostgresExecutionAuditRepository` con `pg_advisory_xact_lock` por `(mode, iol_order_id)`) y `InMemoryExecutionAuditRepository`.
- **Pendiente**:
  - ✅ Validada la persistencia de simulaciones, rechazos y deduplicación con PostgreSQL 16.16 local y FastMCP.
  - Exponer la auditoría en endpoints y dashboard (tarea #21).
  - Evaluar en una migración futura de `backend/db/schema.sql` agregar un índice único parcial `UNIQUE (mode, iol_order_id) WHERE iol_order_id IS NOT NULL` como segunda línea de defensa adicional al `pg_advisory_xact_lock`.

### Avance Agente 2 · Ejecución determinística paper
- **Tarea 20 (avance parcial — solo simulación paper):** implementado `backend/app/execution/paper.py` con `execute_deterministic_order`, `PaperOrderRequest`, `PaperExecutionResult`, `PaperAuditPayload`, `LiveExecutionNotAllowedError`, `AuditRepositoryProtocol` y `build_paper_idempotency_key`.
- Bloqueo duro: cualquier ejecución con `dry_run is not True` lanza `LiveExecutionNotAllowedError`; no hay llamadas a IOL ni órdenes reales.
- Reutiliza `backend/app/execution/risk.py` (`TradingCostModel.from_bps`, `compute_leg_cost`, `compute_round_trip_cost`, `estimate_net_expected_edge`) para costos ida y vuelta, slippage y `net_expected_edge`, además de validar `max_order_notional`, `max_daily_notional` y `min_net_expected_edge`.
- Contrato de idempotencia acordado con `execution/audit.py` (Agente 3): prefijo obligatorio `paper:` (`paper:<sha256[:24]>` o `paper:<sanitized>`), deduplicación en memoria (`idempotency_store`) y por protocolo estructural (`AuditRepositoryProtocol`: `find_by_idempotency_key` + `record_execution`).
- ✅ [PaperOrderAdapter](backend/app/mcp_server/paper_adapter.md) conecta el ejecutor a PostgreSQL mediante inyección en FastMCP local. Queda activar el adaptador por defecto en el servidor stdio, validar C5 y coordinar FastAPI.

### Avance Agente 5 · Persistencia DSL y toggle daytrading
- **Hecho:** implementado `backend/app/execution/settings.py` con persistencia y lectura de estrategias `CustomStrategyDSL` (tabla `strategies`) y configuración/toggle `daytrading_enabled` (tabla `system_config`), incluyendo `LiveModeNotAllowedError`, modelos Pydantic v2 (`StoredStrategy`, `DaytradingToggleState`, `CustomStrategyCreateRequest`), protocolo `SettingsStore`, `PostgresSettingsRepository` (transaccional con `psycopg` 3 y `Jsonb`) e `InMemorySettingsRepository`.
- **Pendiente derivado:** integrar `SettingsStore` / `PostgresSettingsRepository` en FastMCP (Agente 1, tareas #12, #15 y #19) y validar `PostgresSettingsRepository` contra una instancia real de PostgreSQL (no había Postgres local en `127.0.0.1:5432` durante la validación).

### Avance Agente 1 · Tarea 19 (FastMCP local)
- **Avance parcial tarea 19**: se implementó el servidor FastMCP estrictamente local (`stdio`) en `backend/app/mcp_server/server.py` (con `backend/requirements-mcp.txt` separado y `backend/app/mcp_server/README.md`), exponiendo las 10 tools determinísticas con adaptadores inyectables (`QuantDataProvider`, `BacktestRunner`, `SettingsProvider`, `PaperOrderExecutor`) y rechazo incondicional de `dry_run=False`.
- ✅ [Backtest diario por stdio](backend/app/mcp_server/README.md) conectado a `run_backtest` y validado con PostgreSQL 16 local y datos sintéticos. El servidor detecta el adaptador PAPER del PR #45.
- 🟡 Integrar ambos PR y recorrer C5 con históricos de mercado. Siguen pendientes intradía, cierre EOD y validación conjunta con el MCP de lectura.

### Avance Agente 6 / Agente F · Demo local reproducible offline
- ✅ **Demo local offline reproducible (`backend/demo/`)** actualizada para C6: conecta los tres escenarios sintéticos determinísticos (`SYN_TREND`, `SYN_SIDEWAYS`, `SYN_TECH_FOMC`, `is_synthetic=True`, aviso `[DATOS SINTÉTICOS]`) a `app.quant.analysis` (`analyze_asset_snapshot` + `MacroAnalysisContext` con `bbw_unit="percent"` y `rates_beta_unit="decimal_per_bp"`), `app.execution.paper` (`execute_deterministic_order`, `dry_run=True`, `mode="PAPER"`, con verificación de idempotencia `SIMULATED` -> `DUPLICATE`) y `app.execution.audit` (`InMemoryExecutionAuditRepository`, auditando `OPEN_LONG` y vetos `VETO_HOLD` con 0 órdenes ejecutadas), junto a `risk.py`, `dsl.py` y `backtest/metrics.py`, 100 % offline sin IOL, red ni PostgreSQL.
- 🟡 **Pendiente de integración sobre C6 completo**: conectar con `execution/settings.py`, `mcp_server/server.py` y el backtester completo (`POST /backtest/run`) cuando se integren en `main`.

## Backtest · universo histórico (tarea B)
| # | Prioridad | Tarea | Depende de |
|---|---|---|---|
| B1 | ✅ | [`app/backtest/universe.py`](backend/app/backtest/universe.md): `resolve_universe(conn, *, market, session_date, window_days, top_n)` con `ranking_date < session_date`, faltantes informados y validación manual | 9 |
| B2 | 🟡 | Universo integrado al simulador diario y validado en PostgreSQL 16 con datos sintéticos. Falta contrastar los rankings con históricos de mercado. | B1 |


### Avance · Sesión intradiaria del backtest (feat/backtest-session)
- **Hecho:** [`backend/app/backtest/session.py`](backend/app/backtest/session.py) con `evaluate_session(*, bars, snapshots, session_open, session_close, rank, commission_bps)`: horarios locales, bloqueo de 15 minutos, RVOL, ADR contra costo ida y vuelta, cierre EOD y última vela ausente. Firma, unidades y ejemplo en [session.md](backend/app/backtest/session.md). Validado manualmente, sin suites.
- 🟡 Integrar en `runner.py` (responsable: feat/backtest-integracion) con snapshots intradiarios de la tarea A y ranking previo de la tarea B. Acordar si el timestamp de la vela es apertura o cierre para evitar sesgo de futuro.

### Avance · Reparto del portfolio (feat/bot-allocation)
- **Hecho:** [`backend/app/execution/allocation.py`](backend/app/execution/allocation.py) con `allocate_portfolio(*, method, cash, assets, max_position_pct, one_way_total_rate)` (EQUAL, MANUAL, SCORE, VOL_PARITY, tope por activo con redistribución, exceso en caja con aviso). Firma, unidades y validación manual en [allocation.md](backend/app/execution/allocation.md). Sin suites.
- 🟡 Importarla desde el router del bot (P1) sin cambiar la firma. Decidir de dónde salen `score` y `vol` por activo (señales de `quant` y volatilidad realizada hasta la última barra cerrada).

## MCP local: control del bot
- [x] Herramientas `get_bot_plan`, `set_bot_plan`, `start_bot`, `stop_bot` y `get_bot_status`; `control_paper_monitor` queda solo con `close_all`.
- [ ] 🟡 Probar el MCP contra el backend real de `feat/bot-plan-api` (contrato y 409) y con las ventanas nativas de Windows.
- [ ] 🟡 Actualizar el prompt del agente del sitio (`backend/app/ai/`) para que use el plan y no opere a mano.

## Agente y control del bot (P4)
- [x] Herramientas `get_bot_plan`, `set_bot_plan`, `start_bot`, `stop_bot`, `get_bot_status` en el agente y reglas de prompt (el agente no opera a mano, pregunta lo que falta, confirma antes de prender, solo PAPER).
- [ ] 🔴 Probar de punta a punta con el chat y Gemini cuando se mergee `feat/bot-plan-api` (endpoints `/api/bot/*`); hasta entonces las herramientas devuelven `unavailable`.
- [ ] 🟡 Reconciliar la regla 6/9 del prompt con el PR #75 (compras desde el chat local) para que no se contradigan.

## Plan de inversión y control del bot (feat/bot-plan-api)
- [x] `/api/bot` (plan, start, stop, status) con validación, `missing_fields`, confirmación de ALL_IN y límites del plan en el monitor. Ver `backend/app/api/bot.md`.
- [ ] 🟡 Fuente de score y volatilidad por activo para que el bot admita reparto `SCORE` y `VOL_PARITY` (hoy el plan es inválido con esos métodos).
- [ ] 🟡 El agente de chat debe usar estas rutas (pedir activos, estrategia, reparto y riesgo antes de prender) y no abrir/cerrar a mano.
- [ ] 🟢 El monitor no ejecuta `CUSTOM_DSL`, `FIXED`, `sizing` ni cripto todavía.



## Recorrido real
- [x] Recorrido sobre la app real con Wieli, subtítulos, 3 guiones de ≈60 s, controles y modo demostración DEMO / PAPER.
- [ ] 🟡 Validar el recorrido con sesión real, con el panel Bot (P5) ya mergeado y con el monitor local encendido; ajustar tiempos si cambian los textos.
- [ ] 🟢 Probar `prefers-reduced-motion` y celular en un dispositivo real; agregar `data-tour` al panel Bot cuando exista.
