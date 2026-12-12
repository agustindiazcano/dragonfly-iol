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

## Entrada por reglas personalizadas

Para simular una regla, en la solicitud anterior reemplazá `mode` y agregá
`custom_strategy` como en este fragmento.

```json
{
  "mode": "CUSTOM_DSL",
  "custom_strategy": {
    "symbol": "GGAL",
    "conditions": [
      {"indicator": "close", "op": "crosses_above", "target": "bb_mid"},
      {"indicator": "volume", "op": "gt", "target": 0}
    ],
    "trailing_stop_pct": 3
  }
}
```

La estrategia debe coincidir con el único símbolo solicitado. Se evalúan
todas las condiciones con AND al cierre. Los cruces usan la sesión anterior
dentro del rango. Si faltan datos se omite la señal. Si ninguna sesión previa
al último día permite evaluar todas las condiciones, se devuelve 404.
Una regla evaluable que nunca se cumple devuelve cero operaciones.

Una señal válida sin posición abre en la próxima apertura, salvo que el
snapshot de la señal indique `HIGH_RISK_EVENT`. No se exige régimen de tendencia
ni se usan los pesos y umbrales del score. La regla solo define entradas.
Una condición falsa posterior no cierra la posición. Las salidas se producen
por riesgo o fin del período. Rige el trailing de `custom_strategy` (1,5 %
por defecto) en lugar del general. Stop loss y take profit son los generales.

## Alcance y supuestos

- Entre 1 y 20 símbolos distintos, en la misma moneda sin conversión, hasta
  3661 días cerrados. Deben compartir las mismas fechas UTC. Se toman solo las
  sesiones almacenadas, sin completar feriados ni detectar huecos comunes.
- El capital inicial se divide por igual. Cada símbolo reinvierte el saldo
  disponible en una única posición larga fraccionaria, incluidos los costos
  de entrada. No hay transferencias entre símbolos ni apalancamiento.
- La señal de cierre se ejecuta en la apertura de la próxima vela disponible.
  El score usa únicamente snapshots del período. El primer día no tiene
  snapshot previo. WEIGHTED_SCORE solo abre en régimen TRENDING. El componente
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
