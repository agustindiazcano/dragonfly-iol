# Reparto del portfolio (`app/execution/allocation.py`)

Módulo puro: sin red, base de datos, IOL ni órdenes. Solo simulación PAPER (`dry_run=True`). Sin lookahead: usa solo lo que se pasa por argumento. El bot (no el agente de IA) lo usa para repartir "toda la plata" entre activos.

## Firma para el integrador

```python
from app.execution.allocation import allocate_portfolio

res = allocate_portfolio(
    method="SCORE",              # EQUAL | MANUAL | SCORE | VOL_PARITY
    cash=1000.0,                 # caja disponible (moneda de la cuenta)
    assets=[                     # dicts con symbol y price; el resto según método
        {"symbol": "A", "price": 10.0, "weight": None, "score": 3.0, "vol": None},
        {"symbol": "B", "price": 20.0, "weight": None, "score": 1.0, "vol": None},
    ],
    max_position_pct=40,         # tope por activo en PUNTOS PORCENTUALES (40 = 40 %)
    one_way_total_rate=0.0025,   # costo de UN lado, decimal (25 bps)
)
```

Todos los argumentos son con nombre y obligatorios. Devuelve `AllocationList` (subclase de `list[Allocation]`, mismo orden que `assets`) con el resumen en `res.summary`.

`Allocation`: `symbol`, `weight` (fracción 0-1 de la caja comprometida), `amount` (monto **neto** tras costos de ida), `quantity` (fraccionaria, `amount / price`), `reason` (motivo si quedó en 0 o recortada).
`AllocationSummary`: `cash`, `allocated_gross`, `unallocated_cash`, `total_costs`, `warnings`.

## Reglas

| Método | Datos por activo | Reparto |
|---|---|---|
| EQUAL | `price` | partes iguales |
| MANUAL | `weight` en [0, 1] | pesos dados; la suma debe ser <= 1 (el resto queda en caja) |
| SCORE | `score` >= 0 | proporcional al score |
| VOL_PARITY | `vol` > 0 | proporcional a `1 / vol` |

- Costos: `gross = weight * cash`; `amount = gross / (1 + one_way_total_rate)`, así `amount * (1 + rate) = gross <= cash` (consistente con `backtest/sizing.py`).
- Tope: ningún activo supera `max_position_pct`. En EQUAL/SCORE/VOL_PARITY el excedente se redistribuye entre los no topeados (en cascada). Si todos topean, lo que no se puede colocar queda en caja y se avisa en `warnings`. En MANUAL solo se recorta (no se reescriben los pesos del usuario) y el excedente queda en caja.
- Datos faltantes: precio inválido (`<= 0`, nulo, NaN), `score` faltante/negativo/0 o `vol` faltante/`<= 0` dan `quantity = 0` con `reason`, y su parte se reparte entre los demás.
- `ValueError` claro ante: método desconocido, `cash < 0`, `max_position_pct` fuera de (0, 100], tasa negativa, `assets` vacío o con símbolos repetidos, MANUAL con `weight` faltante, fuera de [0, 1] o suma > 1.
- Nunca se supera la caja (el acumulado se acota a `cash`).

## Validación manual (2026-12-12, `PYTHONPATH=backend`)

Caja 1000, A=10, B=20, C=50, tasa 0.0025.

| Caso | Resultado |
|---|---|
| EQUAL, tope 100 | 1/3 cada uno, neto 332.50, costos 2.49 |
| MANUAL 0.5/0.3/0.1 | pesos respetados, 100 sin asignar |
| SCORE 3/1/0.5 | 66.7 % / 22.2 % / 11.1 % |
| VOL_PARITY 0.01/0.02/0.04 | 57.1 % / 28.6 % / 14.3 % |
| SCORE 10/1/1, tope 40 | A 40 %, B y C 30 % (excedente redistribuido) |
| EQUAL, 2 activos, tope 25 | 25 % + 25 %, 500 en caja y aviso |
| MANUAL suma 1.2 | `ValueError` "los pesos suman 1.2000 > 1" |
| MANUAL sin weight de C | `ValueError` "falta weight para C" |
| SCORE con score faltante y negativo | A recibe 100 %; B y C con qty 0 y motivo |
| Precio 0 en A (EQUAL) | A qty 0 con motivo; B y C 50 % |
