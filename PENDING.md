# PENDING

Tareas pendientes de Wiel. Se actualiza al terminar cada tarea.

📄 **Planificación completa: [`PLANIFICACION.md`](PLANIFICACION.md)** (Parte I: visión y datos · Parte II: plan quant, secciones 8 a 14 · Parte III: roles y ejecución en paralelo, secciones 15 a 18).

Prioridad: 🔴 bloqueante · 🟡 siguiente · 🟢 más adelante · ⚪ backlog

## Coordinación (Persona A: Data/Quant · Persona B: API/MCP/UI)
_Ver `PLANIFICACION.md`, secciones 15 a 18._
| # | Prioridad | Tarea | Responsable |
|---|---|---|---|
| C1 | ✅ | Contrato inicial: `docker-compose.yml`, `backend/db/schema.sql` y `backend/app/schemas/contracts.py` implementados | A + B |
| C1-P | ✅ | Contratos Pydantic para indicadores, score, recomendaciones macro, backtest y DSL implementados en su rama | A + B |
| C2 | 🔴 | Crear ramas `feat/quant-engine` (A) y `feat/api-mcp-ui` (B), cada una con su worktree | A + B |
| C3 | ✅ | Ejemplos JSON de los seis contratos en `backend/mocks/`, disponibles hasta el Sync Point 1 | B |
| C4 | 🟡 | Sync Point 1 (fin día 1): base poblada con velas e indicadores reales; GET y MCP devuelven datos reales | A + B |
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
| 4 | 🔴 | Conector OAuth2 a IOL API v2 | 2 |
| 5 | 🟡 | Confirmar con soporte de IOL si hay WebSocket oficial y su autenticación | — |
| 6 | 🟡 | Adaptadores de fallback: yfinance (USA, commodities, earnings, `^TNX`), Binance (BTC), FRED y JSON de FOMC | 2 |
| 7 | 🟡 | Warm start: velas de 180 días + MACD, DEA, Bollinger, RVOL, ADR%, ADX (+DI/-DI), Choppiness. Parcial: carga local de velas diarias de 180 d?as y rangos intradiarios implementada en `backend/app/ingestion/warm_start.py`; falta integrar indicadores; persistencia OHLCV y cálculo de MACD, DEA, histograma, bandas de Bollinger y BBW en `backend/app/quant/trend.py` implementados; también ADX, +DI, -DI y Choppiness en `backend/app/quant/direction.py`; también RVOL y ADR% en `backend/app/quant/activity.py` | 3, 4, 6 |
| 8 | 🟡 | Betas rolling y R² contra `^TNX`, `^GSPC` y BTC _(módulo puro `backend/app/quant/betas.py` implementado; falta integrar con warm-start/DB)_ | 7 |
| 9 | 🟡 | Ranking Top 10/20 por volumen con alta automática en tracking *(en curso: cálculo puro en `backend/app/quant/volume.py`; pendiente persistencia en `volume_rankings` y actualización real en `assets.is_tracked`)* | 7 |

✅ **Tarea #4 completada.** El conector OAuth2 de IOL API v2 está implementado. Queda pendiente validar la autenticación en sandbox.

🟡 **Avance parcial (tareas #7 y #12 siguen pendientes):** se implementó el módulo puro `backend/app/quant/activity.py` (RVOL diario e intradiario por franja horaria, ADR% en puntos porcentuales y evaluación del filtro RVOL/ADR% para daytrading).

## Fase 2 · Motor y backtest
_Ver `PLANIFICACION.md`, secciones 10 a 13._
| # | Prioridad | Tarea | Depende de |
|---|---|---|---|
| 10 | 🟡 | Detector de mercado lateral (ADX, Choppiness, BBW) + viabilidad por comisiones _(clasificación disponible en snapshots diarios de PostgreSQL; resta exponer el régimen y la evaluación de costos en API/MCP)_ | 7 |
| 11 | 🟡 | Score ponderado con reglas de apertura y cierre automáticas _(avance parcial: módulo puro `backend/app/quant/score.py` con 5 componentes normalizados en `[-1, 1]`, score ponderado y reglas simuladas LONG/cierre; falta integrar con `quant/macro.py`, API/MCP y backtest)_ | 7, 8, 10 |
| 12 | 🟡 | Modo daytrading: filtro de 15 min iniciales, EOD Flat, RVOL ≥ 1.3, ADR% ≥ 4× comisión _(avance parcial: módulo puro `backend/app/quant/daytrading.py` implementado; falta integrar con score, backtest, `system_config` y MCP)_ | 11 |
| 13 | 🟡 | Motor de comisiones, trailing stop y stop loss / take profit _(avance: módulo puro `backend/app/execution/risk.py` implementado; falta integrar en backtest y ejecución de órdenes)_ | 11 |
| 14 | 🟢 | Reglas de recomendación por beta (tasas, SPX, BTC) _(avance parcial: módulo puro `backend/app/quant/macro.py` con matriz 10.C, filtro `\|correlation\| >= 0.35`, ventana causal `(0, 48h]` para FOMC/earnings, conversión explícita de `^TNX` desde `decimal_per_bp` de `betas.py` y helper `macro_beta`; pendiente integrar con `quant/score.py`, pipeline de indicadores y API/MCP)_ | 8 |
| 15 | 🟢 | Evaluador de reglas DSL _(avance: evaluador puro y determinístico en `backend/app/execution/dsl.py` con despacho explícito de operadores, cruces, trazabilidad por condición y soporte `IndicatorSnapshot`/OHLCV; falta integrar con `strategies`, backtester y FastMCP)_ | 11 |
| 16 | 🟢 | Backtest configurable: `POST /backtest/run` (equity, Sharpe, drawdown, win rate, profit factor, comisiones, trades) _(avance parcial: módulo puro `backend/app/backtest/metrics.py` para `BacktestReport` — retorno neto, Sharpe con frecuencia explícita, max drawdown causal, win rate, profit factor y comisiones totales; faltan simulador completo y endpoint `POST /backtest/run`)_ | 13 |
| 17 | 🟢 | Estrategias quant: Cross-Sectional Momentum, Z-Score Mean Reversion, Volatility Targeting, Quarter-Kelly | 16 |

## Fase 3 · Doble MCP y UI
_Ver `PLANIFICACION.md`, secciones 9 y 14._
| # | Prioridad | Tarea | Depende de |
|---|---|---|---|
| 18 | ✅ | Cliente de solo lectura del MCP oficial de IOL y pestaña de cartera y saldos | — |
| 18a | ✅ | Validar en Chrome la cartera autorizada de ambos países | 18 |
| 18b | ✅ | Terminal local con cotizaciones, puntas, opciones, velas y actividad del MCP. Ejecución deshabilitada | 18 |
| 18c | 🟡 | Definir autenticación por usuario y aislamiento de credenciales antes de habilitar las consultas de IOL en la nube | 18b |
| 19 | 🟢 | FastMCP propio con las tools determinísticas, incluido `run_configurable_backtest` y el toggle de daytrading | 16 |
| 20 | 🟢 | `execute_deterministic_order` con `dry_run=True` por defecto (paper por defecto, live con toggle explícito) | 13, 19 |
| 21 | 🟢 | Dashboard mínimo: Top 10, régimen, score, trailing stops y auditoría de órdenes | 1, 11 |
| 22 | 🟢 | Gráficos con Lightweight Charts e indicadores calculados por el backend | 21 |

## Infra
| # | Prioridad | Tarea | Depende de |
|---|---|---|---|
| 23 | ✅ | Terraform para Google Cloud en `infra/terraform/` (Cloud SQL PostgreSQL 16, Cloud Run, Artifact Registry, Secret Manager, Vertex AI, WIF) | 2 |
| 24 | ✅ | GitHub Actions para build y deploy en `.github/workflows/deploy.yml` (sin tests, OIDC WIF) | 23 |

## Fase 4 · Opcional
| # | Prioridad | Tarea | Depende de |
|---|---|---|---|
| 25 | ⚪ | Meta-labeling: Triple Barrier + LightGBM para estimar P(éxito) | 17 |
| 26 | ⚪ | Detección de regímenes con HMM (`hmmlearn`) | 7 |
| 27 | ⚪ | Sentimiento de noticias (FinBERT / Finnhub) como filtro de veto | 11 |
| 28 | ⚪ | Evaluar APIs oficiales de BYMA, Primary/Matriz y Matba Rofex | — |

### Avance Agente 2 · Ejecución determinística paper
- **Tarea 20 (avance parcial — solo simulación paper):** implementado `backend/app/execution/paper.py` con `execute_deterministic_order`, `PaperOrderRequest`, `PaperExecutionResult`, `PaperAuditPayload`, `LiveExecutionNotAllowedError`, `AuditRepositoryProtocol` y `build_paper_idempotency_key`.
- Bloqueo duro: cualquier ejecución con `dry_run is not True` lanza `LiveExecutionNotAllowedError`; no hay llamadas a IOL ni órdenes reales.
- Reutiliza `backend/app/execution/risk.py` (`TradingCostModel.from_bps`, `compute_leg_cost`, `compute_round_trip_cost`, `estimate_net_expected_edge`) para costos ida y vuelta, slippage y `net_expected_edge`, además de validar `max_order_notional`, `max_daily_notional` y `min_net_expected_edge`.
- Contrato de idempotencia acordado con `execution/audit.py` (Agente 3): prefijo obligatorio `paper:` (`paper:<sha256[:24]>` o `paper:<sanitized>`), deduplicación en memoria (`idempotency_store`) y por protocolo estructural (`AuditRepositoryProtocol`: `find_by_idempotency_key` + `record_execution`).
- Pendiente: conectar `execute_deterministic_order` al repositorio real de `execution/audit.py`, FastAPI y FastMCP (Tarea 19/20).
