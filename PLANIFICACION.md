# Planificación de Wiel

## 1. Visión
App de inversiones con un **sistema de trading autónomo en el backend**. El backend consume datos de mercado (Argentina y USA), decide y ejecuta órdenes vía **InvertirOnline (IOL)**, tanto por su **MCP** como por su **API REST**. El frontend (Next.js) muestra portfolio, señales, órdenes y estado del bot.

## 2. Arquitectura

```
Frontend (Next.js + TS)
        │ REST / SSE
Backend (FastAPI)
 ├─ API HTTP (portfolio, órdenes, estado del bot)
 ├─ Motor de trading autónomo (worker)
 │    ├─ Ingesta de datos de mercado (AR + USA)
 │    ├─ Estrategias → señales
 │    ├─ Gestión de riesgo (límites, stop, tamaño de posición)
 │    └─ Ejecución de órdenes
 ├─ Cliente IOL (MCP + API REST)
 └─ Proveedores de datos (BYMA, Alpaca, ...)
Infra: Google Cloud (Cloud Run / Secret Manager) con Terraform, CI/CD en GitHub Actions
```

## 3. Integración con InvertirOnline

| Vía | Uso | Notas |
|---|---|---|
| MCP de IOL | Consultas y operaciones desde el agente | Fuente principal acordada |
| [API REST v2 de IOL](https://api-sandbox.invertironline.com/) | Cotizaciones, series históricas, estado de cuenta, órdenes | Documentación marcada como **BETA**: los endpoints pueden cambiar. Tiene sandbox |
| WebSocket de IOL | Streaming de puntas / market data | ⚠️ **No hay documentación oficial pública.** Un proyecto de terceros ([arbitraje_screener](https://github.com/mique01/arbitraje_screener)) menciona `wss://stream-marketdata.invertironline.com` (hasta 25 tickers por conexión, heartbeat de 15 s) y existe el cliente no oficial [pyIol2](https://github.com/ezeprimo/pyIol2). **Hay que confirmarlo con IOL antes de depender de esto.** |

**¿Hay websocket?** Aparentemente sí, pero no está documentado oficialmente. Plan: arrancar con polling REST y tratar el websocket como mejora una vez confirmado con soporte de IOL.

## 4. Datos financieros: recomendación

### Argentina (BYMA)

| Opción | Tipo | Ventajas | Contras | Recomendación |
|---|---|---|---|---|
| IOL (REST / WS) | Broker | Ya la usamos para operar; precios consistentes con las órdenes | WS sin documentar | 🟢 **Fuente principal** |
| [BYMA Open Data](https://github.com/franco-lamas/PyOBD) (no oficial) | Gratis, sin clave | Acciones, CEDEARs, bonos, índices, históricos | Diferido (~15 min), sin documentación oficial, puede cambiar | 🟡 Respaldo / históricos |
| [APIs oficiales de BYMA](https://www.byma.com.ar/en/byma-apis) | Oficial | Datos oficiales | Varias requieren homologación o ser agente miembro | ⚪ Evaluar más adelante |

### USA

| Opción | Tiempo real | Costo aprox. | Recomendación |
|---|---|---|---|
| **Alpaca** | Gratis: solo IEX, 30 símbolos por WebSocket. Pago (~$99/mes): SIP completo | $0 – $99/mes | 🟢 **Recomendado**: tiene datos + paper trading gratis para probar el bot |
| Finnhub | WebSocket gratis (uso personal) | $0 en free tier | 🟡 Alternativa; revisar licencia comercial |
| Massive (ex Polygon.io) | Real time desde plan Advanced | ~$199/mes | ⚪ Si se necesita profundidad de mercado |

Fuente de precios: comparativas de terceros ([geekflare](https://geekflare.com/guides/best-stock-market-api/), [apiscout](https://apiscout.dev/guides/best-stock-market-financial-apis-2026)). **Verificar precios y límites en cada proveedor antes de contratar.**

### Pendiente de investigar
Primary/Matriz y Matba Rofex (derivados y futuros) no se pudieron verificar en esta búsqueda.

## 5. Sistema de trading autónomo

| Componente | Responsabilidad |
|---|---|
| Ingesta | Normaliza datos de IOL, BYMA y Alpaca a un formato común |
| Estrategias | Generan señales de compra/venta |
| Riesgo | Límite por posición, pérdida máxima diaria, stop loss, kill switch |
| Ejecución | Envía órdenes a IOL, controla estados y reintentos |
| Auditoría | Registro de cada decisión y orden |

**Reglas de seguridad (sin tests, por lo tanto críticas):**
- Arrancar en **modo simulación / paper trading** (sandbox de IOL y paper de Alpaca).
- Kill switch manual y límites duros de monto por orden y por día.
- Pasar a dinero real solo con aprobación explícita.
- Credenciales solo en Secret Manager / GitHub Secrets.

## 6. Infraestructura
- Google Cloud con Terraform en `infra/`.
- El motor autónomo corre como proceso continuo (worker), no como request HTTP.
- GitHub Actions para build y deploy.
- Sin tests, por decisión del equipo.

## 7. Fases

| Fase | Objetivo | Prioridad |
|---|---|---|
| 1 | Esqueleto de front y back | 🔴 |
| 2 | Cliente IOL (REST + MCP) en sandbox | 🟡 |
| 3 | Ingesta de datos AR y USA | 🟡 |
| 4 | Motor de trading en simulación + gestión de riesgo | 🟢 |
| 5 | Terraform + GitHub Actions + deploy | 🟢 |
| 6 | Operación con dinero real (con aprobación) | ⚪ |

---

# Parte II · Plan quant y de ejecución (hackathon)

> Esta parte **amplía y, donde haya conflicto, reemplaza** lo de la Parte I. Cambios principales: base de datos **PostgreSQL**, **yfinance y Binance** como fallbacks gratuitos (Alpaca queda como opción), **doble MCP** y motor determinístico con score ponderado, daytrading y backtest.
> Archivo de planificación: **`PLANIFICACION.md`** (raíz del repo). Tareas derivadas en `PENDING.md`.

## 8. Fuentes de datos e indicadores

La API v2 de IOL (OAuth2 Bearer) da cotizaciones, paneles, estado de cartera, órdenes y series históricas OHLCV. El MCP oficial de IOL (`https://mcp.invertironline.com`) permite consultar portafolio (Argentina y EE. UU.), evolución patrimonial, cotizaciones (acciones, bonos, opciones con griegas, ONs, letras, CEDEARs) y eventos corporativos.

**IOL no entrega indicadores técnicos precalculados**, solo datos crudos (precio, volumen y velas). Estrategia: descargar el histórico OHLCV al iniciar (**warm start**), persistirlo en PostgreSQL y calcular todo en Python (numpy / pandas-ta / TA-Lib).

| Dato / Mercado | Fuente primaria | Fallback gratuito |
|---|---|---|
| Merval, CEDEARs, bonos, ADRs | IOL API v2 (serie histórica y paneles) | yfinance (tickers `.BA` y ADRs) |
| Acciones USA, S&P 500, Nasdaq | IOL API v2 | yfinance / Finnhub (free) / Alpha Vantage |
| Cripto (BTC, ETH, SOL) | No disponible en IOL | API pública de Binance (klines, ticker/24hr, sin clave) |
| Earnings USA | No disponible en IOL | Finnhub `/calendar/earnings` o yfinance |
| Tasas USA (FOMC) | No disponible en IOL | FRED (`FEDFUNDS`, `DGS10`) + JSON estático con las 8 reuniones anuales |
| Indicadores | Cálculo local en FastAPI | N/A (determinístico sobre las velas guardadas) |

> ⚠️ yfinance no es una API oficial de Yahoo: puede romperse o limitarse sin aviso. Aceptable para el hackathon; no para producción.

### Commodities y benchmarks (warm start con yfinance y Binance)

| Categoría | Activos | Tickers | Uso |
|---|---|---|---|
| Commodities | Oro, plata, WTI, Brent, gas natural, cobre, soja, maíz | `GC=F`, `SI=F`, `CL=F`, `BZ=F`, `NG=F`, `HG=F`, `ZS=F`, `ZC=F` | Contexto macro y correlación con energía/minería/agro |
| Bolsa USA | S&P 500, Nasdaq 100 | `^GSPC` (SPY), `^IXIC` (QQQ) | Beta SPX y filtro de tendencia general |
| Tasa USA | Bono Tesoro 10Y | `^TNX` (y FRED `DGS10`) | Beta de tasas |
| Cripto | Bitcoin | `BTCUSDT` (Binance) | Beta BTC y apetito de riesgo |

### Definiciones de indicadores

```
ADR%(n)  = (1/n) * Σ[(High_i - Low_i) / Low_i] * 100
RVOL     = Volumen actual / Media móvil del volumen (20 períodos)
MACD     = EMA12 - EMA26
DEA      = EMA9(MACD)            (línea señal)
Hist     = MACD - DEA
ADX(14)  con +DI y -DI
Beta_f   = Cov(r_activo, r_factor) / Var(r_factor)   (rolling, 60 períodos por defecto)
```
Para la tasa `^TNX` el retorno del factor es la variación en puntos básicos.

## 9. Arquitectura (FastAPI + PostgreSQL + doble MCP)

```
[ Agente IA (Claude / cliente MCP) ]
      |  lectura cuenta/cartera          |  estrategias, filtros, ejecución
      v                                  v
[ MCP oficial IOL ]            [ MCP propio (FastMCP / FastAPI) ]
                                         |
                                         v
                              [ Backend Core (FastAPI) ]
                               |- Ingestion & Warm-Start (IOL + APIs gratuitas)
                               |- Quant & Indicator Engine (MACD, BB, ADR, RVOL, ADX, betas)
                               |- Regime Detector (tendencia vs lateral)
                               |- Weighted Scoring & Strategy Selector
                               |- Risk, Trailing Stop & Commission Engine
                               |- Rule DSL Evaluator (estrategias custom seguras)
                               |- Backtester configurable
                                         |
                                         v
                              [ PostgreSQL (series temporales) ]
```

### Esquema de base de datos

| Tabla | Campos principales |
|---|---|
| `assets` | symbol, market (BCBA, NYSE, NASDAQ, CRYPTO), asset_type, is_tracked |
| `ohlcv_candles` | symbol, timeframe, timestamp, open, high, low, close, volume. **PK compuesta** `(symbol, timeframe, timestamp)` |
| `indicators_snapshot` | symbol, timestamp, macd, dea, macd_hist, bb_upper, bb_mid, bb_lower, bb_width, rvol, adr_pct, adx, plus_di, minus_di, chop_index, beta_spx, beta_us_rates, beta_btc, r2_spx, r2_us_rates, r2_btc, regime |
| `volume_rankings` | ranking_date, market, window_days, rank, symbol, total_volume, avg_daily_volume |
| `strategies` | id, name, strategy_type (TREND, MEAN_REVERSION, CUSTOM_DSL), rules_json (JSONB), trailing_stop_pct, stop_loss_pct, commission_bps, active |
| `system_config` | Config default (p. ej. `daytrading_enabled=true`), editable por API o MCP |
| `execution_audit` | timestamp, symbol, strategy_id, action, price, qty, estimated_commission, net_expected_edge, mode (PAPER / LIVE), iol_order_id |

### Tools del MCP propio

| Tool | Qué hace |
|---|---|
| `rank_assets_by_volume(market, lookback_days=30, top_n=10)` | Top N por volumen, activa tracking y dispara descarga y cálculo |
| `get_asset_indicators(symbol, timeframe="1d")` | MACD, DEA, Bollinger, RVOL, ADR%, ADX, betas y régimen |
| `detect_sideways_and_suggest(symbol)` | Evalúa si está lateral y recomienda acción |
| `compute_weighted_score(symbol, weights)` | Score ponderado y estrategia a activar |
| `configure_custom_strategy(symbol, conditions, trailing_stop_pct)` | Guarda estrategia en DSL JSON (ej. `{"indicator":"close","op":"crosses_above","target":"bb_lower"}` AND `{"indicator":"macd","op":"crosses_above","target":"dea"}`) |
| `simulate_strategy_with_fees(symbol, strategy_id, capital)` | Backtest determinístico con comisiones ida y vuelta y trailing stop |
| `run_configurable_backtest(config)` | Backtest completo configurable (ver sección 12) |
| `get_macro_context(symbol)` | Días a earnings y FOMC, variación de S&P 500, Nasdaq y BTC |
| `execute_deterministic_order(symbol, strategy_id, dry_run=True)` | Verifica señales, riesgo y comisiones antes de enviar la orden a IOL |
| Toggle de daytrading | Activa o desactiva `daytrading_enabled` |

## 10. Lógica determinística

### A. Detector de mercado lateral
Un mercado lateral destruye las estrategias de tendencia (señales falsas y comisiones). Se marca `SIDEWAYS` combinando:
- **ADX(14) < 20** (sin fuerza direccional).
- **Choppiness Index(14) > 61.8**.
- **Bollinger Bandwidth** por debajo de su percentil 20 de los últimos 90 días.

Cuando marca `SIDEWAYS`:
1. **Bloqueo de tendencia:** se desactivan las estrategias de cruce MACD y breakout.
2. **Viabilidad por comisiones:** si el ancho del canal de Bollinger (%) es menor que **3 × costo total ida y vuelta** (comisión + derechos de mercado + IVA + slippage), la sugerencia es **NO OPERAR** (cash / renta fija corta).
3. Si el rango cubre costos: **Mean Reversion** (entrada en banda inferior con RVOL creciente, salida en la media o banda superior, stop bajo el soporte).

### B. Score ponderado
Cada componente se normaliza a [-1, +1]:

| Componente | Qué mide |
|---|---|
| S_trend (MACD/DEA) | Posición y pendiente de MACD-DEA |
| S_adx (+DI/-DI) | Dirección: +DI > -DI con ADX creciente suma alcista; al revés, bajista |
| S_bollinger | Posición relativa (%B) |
| S_rvol | Confirmación por volumen (RVOL < 1 atenúa la señal) |
| S_macro_beta | Penaliza si faltan menos de 48 h para earnings o FOMC; incluye reglas de beta |

`Score = w1·S_trend + w2·S_adx + w3·S_bollinger + w4·S_rvol + w5·S_macro_beta`

Cruce (régimen, score):
- `TRENDING` y `|Score| > θ` → Momentum / Trend Following con trailing stop (3–5 % o 2·ATR, configurable).
- `SIDEWAYS` con rango viable → Mean Reversion.
- `HIGH_RISK_EVENT` (earnings o FOMC inminente) → reducir tamaño o esperar.

### C. Betas macro y recomendaciones
Se calcula beta rolling (default 60 períodos) y R² contra tasas USA (`^TNX`), S&P 500 (`^GSPC`) y BTC (`BTCUSDT`). **Solo se dispara una recomendación si |correlación| ≥ 0.35**, para filtrar betas espurios.

| Factor | Condición | Recomendación |
|---|---|---|
| Tasas USA | beta_rates < -0.5 (típico tech/growth) y FOMC en < 48 h o `^TNX` al alza | Reducir tamaño al 50 %, ajustar trailing stop o esperar el dato |
| Tasas USA | beta_rates > +0.5 (ej. bancos) con `^TNX` al alza | Priorizar en el ranking; multiplicador de score +0.15 |
| S&P 500 | beta_SPX > 1.3 y S&P en tendencia bajista (ADX > 25, -DI > +DI) | Bloquear compras (longs); Volatility Targeting estricto |
| S&P 500 | \|beta_SPX\| < 0.3 (descorrelacionado) | Diversificador; priorizar si la cartera ya supera beta 1.2 |
| BTC | beta_BTC > 0.6 y BTC cae más de 3 % intradiario | Alerta de contagio, estrechar trailing stop y prohibir nuevos longs hasta que se estabilice |

## 11. Configuración default, daytrading y reglas de apertura/cierre

Se carga en `system_config` al iniciar y se modifica por API o MCP.

**Modo daytrading (`daytrading_enabled = true` por default):**
- Timeframe de 5m o 15m (configurable).
- Sin entradas en los **primeros 15 minutos** de la apertura.
- **EOD Flat:** cierre total **15 minutos antes** del cierre del mercado.
- Solo Top 10/20 por volumen con **RVOL ≥ 1.3** y **ADR% ≥ 4 × comisión ida y vuelta**.
- Trailing stop 1.5 % (o 1.5·ATR14) y stop loss de emergencia 2.0 %.

**Pesos iniciales del score:** MACD/DEA 0.25 · ADX/+DI/-DI 0.25 · Bollinger 0.20 · RVOL 0.15 · Macro/Beta 0.15.

| Regla | Condición |
|---|---|
| **Apertura (LONG)** | Score ≥ +0.60 **y** ADX ≥ 22 **y** sin veto por FOMC/earnings inminente **y** sin lateral sin rango viable |
| **Cierre** | Cualquiera de: Score ≤ +0.10 · trailing stop · stop loss o take profit · cierre EOD (con daytrading activo) |

## 12. Backtest configurable

Endpoint `POST /backtest/run` y tool MCP `run_configurable_backtest(config)`.

| Parámetro | Valores |
|---|---|
| `symbols` | Lista de tickers o `"TOP_10_VOLUME"` |
| `timeframe` | `5m`, `15m`, `1h`, `1d` |
| `start_date` / `end_date` | Rango del backtest |
| `initial_capital` | Capital inicial |
| `mode` | `WEIGHTED_SCORE` (default), `QUANT_MOMENTUM`, `MEAN_REVERSION`, `CUSTOM_DSL` |
| `daytrading_enabled` | `true` / `false` (aplica cierre EOD) |
| `weights` | Pesos del score: macd, adx, bollinger, rvol, macro_beta |
| `entry_threshold` / `exit_threshold` | Umbrales de apertura y cierre |
| `trailing_stop_pct`, `stop_loss_pct`, `take_profit_pct` | Gestión de salida |
| `commission_bps`, `slippage_bps` | Costos por trade ida y vuelta |
| `sizing_method` | `FIXED`, `VOLATILITY_TARGETING`, `QUARTER_KELLY` |

**Salida:** curva de equity, retorno neto post-comisiones, Sharpe, Max Drawdown, Win Rate, Profit Factor, comisiones totales y log de operaciones.

## 13. Estrategias quant de manual

| # | Estrategia | Mecanismo |
|---|---|---|
| 1 | **Cross-Sectional Momentum** | Sobre el Top 20 por volumen, rankear por retorno ajustado por volatilidad (ventana de 20 a 120 días) y asignar capital al cuartil superior |
| 2 | **Mean Reversion (Z-Score / Ornstein-Uhlenbeck)** | `Z = (P - media_n) / desvío_n`. Comprar si Z < -2.0 y la reversión se confirma con ADF o Hurst H < 0.45. Time-stop según half-life |
| 3 | **Volatility Targeting / Risk Parity** | `w_i = vol_objetivo / σ_i`: el tamaño baja cuando sube la volatilidad |
| 4 | **Kelly fraccional** | `f* = (p·b − (1−p)) / b`. Usar Quarter-Kelly (0.25·f*) o Half-Kelly. Si `f* ≤ 0`, no se opera esa estrategia en ese activo |
| 5 | **Régimen con HMM** | 3 estados (alcista baja vol., lateral, bajista alta vol.) con `hmmlearn`. Asignar capital solo si P(alcista) > 0.70 |
| 6 | **Meta-labeling (Triple Barrier + LightGBM/XGBoost)** | La estrategia determinística da la dirección. Un clasificador estima P(éxito); si P < 0.55 se descarta la señal y P alimenta Kelly |

## 14. Roadmap priorizado (sin tests)

**Se eliminan por completo los tests** (unit, integración, fixtures, pytest). La validación se hace levantando el stack y llamando a los endpoints reales vía Swagger (`/docs`) y MCP con `dry_run=true`.

| Fase | Contenido | Prioridad |
|---|---|---|
| 1 · Base y datos | Docker Compose (FastAPI + PostgreSQL), esquema SQL con defaults, OAuth2 a IOL v2, adaptadores (yfinance, Binance, FRED/JSON), warm start de 180 días con MACD, DEA, Bollinger, RVOL, ADR%, ADX y betas, ranking Top 10/20 | 🔴 |
| 2 · Motor y backtest | Score ponderado con apertura/cierre automáticos, daytrading + EOD Flat, detector lateral, reglas de beta, comisiones y trailing stop, DSL, backtest configurable, estrategias quant (Momentum, Z-Score, Vol Targeting, Quarter-Kelly) | 🟡 |
| 3 · Doble MCP y UI | Cliente del MCP oficial de IOL, FastMCP propio con las tools, dashboard mínimo (Top 10, régimen, score, trailing stops, auditoría; paper por defecto y toggle explícito a live) | 🟢 |
| 4 · Opcional | Meta-labeling (LightGBM + Triple Barrier) y sentimiento de noticias (FinBERT / Finnhub) como filtro de veto | ⚪ |

---

# Parte III · Reparto de roles y ejecución en paralelo

> Las rutas `app/...` viven dentro de `backend/` (es decir `backend/app/...`), según la estructura del repo.

## 15. Roles y propiedad de carpetas

| Dimensión | Persona A: Data, Quant y Backtester | Persona B: API, Dual MCP, Ejecución y UI |
|---|---|---|
| Foco | Ingesta, indicadores, betas, score ponderado, estrategias quant y simulador | Routers FastAPI, DSL custom, ejecución en IOL, Dual MCP y dashboard mínimo |
| Carpetas propias | `backend/app/ingestion/`, `backend/app/quant/`, `backend/app/backtest/`, `backend/db/schema.sql` | `backend/app/api/`, `backend/app/mcp_server/`, `backend/app/execution/`, `frontend/` |
| Dependencias externas | yfinance, Binance API, FRED/FOMC JSON, OHLCV de IOL | OAuth2 y órdenes de IOL, MCP oficial de IOL, FastMCP, cliente agéntico |
| Fase 4 (opcional) | Meta-labeling (LightGBM + Triple Barrier) | Pipeline de sentimiento de noticias (Finnhub/RSS) |

## 16. Contrato inicial conjunto (primeros 45 minutos)

Antes de separarse, ambos definen y mergean a `main` tres archivos base para trabajar sin bloquearse:

| Archivo | Contenido |
|---|---|
| `docker-compose.yml` | PostgreSQL + FastAPI |
| `backend/db/schema.sql` | `assets`, `ohlcv_candles`, `indicators_snapshot` (con `adx`, `plus_di`, `minus_di`, `beta_spx`, `beta_us_rates`, `beta_btc`), `volume_rankings`, `strategies`, `system_config` (con `daytrading_enabled = true` y pesos default) y `execution_audit` |
| `backend/app/schemas/contracts.py` | Modelos Pydantic con las firmas exactas de entrada y salida: `IndicatorSnapshot`, `BetaRecommendation`, `ScoreResult`, `BacktestConfig`, `BacktestReport`, `CustomStrategyDSL` |

## 17. Plan en paralelo (sin tests)

La validación se hace levantando el stack y probando contra `/docs` (Swagger) y el cliente MCP con `dry_run=true`.

### Día 1 · Base, ingesta y estructura

| Persona A (Data y Quant) | Persona B (API, MCP y Broker) |
|---|---|
| Conectores de ingesta: OHLCV de IOL, yfinance (USA, `^GSPC`, `^TNX`, earnings y commodities `GC=F`, `SI=F`, `CL=F`, `BZ=F`, `NG=F`, `HG=F`, `ZS=F`, `ZC=F`), Binance (`BTCUSDT`) y JSON de fechas FOMC | Cliente OAuth2 de IOL API v2 (token y refresh) y servicio de estado de cuenta y órdenes con `dry_run=true` por defecto |
| Job de warm-start con histórico diario e intradiario (5m/15m) en `ohlcv_candles` | Estructura FastAPI con CRUD de `system_config` (toggle `daytrading_enabled`, pesos, comisiones) y endpoints de lectura sobre PostgreSQL |
| Cálculo vectorizado de MACD, DEA, Bollinger, RVOL, ADR%, ADX (+DI/-DI) y Choppiness en `indicators_snapshot` | Conexión al MCP oficial de IOL (`https://mcp.invertironline.com`) y esqueleto de FastMCP conectado a FastAPI |

**Sync Point 1 (fin del día 1):** A corre el warm-start y deja PostgreSQL con velas e indicadores reales. B verifica que los GET y el MCP devuelvan datos reales de la base.

### Día 2 · Motor determinístico, backtester y ejecución

| Persona A (Data y Quant) | Persona B (API, MCP y Broker) |
|---|---|
| Filtro Top 10 / Top 20 por volumen (30 días) con alta automática en `assets.is_tracked` y recálculo inmediato | Evaluador seguro de DSL (`CustomStrategyDSL`), sin ejecutar código arbitrario |
| Betas rolling (`^TNX`, `^GSPC`, `BTCUSDT`, con filtro R²), matriz de recomendaciones y detector de mercado lateral | Motor de ejecución y riesgo: comisiones ida y vuelta exactas, trailing stop (1.5 % default en daytrading), stop loss y registro en `execution_audit` |
| Score ponderado default (apertura ≥ 0.60 con ADX ≥ 22; cierre ≤ 0.10 o EOD Flat con daytrading activo) | Tools en FastMCP: `rank_assets_by_volume`, `get_asset_indicators`, `detect_sideways_and_suggest`, `compute_weighted_score`, `configure_custom_strategy`, `get_macro_context`, `execute_deterministic_order` |
| Backtester configurable (`WEIGHTED_SCORE`, `QUANT_MOMENTUM`, `MEAN_REVERSION`, `CUSTOM_DSL`, daytrading, comisiones, slippage, Volatility Targeting y Quarter-Kelly) | Conectar `POST /backtest/run` y la tool `run_configurable_backtest` al servicio de A |

**Sync Point 2 (fin del día 2):** flujo completo por CLI/MCP. Pedir al agente el Top 10 de volumen, consultar betas y régimen, correr un backtest con daytrading activo y simular una orden en `dry_run`.

### Día 3 · Integración, dashboard y demo

| Persona A (Data y Quant) | Persona B (API, MCP y Broker) |
|---|---|
| Calibrar umbrales y validar que las métricas del backtest (Sharpe, Max Drawdown, comisiones, equity curve) y el cierre EOD Flat cierren bien con datos reales | Dashboard mínimo: Top 10 por volumen, badges de régimen y beta, toggle de daytrading, formulario de backtest con gráfico de equity y tabla de `execution_audit` |
| 2 o 3 escenarios reproducibles para la demo: activo en tendencia que abre por score, activo lateral que bloquea por comisiones, activo con beta negativo alto ante FOMC | Agente en vivo usando ambos MCP a la vez: el oficial de IOL lee la cartera y el FastMCP propio configura la estrategia y ejecuta |
| (Si sobra tiempo) LightGBM con Triple Barrier para inyectar P(éxito) en Quarter-Kelly | (Si sobra tiempo) Titulares de Finnhub/RSS para sumar sentimiento al score |

## 18. Reglas de coordinación

| Regla | Detalle |
|---|---|
| Ramas separadas | A trabaja en `feat/quant-engine` y B en `feat/api-mcp-ui`. Se mergea a `main` solo en los Sync Points (2 veces al día) |
| Mocks hasta el Sync Point 1 | Mientras A termina el warm-start, B usa un JSON estático que cumple `contracts.py` para no frenar FastMCP ni el frontend |
| Prioridad de demo | Si el tiempo aprieta el día 3, se recorta el dashboard antes que el flujo Dual MCP. Ver al agente consultar IOL, rankear por volumen, evaluar betas y ADX, correr un backtest con comisiones y ejecutar una regla determinística pesa más que una UI pulida |

> Nota sobre `AGENTS.md`: cada agente sigue usando su propio worktree. Las ramas `feat/quant-engine` y `feat/api-mcp-ui` son las ramas largas de cada persona, y los cambios entran a `main` por PR en los Sync Points.
