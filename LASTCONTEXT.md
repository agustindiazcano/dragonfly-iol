# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Se agregó la Parte II de `PLANIFICACION.md` (fuentes y fallbacks, arquitectura con PostgreSQL y doble MCP, indicadores y betas, score ponderado, daytrading, backtest, estrategias quant y roadmap sin tests) y se cargaron todas las tareas en `PENDING.md`. Se sumó la Parte III con el reparto de roles entre Persona A (Data/Quant) y Persona B (API/MCP/UI), el contrato inicial, los Sync Points y las reglas de coordinación.

## Decisiones
- Stack: Next.js + TS (front), FastAPI (back), MCP de InvertirOnline.
- Deploy en Google Cloud con Terraform y GitHub Actions.
- Trading autónomo en el backend; arrancar en simulación.
- WebSocket de IOL sin documentación oficial: confirmar antes de usarlo.
- PostgreSQL, yfinance y Binance como fallbacks, doble MCP (oficial de IOL + FastMCP propio).
- Paper trading y `dry_run` por defecto; live solo con toggle explícito.
- Sin tests por falta de tiempo.
- La tarea 6 agregó los adaptadores de respaldo de Yahoo Finance, Binance y FRED y el calendario FOMC de 2025 a 2027. El warm start de la tarea 7 puede consumir las velas normalizadas en UTC.
- Commits atómicos por tarea, una rama por tarea y PR a `main`.

## Próximos pasos
Ver `PENDING.md` (empezar por los ítems 🔴).
