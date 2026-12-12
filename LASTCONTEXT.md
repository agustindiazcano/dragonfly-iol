# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Merge de `origin/main` (que sumó `PLANIFICACION.md` Parte II y III) con la implementación de la app **Wield** en `frontend/` (Next.js 16 + TypeScript + Tailwind CSS, estética macOS Sequoia / Liquid Glass, datos reales en vivo Merval / Bolsa USA / ETF / Opciones, `/trading-system` con RSI, MACD/DEA, Bollinger, VWAP, ATR, EMA 9/21 y Trading Bot, más minimización real al Dock).

## Decisiones
- Stack: Next.js + TS (front), FastAPI (back), MCP de InvertirOnline.
- Deploy en Google Cloud con Terraform y GitHub Actions.
- Trading autónomo en el backend; arrancar en simulación.
- PostgreSQL, yfinance y Binance como fallbacks, doble MCP (oficial de IOL + FastMCP propio).
- Paper trading y `dry_run` por defecto; live solo con toggle explícito.
- Sin tests por falta de tiempo.
- Commits atómicos por tarea, una rama por tarea y PR a `main`.

## Próximos pasos
Ver `PENDING.md` (continuar con `backend/` FastAPI, esquema SQL y conector OAuth2 IOL).
