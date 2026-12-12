# Dimensionamiento de posiciones (`app/backtest/sizing.py`)

Módulo puro: sin red, base de datos, IOL ni órdenes. Solo simulación PAPER (`dry_run=True`). Reutiliza `quant/strategies.py` (`volatility_targeting`, `quarter_kelly`).

## Firma para el integrador

```python
from app.backtest.sizing import position_size

qty = position_size(
    method="QUARTER_KELLY",        # FIXED | VOLATILITY_TARGETING | QUARTER_KELLY
    cash=10_000.0,                 # caja disponible (moneda de la cuenta)
    price=100.0,                   # precio de entrada
    one_way_total_rate=0.0025,     # costo de UN lado, decimal (50 bps ida y vuelta = 0.0025)
    closes=None,                   # cierres hasta la última barra cerrada
    closed_trades=[50, -30] * 6,   # PnL neto o trades con .net_pnl, solo previos a la decisión
    target_vol=0.01,               # vol objetivo POR PERÍODO, decimal, misma frecuencia que closes
    window=20,                     # retornos para la vol realizada (>= 2)
    min_trades=10,                 # mínimo de trades cerrados para Kelly (>= 2)
)
```

Devuelve la **cantidad fraccionaria** (`float >= 0`). Garantiza `qty * price * (1 + one_way_total_rate) <= cash`. Todos los argumentos son con nombre y obligatorios (pasar `None` en los que el método no usa).

## Reglas

| Método | Qué usa | Devuelve 0 cuando |
|---|---|---|
| FIXED | toda la caja | caja o precio inválidos |
| VOLATILITY_TARGETING | `min(1, target_vol / vol_realizada)` con los últimos `window + 1` cierres | menos de `window + 1` cierres, huecos o precios <= 0, vol nula |
| QUARTER_KELLY | win rate y payoff (ganancia media / pérdida media) de `closed_trades`, a un cuarto | menos de `min_trades`, sin pérdidas o sin ganancias, `f* <= 0` |

- Causalidad: el integrador pasa solo cierres hasta la barra de decisión y trades ya cerrados. Los objetos con `exit_timestamp=None` se ignoran como abiertos.
- Sin apalancamiento: la fracción nunca supera 1.
- Para detalle auditable (motivo, fracción, costo de entrada) usar `compute_position_size` / `size_*`, que devuelven `PositionSizingResult` con `reason`.

## Validación manual (2026-12-12)

| Caso | Resultado |
|---|---|
| FIXED, caja 10000, precio 100, tasa 0.0025 | 99.7506 (consume exactamente 10000) |
| VT, vol por barra ~1 % = objetivo | 97.22 (fracción ~0,97) |
| VT con 10 cierres (window 20) | 0.0 |
| VT con precios planos | 0.0 |
| Kelly p=0,5 payoff 1,67, 12 trades | 4.9875 (5 % de la caja) |
| Kelly sin ventaja (p=0,5 con pérdidas mayores) | 0.0 |
| Kelly con 5 trades / sin pérdidas | 0.0 |
| Caja 0 | 0.0 |

## Integración
El [simulador diario](README.md) llama a `position_size` al abrir. Para Kelly normaliza los resultados por el capital de cada operación y usa exclusivamente los retornos porcentuales netos ya cerrados, incluidas las referencias sin capital asignado.
