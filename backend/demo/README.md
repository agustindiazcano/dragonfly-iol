# Demo local reproducible de Wiel (`backend/demo/`)

> **[DATOS SINTÉTICOS]** Todas las series OHLCV, benchmarks (`^TNX`, `^GSPC`, `BTCUSDT`) y fechas FOMC de esta demo son **estrictamente sintéticos y determinísticos** (`is_synthetic=True`, tickers `SYN_TREND`, `SYN_SIDEWAYS`, `SYN_TECH_FOMC`).
> Esta demo corre **100 % offline**: **no se conecta a InvertirOnline (IOL)**, **no usa servicios en la nube**, **no requiere PostgreSQL** y **no emite órdenes reales**.

## Qué valida esta demo

Ejecuta de punta a punta los módulos puros reales de `backend/app/` (sin hardcodear resultados):

- `app.quant.trend` (MACD, DEA, histograma, Bandas de Bollinger y BBW).
- `app.quant.direction` (ADX, +DI, -DI y Choppiness Index).
- `app.quant.activity` (RVOL diario y ADR%).
- `app.quant.betas` (betas rolling de 60 días, correlación de Pearson y $R^2$ frente a `^TNX`, `^GSPC` y `BTCUSDT`).
- `app.quant.regime` (clasificación `TRENDING` / `SIDEWAYS`, compresión `BBW < p20` en 90 días y viabilidad frente a `3 × costo ida y vuelta`).
- `app.quant.macro` (matriz 10.C, conversión explícita `decimal_per_bp` -> `per_pct_point`, filtro `|r| >= 0.35`, ventana causal FOMC `(0, 48h]` y `macro_beta_score`).
- `app.quant.score` (score ponderado de 5 componentes, estrategia sugerida y reglas de apertura/veto `OPEN_LONG` / `HOLD`).
- `app.execution.risk` (simulación causal de posición con trailing stop, stop loss y costos ida y vuelta sin duplicación).
- `app.execution.dsl` (BONUS: evaluación determinística de `CustomStrategyDSL` con operadores directos y de cruce).
- `app.backtest.metrics` (construcción y validación Pydantic de `BacktestReport`).

## Cómo ejecutar

Desde la raíz del repositorio:

### PowerShell (Windows)

```powershell
$env:PYTHONPATH="backend"
python -m demo.run_demo
```

Salida estructurada en JSON o escenario puntual:

```powershell
$env:PYTHONPATH="backend"
python -m demo.run_demo --format json
python -m demo.run_demo --scenario trend
python -m demo.run_demo --scenario sideways
python -m demo.run_demo --scenario fomc
```

### Bash (Linux / macOS)

```bash
PYTHONPATH=backend python -m demo.run_demo
PYTHONPATH=backend python -m demo.run_demo --format json
PYTHONPATH=backend python -m demo.run_demo --scenario trend
PYTHONPATH=backend python -m demo.run_demo --scenario sideways
PYTHONPATH=backend python -m demo.run_demo --scenario fomc
```

## Resultados verificados

Los valores debajo se reproducen de manera idéntica en cada ejecución (fórmulas cerradas determinísticas):

| Escenario | Ticker sintético | Régimen (`regime.py`) | Viabilidad costos | Macro / FOMC (`betas.py` + `macro.py`) | Score y decisión (`score.py`) | Ejecución simulada |
|---|---|---|---|---|---|---|
| **1 · Tendencia** | `SYN_TREND` | `TRENDING` (`TREND_FOLLOWING`), `ADX=84.25`, `CHOP=12.27`, `RVOL=2.02` | `VIABLE` (`BBW=23.91% >= 4.81%`) | `FOMC<48h=False` (próx. `336h`), `macro_beta=0.0` | `score=0.6710`, `strategy=TREND`, **`OPEN_LONG`** | 1 trade `LONG` cerrado por `TRAILING_STOP` (`148.884 -> 158.0747`, pico `162.9636`, `13` barras): PnL neto `+$5,472.67`, retorno neto `+5.4727%`, Sharpe `6.5415`, MaxDD `2.5896%`, WinRate `1.0`, comisiones `$293.80`. **BONUS DSL**: `triggered=True (4/4)` (`rvol crosses_above 1.3`, `macd > dea`, `adx >= 25`, `close > bb_mid`). |
| **2 · Lateral bloqueado por costos** | `SYN_SIDEWAYS` | `SIDEWAYS` (`NO_OPERAR`), `ADX=2.00 < 20`, `CHOP=83.86 > 61.8`, `BBW=2.44% < p20 (5.01%)` | **`NOT_VIABLE`** (`2.44% < 3×1.60% = 4.81%`) | `FOMC<48h=False`, `macro_beta=0.0` | `score=-0.0551`, `strategy=None`, **`HOLD`** (veto `SIDEWAYS` no viable) | 0 trades. |
| **3 · Beta negativo ante FOMC** | `SYN_TECH_FOMC` | `INDETERMINATE` técnico elevado a **`HIGH_RISK_EVENT`** | `VIABLE` (`BBW=27.37%`) | `beta_raw=-0.008034 dec/bp` -> **`beta_norm=-0.8034/pp`** (`< -0.5`), `r=-0.9799` (`|r|>=0.35`), `R²=0.9603`, `FOMC<48h=True` (`24.0h`). Emite `BetaRecommendation` para `^TNX` y `macro_beta=-0.65`. | `score=-0.4473`, `regime=HIGH_RISK_EVENT`, `strategy=None`, **`HOLD`** (veto FOMC `< 48h`) | 0 trades. |

## Estructura

- `backend/demo/__init__.py`: exporta los constructores sintéticos y el aviso de datos sintéticos.
- `backend/demo/synthetic_data.py`: generadores determinísticos de velas OHLCV diarias (`SYN_TREND`, `SYN_SIDEWAYS`, `SYN_TECH_FOMC`), benchmarks (`^TNX`, `^GSPC`, `BTCUSDT`) y calendario FOMC sintético.
- `backend/demo/run_demo.py`: CLI ejecutable (`--format text|json`, `--scenario all|trend|sideways|fomc`) que invoca directamente los módulos reales del backend.

## Dependencias pendientes

Esta demo valida los módulos puros ya presentes en `main`. Quedan pendientes de integración (en sus respectivas ramas/PRs en paralelo):

- **`backend/app/quant/analysis.py`**: servicio integrador de análisis quant (indicadores + régimen + betas + macro + score) sobre series reales/persistidas.
- **`backend/app/execution/paper.py`**: ejecutor simulado (`execute_deterministic_order` en modo `dry_run=True` / `PAPER`).
- **`backend/app/execution/audit.py`**: registro de auditoría en `execution_audit` para cada decisión y orden simulada.
- **`backend/app/execution/settings.py`**: lectura/actualización de configuración de `system_config` (pesos del score, costos, toggle `daytrading_enabled`).
- **`backend/app/mcp_server/server.py`**: servidor FastMCP propio exponiendo las tools determinísticas y el flujo Dual MCP.
- **Backtester completo (`POST /backtest/run`, en desarrollo por Codex)**: reemplaza la simulación de posición única de esta demo por el simulador multi-activo y multi-estrategia completo (`WEIGHTED_SCORE`, `QUANT_MOMENTUM`, `MEAN_REVERSION`, `CUSTOM_DSL`, EOD Flat y sizing).
