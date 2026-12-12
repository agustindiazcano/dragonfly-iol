# Demo local reproducible de Wiel (`backend/demo/`)

> **[DATOS SINTÉTICOS]** Todas las series OHLCV, benchmarks (`^TNX`, `^GSPC`, `BTCUSDT`) y fechas FOMC de esta demo son **estrictamente sintéticos y determinísticos** (`is_synthetic=True`, tickers `SYN_TREND`, `SYN_SIDEWAYS`, `SYN_TECH_FOMC`).
> Esta demo corre **100 % offline** en modo **`PAPER` (`dry_run=True`)**: **no se conecta a InvertirOnline (IOL)**, **no usa servicios en la nube**, **no requiere PostgreSQL** y **no emite órdenes reales**.

## Qué valida esta demo

Ejecuta de punta a punta los módulos reales de `backend/app/` (sin hardcodear resultados):

- `app.quant.trend` (MACD, DEA, histograma, Bandas de Bollinger y BBW en puntos porcentuales).
- `app.quant.direction` (ADX, +DI, -DI y Choppiness Index).
- `app.quant.activity` (RVOL diario y ADR% en puntos porcentuales).
- `app.quant.betas` (betas rolling de 60 días en `decimal_per_bp` para `^TNX`, correlación de Pearson y $R^2$ frente a `^TNX`, `^GSPC` y `BTCUSDT`).
- `app.quant.analysis` (`analyze_asset_snapshot` y `MacroAnalysisContext`): fachada determinística que integra `app.quant.regime`, `app.quant.macro` y `app.quant.score` con unidades explícitas (`bbw_unit="percent"`, `rates_beta_unit="decimal_per_bp"`), causalidad estricta (`as_of`, `prev_snapshot`), viabilidad frente a `3 × costo ida y vuelta`, ventana causal FOMC `(0, 48h]`, recomendaciones 10.C y score ponderado sin doble penalización.
- `app.execution.paper` (`execute_deterministic_order`, `PaperOrderRequest` en `mode="PAPER"`, `dry_run=True`): simulación determinística de orden con costos de `app.execution.risk`, límites de nocional, `net_expected_edge` y verificación de idempotencia (`SIMULATED` -> reenvío `DUPLICATE`).
- `app.execution.audit` (`InMemoryExecutionAuditRepository`, `ExecutionAuditEntry`, `format_paper_idempotency_key`): auditoría en memoria con prefijo `paper:`, sanitización estricta y trazabilidad tanto de la orden simulada (`OPEN_LONG`) como de los vetos (`VETO_HOLD`, `qty=0.0`).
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

| Escenario | Ticker sintético | Análisis integrado (`app.quant.analysis`) | Macro / FOMC (`rates_beta_unit="decimal_per_bp"`) | Ejecución paper y auditoría (`paper.py` + `audit.py`) | Simulación / Backtest |
|---|---|---|---|---|---|
| **1 · Tendencia** | `SYN_TREND` | `TRENDING` (`TREND_FOLLOWING`), `VIABLE` (`BBW=23.905% >= 4.8108%`), `score=0.671`, `strategy=TREND`, **`OPEN_LONG`** (`entry_allowed=True`) | `FOMC<48h=False` (próx. `336.0h`), `macro_beta=0.0` | **1 orden paper** `SIMULATED` (`mode=PAPER`, `dry_run=True`, `qty=638.0807`, `precio=148.884`, `efectivo=148.9584`, `comisión=$292.13`, `slippage=$97.38`, `edge_neto=$4,360.50`, `audit_id=1`, `paper:c43a61f9f25a3f7e24521a1d`). Reenvío idéntico -> **`DUPLICATE`** (`duplicate_of_audit_id=1`). 1 registro `OPEN_LONG` en memoria. | 1 trade `LONG` cerrado por `TRAILING_STOP` (`148.884 -> 158.0747`, pico `162.9636`, `13` barras): PnL neto `+$5,472.67`, retorno neto `+5.4727%`, Sharpe `6.5415`, MaxDD `2.5896%`, WinRate `1.0`, comisiones `$293.80`. **BONUS DSL**: `triggered=True (4/4)`. |
| **2 · Lateral bloqueado por costos** | `SYN_SIDEWAYS` | `SIDEWAYS` (`NO_OPERAR`), `ADX=1.9993 < 20`, `CHOP=83.8562 > 61.8`, `BBW=2.4391%` (`COMPRESSED`, `p=0.56`), **`NOT_VIABLE`** (`< 3×1.6036% = 4.8108%`), `score=-0.0551`, **`HOLD`** (`entry_allowed=False`) | `FOMC<48h=False` (próx. `504.0h`), `macro_beta=0.0` | **`SKIPPED_BY_VETO`** (**0 órdenes ejecutadas**). Veto auditado en memoria (`action=VETO_HOLD`, `qty=0.0`, `mode=PAPER`, `paper:veto-sideways-20261127T210000Z`). | 0 trades. |
| **3 · Beta negativo ante FOMC** | `SYN_TECH_FOMC` | `INDETERMINATE` técnico elevado a **`HIGH_RISK_EVENT`** (`event_veto_active=True`), `VIABLE` (`BBW=27.368%`), `score=-0.3948`, `strategy=None`, **`HOLD`** (`entry_allowed=False`) | `beta_raw=-0.008034 dec/bp` -> **`beta_norm=-0.8034/pp`** (`< -0.5`), `r=-0.9799` (`|r|>=0.35`), `R²=0.9603`, `FOMC<48h=True` (`24.0h`). Emite `BetaRecommendation` para `^TNX` y `macro_beta=-0.65` (sin doble penalización). | **`SKIPPED_BY_VETO`** (**0 órdenes ejecutadas**). Veto auditado en memoria (`action=VETO_HOLD`, `qty=0.0`, `mode=PAPER`, `paper:veto-fomc-20261127T210000Z`). | 0 trades. |

## Estructura

- `backend/demo/__init__.py`: exporta los constructores sintéticos y el aviso de datos sintéticos.
- `backend/demo/synthetic_data.py`: generadores determinísticos de velas OHLCV diarias (`SYN_TREND`, `SYN_SIDEWAYS`, `SYN_TECH_FOMC`), benchmarks (`^TNX`, `^GSPC`, `BTCUSDT`) y calendario FOMC sintético.
- `backend/demo/run_demo.py`: CLI ejecutable (`--format text|json`, `--scenario all|trend|sideways|fomc`) que invoca `app.quant.analysis`, `app.execution.paper`, `app.execution.audit` (en memoria), `app.execution.risk`, `app.execution.dsl` y `app.backtest.metrics`.

## Dependencias pendientes

Quedan pendientes de integración fuera de esta demo offline (en sus respectivas ramas/PRs):

- **`backend/app/execution/settings.py`** y **`backend/app/mcp_server/server.py`**: exposición de las tools determinísticas en el servidor FastMCP local con adaptadores inyectados.
- **Backtester completo (`POST /backtest/run`)**: simulador multi-activo y multi-estrategia completo (`WEIGHTED_SCORE`, `QUANT_MOMENTUM`, `MEAN_REVERSION`, `CUSTOM_DSL`, EOD Flat y sizing) sobre PostgreSQL.
