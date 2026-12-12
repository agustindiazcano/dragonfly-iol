# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Se implementó el módulo puro de indicadores de tendencia y volatilidad en [`backend/app/quant/trend.py`](backend/app/quant/trend.py) (rama `feat/quant-trend`) usando únicamente Python estándar. Incluye `compute_ema`, `compute_macd` (MACD, DEA e histograma), `compute_bollinger` (media, superior, inferior y `bb_width`/BBW), `compute_bbw` y `compute_trend_indicators`, con documentación completa en español y validación manual por CLI (`python -c`) cubriendo doctests, casos normales contra referencia independiente, calentamiento, series cortas, `None`/`NaN`/infinitos/no numéricos, volatilidad cero y causalidad estricta (sin look-ahead bias). Se dejó la tarea 7 de `PENDING.md` abierta indicando el avance parcial de `trend.py`.

## Decisiones
- Stack: Next.js + TS (front), FastAPI (back), MCP de InvertirOnline.
- Deploy en Google Cloud con Terraform y GitHub Actions.
- Trading autónomo en el backend; arrancar en simulación.
- WebSocket de IOL sin documentación oficial: confirmar antes de usarlo.
- PostgreSQL, yfinance y Binance como fallbacks, doble MCP (oficial de IOL + FastMCP propio).
- Paper trading y `dry_run` por defecto; live solo con toggle explícito.
- Sin tests por falta de tiempo.
- Commits atómicos por tarea, una rama por tarea y PR a `main`.
- `backend/app/quant/trend.py` sin dependencias externas ni `__init__.py` compartidos (namespace packages de Python 3.12).
- Semilla `SMA(n)` para `EMA`, desvío poblacional (`ddof=0`) para Bandas de Bollinger, `bb_width` en puntos porcentuales (`((bb_upper - bb_lower) / bb_mid) * 100` cuando `bb_mid > 0`), y reinicio de ventana/calentamiento ante valores faltantes o no finitos (sin interpolar ni usar datos futuros).

## Próximos pasos
Ver `PENDING.md` (empezar por los ítems 🔴 y completar el resto de la tarea 7: RVOL, ADR%, ADX/+DI/-DI, Choppiness y warm start de 180 días).
