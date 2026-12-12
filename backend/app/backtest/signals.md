# Señales causales de backtest (`QUANT_MOMENTUM` y `MEAN_REVERSION`)

`app.backtest.signals` adapta `app.quant.strategies` para generar señales
determinísticas y estrictamente causales para el motor de backtest, sin duplicar
fórmulas ni acceder a IOL, PostgreSQL o red.

## Firma acordada para el integrador: `evaluate_signal`

```python
def evaluate_signal(
    *,
    mode: Literal["QUANT_MOMENTUM", "MEAN_REVERSION"],
    symbol: str,
    closes_by_symbol: Mapping[str, Sequence[CloseObservation | tuple[datetime, Price]]],
    universe: Sequence[str],        # entrada; no se consulta ningún ranking
    as_of: datetime,                # timezone-aware; solo se usan cierres con timestamp <= as_of
    in_position: bool,
    bars_held: int,                 # barras desde la apertura; 0 si no hay posición
    time_stop_bars: int | None,     # plazo congelado al abrir (barras); None antes de abrir
) -> SignalDecision: ...

@dataclass(frozen=True, slots=True)
class SignalDecision:
    action: Literal["HOLD", "OPEN_LONG", "CLOSE"]  # ejecutar en la apertura de la barra siguiente
    exit_after_bars: int | None  # MEAN_REVERSION: ceil(semivida AR(1)) en barras; QUANT_MOMENTUM: None
    usable: bool                 # False si falta historial (calentamiento) o símbolo fuera del universo
    reason: str
```

Uso por el runner: al recibir `OPEN_LONG` en `MEAN_REVERSION`, guardar `exit_after_bars`
y pasarlo como `time_stop_bars` en cada barra siguiente junto con `bars_held`.
Si `usable` es `False`, no operar ni contar la barra como evaluada.
El precio es un cierre ya cerrado (unidad: moneda del activo, sin ajustar por comisiones).
Las series deben ser estrictamente crecientes en el tiempo y sin lookahead: los datos
posteriores a `as_of` se descartan sin leerlos. La ventana es de 60 barras (momentum:
61 cierres alineados en el calendario común del universo, máximo 20 símbolos).

Ejemplo mínimo:

```python
d = evaluate_signal(mode="MEAN_REVERSION", symbol="GGAL", closes_by_symbol={"GGAL": closes},
                    universe=["GGAL"], as_of=ts, in_position=False, bars_held=0, time_stop_bars=None)
if d.action == "OPEN_LONG":
    stop = d.exit_after_bars          # congelar
```

### Validación manual (sin suites)

Verificado con datos sintéticos fijos (semilla 1): con 8 símbolos solo los 2 mejores
(cuartil superior) dan `OPEN_LONG`; un símbolo abierto fuera del cuartil da `CLOSE`
(`ROTATION_EXIT`) y uno fuera del universo `CLOSE` (`OUT_OF_UNIVERSE_EXIT`); multiplicar
por 50 todos los precios posteriores a `as_of` no cambia ninguna decisión; con 10 barras
o serie vacía devuelve `HOLD` con `usable=False` sin excepción; una serie OU con
Z=-5,5, Hurst 0,06 y semivida 1,26 abre con `exit_after_bars=2`, mantiene con
`bars_held=1` y cierra con `HALF_LIFE_TIME_STOP` en `bars_held=2`; con Z>=0 cierra por
`MEAN_REVERSION_EXIT`.

## Firmas de las funciones base, unidades y ejemplo mínimo (para `feat/backtest-integracion`)

### Firmas públicas

```python
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from app.quant.strategies import MomentumRank, Price

SignalAction = Literal["OPEN_LONG", "CLOSE", "HOLD"]
PriceSeriesItem = CloseObservation | tuple[datetime, Price]

@dataclass(frozen=True, slots=True)
class CloseObservation:
    timestamp: datetime
    close: Price

@dataclass(frozen=True, slots=True)
class MomentumSymbolSignal:
    symbol: str
    action: SignalAction
    usable: bool
    in_top_quartile: bool
    rank: int | None
    score: float | None
    target_weight: float
    reason: MomentumReason

@dataclass(frozen=True, slots=True)
class MomentumSignalResult:
    as_of: datetime
    universe: tuple[str, ...]
    lookback_days: int
    usable: bool
    rankings: tuple[MomentumRank, ...]
    selected_symbols: tuple[str, ...]
    insufficient_history_symbols: tuple[str, ...]
    signals: dict[str, MomentumSymbolSignal]

@dataclass(frozen=True, slots=True)
class MeanReversionSignal:
    symbol: str
    as_of: datetime
    action: SignalAction
    usable: bool
    z_score: float | None
    hurst: float | None
    half_life: float | None
    time_stop_bars: int | None
    bars_held: int
    exit_z: float
    reason: MeanReversionReason

def generate_momentum_signals(
    universe: Sequence[str],
    series_by_symbol: Mapping[str, Sequence[PriceSeriesItem]],
    *,
    as_of: datetime,
    lookback_days: int = 60,
    open_positions: Collection[str] = (),
) -> MomentumSignalResult: ...

def generate_mean_reversion_signal(
    symbol: str,
    series: Sequence[PriceSeriesItem],
    *,
    as_of: datetime,
    window: int = 60,
    in_position: bool = False,
    bars_held: int = 0,
    half_life: float | None = None,
    exit_z: float = 0.0,
) -> MeanReversionSignal: ...
```

### Unidades y reglas causales

- `as_of: datetime`: instante de evaluación **timezone-aware** (se normaliza a
  UTC). Toda observación con `timestamp > as_of` se descarta antes del cálculo
  sin inspeccionar su precio (garantía estricta de cero *lookahead*).
- Series de entrada: cada observación es `CloseObservation(timestamp, close)` o
  una tupla `(timestamp, close)` con `timestamp` timezone-aware en orden
  estrictamente creciente.
- `lookback_days: int`: ventana de retornos para `QUANT_MOMENTUM`, entre `20` y
  `120` barras (default `60`). Cada símbolo necesita `lookback_days + 1` cierres
  positivos finitos alineados al calendario común hasta `as_of`.
- `window: int`: ventana de barras para `MEAN_REVERSION`, entero `>= 20`
  (default `60`).
- `bars_held: int`: cantidad entera (`>= 0`) de barras transcurridas desde la
  apertura de la posición simulada. Debe ser `0` cuando `in_position=False`.
- `half_life: float | None`: semivida AR(1) en **barras del timeframe**
  evaluado (debe congelarse al abrir la posición a partir de `signal.half_life`).
  El time-stop es `time_stop_bars = ceil(half_life)` barras.
- `exit_z: float`: umbral de reversión a la media para salida con posición
  abierta (default `0.0`, debe cumplir `exit_z > -2.0`).
- `action: Literal["OPEN_LONG", "CLOSE", "HOLD"]`: acción determinística para
  ejecutar en la apertura de la barra siguiente.
- `usable: bool`: indica si el historial disponible hasta `as_of` alcanzó para
  evaluar la estrategia (`True`) o si está en calentamiento / incompleto
  (`False`). Compatible con el chequeo `usable |= ...` de `app.backtest.runner`.

### Ejemplo mínimo ejecutable

```python
from datetime import UTC, datetime, timedelta
from math import sin

from app.backtest.signals import (
    CloseObservation,
    generate_mean_reversion_signal,
    generate_momentum_signals,
)

start = datetime(2026, 1, 1, tzinfo=UTC)
dates = [start + timedelta(days=i) for i in range(65)]
as_of = dates[60]

# 1) QUANT_MOMENTUM (universo Top 20, aquí 4 símbolos)
series_by_symbol = {
    "AAA": [CloseObservation(d, 100.0 * (1.006 ** i)) for i, d in enumerate(dates)],
    "BBB": [CloseObservation(d, 100.0 * (1.003 ** i)) for i, d in enumerate(dates)],
    "CCC": [CloseObservation(d, 100.0 * (1.001 ** i)) for i, d in enumerate(dates)],
    "DDD": [CloseObservation(d, 100.0 * (0.999 ** i)) for i, d in enumerate(dates)],
}
mom = generate_momentum_signals(
    ["AAA", "BBB", "CCC", "DDD"],
    series_by_symbol,
    as_of=as_of,
    lookback_days=60,
    open_positions=["DDD"],
)
assert mom.usable is True
assert mom.selected_symbols == ("AAA",)
assert mom.signals["AAA"].action == "OPEN_LONG"
assert mom.signals["DDD"].action == "CLOSE"

# 2) MEAN_REVERSION (entrada + time-stop / reversión)
mr_prices = [100.0 + 2.0 * sin(i * 1.9) for i in range(59)] + [92.0]
mr_series = [CloseObservation(dates[i], mr_prices[i]) for i in range(60)]

entry = generate_mean_reversion_signal("GGAL", mr_series, as_of=dates[59], window=60)
# Si entry.action == "OPEN_LONG", congelar entry.half_life al abrir la posición:
if entry.action == "OPEN_LONG":
    exit_stop = generate_mean_reversion_signal(
        "GGAL",
        mr_series,
        as_of=dates[59],
        window=60,
        in_position=True,
        bars_held=entry.time_stop_bars or 1,
        half_life=entry.half_life,
    )
    assert exit_stop.action == "CLOSE"
    assert exit_stop.reason == "HALF_LIFE_TIME_STOP"
```

## Reglas de integración con `app.backtest.runner`

### `QUANT_MOMENTUM`
- Recibe el universo vigente en `as_of` (hasta 20 símbolos sin duplicados).
- Alinea todas las series truncadas (`<= as_of`) en un calendario común UTC,
  completando huecos con `None`, y delega el ranking y pesos del cuartil
  superior a `app.quant.strategies.cross_sectional_momentum`.
- Transiciones por símbolo:
  - En cuartil superior y sin posición -> `OPEN_LONG` (`TOP_QUARTILE_ENTRY`).
  - En cuartil superior y con posición -> `HOLD` (`TOP_QUARTILE_HOLD`).
  - Fuera del cuartil superior y con posición -> `CLOSE` (`ROTATION_EXIT`).
  - Símbolo con posición abierta que salió del universo -> `CLOSE`
    (`OUT_OF_UNIVERSE_EXIT`).
  - Si ningún símbolo alcanza historial válido (`usable=False`), emite `HOLD`
    para todos (`INSUFFICIENT_HISTORY`) y lista el universo en
    `insufficient_history_symbols`.

### `MEAN_REVERSION`
- Delega Z-Score, exponente de Hurst, semivida AR(1), `enter_long` (`Z < -2.0`,
  `Hurst < 0.45` y semivida válida) y `time_stop_bars` a
  `app.quant.strategies.mean_reversion`.
- Con posición abierta (`in_position=True`), evalúa salidas en este orden:
  1. Reversión a la media: `z_score >= exit_z` -> `CLOSE`
     (`MEAN_REVERSION_EXIT`).
  2. Time-stop por semivida: `bars_held >= time_stop_bars` -> `CLOSE`
     (`HALF_LIFE_TIME_STOP`), incluso si la ventana actual devolvió `None`,
     siempre que se haya pasado el `half_life` congelado de entrada.
  3. En otro caso -> `HOLD`.
- Sin historial suficiente y sin posición abierta devuelve `HOLD` con
  `usable=False` y `reason="INSUFFICIENT_HISTORY"`, sin lanzar error.
