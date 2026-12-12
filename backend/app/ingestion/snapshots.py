"""Materializa indicadores diarios a partir de velas cerradas en PostgreSQL."""

import argparse
from collections import deque
from datetime import UTC, date, datetime, time
from typing import Any

from psycopg import Connection

from app.db import get_connection
from app.ingestion.candles import CandleRow, read_candles
from app.quant.activity import compute_activity_from_candles
from app.quant.betas import (
    BENCHMARK_BTC,
    BENCHMARK_SPX,
    BENCHMARK_US_RATES,
    MACRO_BENCHMARKS,
    rolling_macro_betas,
)
from app.quant.direction import compute_directional_indicators
from app.quant.regime import MarketRegime, RegimeConfig, classify_regime, percent_to_fraction
from app.quant.trend import compute_trend_indicators
from app.schemas.contracts import IndicatorSnapshot

DAILY_TIMEFRAME = "1d"
FIRST_TIMESTAMP = datetime.min.replace(tzinfo=UTC)

UPSERT_SNAPSHOTS = """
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


def _daily_closes(candles: list[CandleRow]) -> dict[date, float]:
    closes: dict[date, float] = {}
    for candle in candles:
        session = candle.timestamp.astimezone(UTC).date()
        if session in closes:
            raise ValueError(f"Más de una vela diaria para {candle.symbol} el {session} (UTC)")
        closes[session] = float(candle.close)
    return closes


def _build_snapshots(
    candles: list[CandleRow],
    benchmarks: dict[str, dict[date, float]],
    start: date,
) -> list[IndicatorSnapshot]:
    asset_closes = _daily_closes(candles)
    closes = list(asset_closes.values())
    trend = compute_trend_indicators(closes)
    direction = compute_directional_indicators(
        [candle.high for candle in candles],
        [candle.low for candle in candles],
        closes,
    )
    activity = compute_activity_from_candles(candles, timeframe=DAILY_TIMEFRAME)
    betas = {
        benchmark: {point.timestamp: point for point in points}
        for benchmark, points in rolling_macro_betas(asset_closes, benchmarks).items()
    }

    config = RegimeConfig()
    bbw_history: deque[float] = deque(maxlen=config.bbw_lookback)
    snapshots = []
    for index, (session, candle) in enumerate(zip(asset_closes, candles, strict=True)):
        trend_point = trend[index]
        bbw = (
            percent_to_fraction(trend_point.bb_width) if trend_point.bb_width is not None else None
        )
        if session >= start:
            direction_point = direction.at(index)
            activity_point = activity[index]
            regime = classify_regime(
                adx=direction_point.adx,
                chop_index=direction_point.chop_index,
                bbw=bbw,
                bbw_history=list(bbw_history),
                config=config,
            ).regime
            spx = betas[BENCHMARK_SPX].get(session)
            rates = betas[BENCHMARK_US_RATES].get(session)
            btc = betas[BENCHMARK_BTC].get(session)
            snapshots.append(
                IndicatorSnapshot(
                    symbol=candle.symbol,
                    timeframe=DAILY_TIMEFRAME,
                    timestamp=candle.timestamp,
                    macd=trend_point.macd,
                    dea=trend_point.dea,
                    macd_hist=trend_point.macd_hist,
                    bb_upper=trend_point.bb_upper,
                    bb_mid=trend_point.bb_mid,
                    bb_lower=trend_point.bb_lower,
                    bb_width=trend_point.bb_width,
                    rvol=activity_point.rvol,
                    adr_pct=activity_point.adr_pct,
                    adx=direction_point.adx,
                    plus_di=direction_point.plus_di,
                    minus_di=direction_point.minus_di,
                    chop_index=direction_point.chop_index,
                    beta_spx=spx.beta if spx else None,
                    beta_us_rates=rates.beta if rates else None,
                    beta_btc=btc.beta if btc else None,
                    r2_spx=spx.r2 if spx else None,
                    r2_us_rates=rates.r2 if rates else None,
                    r2_btc=btc.r2 if btc else None,
                    regime=None if regime is MarketRegime.INDETERMINATE else regime.value,
                )
            )
        if bbw is not None:
            bbw_history.append(bbw)

    return snapshots


def materialize_daily_snapshots(
    connection: Connection[Any], symbol: str, start: date, end: date
) -> int:
    """Persiste las sesiones de [start, end) UTC y devuelve la cantidad procesada."""
    symbol = symbol.strip().upper()
    if not symbol:
        raise ValueError("El símbolo no puede estar vacío")
    if start >= end or end > datetime.now(UTC).date():
        raise ValueError("Usá un rango UTC no vacío cuyo fin exclusivo sea hoy o anterior")

    start_timestamp = datetime.combine(start, time.min, tzinfo=UTC)
    end_timestamp = datetime.combine(end, time.min, tzinfo=UTC)
    with connection.transaction():
        candles = read_candles(connection, symbol, DAILY_TIMEFRAME, FIRST_TIMESTAMP, end_timestamp)
        if not candles or candles[-1].timestamp < start_timestamp:
            return 0
        benchmarks = {
            benchmark: _daily_closes(
                candles
                if benchmark == symbol
                else read_candles(
                    connection, benchmark, DAILY_TIMEFRAME, FIRST_TIMESTAMP, end_timestamp
                )
            )
            for benchmark in MACRO_BENCHMARKS
        }
        snapshots = _build_snapshots(candles, benchmarks, start)
        with connection.cursor() as cursor:
            cursor.executemany(UPSERT_SNAPSHOTS, (snapshot.model_dump() for snapshot in snapshots))
    return len(snapshots)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", required=True, help="Símbolo registrado en assets")
    parser.add_argument("--start", required=True, type=date.fromisoformat, help="Fecha UTC inclusiva")
    parser.add_argument("--end", required=True, type=date.fromisoformat, help="Fecha UTC exclusiva")
    args = parser.parse_args()
    try:
        with get_connection() as connection:
            count = materialize_daily_snapshots(connection, args.symbol, args.start, args.end)
    except ValueError as error:
        parser.error(str(error))
    print(f"Snapshots diarios procesados: {count}")


if __name__ == "__main__":
    main()
