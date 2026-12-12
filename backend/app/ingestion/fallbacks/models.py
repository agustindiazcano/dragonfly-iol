"""Modelos de datos de los proveedores de respaldo."""

from datetime import UTC, date, datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, FiniteFloat, NonNegativeFloat


Timeframe = Literal["5m", "15m", "1h", "1d"]
RateSeries = Literal["FEDFUNDS", "DGS10"]


class Candle(BaseModel):
    symbol: str
    timeframe: Timeframe
    timestamp: AwareDatetime
    open: FiniteFloat
    high: FiniteFloat
    low: FiniteFloat
    close: FiniteFloat
    volume: NonNegativeFloat


class BinanceTicker(BaseModel):
    symbol: str
    timestamp: AwareDatetime
    last_price: FiniteFloat
    price_change_pct: FiniteFloat
    volume: NonNegativeFloat


class RateObservation(BaseModel):
    series_id: RateSeries
    date: date
    value_pct: FiniteFloat


class FomcMeeting(BaseModel):
    start: date
    end: date
    decision: bool = True


def validate_candle_range(start: datetime, end: datetime) -> None:
    if (
        start.utcoffset() is None
        or end.utcoffset() is None
        or start.astimezone(UTC) >= end.astimezone(UTC)
    ):
        raise ValueError("Se requieren dos fechas con zona horaria y start anterior a end")
