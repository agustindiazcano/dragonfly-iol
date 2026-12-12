# Universo histórico Top 10 / Top 20 para backtest (`app.backtest.universe`)

Resuelve de forma causal y determinística qué símbolos conformaban el universo histórico por volumen para cada sesión UTC a simular, consumiendo `app.quant.readings.read_rankings` (o un lector inyectable equivalente) con **mercado (`market`) y ventana (`window_days`) explícitos**.

## Firmas propuestas, unidades y ejemplo mínimo (para `feat/backtest-integracion`)

### Firma acordada con el integrador

```python
def resolve_universe(
    conn: Connection[Any], *, market: str, session_date: date,
    window_days: int, top_n: int,
) -> list[VolumeRank]: ...
```

Todos los argumentos son explícitos. `session_date` es fecha UTC (`datetime.date`), `window_days` son días calendario del ranking persistido y `top_n` va de 1 a 20. Devuelve las filas `VolumeRank` ordenadas por `rank` del último ranking con `ranking_date < session_date`. Si faltan datos la lista es más corta o vacía; el motivo (`MISSING`, `STALE`, `PARTIAL`) se obtiene con `resolve_session_universe`, que devuelve `SessionUniverse.status` y `missing`. Es solo lectura; no envía órdenes.

### Firmas públicas

```python
from collections.abc import Iterable, Sequence
from datetime import date
from typing import Any, Literal, Protocol
from psycopg import Connection
from app.quant.readings import RankingQuery, VolumeRank

UniverseStatus = Literal["COMPLETE", "PARTIAL", "MISSING", "STALE"]
MissingReason = Literal["NO_PRIOR_RANKING", "STALE_RANKING", "INSUFFICIENT_SYMBOLS"]

class RankingReader(Protocol):
    def __call__(self, query: RankingQuery) -> Sequence[VolumeRank]: ...

class PostgresRankingReader:
    def __init__(self, conn: Connection[Any]) -> None: ...
    def __call__(self, query: RankingQuery) -> list[VolumeRank]: ...

class InMemoryRankingReader:
    def __init__(self, rows: Iterable[VolumeRank | Mapping[str, Any]]) -> None: ...
    def __call__(self, query: RankingQuery) -> list[VolumeRank]: ...

def resolve_top_n_from_symbols_spec(symbols_spec: str) -> int: ...

def resolve_session_universe(
    session_date: date,
    *,
    market: str,
    window_days: int = 30,
    top_n: int = 10,
    max_staleness_days: int | None = None,
    conn: Connection[Any] | None = None,
    reader: RankingReader | None = None,
) -> SessionUniverse: ...

def resolve_universe_for_sessions(
    session_dates: Iterable[date],
    *,
    market: str,
    window_days: int = 30,
    top_n: int = 10,
    max_staleness_days: int | None = None,
    conn: Connection[Any] | None = None,
    reader: RankingReader | None = None,
) -> HistoricalUniverseRange: ...

def resolve_universe_range(
    start_date: date,
    end_date: date,
    *,
    market: str,
    window_days: int = 30,
    top_n: int = 10,
    max_staleness_days: int | None = None,
    weekdays_only: bool = True,
    conn: Connection[Any] | None = None,
    reader: RankingReader | None = None,
) -> HistoricalUniverseRange: ...
```

### Modelos de retorno (dataclasses inmutables)

- `SessionUniverse`:
  - `session_date: date` — fecha calendario UTC de la sesión simulada.
  - `market: str` — mercado normalizado en mayúsculas (ej. `"BCBA"`, `"NYSE"`, `"CRYPTO"`).
  - `window_days: int` — ventana del ranking en días calendario (`>= 1`).
  - `top_n: int` — cantidad de símbolos solicitada (`1..20`; presets `10` y `20`).
  - `status: UniverseStatus` — `"COMPLETE" | "PARTIAL" | "MISSING" | "STALE"`.
  - `ranking_date: date | None` — fecha del último ranking válido estrictamente anterior (`ranking_date < session_date`), o `None` si `status` es `"MISSING"` o `"STALE"`.
  - `staleness_days: int | None` — `(session_date - ranking_date).days` en días calendario (`>= 1` cuando existe ranking previo).
  - `symbols: tuple[str, ...]` — símbolos resueltos en orden ascendente de `rank` (vacío si `"MISSING"` o `"STALE"`).
  - `entries: tuple[VolumeRank, ...]` — filas `VolumeRank` originales validadas.
  - `missing: UniverseMissingDetail | None` — detalle estructurado del faltante (`None` solo cuando `status == "COMPLETE"`).
  - Propiedades: `is_complete`, `is_usable`, `available_count`, `shortfall`.
- `UniverseMissingDetail`:
  - `session_date: date`, `reason: MissingReason`, `requested_top_n: int`, `available_count: int`, `shortfall: int`, `ranking_date: date | None`, `stale_ranking_date: date | None`, `staleness_days: int | None`, `max_staleness_days: int | None`, `message: str`.
- `UniverseMissingReport`:
  - `total_sessions`, `complete_sessions`, `partial_sessions`, `missing_sessions`, `stale_sessions`, `missing_dates`, `stale_dates`, `partial_dates`, `details`, más propiedades `has_missing` y `has_unusable_sessions`.
- `HistoricalUniverseRange`:
  - `market`, `window_days`, `top_n`, `max_staleness_days`, `start_date`, `end_date`, `sessions: tuple[SessionUniverse, ...]`, `all_symbols: tuple[str, ...]`, `missing_report: UniverseMissingReport`, más métodos `for_date(session_date)` y `symbols_by_date()`.

### Unidades y contratos temporales

| Parámetro / campo | Tipo | Unidad / contrato |
|---|---|---|
| `session_date`, `start_date`, `end_date` | `datetime.date` (no `datetime`) | Fecha calendario **UTC**, `<= hoy UTC` (validado por `RankingQuery.before`). |
| `ranking_date` | `datetime.date` | Fecha de corte del ranking en `volume_rankings`. Regla estricta: **`ranking_date < session_date`**. |
| `staleness_days` | `int` (`>= 1`) | Antigüedad calendario en días: `(session_date - ranking_date).days`. |
| `max_staleness_days` | `int \| None` | Tope máximo opcional de antigüedad en días calendario (`>= 1`). Si `staleness_days > max_staleness_days`, la sesión se marca `"STALE"` y no expone símbolos. |
| `market` | `str` | Obligatorio y específico (`"BCBA"`, `"NYSE"`, `"NASDAQ"`, `"CRYPTO"`, etc.). Se normaliza con `.strip().upper()`. Se rechaza vacío o `"ALL"`. |
| `window_days` | `int` | Ventana calendario del ranking en días (`1..2147483647`, default `30`). |
| `top_n` | `int` | Tamaño del universo (`1..20`; presets `DEFAULT_TOP_N = 10` y `EXTENDED_TOP_N = 20`). |
| `total_volume`, `avg_daily_volume` | `float` (`>= 0`) | Heredados de `VolumeRank` (nominales/unidades según `volume_rankings`). |

### Ejemplo mínimo ejecutable

```python
from datetime import date
from app.backtest.universe import (
    InMemoryRankingReader,
    resolve_session_universe,
    resolve_universe_range,
)
from app.quant.readings import VolumeRank

rows = [
    VolumeRank(
        ranking_date=date(2026, 3, 2),
        market="BCBA",
        window_days=30,
        rank=i,
        symbol=f"SYM{i:02d}",
        total_volume=100_000.0 * (21 - i),
        avg_daily_volume=5_000.0 * (21 - i),
    )
    for i in range(1, 11)
]
reader = InMemoryRankingReader(rows)

# 1) Sesión individual (usa ranking_date=2026-03-02 < 2026-03-03)
session = resolve_session_universe(
    date(2026, 3, 3),
    market="BCBA",
    window_days=30,
    top_n=10,
    max_staleness_days=5,
    reader=reader,
)
assert session.status == "COMPLETE"
assert session.ranking_date == date(2026, 3, 2)
assert len(session.symbols) == 10

# 2) Rango de sesiones (con PostgreSQL real, pasar conn=conn en lugar de reader=reader)
universe_range = resolve_universe_range(
    date(2026, 3, 2),
    date(2026, 3, 4),
    market="BCBA",
    window_days=30,
    top_n=10,
    reader=reader,
)
# 2026-03-02 no tiene ranking estrictamente anterior -> MISSING
assert universe_range.missing_report.missing_dates == (date(2026, 3, 2),)
assert universe_range.for_date(date(2026, 3, 3)).is_complete
```

---

## Regla anti-lookahead estricta

1. `resolve_session_universe` construye siempre `RankingQuery(market=..., window_days=..., top_n=..., before=session_date)` y delega en `app.quant.readings.read_rankings` (cuyo SQL exige `ranking_date < %(before)s`).
2. Como defensa en profundidad, cada fila devuelta por el lector se vuelve a verificar en Python: si `entry.ranking_date >= session_date`, se lanza `LookaheadViolationError(UniverseError)`.
3. También se rechazan filas con `market` o `window_days` distintos a los solicitados, múltiples `ranking_date` mezcladas, `rank < 1` o símbolos/ranks duplicados.
4. En consecuencia, insertar o modificar cualquier ranking con fecha `>= session_date` jamás modifica el universo resuelto para `session_date`.

## Uso desde `runner.py`

`BacktestConfig.symbols` admite `"TOP_10_VOLUME"` con `market` obligatorio y `ranking_window_days` (30 por defecto). El [simulador diario](README.md) usa diez activos y exige todas las sesiones completas. Para otros consumidores del módulo conviene seguir estas pautas.

- Recibir `market` y `window_days` explícitamente (parámetro de configuración o contexto de la corrida) y traducir el alias con `resolve_top_n_from_symbols_spec("TOP_10_VOLUME") -> 10` (o usar `top_n=20` para estrategias como Cross-Sectional Momentum).
- Pasar la conexión de solo lectura de PostgreSQL (`conn=conn`) a `resolve_universe_for_sessions` (sobre el calendario efectivo de sesiones) o `resolve_universe_range`.
- Usar `universe_range.all_symbols` para cargar una sola vez las velas e indicadores del superset de tickers en PostgreSQL y `universe_range.for_date(day)` para restringir las decisiones de cada sesión al Top N vigente antes de ese día.
- Inspeccionar `universe_range.missing_report` para decidir si rechazar con `InsufficientHistory` cuando `has_unusable_sessions` es `True` o si reportar degradación en sesiones `PARTIAL`.

## Validación manual local (sin suites de tests)

Ejecutada con `PYTHONPATH=backend` y un lector en memoria, más una conexión simulada que corre la lógica de `read_rankings` real (sin PostgreSQL):

| Caso | Resultado |
|---|---|
| Rankings del 2026-03-02 más rankings futuros (2026-03-03 y 2026-03-10) para la sesión 2026-03-03 | Mismo resultado que sin los futuros: `COMPLETE`, `ranking_date=2026-03-02` |
| Lector que devuelve `ranking_date == session_date` | `LookaheadViolationError` |
| `resolve_universe(conn, market="bcba", ...)` con `top_n=10` | 10 filas, `ranking_date=2026-03-02`, mercado normalizado |
| Solo rankings futuros | Lista vacía; `resolve_session_universe` informa `MISSING` |
| `top_n=20` con 10 filas | `PARTIAL`, `shortfall=10`, motivo `INSUFFICIENT_SYMBOLS` |
| Ranking de 18 días con `max_staleness_days=5` | `STALE` |

Se verificó la integración diaria en PostgreSQL 16 con rankings sintéticos. Falta ensayar con históricos de mercado.
