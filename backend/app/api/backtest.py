"""Router independiente de simulación histórica, sin acceso al broker."""

import psycopg
from app.backtest.runner import InsufficientHistory, run_backtest
from app.schemas.contracts import BacktestConfig, BacktestReport
from fastapi import APIRouter, HTTPException
from pydantic import ValidationError

router = APIRouter(prefix="/backtest", tags=["backtest"])


@router.post("/run")
def simulate(config: BacktestConfig) -> BacktestReport:
    """Simula sesiones cerradas de 1d con WEIGHTED_SCORE, FIXED y sin daytrading."""
    try:
        return run_backtest(config)
    except InsufficientHistory as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    except psycopg.Error as exc:
        raise HTTPException(
            503, detail="Historial temporalmente no disponible."
        ) from exc
    except (ValidationError, ArithmeticError) as exc:
        raise HTTPException(
            422, detail="Datos históricos o parámetros fuera de rango."
        ) from exc
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
