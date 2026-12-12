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
- Commits atómicos por tarea, una rama por tarea y PR a `main`.

## Próximos pasos
C3 quedó lista con seis ejemplos JSON ficticios en `backend/mocks/`, validados contra los contratos del PR #5. Resolver los pendientes bloqueantes de `PENDING.md` y usar los ejemplos mientras el warm start y la integración con datos reales llegan al Sync Point 1.
