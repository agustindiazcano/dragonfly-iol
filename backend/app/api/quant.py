"""Router independiente de consultas cuantitativas históricas."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any

import psycopg
from app.db import get_connection
from app.quant.readings import (
    IndicatorQuery,
    RankingQuery,
    VolumeRank,
    read_indicators,
    read_rankings,
)
from app.schemas.contracts import IndicatorSnapshot
from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix="/quant", tags=["Quant"])


@contextmanager
def _connection() -> Iterator[psycopg.Connection[Any]]:
    try:
        with get_connection() as conn:
            conn.read_only = True
            yield conn
    except psycopg.Error as exc:
        raise HTTPException(
            status_code=503, detail="No se pudieron consultar los datos quant"
        ) from exc


@router.get("/indicators", summary="Indicadores históricos de un activo")
def indicators(query: Annotated[IndicatorQuery, Query()]) -> list[IndicatorSnapshot]:
    with _connection() as conn:
        return read_indicators(conn, query)


@router.get("/rankings", summary="Último ranking de volumen anterior al corte UTC")
def rankings(query: Annotated[RankingQuery, Query()]) -> list[VolumeRank]:
    with _connection() as conn:
        return read_rankings(conn, query)
