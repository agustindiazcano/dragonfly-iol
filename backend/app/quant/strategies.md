# Estrategias para simulación

`app.quant.strategies` implementa los cuatro cálculos de la sección 13 de la planificación. No consulta el mercado ni envía órdenes. El backtester todavía debe seleccionar y conectar las funciones según `BacktestConfig`.

## Datos y tiempo

Pasar cierres positivos en orden cronológico y el índice inclusivo `as_of` de la última barra **cerrada**. Alinear los símbolos en un mismo calendario, representar huecos con `None` y reconstruir el universo por volumen vigente en ese instante. No usar el ranking de hoy en una simulación histórica. Como las funciones reciben listas sin fechas, el llamador debe garantizar esa alineación. Ejecutar la señal recién en la barra siguiente.

## Modos

- `QUANT_MOMENTUM` usa `cross_sectional_momentum(top20, as_of=t, days=60)`. El diccionario contiene hasta 20 símbolos del mismo mercado y sus cierres diarios. Cada uno necesita `days + 1` cierres consecutivos (20 a 120 retornos). El puntaje es el retorno simple acumulado dividido por el desvío muestral de los retornos diarios. Se excluyen ventanas inválidas y volatilidades de hasta 1e-12. La lista de `MomentumRank` se ordena por puntaje decreciente y símbolo ascendente para desempatar. El cuartil superior de los válidos, redondeado hacia arriba, recibe pesos iguales. El resto recibe cero. Es una selección relativa y puede incluir retornos negativos. Sin candidatos devuelve una lista vacía.
- `MEAN_REVERSION` usa `mean_reversion(closes, as_of=t, window=60)`. Requiere al menos 20 barras y devuelve `None` si la ventana está incompleta, es inválida o prácticamente constante. El Z usa el desvío poblacional e incluye el último cierre. Hurst se estima por la pendiente entre logaritmos de rezago y desvío de diferencias de precios (rezagos desde 1 hasta el mínimo entre 20 y un cuarto de la ventana). Es una estimación sensible a ventanas cortas. Para la semivida se ajusta un AR(1) con intercepto y pendiente φ entre 0 y 1 exclusivamente. La semivida es `-ln(2)/ln(φ)` barras. Solo hay `enter_long` con Z < −2, Hurst válido < 0,45 y semivida disponible. Al abrir, conservar `time_stop_bars` (una semivida redondeada hacia arriba) y cerrar al cumplir ese plazo si no hubo una salida anterior.

## Tamaño de posición

Ambos cálculos devuelven fracciones del capital. Calcular las entradas únicamente con datos conocidos al cierre evaluado. Las entradas inválidas dan peso cero.

- `VOLATILITY_TARGETING` usa `volatility_targeting(target_vol, realized_vol)` con volatilidades positivas en las mismas unidades y frecuencia. Devuelve el cociente limitado a 1. Por ejemplo, 0,10 / 0,25 da 0,40.
- `QUARTER_KELLY` usa `quarter_kelly(win_rate, payoff_ratio)` con la fracción ganadora en [0, 1] y la ganancia media dividida por la pérdida media absoluta, ambas netas de costos y de operaciones ya cerradas para ese símbolo y estrategia. Sin pérdidas observadas no hay cociente estimable y corresponde peso cero. Con p = 0,60 y b = 2 se obtiene 0,10. El resultado está entre 0 y 0,25.

El simulador debe definir la volatilidad objetivo, la ventana histórica y el mínimo de operaciones para estimar Kelly. También debe aplicar los límites de cartera, efectivo, costos, stops y filtros de sesión. Estas funciones no reservan capital ni persisten posiciones.
