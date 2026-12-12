"""Carga local de velas históricas en PostgreSQL."""

import argparse
import asyncio
import os
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal

import httpx
import psycopg

from .candles import CandleRow, upsert_candles
from .fallbacks.binance import BinanceFallback
from .fallbacks.models import Timeframe, validate_candle_range
from .fallbacks.yahoo import YFinanceFallback


Source = Literal["yahoo", "binance"]
INTERVALS: dict[Timeframe, timedelta] = {
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "1h": timedelta(hours=1),
    "1d": timedelta(days=1),
}
YAHOO_LOOKBACK = {"5m": 60, "15m": 60, "1h": 730}


@dataclass(frozen=True)
class Asset:
    source: Source
    symbol: str
    market: str
    asset_type: str


BENCHMARKS = (
    Asset("yahoo", "^TNX", "US", "index"),
    Asset("yahoo", "^GSPC", "US", "index"),
    Asset("binance", "BTCUSDT", "BINANCE", "crypto"),
)


def parse_timestamp(value: str) -> datetime:
    try:
        timestamp = datetime.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Usá una fecha ISO 8601 con hora y zona") from exc
    if timestamp.utcoffset() is None:
        raise argparse.ArgumentTypeError("La fecha requiere una zona horaria (Z o ±HH:MM)")
    return timestamp.astimezone(UTC)


async def download(
    client: httpx.AsyncClient,
    asset: Asset,
    timeframe: Timeframe,
    start: datetime,
    end: datetime,
    as_of: datetime,
) -> list[CandleRow]:
    adapter = YFinanceFallback() if asset.source == "yahoo" else BinanceFallback(client)
    candles = await adapter.candles(asset.symbol, timeframe, start, end)
    duration = INTERVALS[timeframe]
    if asset.source == "yahoo" and timeframe == "1d":
        # Yahoo fecha las velas diarias a la medianoche de la sesión. Una
        # espera de 25 horas también cubre el día del cambio de hora.
        duration = timedelta(hours=25)

    return [
        CandleRow(
            symbol=asset.symbol,
            timeframe=timeframe,
            timestamp=candle.timestamp.astimezone(UTC),
            open=Decimal(str(candle.open)),
            high=Decimal(str(candle.high)),
            low=Decimal(str(candle.low)),
            close=Decimal(str(candle.close)),
            volume=Decimal(str(candle.volume)),
        )
        for candle in candles
        if start <= candle.timestamp < end and candle.timestamp + duration <= as_of
    ]


def persist(database_url: str, asset: Asset, rows: list[CandleRow]) -> None:
    with psycopg.connect(database_url, connect_timeout=5) as connection:
        connection.execute(
            """
            INSERT INTO assets (symbol, market, asset_type)
            VALUES (%s, %s, %s)
            ON CONFLICT (symbol) DO NOTHING
            """,
            (asset.symbol, asset.market, asset.asset_type),
        )
        upsert_candles(connection, rows)


async def run(
    assets: tuple[Asset, ...],
    timeframe: Timeframe,
    start: datetime,
    end: datetime,
    as_of: datetime,
    database_url: str | None,
) -> int:
    print(f"Rango UTC: [{start.isoformat()}, {end.isoformat()})")
    failed = False
    async with httpx.AsyncClient() as client:
        for asset in assets:
            label = f"{asset.source} {asset.symbol} {timeframe}"
            try:
                rows = await download(client, asset, timeframe, start, end, as_of)
            except Exception as exc:
                print(f"{label}: error de descarga: {exc}", file=sys.stderr)
                failed = True
                continue

            if not rows:
                print(f"{label}: 0 velas cerradas en el rango")
                continue
            if database_url is not None:
                try:
                    persist(database_url, asset, rows)
                except psycopg.Error as exc:
                    reason = f" (SQLSTATE {exc.sqlstate})" if exc.sqlstate else ""
                    print(f"{label}: error de PostgreSQL{reason}", file=sys.stderr)
                    failed = True
                    continue

            status = "disponibles para cargar (--dry-run)" if database_url is None else "cargadas"
            print(f"{label}: {len(rows)} velas {status}")

    return int(failed)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    targets = parser.add_mutually_exclusive_group(required=True)
    targets.add_argument("--benchmarks", action="store_true", help="Carga ^TNX, ^GSPC y BTCUSDT")
    targets.add_argument("--symbol", help="Símbolo tal como lo identifica el proveedor")
    parser.add_argument("--source", choices=("yahoo", "binance"))
    parser.add_argument("--market", help="Mercado para el alta en assets")
    parser.add_argument("--asset-type", help="Tipo de activo para el alta en assets")
    parser.add_argument("--timeframe", choices=INTERVALS, default="1d")
    parser.add_argument("--start", type=parse_timestamp, help="Inicio intradiario inclusivo (ISO 8601)")
    parser.add_argument("--end", type=parse_timestamp, help="Fin intradiario exclusivo (ISO 8601)")
    parser.add_argument("--dry-run", action="store_true", help="Descarga sin escribir en PostgreSQL")
    args = parser.parse_args()

    if args.benchmarks:
        if any(value is not None for value in (args.source, args.market, args.asset_type)):
            parser.error("--benchmarks ya define fuente, mercado y tipo de activo")
        assets = BENCHMARKS
    else:
        symbol = args.symbol.strip().upper()
        market = (args.market or "").strip()
        asset_type = (args.asset_type or "").strip()
        if not all((args.source, symbol, market, asset_type)):
            parser.error("--symbol requiere un símbolo válido, --source, --market y --asset-type")
        assets = (Asset(args.source, symbol, market, asset_type),)

    as_of = datetime.now(UTC).replace(microsecond=0)
    if args.timeframe == "1d":
        if args.start is not None or args.end is not None:
            parser.error("1d usa una ventana móvil de 180 días. Usá --start y --end para intradía.")
        start, end = as_of - timedelta(days=180), as_of
    else:
        start, end = args.start, args.end
        if start is None or end is None:
            parser.error("La carga intradiaria requiere --start y --end con zona horaria")
        try:
            validate_candle_range(start, end)
        except ValueError as exc:
            parser.error(str(exc))
        if end > as_of:
            parser.error("--end debe ser anterior o igual a la hora actual")
        if any(asset.source == "yahoo" for asset in assets):
            days = YAHOO_LOOKBACK[args.timeframe]
            if start < as_of - timedelta(days=days):
                parser.error(f"Yahoo {args.timeframe} admite rangos dentro de los últimos {days} días")

    database_url = None if args.dry_run else os.getenv("DATABASE_URL")
    if not args.dry_run and not database_url:
        parser.error("Definí DATABASE_URL para tu PostgreSQL local o usá --dry-run")

    return asyncio.run(run(assets, args.timeframe, start, end, as_of, database_url))


if __name__ == "__main__":
    sys.exit(main())
