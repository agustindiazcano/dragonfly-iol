"""Velas y ticker móvil de 24 horas del mercado Spot de Binance."""

from datetime import UTC, datetime

import httpx

from .models import BinanceTicker, Candle, Timeframe, validate_candle_range


class BinanceFallback:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def candles(
        self, symbol: str, timeframe: Timeframe, start: datetime, end: datetime
    ) -> list[Candle]:
        """Descarga velas cerradas en [start, end), paginadas por apertura."""
        validate_candle_range(start, end)
        symbol = symbol.strip().upper()
        cursor = _ceil_milliseconds(start)
        end_ms = _ceil_milliseconds(end)
        now_ms = _ceil_milliseconds(datetime.now(UTC))
        candles: list[Candle] = []

        while cursor < min(end_ms, now_ms):
            response = await self.client.get(
                "https://data-api.binance.vision/api/v3/klines",
                params={
                    "symbol": symbol,
                    "interval": timeframe,
                    "startTime": cursor,
                    "endTime": min(end_ms, now_ms) - 1,
                    "limit": 1000,
                },
            )
            response.raise_for_status()
            rows = response.json()
            if not rows:
                break
            for row in rows:
                opened, open_, high, low, close, volume, closed = row[:7]
                if cursor <= opened < end_ms and closed < now_ms:
                    candles.append(
                        Candle(
                            symbol=symbol,
                            timeframe=timeframe,
                            timestamp=datetime.fromtimestamp(opened / 1000, UTC),
                            open=open_,
                            high=high,
                            low=low,
                            close=close,
                            volume=volume,
                        )
                    )
            if len(rows) < 1000:
                break
            next_cursor = rows[-1][0] + 1
            if next_cursor <= cursor:
                raise ValueError("Binance devolvió una página de velas sin avance")
            cursor = next_cursor
        return candles

    async def ticker_24h(self, symbol: str = "BTCUSDT") -> BinanceTicker:
        response = await self.client.get(
            "https://data-api.binance.vision/api/v3/ticker/24hr",
            params={"symbol": symbol.strip().upper()},
        )
        response.raise_for_status()
        data = response.json()
        return BinanceTicker(
            symbol=data["symbol"],
            timestamp=datetime.fromtimestamp(data["closeTime"] / 1000, UTC),
            last_price=data["lastPrice"],
            price_change_pct=data["priceChangePercent"],
            volume=data["volume"],
        )


def _ceil_milliseconds(value: datetime) -> int:
    epoch_delta = value - datetime(1970, 1, 1, tzinfo=UTC)
    return (
        epoch_delta.days * 86_400_000
        + epoch_delta.seconds * 1000
        + (epoch_delta.microseconds + 999) // 1000
    )
