# LASTCONTEXT

## OAuth2 de IOL API v2

Se implementó el conector con sandbox por defecto y renovación anticipada. Queda pendiente validar la autenticación con una cuenta de sandbox.

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Se implementaron los seis contratos Pydantic v2 de C1 en `backend/app/schemas/contracts.py`. El snapshot admite métricas nulas durante el calentamiento y distingue los timeframes. El siguiente paso es integrar los contratos con el stack y el motor quant.

## Decisiones
- Stack: Next.js + TS (front), FastAPI (back), MCP de InvertirOnline.
- Deploy en Google Cloud con Terraform y GitHub Actions.
- Trading autónomo en el backend; arrancar en simulación.
- WebSocket de IOL sin documentación oficial: confirmar antes de usarlo.
- PostgreSQL: esquema de las siete tablas en `backend/db/schema.sql` con defaults de daytrading y pesos del score. Las instantáneas conservan un registro por símbolo, temporalidad y fecha. Próximo paso: aplicar el esquema en el stack e iniciar la ingesta.
- Paper trading y `dry_run` por defecto; live solo con toggle explícito.
- Sin tests por falta de tiempo.
- Commits atómicos por tarea, una rama por tarea y PR a `main`.

## Próximos pasos
Ver `PENDING.md` (empezar por los ítems 🔴).
