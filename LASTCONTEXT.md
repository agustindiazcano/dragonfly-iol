# LASTCONTEXT

## OAuth2 de IOL API v2

Se implementó el conector con sandbox por defecto y renovación anticipada. Queda pendiente validar la autenticación con una cuenta de sandbox.

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Se implementó el módulo puro de cálculo quant [`backend/app/quant/betas.py`](backend/app/quant/betas.py) (avance parcial de la tarea 8 de `PENDING.md`, rama `feat/quant-betas`), usando solo la biblioteca estándar de Python y sin crear archivos `__init__.py` compartidos. Incluye cálculo de beta, correlación de Pearson y R² móviles (ventana default 60) contra `^TNX`, `^GSPC`, `BTCUSDT` y benchmarks genéricos.

## Contexto de integraciones previas
- Se agregó **Cuenta IOL** a la terminal de Balta (posiciones, efectivo disponible T0 y valor total para Argentina y EE. UU.; consulta `get_portfolio` vía MCP oficial de IOL desde FastAPI y OAuth de solo lectura).
- Se implementaron los seis contratos Pydantic v2 de C1 en `backend/app/schemas/contracts.py`, los mocks en `backend/mocks/`, el esquema SQL (`backend/db/schema.sql`), persistencia OHLCV y adaptadores de fallback.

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
- `backend/app/quant/betas.py`: alineación por intersección exacta de fechas disponibles (sin forward-fill ni interpolación) antes de calcular retornos sobre precios o sobre retornos ya alineados; variación de `^TNX` en puntos básicos (`percent` por defecto para convención `yfinance ^TNX` / FRED `DGS10`, configurable a `tnx_index`/`decimal`/`bps`); exclusión de valores no finitos sin rellenar; `None` durante calentamiento (`< window`) y varianza cero del benchmark (`beta=0.0` con `correlation=None` y `r2=None` cuando solo el activo tiene varianza cero); sin recomendaciones (quedan para la tarea 14).

## Próximos pasos
- C3 quedó lista con seis ejemplos JSON ficticios en `backend/mocks/`, validados contra los contratos del PR #5, mientras se completan los pendientes bloqueantes de `PENDING.md` y el warm start (tarea 7).
- Integrar `backend/app/quant/betas.py` con la ingesta/warm-start y `indicators_snapshot` para cerrar la tarea 8.
- Implementar las reglas de recomendación por beta en la tarea 14.
