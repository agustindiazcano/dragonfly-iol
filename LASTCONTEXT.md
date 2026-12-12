# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Se implementó el módulo puro de indicadores direccionales en `backend/app/quant/direction.py` (`true_range`, `wilder_smooth`, `compute_adx`, `compute_choppiness_index` y `compute_directional_indicators`), agregando ADX, +DI, -DI y Choppiness Index con Python estándar únicamente como avance parcial de la tarea 7 de `PENDING.md`.

## Decisiones
- Stack: Next.js + TS (front), FastAPI (back), PostgreSQL con persistencia OHLCV mediante psycopg 3 (`backend/db/schema.sql` + `backend/app/ingestion/candles.py`), MCP de InvertirOnline.
- Integración y contratos ya disponibles en `main`: OAuth2 IOL v2 (sandbox por defecto), adaptadores de fallback (Yahoo Finance, Binance, FRED, calendario FOMC), contratos Pydantic v2 en `backend/app/schemas/contracts.py` y mocks JSON en `backend/mocks/`.
- Indicadores direccionales (`backend/app/quant/direction.py`):
  - Solo Python estándar (sin numpy, pandas ni dependencias externas), compatible con `int`, `float` y `Decimal`, usando namespace packages de Python 3.12 (sin `__init__.py` compartido).
  - Suavizado de Wilder (`RMA`) y cálculo causal estricto sin look-ahead bias: devuelve `None` durante el calentamiento (`period + 1` velas para `+DI`, `-DI` y `chop_index`; `2 * period` velas para `adx`).
  - Valores faltantes (`None`/`NaN`) emiten `None` y reinician el calentamiento causal; rangos nulos o series planas devuelven `0.0` en `+DI`/`-DI`/`ADX` y `100.0` en `chop_index` (evitando división por cero y `log10(0)`); entradas inválidas (`high < low`, infinitos, longitudes distintas, períodos inválidos, tipos no numéricos) lanzan `ValueError`/`TypeError`.
  - Validado manualmente con `python -c` sobre tendencia fuerte alcista/bajista, mercado lateral, series planas, calentamiento, invarianza causal por prefijo, valores faltantes/inválidos y contraste exacto contra fórmulas de Wilder.
- Sin tests por falta de tiempo. Paper trading y `dry_run` por defecto.
- Commits atómicos por tarea, una rama por tarea y PR a `main`.

## Próximos pasos
Completar el resto de la tarea 7 de `PENDING.md` (MACD, DEA, Bollinger, RVOL, ADR% y job de warm start de 180 días sobre las velas persistidas) para habilitar el detector de mercado lateral (tarea 10) y el score ponderado (tarea 11).
