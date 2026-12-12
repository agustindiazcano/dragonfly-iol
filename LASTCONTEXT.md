# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Se creó `PLANIFICACION.md` con la arquitectura, el trading autónomo, la integración con IOL (MCP + REST + WebSocket) y la recomendación de datos para Argentina (IOL + BYMA) y USA (Alpaca).

## Decisiones
- Stack: Next.js + TS (front), FastAPI (back), MCP de InvertirOnline.
- Deploy en Google Cloud con Terraform y GitHub Actions.
- Trading autónomo en el backend; arrancar en simulación.
- WebSocket de IOL sin documentación oficial: confirmar antes de usarlo.
- Sin tests por falta de tiempo.
- Commits atómicos por tarea, una rama por tarea y PR a `main`.

## Próximos pasos
Ver `PENDING.md` (empezar por los ítems 🔴).
