from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from psycopg import Connection
from psycopg.rows import class_row


@dataclass(frozen=True, slots=True)
class CandleRow:
    symbol: str
    timeframe: str
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal

    def __post_init__(self) -> None:
        if self.timestamp.utcoffset() is None:
            raise ValueError("El timestamp de la vela debe incluir zona horaria")
        prices_and_volume = (self.open, self.high, self.low, self.close, self.volume)
        if not all(value.is_finite() for value in prices_and_volume):
            raise ValueError("Los precios y el volumen deben ser finitos")


def upsert_candles(connection: Connection[Any], candles: Iterable[CandleRow]) -> None:
    """Persiste el lote de forma atómica, con prioridad para la última vela de cada clave."""
    values = (
        (
            candle.symbol,
            candle.timeframe,
            candle.timestamp,
            candle.open,
            candle.high,
            candle.low,
            candle.close,
            candle.volume,
        )
        for candle in candles
    )
    with connection.transaction(), connection.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO ohlcv_candles (symbol, timeframe, timestamp, open, high, low, close, volume)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (symbol, timeframe, timestamp) DO UPDATE
            SET open = EXCLUDED.open,
                high = EXCLUDED.high,
                low = EXCLUDED.low,
                close = EXCLUDED.close,
                volume = EXCLUDED.volume
            """,
            values,
        )


def read_candles(
    connection: Connection[Any],
    symbol: str,
    timeframe: str,
    start: datetime,
    end: datetime,
) -> list[CandleRow]:
    """Lee las velas del intervalo [start, end) en orden ascendente."""
    if start.utcoffset() is None or end.utcoffset() is None:
        raise ValueError("Los límites del rango deben incluir zona horaria")
    if start.astimezone(UTC) > end.astimezone(UTC):
        raise ValueError("El inicio del rango debe ser anterior o igual al fin")

    with connection.cursor(row_factory=class_row(CandleRow)) as cursor:
        cursor.execute(
            """
            SELECT symbol, timeframe, timestamp, open, high, low, close, volume
            FROM ohlcv_candles
            WHERE symbol = %s AND timeframe = %s AND timestamp >= %s AND timestamp < %s
            ORDER BY timestamp
            """,
            (symbol, timeframe, start, end),
        )
        return cursor.fetchall()
