"""Carga local de una rueda sintética BCBA con calentamiento para 5m y 15m."""

import argparse
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

import psycopg
from app.ingestion.candles import CandleRow, upsert_candles
from app.ingestion.intraday_snapshots import (
    IntradayTimeframe,
    materialize_intraday_snapshots,
)

SYMBOL = "SYN_INTRADAY"
SESSION = date(2026, 3, 6)
MARKET_TZ = "America/Argentina/Buenos_Aires"
OPEN_UTC = time(14, tzinfo=UTC)
CLOSE = datetime.combine(SESSION, time(20, tzinfo=UTC))
WARMUP = 20
TIMEFRAMES: tuple[IntradayTimeframe, ...] = ("5m", "15m")


def _five_minute_bars(day: date) -> list[CandleRow]:
    """Crea una trayectoria determinística. La rueda final duplica el volumen."""
    start = datetime.combine(day, OPEN_UTC)
    price = Decimal(100)
    wick = Decimal("0.01")
    bars = []
    for i in range(72):
        if day == SESSION:
            # Aceleración tras el bloqueo de apertura y continuidad hasta el cierre.
            step = Decimal("0.65") if 21 <= i < 33 else Decimal("0.04")
        else:
            step = Decimal("-0.09") if i < 36 else Decimal("0.09")
        close = price + step
        bars.append(
            CandleRow(
                symbol=SYMBOL,
                timeframe="5m",
                timestamp=start + timedelta(minutes=i * 5),
                open=price,
                high=max(price, close) + wick,
                low=min(price, close) - wick,
                close=close,
                volume=Decimal(2000 if day == SESSION else 1000),
            )
        )
        price = close
    return bars


def _aggregate(bars: list[CandleRow]) -> Iterator[CandleRow]:
    """Deriva cada vela de 15 minutos de tres velas consecutivas de cinco."""
    for i in range(0, len(bars), 3):
        group = bars[i : i + 3]
        yield CandleRow(
            symbol=SYMBOL,
            timeframe="15m",
            timestamp=group[0].timestamp,
            open=group[0].open,
            high=max(bar.high for bar in group),
            low=min(bar.low for bar in group),
            close=group[-1].close,
            volume=sum((bar.volume for bar in group), Decimal(0)),
        )


def load_demo(conn: psycopg.Connection[Any]) -> dict[str, int]:
    """Escribe en una sola transacción. Requiere una base exclusiva para la demo."""
    if conn.info.hostaddr != "127.0.0.1" or not conn.info.dbname.startswith(
        "wiel_demo"
    ):
        raise ValueError(
            "Usá PostgreSQL en 127.0.0.1 y una base con prefijo wiel_demo."
        )
    days = [SESSION]
    while len(days) <= WARMUP:
        day = days[-1] - timedelta(days=1)
        while day.weekday() >= 5:
            day -= timedelta(days=1)
        days.append(day)
    start = datetime.combine(days[-1], OPEN_UTC)
    counts: dict[str, int] = {}
    with conn.transaction():
        if conn.execute(
            """SELECT 1 FROM assets
               WHERE symbol <> %s OR asset_type <> 'SYNTHETIC' OR market <> 'BCBA'
               LIMIT 1""",
            (SYMBOL,),
        ).fetchone():
            raise ValueError(
                "Usá una base exclusiva para SYN_INTRADAY, sin otros activos."
            )
        conn.execute(
            """INSERT INTO assets (symbol, market, asset_type, is_tracked)
               VALUES (%s, 'BCBA', 'SYNTHETIC', true) ON CONFLICT (symbol) DO NOTHING""",
            (SYMBOL,),
        )
        prior_volume = Decimal(0)
        candles = []
        for day in reversed(days):
            bars = _five_minute_bars(day)
            if day < SESSION:
                prior_volume += sum(bar.volume for bar in bars)
            candles.extend(bars)
            candles.extend(_aggregate(bars))
        upsert_candles(conn, candles)
        # El universo sintético contiene un solo símbolo y 20 ruedas en 30 días.
        conn.execute(
            """INSERT INTO volume_rankings
               (ranking_date, market, window_days, rank, symbol, total_volume, avg_daily_volume)
               VALUES (%s, 'BCBA', 30, 1, %s, %s, %s)
               ON CONFLICT (market, window_days, ranking_date, symbol) DO UPDATE
               SET total_volume = EXCLUDED.total_volume, avg_daily_volume = EXCLUDED.avg_daily_volume""",
            (days[1], SYMBOL, prior_volume, prior_volume / WARMUP),
        )
        for timeframe in TIMEFRAMES:
            counts[timeframe] = materialize_intraday_snapshots(
                conn,
                symbol=SYMBOL,
                timeframe=timeframe,
                start=start,
                end=CLOSE,
                as_of=CLOSE,
                session_tz=MARKET_TZ,
            )
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=5432)
    parser.add_argument("--database", default="wiel_demo")
    parser.add_argument("--user", default="postgres")
    args = parser.parse_args()
    if not args.database.startswith("wiel_demo"):
        parser.error("Elegí una base local de demostración con prefijo wiel_demo.")
    try:
        with psycopg.connect(
            host="127.0.0.1",
            hostaddr="127.0.0.1",
            port=args.port,
            dbname=args.database,
            user=args.user,
            connect_timeout=5,
        ) as conn:
            counts = load_demo(conn)
    except (ValueError, psycopg.Error) as error:
        parser.exit(1, f"No se pudo cargar la demo local: {error}\n")
    print(f"[DATOS SINTÉTICOS] {SYMBOL} BCBA {SESSION} · snapshots procesados {counts}")


if __name__ == "__main__":
    main()
