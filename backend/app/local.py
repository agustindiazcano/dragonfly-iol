"""Entrada de Uvicorn para la terminal y los históricos en el equipo local."""

import os

from app.main import app

if not os.getenv("K_SERVICE"):
    from app.api.backtest import router as backtest_router
    from app.api.quant import router as quant_router

    app.include_router(quant_router)
    app.include_router(backtest_router)
