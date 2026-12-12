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

## Universo, señales y tamaño en 1d

Para usar Momentum con el Top 10 de BCBA, reemplazá estos campos del primer
ejemplo y elegí un período con al menos 62 sesiones completas.

```json
{
  "symbols": "TOP_10_VOLUME",
  "market": "BCBA",
  "ranking_window_days": 30,
  "mode": "QUANT_MOMENTUM",
  "sizing_method": "VOLATILITY_TARGETING",
  "target_vol": 0.01,
  "volatility_window": 20
}
```

- El alias requiere un mercado explícito. Se toma el último ranking completo
  anterior a cada sesión en UTC para ese mercado y ventana. Si el más reciente
  tiene menos de diez activos o falta, la corrida devuelve 404. No se limita su
  antigüedad. Cuando un símbolo deja el Top 10 se cancela su entrada pendiente
  o se liquida su posición en la apertura. El reemplazo hereda su cupo de
  capital y evalúa su primera señal al cierre. Se requieren velas y snapshots
  diarios para los símbolos seleccionados, incluida la apertura de salida.
- `QUANT_MOMENTUM` compara 60 retornos dentro del período y elige el cuartil
  superior. Cada entrada tiene como máximo su peso objetivo sobre el patrimonio
  al cierre anterior y su parte igual de la caja disponible tras las salidas.
  No se rebalancean posiciones retenidas. También se puede pasar una lista
  explícita de hasta 20 símbolos para definir el universo.
- `MEAN_REVERSION` usa 60 cierres, el Z y Hurst. Congela el plazo de salida
  al abrir. Cuando vuelve a la media o vence ese plazo, liquida en la apertura
  siguiente. Ambos modos vetan entradas ante `HIGH_RISK_EVENT` en la señal.
- En cualquier modo diario, `FIXED` usa todo el presupuesto de entrada.
  `VOLATILITY_TARGETING` usa la volatilidad de los últimos
  `volatility_window` retornos cerrados (20 por defecto) y `target_vol` en
  fracción diaria (0,01 equivale al 1 %). Sin datos suficientes o con
  volatilidad nula, la cantidad es cero.
- `QUARTER_KELLY` estima probabilidades y relación ganancia/pérdida con
  retornos porcentuales netos de señales cerradas para ese símbolo y estrategia.
  Requiere `kelly_min_trades` (10 por defecto), ganancias, pérdidas y ventaja
  positiva. Cuando el tamaño es cero sigue una posición de referencia de una
  unidad con los mismos costos y salidas para reunir historial. Esas referencias
  no alteran caja, comisiones, curva ni operaciones reportadas. No se usan
  señales posteriores ni resultados de otro backtest.

## Alcance y supuestos

- Entre 1 y 20 símbolos distintos, en la misma moneda sin conversión, hasta
  3661 días cerrados. Deben compartir las mismas fechas UTC. Se toman solo las
  sesiones almacenadas, sin completar feriados ni detectar huecos comunes.
- Salvo Momentum, el capital inicial se divide por igual. Cada símbolo reinvierte el saldo
  disponible en una única posición larga fraccionaria, incluidos los costos
  de entrada. No hay apalancamiento.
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
o datos inválidos. La simulación diaria requiere desactivar daytrading.
Las corridas de 5m o 15m con daytrading usan el motor intradiario de #55 y
sus propias restricciones. 1h sigue pendiente. Un 503 indica un problema
de acceso a PostgreSQL.
