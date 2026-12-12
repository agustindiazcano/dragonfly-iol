"""Velas y calendario de resultados publicados por Yahoo Finance."""

import asyncio
from datetime import UTC, datetime

import yfinance

from .models import Candle, Timeframe, validate_candle_range


COMMODITIES = ("GC=F", "SI=F", "CL=F", "BZ=F", "NG=F", "HG=F", "ZS=F", "ZC=F")
BENCHMARKS = ("^GSPC", "^IXIC", "^TNX")
OHLCV = ["Open", "High", "Low", "Close", "Volume"]


class YFinanceFallback:
    async def candles(
        self, symbol: str, timeframe: Timeframe, start: datetime, end: datetime
    ) -> list[Candle]:
        """Devuelve las velas publicadas en [start, end) con precios sin ajustar."""
        validate_candle_range(start, end)
        return await asyncio.to_thread(
            self._candles, symbol.strip().upper(), timeframe, start, end
        )

    @staticmethod
    def _candles(
        symbol: str, timeframe: Timeframe, start: datetime, end: datetime
    ) -> list[Candle]:
        history = yfinance.Ticker(symbol).history(
            start=start,
            end=end,
            interval=timeframe,
            auto_adjust=False,
            actions=False,
            raise_errors=True,
        )
        if history.empty:
            return []

        candles: dict[datetime, Candle] = {}
        for index, open_, high, low, close, volume in (
            history.dropna(subset=OHLCV)[OHLCV].itertuples(name=None)
        ):
            timestamp = index.tz_convert(UTC).to_pydatetime()
            if start <= timestamp < end:
                candles[timestamp] = Candle(
                    symbol=symbol,
                    timeframe=timeframe,
                    timestamp=timestamp,
                    open=open_,
                    high=high,
                    low=low,
                    close=close,
                    volume=volume,
                )
        return [candles[timestamp] for timestamp in sorted(candles)]

    async def earnings_dates(self, symbol: str, limit: int = 12) -> list[datetime]:
        """Devuelve fechas en UTC de resultados publicados y estimados."""
        if limit < 1:
            raise ValueError("limit debe ser positivo")

        return await asyncio.to_thread(self._earnings_dates, symbol.strip().upper(), limit)

    @staticmethod
    def _earnings_dates(symbol: str, limit: int) -> list[datetime]:
        events = yfinance.Ticker(symbol).get_earnings_dates(limit=limit)
        if events is None or events.empty:
            return []

        dates = {timestamp.to_pydatetime() for timestamp in events.index.dropna().tz_convert(UTC)}
        return sorted(dates)[-limit:]
