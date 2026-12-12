# LASTCONTEXT

## OAuth2 de IOL API v2

Se implementó el conector con sandbox por defecto y renovación anticipada. Queda pendiente validar la autenticación con una cuenta de sandbox.

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Se agregó **Cuenta IOL** a la terminal de Balta. Muestra posiciones, efectivo disponible T0 y valor total para Argentina y Estados Unidos, con actualización manual.

La tarea 7 incorporó ADX, +DI, -DI y Choppiness Index con suavizado de Wilder en `backend/app/quant/direction.py`.

La tarea 10 incorporó la clasificación de mercado lateral y la evaluación de costos en `backend/app/quant/regime.py`. Antes de pasarlos a regime, dividir por 100 los valores en puntos porcentuales de `trend.bb_width` (incluidos historial y umbrales BBW) y `activity.adr_pct`: regime usa fracciones decimales. Mapear `INDETERMINATE` al régimen nulo del snapshot.

La tarea 9 incorporó el ranking Top 10/20 y los candidatos a tracking en `backend/app/quant/volume.py`. Quedan pendientes la persistencia del ranking y el alta en la base de datos.

La tarea 8 incorporó beta, correlación y R² móviles en `backend/app/quant/betas.py` para tasas de EE. UU., S&P 500 y BTC. Queda pendiente integrarlos al warm start.

Las tareas 7 y 12 avanzaron con el cálculo de RVOL diario e intradiario, ADR% y el filtro de actividad para daytrading en `backend/app/quant/activity.py`.

## Decisiones
- FastAPI consulta `get_portfolio` en el MCP oficial de IOL. Next.js presenta los datos mediante una ruta local del servidor.
- El botón Vincular IOL inicia OAuth desde la terminal local. Elegir Solo lectura en IOL. Los tokens se guardan en el backend local.
- Se verificaron TypeScript, la redirección OAuth y los modelos con respuestas reales de ambas carteras obtenidas desde Codex.
- La cuenta IOL se muestra en una pestaña separada de las posiciones de simulación.

## Próximos pasos
Completar el consentimiento OAuth y verificar la consulta de cartera con la cuenta de demo. Continuar con las tareas pendientes en `PENDING.md`.
## Contexto de integraciones previas
Se implementaron los seis contratos Pydantic v2 de C1 en `backend/app/schemas/contracts.py`. El snapshot admite métricas nulas durante el calentamiento y distingue los timeframes. El siguiente paso es integrar los contratos con el stack y el motor quant.

La tarea 7 incorporó EMA, MACD, DEA, histograma y bandas de Bollinger con BBW en `backend/app/quant/trend.py`. El módulo usa Python estándar, inicializa EMA mediante SMA, calcula Bollinger con desvío poblacional y reinicia el calentamiento ante datos faltantes o no finitos. Quedan pendientes la carga histórica de 180 días y la integración de los indicadores con la base.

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
