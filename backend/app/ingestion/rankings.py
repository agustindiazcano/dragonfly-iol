"""Calcula y persiste el ranking diario de volumen en PostgreSQL."""

import argparse
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
import json
from typing import Any

import psycopg
from psycopg.rows import dict_row

from app.quant.volume import (
    ALL_MARKETS,
    DAILY_TIMEFRAME,
    DEFAULT_TOP_N,
    DEFAULT_WINDOW_DAYS,
    EXTENDED_TOP_N,
    VolumeRankingResult,
    compute_volume_ranking,
)


@dataclass(frozen=True, slots=True)
class PersistedVolumeRanking:
    ranking: VolumeRankingResult
    newly_tracked: tuple[str, ...]


def refresh_volume_ranking(
    connection: psycopg.Connection[Any],
    *,
    market: str,
    cutoff_date: date,
    top_n: int = DEFAULT_TOP_N,
    window_days: int = DEFAULT_WINDOW_DAYS,
) -> PersistedVolumeRanking:
    """Reemplaza un ranking por mercado y da de alta sus activos en la misma transacción."""
    market = market.strip().upper()
    if not market or market == ALL_MARKETS:
        raise ValueError("Indicá un mercado específico")
    if type(top_n) is not int or top_n not in (DEFAULT_TOP_N, EXTENDED_TOP_N):
        raise ValueError("top_n debe ser 10 o 20")
    if type(window_days) is not int or not 1 <= window_days <= 2_147_483_647:
        raise ValueError("window_days debe ser un entero positivo válido para PostgreSQL")
    if not isinstance(cutoff_date, date) or isinstance(cutoff_date, datetime):
        raise ValueError("cutoff_date debe ser una fecha de calendario")
    try:
        start = datetime.combine(cutoff_date - timedelta(days=window_days - 1), time.min, UTC)
        end = datetime.combine(cutoff_date + timedelta(days=1), time.min, UTC)
    except OverflowError as error:
        raise ValueError("La ventana y el corte deben estar dentro del rango de fechas") from error

    with connection.transaction(), connection.cursor(row_factory=dict_row) as cursor:
        # Serializa recálculos del mercado, incluso cuando aún no hay filas de ranking.
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
            (f"wiel.volume_rankings:{market}",),
        )
        cursor.execute(
            """
            SELECT c.symbol, c.timeframe, c.timestamp, c.open, c.high, c.low, c.close,
                   c.volume, a.is_tracked
            FROM assets AS a
            JOIN ohlcv_candles AS c ON c.symbol = a.symbol
            WHERE upper(btrim(a.market)) = %s AND c.timeframe = %s
              AND lower(btrim(a.asset_type)) <> 'index'
              AND c.timestamp >= %s AND c.timestamp < %s
            """,
            (market, DAILY_TIMEFRAME, start, end),
        )
        candles = cursor.fetchall()
        stored_symbols: dict[str, str] = {}
        tracked_symbols: set[str] = set()
        for candle in candles:
            symbol = candle["symbol"]
            normalized_symbol = symbol.strip().upper()
            if stored_symbols.setdefault(normalized_symbol, symbol) != symbol:
                raise ValueError(f"Hay activos con el mismo símbolo normalizado: {normalized_symbol}")
            if candle["is_tracked"]:
                tracked_symbols.add(symbol)

        ranking = compute_volume_ranking(
            candles,
            market=market,
            cutoff_date=cutoff_date,
            top_n=top_n,
            window_days=window_days,
            tracked_symbols=tracked_symbols,
            session_tz=UTC,
        )
        # Se reemplaza el conjunto para admitir intercambios de posiciones y reducciones del Top N.
        cursor.execute(
            """
            DELETE FROM volume_rankings
            WHERE market = %s AND window_days = %s AND ranking_date = %s
            """,
            (market, window_days, cutoff_date),
        )
        cursor.executemany(
            """
            INSERT INTO volume_rankings
                (market, window_days, ranking_date, rank, symbol, total_volume, avg_daily_volume)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                (
                    market,
                    window_days,
                    cutoff_date,
                    entry.rank,
                    stored_symbols[entry.symbol],
                    entry.total_volume,
                    entry.avg_daily_volume,
                )
                for entry in ranking.entries
            ),
        )
        candidates = {stored_symbols[symbol]: symbol for symbol in ranking.tracking_candidates}
        cursor.execute(
            """
            UPDATE assets
            SET is_tracked = true
            WHERE symbol = ANY(%s::text[]) AND NOT is_tracked
            RETURNING symbol
            """,
            (list(candidates),),
        )
        changed = {candidates[row["symbol"]] for row in cursor}
        newly_tracked = tuple(symbol for symbol in ranking.tracking_candidates if symbol in changed)

    return PersistedVolumeRanking(ranking=ranking, newly_tracked=newly_tracked)


def main() -> None:
    parser = argparse.ArgumentParser(description="Actualiza el ranking de volumen en PostgreSQL local.")
    parser.add_argument("--market", required=True, help="Mercado de los activos, por ejemplo BCBA")
    parser.add_argument("--cutoff-date", type=date.fromisoformat, required=True, help="Fecha de corte AAAA-MM-DD")
    parser.add_argument("--top-n", type=int, choices=(DEFAULT_TOP_N, EXTENDED_TOP_N), default=DEFAULT_TOP_N)
    parser.add_argument("--window-days", type=int, default=DEFAULT_WINDOW_DAYS)
    args = parser.parse_args()

    try:
        with psycopg.connect(host="127.0.0.1", hostaddr="127.0.0.1", connect_timeout=5) as connection:
            result = refresh_volume_ranking(
                connection,
                market=args.market,
                cutoff_date=args.cutoff_date,
                top_n=args.top_n,
                window_days=args.window_days,
            )
    except (ValueError, psycopg.Error) as error:
        parser.exit(1, f"Error al actualizar el ranking: {error}\n")
    print(json.dumps(asdict(result), default=date.isoformat, ensure_ascii=False))


if __name__ == "__main__":
    main()
