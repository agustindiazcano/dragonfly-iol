# Backtest diario

El router de [la API](../api/backtest.py) propone `POST /backtest/run` con
`BacktestConfig` y respuesta `BacktestReport`. El registro en la aplicación
y la integración en la terminal están pendientes de acuerdo con Lucas.
Para registrar el router en la instancia local de FastAPI se propone:

```python
from app.api.backtest import router as backtest_router

app.include_router(backtest_router)
```

También se puede llamar a `app.backtest.runner.run_backtest(config)` desde
Python. Solo consulta PostgreSQL con una transacción de lectura. No usa IOL.

## Ejemplo de solicitud

Cargar [velas](../ingestion/warm_start.md) y [snapshots diarios](../ingestion/snapshots.md)
con suficiente historial previo para el régimen y los indicadores. El ejemplo
supone que hay datos de GGAL en noviembre de 2026. Ambas fechas del backtest son
inclusivas en UTC, por lo que para materializar estos snapshots hay que usar
`--end 2026-12-01` en la CLI de ingesta.

```json
{
  "symbols": ["GGAL"],
  "timeframe": "1d",
  "start_date": "2026-11-01",
  "end_date": "2026-11-30",
  "initial_capital": 100000,
  "daytrading_enabled": false,
  "mode": "WEIGHTED_SCORE",
  "sizing_method": "FIXED",
  "commission_bps": 20,
  "slippage_bps": 5
}
```

## Alcance y supuestos

- Entre 1 y 20 símbolos distintos, en la misma moneda sin conversión, hasta
  3661 días cerrados. Deben compartir las mismas fechas UTC. Se toman solo las
  sesiones almacenadas, sin completar feriados ni detectar huecos comunes.
- El capital inicial se divide por igual. Cada símbolo reinvierte el saldo
  disponible en una única posición larga fraccionaria, incluidos los costos
  de entrada. No hay transferencias entre símbolos ni apalancamiento.
- La señal de cierre se ejecuta en la apertura de la próxima vela disponible.
  El score usa únicamente snapshots del período. El primer día no tiene
  snapshot previo. Solo se abren posiciones en régimen TRENDING. El componente
  macro es neutro (0, sin redistribuir su peso) hasta contar con eventos
  históricos y contexto causal. No se simulan recomendaciones macro.
- El módulo de riesgo evalúa los stops y el take profit desde la vela de
  entrada, con la política conservadora predeterminada. Se liquida al último
  cierre. Cada timestamp identifica una sesión, incluso para entradas y
  salidas en una misma vela.
- Los costos indicados en puntos básicos son de ida y vuelta. Los precios
  reportados incluyen el deslizamiento y las comisiones van separadas.
  La curva marca al cierre y descuenta costos ya incurridos. Retorno y
  drawdown se expresan en puntos porcentuales, win rate entre 0 y 1 y Sharpe
  anualizado a 252 sesiones. Las métricas no definidas se devuelven como null.

Un 404 indica historial insuficiente o incompatible. Un 422 indica parámetros
o datos inválidos, incluidos intradía, daytrading (activo por defecto en el
contrato), TOP_10_VOLUME, otros modos y tamaños. Un 503 indica un problema
de acceso a PostgreSQL.
