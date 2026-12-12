# Snapshots intradiarios de indicadores (`5m` y `15m`)

## Firma acordada con el integrador: `materialize_intraday_snapshots(conn, *, symbol, timeframe, start, end) -> int`

Devuelve la cantidad procesada en UTC `[start, end)`. `as_of` es opcional: para backtests históricos no cambia nada (todas las velas ya cerraron); para datos en vivo excluye la vela en curso. No hace `commit` propio de la conexión más allá de `conn.transaction()`.

## Firmas propuestas, unidades y ejemplo mínimo (para `feat/backtest-integracion`)

### Firmas públicas (`app.ingestion.intraday_snapshots`)

```python
IntradayTimeframe = Literal["5m", "15m"]

@dataclass(frozen=True, slots=True)
class IntradaySnapshotBatchSummary:
    symbol: str
    timeframe: IntradayTimeframe
    as_of: datetime
    total_candles_read: int
    closed_candles_used: int
    excluded_open_candles: int
    snapshots_built: int
    snapshots_persisted: int
    first_timestamp: datetime | None
    last_timestamp: datetime | None

def validate_intraday_timeframe(timeframe: str) -> IntradayTimeframe: ...

def candle_close_timestamp(
    open_timestamp: datetime,
    timeframe: IntradayTimeframe,
) -> datetime: ...

def is_candle_closed(
    open_timestamp: datetime,
    timeframe: IntradayTimeframe,
    as_of: datetime,
) -> bool: ...

def filter_closed_intraday_candles(
    candles: Sequence[CandleRow],
    timeframe: IntradayTimeframe,
    as_of: datetime,
) -> list[CandleRow]: ...

def build_intraday_snapshots(
    candles: Sequence[CandleRow],
    *,
    timeframe: IntradayTimeframe,
    as_of: datetime,
    start: datetime | None = None,
    end: datetime | None = None,
    rvol_window: int = 20,
    adr_window: int = 14,
    bucket_minutes: int | None = None,
    session_tz: tzinfo | str | None = UTC,
    regime_config: RegimeConfig | None = None,
    daily_snapshots: Sequence[IndicatorSnapshot] | None = None,
    prefer_daily_adr: bool = False,
) -> list[IndicatorSnapshot]: ...

def persist_intraday_snapshots(
    snapshots: Sequence[IndicatorSnapshot],
    *,
    connection: Connection[Any] | None = None,
) -> int: ...

def read_daily_snapshots_for_context(
    connection: Connection[Any],
    symbol: str,
    before_timestamp: datetime,
) -> list[IndicatorSnapshot]: ...

def materialize_intraday_snapshots(
    conn: Connection[Any],
    *,
    symbol: str,
    timeframe: IntradayTimeframe,
    start: datetime,          # UTC, inclusivo
    end: datetime,            # UTC, exclusivo
    as_of: datetime | None = None,  # corte de "vela cerrada"; por defecto ahora UTC
    rvol_window: int = 20,
    adr_window: int = 14,
    bucket_minutes: int | None = None,
    session_tz: tzinfo | str | None = UTC,
    regime_config: RegimeConfig | None = None,
    propagate_daily_context: bool = False,
    prefer_daily_adr: bool = False,
) -> int: ...  # cantidad de snapshots procesados (upsert) en [start, end)

# Misma lógica, devuelve el resumen completo del lote (velas leídas/cerradas/excluidas).
def materialize_intraday_snapshots_summary(conn, *, symbol, timeframe, start, end, ...) -> IntradaySnapshotBatchSummary: ...
```

### Unidades explícitas y convenciones

| Campo / parámetro | Unidad / formato | Notas |
|---|---|---|
| `timeframe` | `"5m"` o `"15m"` | Rechaza `"1d"` y `"1h"` con `ValueError`. |
| `timestamp` / `as_of` / `start` / `end` | `datetime` **UTC timezone-aware** | Se rechazan `datetime` naive. Una vela que abre en `t` está cerrada en `as_of` si y solo si `t + duración <= as_of`. |
| `macd`, `dea`, `macd_hist`, `bb_upper`, `bb_mid`, `bb_lower` | Unidades del precio de cierre (ARS/USD) | Calculados por `app.quant.trend.compute_trend_indicators`. |
| `bb_width` | **Puntos porcentuales** (`2.5` = `2.5 %`) | Se guarda en puntos porcentuales en `IndicatorSnapshot`, igual que `snapshots.py`. Antes de llamar a `app.quant.regime.classify_regime`, se convierte a fracción decimal con `percent_to_fraction(bb_width)` (`/ 100.0`). |
| `adr_pct` | **Puntos porcentuales** (`2.5` = `2.5 %`) | Calculado por `app.quant.activity.compute_activity_from_candles` agregando `max(high)` y `min(low)` por sesiones previas completadas (`< fecha_actual`), sin *lookahead*. Si se pasan `daily_snapshots` (`1d`), sirve como respaldo causal (o fuente prioritaria con `prefer_daily_adr=True`) tomando únicamente el último snapshot `1d` con fecha UTC estrictamente anterior. |
| `rvol` | **Ratio adimensional** (`1.5` = `150 %`) | Calculado por **franja horaria intradiaria** (`(hora, minuto)` o `bucket_minutes` en `session_tz`) contra las `rvol_window` sesiones previas; nunca incluye la vela actual ni velas de la misma sesión. |
| `adx`, `plus_di`, `minus_di`, `chop_index` | Escala `[0.0, 100.0]` | Calculados por `app.quant.direction.compute_directional_indicators`. |
| `beta_spx`, `beta_us_rates`, `beta_btc`, `r2_*` | `None` por defecto, o propagados desde `1d` previo | En intradiario no se inventan betas sobre velas de 5m/15m. Si se provee `daily_snapshots` (o `propagate_daily_context=True`), se propagan desde el último snapshot `1d` cerrado con `fecha_utc < fecha_vela_utc`. |
| `regime` | `"TRENDING"`, `"SIDEWAYS"` o `None` | `MarketRegime.INDETERMINATE` se mapea a `None`. El historial `bbw_history` (hasta `bbw_lookback=90` anchos válidos) es estrictamente causal (`< barra_actual`). |

### Ejemplo mínimo ejecutable (en memoria, sin DB)

```python
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.ingestion.candles import CandleRow
from app.ingestion.intraday_snapshots import build_intraday_snapshots

base = datetime(2026, 11, 2, 14, 0, tzinfo=UTC)
candles = []
for day in range(5):
    for slot in range(12):
        ts = base + timedelta(days=day, minutes=5 * slot)
        price = Decimal("100") + Decimal(day) + Decimal(slot) * Decimal("0.2")
        candles.append(
            CandleRow(
                symbol="GGAL",
                timeframe="5m",
                timestamp=ts,
                open=price,
                high=price + Decimal("0.6"),
                low=price - Decimal("0.4"),
                close=price + Decimal("0.2"),
                volume=Decimal("1000") if day < 4 else Decimal("2000"),
            )
        )

# Corte justo antes de que cierre la última vela (14:55Z cierra a las 15:00Z)
as_of = base + timedelta(days=4, minutes=59)
snapshots = build_intraday_snapshots(
    candles,
    timeframe="5m",
    as_of=as_of,
    rvol_window=3,
    adr_window=3,
)
# La vela de las 14:55Z quedó excluida; la última incluida es 14:50Z (cerrada a 14:55Z)
assert snapshots[-1].timestamp == base + timedelta(days=4, minutes=50)
assert round(snapshots[-1].rvol, 4) == 2.0
```

### Ejemplo mínimo con PostgreSQL

```python
from datetime import UTC, datetime
from app.db import get_connection
from app.ingestion.intraday_snapshots import materialize_intraday_snapshots

with get_connection() as conn:
    n = materialize_intraday_snapshots(
        conn,
        symbol="GGAL",
        timeframe="5m",
        start=datetime(2026, 11, 2, tzinfo=UTC),
        end=datetime(2026, 11, 3, tzinfo=UTC),
    )
    print(n)  # 12 si hay 12 velas cerradas de 5m en ese día; reejecutar devuelve lo mismo sin duplicar
```

---

## Validación manual (sin PostgreSQL local disponible)

Script temporal fuera del repo, con conexión simulada que registra los upserts. Resultados:
vela de 14:55Z excluida con `as_of` 14:59Z y RVOL por franja = 2.0; la ventana `[start, end)` coincide con el recorte del cálculo completo (calentamiento causal); modificar velas futuras no altera snapshots pasados; `1d`/`1h`/datetime naive se rechazan; dos ejecuciones sobre el mismo rango devuelven 24 y 24 con 24 claves intradiarias y una fila `1d` preexistente intacta; el SQL no contiene `DELETE` ni `'1d'`. **Pendiente:** validar contra PostgreSQL 16 real (`ON CONFLICT` sobre el esquema).

## Uso desde CLI local (PostgreSQL)

Desde `backend/`, con las dependencias instaladas y la conexión configurada
(`DATABASE_URL` o `DB_*`) sobre el esquema de [`backend/db/schema.sql`](../../db/schema.sql):

```powershell
$env:PYTHONPATH="backend"
python -m app.ingestion.intraday_snapshots `
  --symbol GGAL `
  --timeframe 5m `
  --start 2026-11-01T00:00:00Z `
  --end 2026-12-01T00:00:00Z `
  --as-of 2026-12-01T00:00:00Z `
  --session-tz America/Argentina/Buenos_Aires
```

Opciones adicionales útiles:
- `--rvol-window` (default `20`) y `--adr-window` (default `14`).
- `--bucket-minutes`: agrupa franjas horarias de RVOL en bloques de N minutos si se requiere.
- `--propagate-daily-context`: lee snapshots `1d` previos (solo lectura) para propagar causalmente betas/R² y completar `adr_pct` durante calentamiento intradiario.
- `--prefer-daily-adr`: prioriza el `adr_pct` del último snapshot `1d` cerrado cuando `--propagate-daily-context` está activo.

## Reglas de causalidad y aislamiento de snapshots diarios (`1d`)

1. **Solo velas cerradas**: toda vela cuyo cierre (`timestamp + duración`) sea posterior a `as_of` se excluye antes de calcular indicadores.
2. **Calentamiento completo**: al materializar `[start, end)`, se leen las velas cerradas previas del mismo `(symbol, timeframe)` para calentar EMA, Wilder, RVOL por franja, ADR% de sesiones cerradas y la ventana de `bbw_history`, pero solo se persisten los snapshots dentro de `[start, end)`.
3. **Persistencia idempotente**: el upsert usa `ON CONFLICT (symbol, timeframe, timestamp) DO UPDATE SET ...` dentro de una transacción. Reejecutar sobre el mismo rango actualiza las mismas claves sin duplicar filas.
4. **Protección estricta de `timeframe = '1d'`**:
   - `validate_intraday_timeframe` y `persist_intraday_snapshots` rechazan cualquier snapshot o llamada cuyo `timeframe` no esté en `{"5m", "15m"}`.
   - No existe ningún `DELETE` ni `TRUNCATE` en el módulo; al estar `timeframe` en la clave primaria `(symbol, timeframe, timestamp)`, recalcular o persistir `5m` o `15m` nunca altera, borra ni sobreescribe los snapshots diarios (`timeframe = '1d'`).
