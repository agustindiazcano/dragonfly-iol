# Servidor FastMCP local (`backend/app/mcp_server`)

Servidor **FastMCP estrictamente local** (transporte `stdio`) para exponer las herramientas determinísticas de **Wiel** a clientes MCP (Claude Desktop, Cursor, CLI agéntica), en paralelo al MCP oficial de InvertirOnline.

## Seguridad y alcance

- **Solo transporte local (`stdio`)**: no levanta servidor HTTP ni se expone en `0.0.0.0` ni en Cloud Run.
- **Dependencias separadas**: `fastmcp` vive en `backend/requirements-mcp.txt` y no se agrega a `backend/requirements.txt`.
- **Modo paper obligatorio**: `execute_deterministic_order` rechaza `dry_run=False` de forma incondicional antes de delegar al adaptador.
- **DSL declarativo seguro**: `configure_custom_strategy` valida exclusivamente `CustomStrategyDSL` (JSON) y nunca ejecuta código arbitrario.

## Instalación local

```powershell
pip install -r backend/requirements.txt -r backend/requirements-mcp.txt
```

## Ejecución local por `stdio`

Desde la raíz del repositorio (con `PYTHONPATH=backend` y las variables de PostgreSQL configuradas):

```powershell
$env:PYTHONPATH = "backend"
python -m app.mcp_server.server
```

## Tools expuestas

| Tool | Descripción |
|---|---|
| `get_asset_indicators(symbol, timeframe="1d")` | Último `IndicatorSnapshot` (MACD, DEA, Bollinger, RVOL, ADR%, ADX, betas y régimen). |
| `get_macro_context(symbol)` | Evalúa `app.quant.macro.evaluate_macro_rules`: betas (`^TNX`, `^GSPC`, `BTCUSDT`), recomendaciones `BetaRecommendation`, flags de riesgo y ventana causal FOMC/earnings. |
| `detect_sideways_and_suggest(symbol, timeframe="1d", round_trip_cost_bps=40.0)` | Evalúa `app.quant.regime.classify_regime` convirtiendo `bb_width` (en puntos porcentuales) a fracción decimal, con viabilidad por comisiones `3x`. |
| `compute_weighted_score(symbol, weights=None, timeframe="1d")` | Valida `ScoreWeights` y ejecuta `app.quant.score.evaluate_score_from_snapshot` integrando macro, régimen y `daytrading_enabled`. |
| `rank_assets_by_volume(market, lookback_days=30, top_n=10)` | Lee el último ranking Top N por volumen desde `volume_rankings`. |
| `run_configurable_backtest(config)` | Valida `BacktestConfig` y llama a `run_backtest` con históricos de PostgreSQL en modo de solo lectura. |
| `configure_custom_strategy(symbol, conditions, trailing_stop_pct=1.5, name=None)` | Valida `CustomStrategyDSL` y persiste la estrategia vía `SettingsProvider`. |
| `set_daytrading_mode(enabled)` | Actualiza `daytrading_enabled` en `system_config` vía `SettingsProvider`. |
| `get_daytrading_mode()` | Consulta el estado actual de `daytrading_enabled`. |
| `execute_deterministic_order(symbol, strategy_id=None, dry_run=True, price=None, quantity=None, idempotency_key=None)` | Rechaza `dry_run=False` siempre y delega `dry_run=True` al `PaperOrderExecutor` inyectado. |

## Backtest diario

Con velas y snapshots diarios para el mismo período UTC, invocá `run_configurable_backtest` con estos argumentos y ajustá el símbolo y las fechas al historial disponible.

```json
{"config":{"symbols":["GGAL"],"timeframe":"1d","start_date":"2026-11-01","end_date":"2026-11-30","initial_capital":100000,"mode":"WEIGHTED_SCORE","sizing_method":"FIXED","daytrading_enabled":false,"commission_bps":20,"slippage_bps":5}}
```

La respuesta incluye `status="ok"`, `validated_config` y `report` con el mismo `BacktestReport` del [simulador diario](../backtest/README.md). Los costos son de ida y vuelta. Indicá explícitamente `daytrading_enabled=false` porque el contrato usa `true` por defecto. Los parámetros incompatibles, el historial insuficiente y la falta de conexión se informan como errores MCP. La herramienta funciona sin registrar la ruta HTTP.

## Arquitectura de adaptadores inyectables

`create_mcp_server(...)` acepta cuatro `Protocol` inyectables:

1. `QuantDataProvider` (default: `PostgresQuantDataProvider` usando `app.db.get_connection` y `fomc_calendar.json`).
2. `BacktestRunner` (default: `PostgresBacktestRunner`, que usa el mismo servicio que el router de FastAPI).
3. `SettingsProvider` (default: `PostgresSettingsProvider`, compatible con el contrato del Agente 5 para `strategies` y `system_config`).
4. `PaperOrderExecutor` (por defecto usa `PaperOrderAdapter()` cuando está instalado el módulo `app.mcp_server.paper_adapter` del PR #45. Si falta ese módulo devuelve `pending_dependency`. Los errores internos del adaptador se propagan).
