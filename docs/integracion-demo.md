# Integración de la demo local de Wiel

## Consumo desde la terminal

Seguí el [arranque local](../README.md#ver-la-cuenta-iol-desde-la-terminal-local) desde `backend/`. Usá un solo proceso de Uvicorn. `app.local:app` reutiliza la aplicación, el inicio del monitor y los controles de origen de `app.main`. Con `K_SERVICE` definido quedan fuera las tres rutas históricas. El contenedor sigue iniciando `app.main:app`.

Configurá PostgreSQL local mediante `DATABASE_URL` o las variables `DB_*` de [Settings](../backend/app/config.py). Verificá `GET /health`, el [esquema](../backend/db/schema.sql) y la carga previa de [velas](../backend/app/ingestion/warm_start.md), [snapshots](../backend/app/ingestion/snapshots.md) y [rankings](../backend/app/ingestion/rankings.md). Consultá el esquema efectivo en [OpenAPI](http://127.0.0.1:8000/openapi.json).

Usá `http://127.0.0.1:8000` como base, ajustando el puerto a `NEXT_PUBLIC_WIEL_PORT` si corresponde. Para llamadas desde el navegador, el origen de Next.js debe figurar en `ALLOWED_ORIGINS` al iniciar Uvicorn. No se necesita vincular IOL ni enviar tokens para estas rutas de solo lectura.

| Solicitud | Resultado |
|---|---|
| `GET /quant/rankings?market=BCBA&window_days=30&top_n=10&before=2026-07-01` | Último ranking histórico hasta el 30 de junio UTC. Mostrar `ranking_date` y distinguirlo del ranking en vivo del monitor. |
| `GET /quant/indicators?symbol=GGAL&timeframe=1d&limit=30&before=2026-07-01` | Hasta 30 snapshots en orden descendente. Para graficar, ordenar por timestamp ascendente y preservar los nulos. |
| `POST /backtest/run` con `Content-Type: application/json` | Enviar directamente `BacktestConfig`. HTTP devuelve `BacktestReport`, sin los envoltorios `config` y `report` de MCP. Ambas fechas son inclusivas. |

Las [consultas GET](../backend/app/api/quant.md) responden `200 []` sin filas. El backtest devuelve 404 si falta historial. Ante 422, revisar `detail` como mensaje o lista de errores. Ante 503, indicar que la base no está disponible. No reemplazar una falla por una curva vacía ni por datos del monitor.

## Backtest para la interfaz

Ejemplo diario con los [contratos del backend](../backend/app/schemas/contracts.py). Ajustá símbolo y fechas según los datos locales. Para `CUSTOM_DSL`, incluí la [regla del mismo símbolo](../backend/app/backtest/README.md#entrada-por-reglas-personalizadas).

```json
{
  "symbols": ["GGAL"],
  "timeframe": "1d",
  "start_date": "2026-03-02",
  "end_date": "2026-06-30",
  "initial_capital": 100000,
  "mode": "WEIGHTED_SCORE",
  "daytrading_enabled": false,
  "commission_bps": 50,
  "slippage_bps": 0,
  "sizing_method": "FIXED"
}
```

- En `paper.ts`, cada compra y venta cobra `fee` como porcentaje. Con tarifa simétrica, `commission_bps = 2 × 100 × fee`. Por ejemplo, 0,25 % por lado equivale a 50 puntos básicos de ida y vuelta. No volver a descontar comisiones del retorno neto.
- La UI puede graficar `equity_curve` y listar `trades`. Retorno y drawdown vienen en puntos porcentuales. Multiplicar `win_rate` por 100 para mostrarlo en porcentaje. Mostrar «sin datos» cuando Sharpe, win rate o profit factor sean nulos.
- El contrato no incluye la cantidad fija de acciones de la simulación local. Acordar el tamaño de posición y la equivalencia de estrategias antes de comparar resultados. No convertir silenciosamente una estrategia local a WEIGHTED_SCORE.
- Verificar aparte el intradía con blackout de apertura y cierre EOD. Un recorrido diario con daytrading desactivado no completa C5.

## Intradía y coordinación pendiente

La entrada local registra los routers existentes. Para ofrecer intradía en la terminal se necesitan el motor del [PR #55](https://github.com/agustindiazcano/dragonfly-iol/pull/55), su integración en `run_backtest`, el contrato de selección de mercado y los [snapshots intradiarios](../backend/app/ingestion/intraday_snapshots.md). Hasta integrar esos cambios, mantener deshabilitadas esas opciones. Que un valor figure en el esquema no garantiza que el motor lo ejecute.

- Para `5m` o `15m` usar `daytrading_enabled=true`, `WEIGHTED_SCORE` o `CUSTOM_DSL` y `sizing_method="FIXED"`. Los símbolos explícitos deben pertenecer a un mismo mercado y al Top 20 previo. Con DSL usar el símbolo de la regla.
- Para selección dinámica enviar `symbols="TOP_10_VOLUME"`, `market` obligatorio y `ranking_window_days=30`. Usar el ranking previo a cada sesión y evitar reconstruir el universo desde el ranking de hoy.
- Falta confirmar con Lucas y Balta el mapeo de estrategias, tamaño, costos y presentación de métricas antes de conectar la pantalla.
- Para cerrar C5, comparar un mismo corte en PostgreSQL, API y MCP. Recorrer ranking, betas, régimen, backtest intradiario y simulación auditada con `dry_run=true`. Verificar que el reintento conserve una sola fila de auditoría.
