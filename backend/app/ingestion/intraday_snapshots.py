"""Materializa snapshots intradiarios (`5m` y `15m`) a partir de velas cerradas.

Módulo de ingestión y cálculo causal para indicadores intradiarios en Wiel:
- Expone funciones puras en memoria (`build_intraday_snapshots`,
  `filter_closed_intraday_candles`, `is_candle_closed`, `candle_close_timestamp`,
  `validate_intraday_timeframe`) reutilizables sin PostgreSQL desde
  `feat/backtest-integracion`.
- Expone persistencia idempotente en `indicators_snapshot`
  (`persist_intraday_snapshots`, `materialize_intraday_snapshots`) con conexión
  inyectable (`connection` opcional; usa `get_connection()` si se omite).
- Garantiza la invariante crítica de aislamiento: solo opera sobre
  `timeframe in {"5m", "15m"}` y nunca borra, sobreescribe ni altera filas
  diarias (`timeframe = '1d'`).

Convenciones de unidades:
- `bb_width` y `adr_pct` se almacenan en el `IndicatorSnapshot` en **puntos
  porcentuales** (por ejemplo, `2.5` equivale a `2.5 %`), igual que
  `backend/app/ingestion/snapshots.py`.
- Antes de invocar `app.quant.regime.classify_regime`, `bb_width` (y su
  historial móvil) se convierte a **fracción decimal** mediante
  `percent_to_fraction` (`/ 100.0`).
- `MarketRegime.INDETERMINATE` se mapea a `None` en `IndicatorSnapshot.regime`.
- `rvol` es un ratio adimensional calculado por franja horaria intradiaria
  contra sesiones previas (sin incluir la vela actual ni velas de la misma
  sesión).
- `adx`, `plus_di`, `minus_di` y `chop_index` están en `[0.0, 100.0]`.
- `timestamp` es siempre `datetime` timezone-aware normalizado a UTC.
- Betas intradiarias (`beta_*`, `r2_*`): por defecto `None`. Opcionalmente se
  pueden propagar de forma estrictamente causal desde snapshots diarios (`1d`)
  cerrados de fechas UTC estrictamente anteriores (`daily_date < candle_date`).
"""

from __future__ import annotations

import argparse
from bisect import bisect_left
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any, Literal, cast

from psycopg import Connection

from app.db import get_connection
from app.ingestion.candles import CandleRow, read_candles
from app.quant.activity import (
    DEFAULT_ADR_WINDOW,
    DEFAULT_RVOL_WINDOW,
    compute_activity_from_candles,
)
from app.quant.direction import compute_directional_indicators
from app.quant.regime import (
    MarketRegime,
    RegimeConfig,
    classify_regime,
    percent_to_fraction,
)
from app.quant.trend import compute_trend_indicators
from app.schemas.contracts import IndicatorSnapshot

IntradayTimeframe = Literal["5m", "15m"]

INTRADAY_TIMEFRAMES: frozenset[str] = frozenset({"5m", "15m"})
TIMEFRAME_DURATIONS: dict[IntradayTimeframe, timedelta] = {
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
}
FIRST_TIMESTAMP = datetime.min.replace(tzinfo=UTC)

UPSERT_INTRADAY_SNAPSHOTS = """
    INSERT INTO indicators_snapshot (
        symbol, timeframe, timestamp,
        macd, dea, macd_hist, bb_upper, bb_mid, bb_lower, bb_width,
        rvol, adr_pct, adx, plus_di, minus_di, chop_index,
        beta_spx, beta_us_rates, beta_btc, r2_spx, r2_us_rates, r2_btc, regime
    )
    VALUES (
        %(symbol)s, %(timeframe)s, %(timestamp)s,
        %(macd)s, %(dea)s, %(macd_hist)s, %(bb_upper)s, %(bb_mid)s, %(bb_lower)s, %(bb_width)s,
        %(rvol)s, %(adr_pct)s, %(adx)s, %(plus_di)s, %(minus_di)s, %(chop_index)s,
        %(beta_spx)s, %(beta_us_rates)s, %(beta_btc)s, %(r2_spx)s, %(r2_us_rates)s, %(r2_btc)s, %(regime)s
    )
    ON CONFLICT (symbol, timeframe, timestamp) DO UPDATE SET
        macd = EXCLUDED.macd, dea = EXCLUDED.dea, macd_hist = EXCLUDED.macd_hist,
        bb_upper = EXCLUDED.bb_upper, bb_mid = EXCLUDED.bb_mid,
        bb_lower = EXCLUDED.bb_lower, bb_width = EXCLUDED.bb_width,
        rvol = EXCLUDED.rvol, adr_pct = EXCLUDED.adr_pct,
        adx = EXCLUDED.adx, plus_di = EXCLUDED.plus_di, minus_di = EXCLUDED.minus_di,
        chop_index = EXCLUDED.chop_index,
        beta_spx = EXCLUDED.beta_spx, beta_us_rates = EXCLUDED.beta_us_rates,
        beta_btc = EXCLUDED.beta_btc, r2_spx = EXCLUDED.r2_spx,
        r2_us_rates = EXCLUDED.r2_us_rates, r2_btc = EXCLUDED.r2_btc,
        regime = EXCLUDED.regime
"""

SELECT_DAILY_SNAPSHOTS = """
    SELECT
        symbol, timeframe, timestamp,
        macd, dea, macd_hist, bb_upper, bb_mid, bb_lower, bb_width,
        rvol, adr_pct, adx, plus_di, minus_di, chop_index,
        beta_spx, beta_us_rates, beta_btc, r2_spx, r2_us_rates, r2_btc, regime
    FROM indicators_snapshot
    WHERE symbol = %s AND timeframe = '1d' AND timestamp < %s
    ORDER BY timestamp
"""

__all__ = [
    "FIRST_TIMESTAMP",
    "INTRADAY_TIMEFRAMES",
    "IntradaySnapshotBatchSummary",
    "IntradayTimeframe",
    "TIMEFRAME_DURATIONS",
    "UPSERT_INTRADAY_SNAPSHOTS",
    "build_intraday_snapshots",
    "candle_close_timestamp",
    "filter_closed_intraday_candles",
    "is_candle_closed",
    "materialize_intraday_snapshots",
    "materialize_intraday_snapshots_summary",
    "persist_intraday_snapshots",
    "read_daily_snapshots_for_context",
    "validate_intraday_timeframe",
]


@dataclass(frozen=True, slots=True)
class IntradaySnapshotBatchSummary:
    """Resumen estructurado de una materialización de snapshots intradiarios."""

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


def validate_intraday_timeframe(timeframe: str) -> IntradayTimeframe:
    """Valida que el timeframe sea estrictamente intradiario soportado (`5m` o `15m`)."""
    if timeframe not in INTRADAY_TIMEFRAMES:
        raise ValueError(
            f"Timeframe intradiario inválido: {timeframe!r}. "
            "Solo se permiten '5m' y '15m' (los snapshots '1d' nunca se modifican aquí)."
        )
    return cast(IntradayTimeframe, timeframe)


def _require_aware_utc(dt: datetime, name: str) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"{name} debe incluir zona horaria (datetime timezone-aware).")
    return dt.astimezone(UTC)


def candle_close_timestamp(open_timestamp: datetime, timeframe: IntradayTimeframe) -> datetime:
    """Devuelve el timestamp UTC de cierre de una vela intradiaria a partir de su apertura."""
    tf = validate_intraday_timeframe(timeframe)
    open_utc = _require_aware_utc(open_timestamp, "open_timestamp")
    return open_utc + TIMEFRAME_DURATIONS[tf]


def is_candle_closed(
    open_timestamp: datetime,
    timeframe: IntradayTimeframe,
    as_of: datetime,
) -> bool:
    """Indica si una vela intradiaria ya cerró completamente en `as_of` (UTC).

    Una vela que abre en `t` con duración `Δ` se considera cerrada si y solo si
    `t + Δ <= as_of`. Cualquier vela en curso (`t + Δ > as_of`) o futura se
    excluye para evitar sesgo intravela.
    """
    as_of_utc = _require_aware_utc(as_of, "as_of")
    return candle_close_timestamp(open_timestamp, timeframe) <= as_of_utc


def filter_closed_intraday_candles(
    candles: Sequence[CandleRow],
    timeframe: IntradayTimeframe,
    as_of: datetime,
) -> list[CandleRow]:
    """Valida orden/consistencia y devuelve únicamente las velas intradiarias cerradas.

    Exige:
    - `timeframe` en `{"5m", "15m"}`.
    - `as_of` timezone-aware.
    - Todas las velas con el mismo `symbol` y `timeframe` solicitado.
    - Timestamps estrictamente crecientes (sin duplicados).
    """
    tf = validate_intraday_timeframe(timeframe)
    as_of_utc = _require_aware_utc(as_of, "as_of")
    if not candles:
        return []

    expected_symbol = candles[0].symbol.strip().upper()
    if not expected_symbol:
        raise ValueError("El símbolo de la vela no puede estar vacío.")

    closed: list[CandleRow] = []
    prev_ts: datetime | None = None
    for candle in candles:
        candle_symbol = candle.symbol.strip().upper()
        if candle_symbol != expected_symbol:
            raise ValueError(
                f"Todas las velas deben pertenecer al mismo símbolo "
                f"(esperado {expected_symbol!r}, recibido {candle_symbol!r})."
            )
        if candle.timeframe != tf:
            raise ValueError(
                f"Timeframe inconsistente en la vela {candle.timestamp.isoformat()}: "
                f"esperado {tf!r}, recibido {candle.timeframe!r}."
            )
        ts_utc = _require_aware_utc(candle.timestamp, "candle.timestamp")
        if prev_ts is not None and ts_utc <= prev_ts:
            raise ValueError(
                "Las velas deben estar ordenadas cronológicamente en forma estrictamente "
                f"creciente y sin duplicados ({prev_ts.isoformat()} >= {ts_utc.isoformat()})."
            )
        prev_ts = ts_utc

        if is_candle_closed(ts_utc, tf, as_of_utc):
            closed.append(candle)

    return closed


def _index_daily_snapshots(
    daily_snapshots: Sequence[IndicatorSnapshot] | None,
    expected_symbol: str,
) -> tuple[list[date], dict[date, IndicatorSnapshot]]:
    """Indexa snapshots diarios (`1d`) por fecha UTC para búsqueda causal `daily_date < D`."""
    if not daily_snapshots:
        return [], {}

    by_date: dict[date, IndicatorSnapshot] = {}
    for snap in daily_snapshots:
        if snap.timeframe != "1d":
            raise ValueError(
                f"daily_snapshots solo acepta snapshots con timeframe='1d'; "
                f"se recibió {snap.timeframe!r}."
            )
        snap_symbol = snap.symbol.strip().upper()
        if snap_symbol != expected_symbol:
            raise ValueError(
                f"daily_snapshots contiene símbolo {snap_symbol!r}, distinto de {expected_symbol!r}."
            )
        snap_date = _require_aware_utc(snap.timestamp, "daily_snapshot.timestamp").date()
        if snap_date in by_date:
            raise ValueError(
                f"Más de un snapshot diario para {expected_symbol} en la fecha UTC {snap_date}."
            )
        by_date[snap_date] = snap

    sorted_dates = sorted(by_date)
    return sorted_dates, by_date


def _latest_prior_daily_snapshot(
    candle_utc_date: date,
    sorted_daily_dates: list[date],
    daily_by_date: dict[date, IndicatorSnapshot],
) -> IndicatorSnapshot | None:
    """Devuelve el último snapshot diario cuya fecha UTC es estrictamente anterior a `candle_utc_date`."""
    if not sorted_daily_dates:
        return None
    idx = bisect_left(sorted_daily_dates, candle_utc_date) - 1
    if idx < 0:
        return None
    return daily_by_date[sorted_daily_dates[idx]]


def build_intraday_snapshots(
    candles: Sequence[CandleRow],
    *,
    timeframe: IntradayTimeframe,
    as_of: datetime,
    start: datetime | None = None,
    end: datetime | None = None,
    rvol_window: int = DEFAULT_RVOL_WINDOW,
    adr_window: int = DEFAULT_ADR_WINDOW,
    bucket_minutes: int | None = None,
    session_tz: tzinfo | str | None = UTC,
    regime_config: RegimeConfig | None = None,
    daily_snapshots: Sequence[IndicatorSnapshot] | None = None,
    prefer_daily_adr: bool = False,
) -> list[IndicatorSnapshot]:
    """Calcula snapshots intradiarios (`5m` o `15m`) en memoria solo sobre velas cerradas.

    Todas las velas cerradas anteriores a `end` (si se indica) participan del
    calentamiento causal (EMA, Wilder, RVOL por franja, ADR% de sesiones previas
    y percentil histórico de BBW). Solo se emiten los snapshots cuyo timestamp
    pertenece al intervalo `[start, end)` cuando dichos límites se informan.

    Unidades del `IndicatorSnapshot` retornado:
    - `bb_width`: puntos porcentuales (`2.5` = `2.5 %`). Internamente se divide
      por `100.0` al llamar a `classify_regime`.
    - `adr_pct`: puntos porcentuales (`2.5` = `2.5 %`). Proviene del rango de
      sesiones cerradas previas calculado por `activity.py`; si es `None` (p. ej.
      durante el calentamiento intradiario) y se proveen `daily_snapshots`, se
      completa causalmente con el último snapshot `1d` de fecha UTC anterior
      (o lo prioriza si `prefer_daily_adr=True`).
    - `rvol`: ratio adimensional por franja horaria intradiaria.
    - `beta_*` y `r2_*`: `None` por defecto, o propagados causalmente desde el
      último snapshot `1d` cerrado de fecha UTC estrictamente anterior si se
      provee `daily_snapshots`.
    - `regime`: `"TRENDING"`, `"SIDEWAYS"` o `None` (mapeando `INDETERMINATE`).
    - `timestamp`: `datetime` timezone-aware en UTC.
    """
    tf = validate_intraday_timeframe(timeframe)
    as_of_utc = _require_aware_utc(as_of, "as_of")
    start_utc = _require_aware_utc(start, "start") if start is not None else None
    end_utc = _require_aware_utc(end, "end") if end is not None else None
    if start_utc is not None and end_utc is not None and start_utc >= end_utc:
        raise ValueError("start debe ser estrictamente anterior a end.")

    closed_candles = filter_closed_intraday_candles(candles, tf, as_of_utc)
    if end_utc is not None:
        closed_candles = [
            candle
            for candle in closed_candles
            if candle.timestamp.astimezone(UTC) < end_utc
        ]
    if not closed_candles:
        return []

    symbol = closed_candles[0].symbol.strip().upper()
    sorted_daily_dates, daily_by_date = _index_daily_snapshots(daily_snapshots, symbol)

    highs = [float(candle.high) for candle in closed_candles]
    lows = [float(candle.low) for candle in closed_candles]
    closes = [float(candle.close) for candle in closed_candles]

    trend = compute_trend_indicators(closes)
    direction = compute_directional_indicators(highs, lows, closes)
    activity = compute_activity_from_candles(
        closed_candles,
        timeframe=tf,
        rvol_window=rvol_window,
        adr_window=adr_window,
        bucket_minutes=bucket_minutes,
        session_tz=session_tz,
    )

    config = regime_config or RegimeConfig()
    bbw_history: deque[float] = deque(maxlen=config.bbw_lookback)
    snapshots: list[IndicatorSnapshot] = []

    for index, candle in enumerate(closed_candles):
        ts_utc = candle.timestamp.astimezone(UTC)
        trend_point = trend[index]
        bbw_fraction = (
            percent_to_fraction(trend_point.bb_width)
            if trend_point.bb_width is not None
            else None
        )

        in_window = start_utc is None or ts_utc >= start_utc
        if in_window:
            direction_point = direction.at(index)
            activity_point = activity[index]
            regime = classify_regime(
                adx=direction_point.adx,
                chop_index=direction_point.chop_index,
                bbw=bbw_fraction,
                bbw_history=list(bbw_history),
                config=config,
            ).regime

            prior_daily = _latest_prior_daily_snapshot(
                ts_utc.date(),
                sorted_daily_dates,
                daily_by_date,
            )

            intraday_adr = activity_point.adr_pct
            daily_adr = prior_daily.adr_pct if prior_daily is not None else None
            if prefer_daily_adr:
                resolved_adr_pct = daily_adr if daily_adr is not None else intraday_adr
            else:
                resolved_adr_pct = intraday_adr if intraday_adr is not None else daily_adr

            snapshots.append(
                IndicatorSnapshot(
                    symbol=symbol,
                    timeframe=tf,
                    timestamp=ts_utc,
                    macd=trend_point.macd,
                    dea=trend_point.dea,
                    macd_hist=trend_point.macd_hist,
                    bb_upper=trend_point.bb_upper,
                    bb_mid=trend_point.bb_mid,
                    bb_lower=trend_point.bb_lower,
                    bb_width=trend_point.bb_width,
                    rvol=activity_point.rvol,
                    adr_pct=resolved_adr_pct,
                    adx=direction_point.adx,
                    plus_di=direction_point.plus_di,
                    minus_di=direction_point.minus_di,
                    chop_index=direction_point.chop_index,
                    beta_spx=prior_daily.beta_spx if prior_daily is not None else None,
                    beta_us_rates=prior_daily.beta_us_rates if prior_daily is not None else None,
                    beta_btc=prior_daily.beta_btc if prior_daily is not None else None,
                    r2_spx=prior_daily.r2_spx if prior_daily is not None else None,
                    r2_us_rates=prior_daily.r2_us_rates if prior_daily is not None else None,
                    r2_btc=prior_daily.r2_btc if prior_daily is not None else None,
                    regime=None if regime is MarketRegime.INDETERMINATE else regime.value,
                )
            )

        if bbw_fraction is not None:
            bbw_history.append(bbw_fraction)

    return snapshots


def _assert_only_intraday_snapshots(snapshots: Sequence[IndicatorSnapshot]) -> None:
    """Invariante crítica: bloquea cualquier intento de escribir filas fuera de `5m`/`15m`."""
    for snap in snapshots:
        if snap.timeframe not in INTRADAY_TIMEFRAMES:
            raise ValueError(
                f"Operación bloqueada: persist_intraday_snapshots solo admite "
                f"timeframe en {{'5m', '15m'}}; se recibió {snap.timeframe!r} "
                f"(los snapshots diarios '1d' están protegidos)."
            )


def persist_intraday_snapshots(
    snapshots: Sequence[IndicatorSnapshot],
    *,
    connection: Connection[Any] | None = None,
) -> int:
    """Persiste snapshots intradiarios de forma idempotente en `indicators_snapshot`.

    Usa `ON CONFLICT (symbol, timeframe, timestamp) DO UPDATE ...` y rechaza
    explícitamente cualquier snapshot cuyo `timeframe` no sea `'5m'` o `'15m'`,
    garantizando que las filas diarias (`timeframe = '1d'`) nunca se alteren.
    """
    _assert_only_intraday_snapshots(snapshots)
    if not snapshots:
        return 0

    payloads = [snapshot.model_dump() for snapshot in snapshots]

    if connection is None:
        with get_connection() as managed_conn:
            with managed_conn.transaction(), managed_conn.cursor() as cursor:
                cursor.executemany(UPSERT_INTRADAY_SNAPSHOTS, payloads)
        return len(payloads)

    with connection.transaction(), connection.cursor() as cursor:
        cursor.executemany(UPSERT_INTRADAY_SNAPSHOTS, payloads)
    return len(payloads)


def read_daily_snapshots_for_context(
    connection: Connection[Any],
    symbol: str,
    before_timestamp: datetime,
) -> list[IndicatorSnapshot]:
    """Lee en modo solo lectura los snapshots `1d` previos para propagación causal."""
    clean_symbol = symbol.strip().upper()
    if not clean_symbol:
        raise ValueError("El símbolo no puede estar vacío.")
    cutoff_utc = _require_aware_utc(before_timestamp, "before_timestamp")

    columns = (
        "symbol",
        "timeframe",
        "timestamp",
        "macd",
        "dea",
        "macd_hist",
        "bb_upper",
        "bb_mid",
        "bb_lower",
        "bb_width",
        "rvol",
        "adr_pct",
        "adx",
        "plus_di",
        "minus_di",
        "chop_index",
        "beta_spx",
        "beta_us_rates",
        "beta_btc",
        "r2_spx",
        "r2_us_rates",
        "r2_btc",
        "regime",
    )
    with connection.cursor() as cursor:
        cursor.execute(SELECT_DAILY_SNAPSHOTS, (clean_symbol, cutoff_utc))
        rows = cursor.fetchall()

    result: list[IndicatorSnapshot] = []
    for row in rows:
        if isinstance(row, IndicatorSnapshot):
            result.append(row)
        elif isinstance(row, dict):
            result.append(IndicatorSnapshot.model_validate(row))
        else:
            result.append(IndicatorSnapshot.model_validate(dict(zip(columns, row, strict=True))))
    return result


def _materialize_with_connection(
    connection: Connection[Any],
    symbol: str,
    timeframe: IntradayTimeframe,
    start_utc: datetime,
    end_utc: datetime,
    as_of_utc: datetime,
    *,
    rvol_window: int,
    adr_window: int,
    bucket_minutes: int | None,
    session_tz: tzinfo | str | None,
    regime_config: RegimeConfig | None,
    propagate_daily_context: bool,
    prefer_daily_adr: bool,
) -> IntradaySnapshotBatchSummary:
    candles = read_candles(connection, symbol, timeframe, FIRST_TIMESTAMP, end_utc)
    closed_candles = filter_closed_intraday_candles(candles, timeframe, as_of_utc)
    excluded_open = len(candles) - len(closed_candles)

    if not closed_candles or closed_candles[-1].timestamp.astimezone(UTC) < start_utc:
        return IntradaySnapshotBatchSummary(
            symbol=symbol,
            timeframe=timeframe,
            as_of=as_of_utc,
            total_candles_read=len(candles),
            closed_candles_used=len(closed_candles),
            excluded_open_candles=excluded_open,
            snapshots_built=0,
            snapshots_persisted=0,
            first_timestamp=None,
            last_timestamp=None,
        )

    daily_context: list[IndicatorSnapshot] | None = None
    if propagate_daily_context:
        daily_context = read_daily_snapshots_for_context(connection, symbol, end_utc)

    snapshots = build_intraday_snapshots(
        closed_candles,
        timeframe=timeframe,
        as_of=as_of_utc,
        start=start_utc,
        end=end_utc,
        rvol_window=rvol_window,
        adr_window=adr_window,
        bucket_minutes=bucket_minutes,
        session_tz=session_tz,
        regime_config=regime_config,
        daily_snapshots=daily_context,
        prefer_daily_adr=prefer_daily_adr,
    )
    persisted = persist_intraday_snapshots(snapshots, connection=connection)

    return IntradaySnapshotBatchSummary(
        symbol=symbol,
        timeframe=timeframe,
        as_of=as_of_utc,
        total_candles_read=len(candles),
        closed_candles_used=len(closed_candles),
        excluded_open_candles=excluded_open,
        snapshots_built=len(snapshots),
        snapshots_persisted=persisted,
        first_timestamp=snapshots[0].timestamp if snapshots else None,
        last_timestamp=snapshots[-1].timestamp if snapshots else None,
    )


def materialize_intraday_snapshots_summary(
    conn: Connection[Any],
    *,
    symbol: str,
    timeframe: IntradayTimeframe,
    start: datetime,
    end: datetime,
    as_of: datetime | None = None,
    rvol_window: int = DEFAULT_RVOL_WINDOW,
    adr_window: int = DEFAULT_ADR_WINDOW,
    bucket_minutes: int | None = None,
    session_tz: tzinfo | str | None = UTC,
    regime_config: RegimeConfig | None = None,
    propagate_daily_context: bool = False,
    prefer_daily_adr: bool = False,
) -> IntradaySnapshotBatchSummary:
    """Lee velas cerradas de `[start, end)` (con calentamiento previo), calcula y persiste.

    Igual que `materialize_intraday_snapshots`, pero devuelve el resumen
    completo del lote. `as_of` (UTC, por defecto ahora) define qué velas están
    cerradas (`timestamp + duración <= as_of`). La transacción de escritura la
    abre `persist_intraday_snapshots` sobre `conn`.
    """
    clean_symbol = symbol.strip().upper()
    if not clean_symbol:
        raise ValueError("El símbolo no puede estar vacío.")
    tf = validate_intraday_timeframe(timeframe)
    start_utc = _require_aware_utc(start, "start")
    end_utc = _require_aware_utc(end, "end")
    if start_utc >= end_utc:
        raise ValueError("El rango debe ser no vacío (start < end).")
    as_of_utc = (
        _require_aware_utc(as_of, "as_of") if as_of is not None else datetime.now(UTC)
    )
    return _materialize_with_connection(
        conn,
        clean_symbol,
        tf,
        start_utc,
        end_utc,
        as_of_utc,
        rvol_window=rvol_window,
        adr_window=adr_window,
        bucket_minutes=bucket_minutes,
        session_tz=session_tz,
        regime_config=regime_config,
        propagate_daily_context=propagate_daily_context,
        prefer_daily_adr=prefer_daily_adr,
    )


def materialize_intraday_snapshots(
    conn: Connection[Any],
    *,
    symbol: str,
    timeframe: IntradayTimeframe,
    start: datetime,
    end: datetime,
    as_of: datetime | None = None,
    rvol_window: int = DEFAULT_RVOL_WINDOW,
    adr_window: int = DEFAULT_ADR_WINDOW,
    bucket_minutes: int | None = None,
    session_tz: tzinfo | str | None = UTC,
    regime_config: RegimeConfig | None = None,
    propagate_daily_context: bool = False,
    prefer_daily_adr: bool = False,
) -> int:
    """Firma acordada para el integrador: devuelve la cantidad de snapshots procesados.

    Procesa el intervalo UTC `[start, end)` de `symbol` en `timeframe`
    (`"5m"` o `"15m"`) y persiste de forma idempotente. Ver
    `materialize_intraday_snapshots_summary` para el detalle del lote.
    """
    summary = materialize_intraday_snapshots_summary(
        conn,
        symbol=symbol,
        timeframe=timeframe,
        start=start,
        end=end,
        as_of=as_of,
        rvol_window=rvol_window,
        adr_window=adr_window,
        bucket_minutes=bucket_minutes,
        session_tz=session_tz,
        regime_config=regime_config,
        propagate_daily_context=propagate_daily_context,
        prefer_daily_adr=prefer_daily_adr,
    )
    return summary.snapshots_persisted


def _parse_cli_datetime(raw: str) -> datetime:
    """Parsea una fecha ISO (`YYYY-MM-DD`, como 00:00Z) o un datetime ISO-8601 aware."""
    text = raw.strip()
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        return datetime.combine(date.fromisoformat(text), time.min, tzinfo=UTC)
    parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return _require_aware_utc(parsed, "timestamp")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Materializa snapshots intradiarios (5m o 15m) sobre velas cerradas en PostgreSQL."
    )
    parser.add_argument("--symbol", required=True, help="Símbolo registrado en assets")
    parser.add_argument(
        "--timeframe",
        required=True,
        choices=sorted(INTRADAY_TIMEFRAMES),
        help="Timeframe intradiario permitido: 5m o 15m",
    )
    parser.add_argument(
        "--start",
        required=True,
        type=_parse_cli_datetime,
        help="Inicio UTC inclusivo (YYYY-MM-DD o ISO-8601 con zona horaria)",
    )
    parser.add_argument(
        "--end",
        required=True,
        type=_parse_cli_datetime,
        help="Fin UTC exclusivo (YYYY-MM-DD o ISO-8601 con zona horaria)",
    )
    parser.add_argument(
        "--as-of",
        default=None,
        type=_parse_cli_datetime,
        help="Instante UTC de corte para excluir velas abiertas (por defecto: ahora UTC)",
    )
    parser.add_argument(
        "--rvol-window",
        type=int,
        default=DEFAULT_RVOL_WINDOW,
        help=f"Ventana de sesiones previas por franja para RVOL (default: {DEFAULT_RVOL_WINDOW})",
    )
    parser.add_argument(
        "--adr-window",
        type=int,
        default=DEFAULT_ADR_WINDOW,
        help=f"Ventana de sesiones previas cerradas para ADR%% (default: {DEFAULT_ADR_WINDOW})",
    )
    parser.add_argument(
        "--bucket-minutes",
        type=int,
        default=None,
        help="Tamaño opcional del bucket horario en minutos para RVOL",
    )
    parser.add_argument(
        "--session-tz",
        default="UTC",
        help="Zona horaria IANA de sesión para agrupar días y franjas (default: UTC)",
    )
    parser.add_argument(
        "--propagate-daily-context",
        action="store_true",
        help="Propaga causalmente betas/R² (y fallback de ADR%%) desde snapshots 1d de fechas UTC anteriores",
    )
    parser.add_argument(
        "--prefer-daily-adr",
        action="store_true",
        help="Prioriza el ADR%% del último snapshot 1d cerrado cuando --propagate-daily-context está activo",
    )
    args = parser.parse_args()

    try:
        with get_connection() as conn:
            summary = materialize_intraday_snapshots_summary(
                conn,
                symbol=args.symbol,
                timeframe=args.timeframe,
                start=args.start,
                end=args.end,
                as_of=args.as_of,
                rvol_window=args.rvol_window,
                adr_window=args.adr_window,
                bucket_minutes=args.bucket_minutes,
                session_tz=args.session_tz,
                propagate_daily_context=args.propagate_daily_context,
                prefer_daily_adr=args.prefer_daily_adr,
            )
    except ValueError as error:
        parser.error(str(error))

    print(
        f"Snapshots intradiarios ({summary.timeframe}) procesados para {summary.symbol}: "
        f"{summary.snapshots_persisted} "
        f"(velas cerradas usadas: {summary.closed_candles_used}, "
        f"velas abiertas excluidas: {summary.excluded_open_candles})"
    )


if __name__ == "__main__":
    main()
