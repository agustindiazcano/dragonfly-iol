# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Se implementó el módulo puro `backend/app/quant/volume.py` para el cálculo del ranking Top 10 / Top 20 por volumen y la detección de candidatos a alta automática en tracking (avance parcial de la tarea 9; la persistencia en `volume_rankings` y la actualización real en `assets.is_tracked` siguen pendientes).

## Decisiones
- Stack: Next.js + TS (front), FastAPI (back), PostgreSQL con persistencia OHLCV mediante psycopg 3, MCP de InvertirOnline.
- Deploy en Google Cloud con Terraform y GitHub Actions.
- Trading autónomo en el backend; arrancar en simulación (`dry_run` / paper por defecto; live solo con toggle explícito).
- Sin tests por falta de tiempo; validaciones manuales con `python -c` y pruebas contra el stack/Swagger/MCP.
- Commits atómicos por tarea, una rama por tarea y PR a `main`.
- Base previa ya en `main`: esquema SQL (`backend/db/schema.sql`), contratos Pydantic (`backend/app/schemas/contracts.py`), mocks JSON (`backend/mocks/`), conector OAuth2 IOL v2, persistencia OHLCV y adaptadores de respaldo (yfinance, Binance, FRED, FOMC).
- Ranking puro por volumen (`backend/app/quant/volume.py`):
  - Solo librería estándar de Python (sin dependencias externas, DB, red ni efectos secundarios) y sin `__init__.py` compartidos (Python 3.12 namespace packages).
  - Ventana calendario cerrada de 30 días por defecto con `cutoff_date` explícita para evitar sesgo de anticipación (*look-ahead bias*).
  - Métricas `"volume"` (nominales, por defecto) y `"traded_value"` (`close * volume`) agregadas internamente con `Decimal`.
  - Desempate determinista: `total_volume` descendente, `sessions_count` descendente, `avg_daily_volume` descendente, `last_candle_date` descendente y `symbol` ascendente.
  - Descarte auditable de velas vacías, inválidas, naive sin zona horaria, de otro timeframe/mercado o fuera de rango, y deduplicación por `(symbol, session_date)`.

## Próximos pasos
- Completar la tarea 9 integrando `backend/app/quant/volume.py` con la persistencia en `volume_rankings`, el alta real en `assets.is_tracked` y la tool `rank_assets_by_volume`.
- Resolver los pendientes bloqueantes de `PENDING.md` (infraestructura/base, warm start e integración hacia Sync Point 1).
