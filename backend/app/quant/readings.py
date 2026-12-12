"""Lecturas históricas para HTTP y MCP, sin recalcular ni activar seguimiento."""

from datetime import UTC, date, datetime, time
from typing import Annotated, Any

from app.schemas.contracts import IndicatorSnapshot, NonNegative, Symbol, Timeframe
from psycopg import Connection
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Identifier = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_upper=True,
        min_length=1,
        max_length=64,
        pattern=r"^[^\x00]+$",
    ),
]


class HistoryQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    before: date = Field(
        default_factory=lambda: datetime.now(UTC).date(),
        description="Fecha UTC excluida. Por defecto hoy. Solo sesiones anteriores.",
    )

    @field_validator("before")
    @classmethod
    def closed_sessions(cls, value: date) -> date:
        if value > datetime.now(UTC).date():
            raise ValueError("before no puede ser posterior a hoy en UTC")
        return value


class IndicatorQuery(HistoryQuery):
    symbol: Identifier
    timeframe: Timeframe = "1d"
    limit: int = Field(default=1, ge=1, le=500)


class RankingQuery(HistoryQuery):
    market: Identifier
    window_days: int = Field(default=30, ge=1, le=2147483647)
    top_n: int = Field(default=10, ge=1, le=20)


class VolumeRank(BaseModel):
    ranking_date: date
    market: str
    window_days: int
    rank: int
    symbol: Symbol
    total_volume: NonNegative
    avg_daily_volume: NonNegative


def read_indicators(
    conn: Connection[Any], query: IndicatorQuery
) -> list[IndicatorSnapshot]:
    """Devuelve primero el snapshot más reciente disponible al inicio de la fecha UTC."""
    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            SELECT symbol, timeframe, timestamp, macd, dea, macd_hist, bb_upper,
                   bb_mid, bb_lower, bb_width, rvol, adr_pct, adx, plus_di,
                   minus_di, chop_index, beta_spx, beta_us_rates, beta_btc,
                   r2_spx, r2_us_rates, r2_btc, regime
            FROM indicators_snapshot
            WHERE symbol = %s AND timeframe = %s AND timestamp < %s
            ORDER BY timestamp DESC
            LIMIT %s
            """,
            (
                query.symbol,
                query.timeframe,
                datetime.combine(query.before, time.min, UTC),
                query.limit,
            ),
        )
        snapshots = []
        for row in cursor:
            row["timestamp"] = row["timestamp"].astimezone(UTC)
            snapshots.append(IndicatorSnapshot.model_validate(row))
        return snapshots


def read_rankings(conn: Connection[Any], query: RankingQuery) -> list[VolumeRank]:
    """Selecciona una sola fecha por mercado y ventana, aunque haya menos de N filas."""
    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            SELECT ranking_date, market, window_days, rank, symbol, total_volume, avg_daily_volume
            FROM volume_rankings
            WHERE market = %(market)s AND window_days = %(window_days)s
              AND ranking_date = (
                  SELECT max(ranking_date) FROM volume_rankings
                  WHERE market = %(market)s AND window_days = %(window_days)s
                    AND ranking_date < %(before)s
              )
            ORDER BY rank
            LIMIT %(top_n)s
            """,
            query.model_dump(),
        )
        return [VolumeRank.model_validate(row) for row in cursor]
