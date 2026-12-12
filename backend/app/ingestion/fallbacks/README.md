# Fuentes de respaldo

Instalar desde la raíz con `python -m pip install -r backend/requirements-fallbacks.txt`. Los módulos se importan como `app.ingestion.fallbacks` desde `backend/`. Binance y FRED reciben un `httpx.AsyncClient` que administra el llamador.

- `yahoo.YFinanceFallback.candles(symbol, timeframe, start, end)` consulta acciones de EE. UU., los benchmarks `^GSPC`, `^IXIC` y `^TNX`, y los futuros de commodities definidos en `COMMODITIES`. Conserva los precios sin ajustar y la fecha de sesión de Yahoo en UTC. Yahoo limita el histórico intradiario y puede incluir la vela abierta.
- `yahoo.YFinanceFallback.earnings_dates(symbol)` devuelve en UTC las fechas históricas y estimadas que publica Yahoo. El proveedor puede revisar las fechas estimadas.
- `binance.BinanceFallback.candles("BTCUSDT", timeframe, start, end)` trae velas cerradas y pagina el histórico. `ticker_24h()` devuelve precio, variación porcentual y volumen base para la ventana móvil de 24 horas.
- `fred.FredFallback.observations(series_id, start, end)` consulta el CSV público sin clave y devuelve las observaciones no faltantes para fechas inclusivas. `FEDFUNDS` es mensual y `DGS10` es diaria. Los valores se expresan en porcentaje.
- `fomc.fomc_meetings(start, end)` filtra las reuniones programadas de 2025 a 2027 que se solapan con fechas inclusivas. Para el calendario de decisiones se usa el último día de cada reunión con `decision=True`. La reunión estratégica de octubre de 2027 viene marcada con `decision=False`. El calendario se revisa cuando la Fed anuncia fechas nuevas. [Calendario oficial de la Reserva Federal](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm), [revisión de 2027](https://www.federalreserve.gov/newsevents/pressreleases/monetary20261112a.htm).

Ambos adaptadores de velas usan `5m`, `15m`, `1h` y `1d` y toman un intervalo `[start, end)` de fechas con zona horaria. Devuelven velas ordenadas por `timestamp` en UTC. Los valores de `^TNX` se conservan en la escala porcentual de Yahoo. Una diferencia de 0,01 puntos porcentuales equivale a un punto básico.
