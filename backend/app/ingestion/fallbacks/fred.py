"""Observaciones de tasas de FRED mediante su descarga pública de CSV."""

import csv
from datetime import date
from io import StringIO

import httpx

from .models import RateObservation, RateSeries


class FredFallback:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def observations(
        self, series_id: RateSeries, start: date, end: date
    ) -> list[RateObservation]:
        """Devuelve datos en [start, end] en porcentaje y con su frecuencia original."""
        if start > end:
            raise ValueError("start debe ser anterior o igual a end")

        response = await self.client.get(
            "https://fred.stlouisfed.org/graph/fredgraph.csv",
            params={"id": series_id, "cosd": start.isoformat(), "coed": end.isoformat()},
        )
        response.raise_for_status()
        rows = csv.DictReader(StringIO(response.text.lstrip("\ufeff")))
        if rows.fieldnames != ["observation_date", series_id]:
            raise ValueError(f"FRED devolvió un CSV inesperado para {series_id}")

        observations: list[RateObservation] = []
        for row in rows:
            observed_on = date.fromisoformat(row["observation_date"])
            value = row[series_id].strip()
            if start <= observed_on <= end and value not in {"", "."}:
                observations.append(
                    RateObservation(series_id=series_id, date=observed_on, value_pct=value)
                )
        return observations
