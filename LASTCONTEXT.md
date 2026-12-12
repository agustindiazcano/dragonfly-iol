# LASTCONTEXT

## OAuth2 de IOL API v2

Se implementó el conector con sandbox por defecto y renovación anticipada. Queda pendiente validar la autenticación con una cuenta de sandbox.

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Se implementó `backend/app/quant/activity.py` como módulo puro (solo biblioteca estándar de Python, sin `__init__.py` compartidos) con el cálculo determinístico de **RVOL** diario e intradiario separado por franja horaria, **ADR%** en puntos porcentuales (diario e intradiario sobre sesiones previas completas) y el filtro de actividad para daytrading (`RVOL >= 1.3`, `ADR% >= 4 × comisión ida y vuelta`).

## Decisiones (módulo quant `activity.py`)
- Sin dependencias externas ni acceso a red/DB; opera sobre secuencias o velas OHLCV (incluyendo `Decimal` y objetos como `CandleRow`).
- RVOL excluye estrictamente la vela actual y datos futuros del promedio histórico; en velas intradiarias separa por franja horaria (`(hora, minuto)` o `bucket_minutes`) sobre sesiones previas, con soporte opcional de `session_tz` para cambios DST.
- ADR% sigue `(1/n) * sum((High - Low) / Low) * 100` en puntos porcentuales (`contracts.py` / `schema.sql`); en velas intradiarias agrega sesiones completadas estrictamente previas para evitar sesgo de futuro.
- Manejo explícito de calentamiento (`None`), volumen cero, `low <= 0`, cierre cero (`close <= 0`) y valores faltantes o no finitos.
- Validado manualmente con `python -B -m doctest` y ejecución directa en Python (sin archivos de tests).

## Próximos pasos (quant)
Completar los módulos quant restantes, el warm start (tarea #7) y las reglas horarias completas de daytrading (tarea #12), además de continuar con los pendientes de `PENDING.md`.

## Contexto previo reciente
Se agregó **Cuenta IOL** a la terminal de Balta. Muestra posiciones, efectivo disponible T0 y valor total para Argentina y Estados Unidos, con actualización manual.

## Decisiones
- FastAPI consulta `get_portfolio` en el MCP oficial de IOL. Next.js presenta los datos mediante una ruta local del servidor.
- El botón Vincular IOL inicia OAuth desde la terminal local. Elegir Solo lectura en IOL. Los tokens se guardan en el backend local.
- Se verificaron TypeScript, la redirección OAuth y los modelos con respuestas reales de ambas carteras obtenidas desde Codex.
- La cuenta IOL se muestra en una pestaña separada de las posiciones de simulación.

## Próximos pasos
Completar el consentimiento OAuth y verificar la consulta de cartera con la cuenta de demo. Continuar con las tareas pendientes en `PENDING.md`.
## Contexto de integraciones previas
Se implementaron los seis contratos Pydantic v2 de C1 en `backend/app/schemas/contracts.py`. El snapshot admite métricas nulas durante el calentamiento y distingue los timeframes. El siguiente paso es integrar los contratos con el stack y el motor quant.

La tarea 7 incorporó EMA, MACD, DEA, histograma y bandas de Bollinger con BBW en `backend/app/quant/trend.py`. El módulo usa Python estándar, inicializa EMA mediante SMA, calcula Bollinger con desvío poblacional y reinicia el calentamiento ante datos faltantes o no finitos. Quedan pendientes el warm start de 180 días, RVOL, ADR%, ADX/+DI/-DI y Choppiness.

## Decisiones
- Stack: Next.js + TS (front), FastAPI (back), PostgreSQL con persistencia OHLCV mediante psycopg 3, MCP de InvertirOnline.
- Deploy en Google Cloud con Terraform y GitHub Actions.
- Trading autónomo en el backend; arrancar en simulación.
- WebSocket de IOL sin documentación oficial: confirmar antes de usarlo.
- PostgreSQL: esquema de las siete tablas en `backend/db/schema.sql` con defaults de daytrading y pesos del score. Las instantáneas conservan un registro por símbolo, temporalidad y fecha. Próximo paso: aplicar el esquema en el stack e iniciar la ingesta.
- Paper trading y `dry_run` por defecto; live solo con toggle explícito.
- Sin tests por falta de tiempo.
- La tarea 6 agregó los adaptadores de respaldo de Yahoo Finance, Binance y FRED y el calendario FOMC de 2025 a 2027. El warm start de la tarea 7 puede consumir las velas normalizadas en UTC.
- Commits atómicos por tarea, una rama por tarea y PR a `main`.

## Próximos pasos
C3 quedó lista con seis ejemplos JSON ficticios en `backend/mocks/`, validados contra los contratos del PR #5. Resolver los pendientes bloqueantes de `PENDING.md` y usar los ejemplos mientras el warm start y la integración con datos reales llegan al Sync Point 1.
