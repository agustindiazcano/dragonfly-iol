# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Se implementó el módulo puro `backend/app/quant/regime.py` (rama `feat/quant-regime`, avance parcial de la tarea 10 de `PENDING.md`) para clasificación determinística de régimen (`TRENDING`, `SIDEWAYS`, `INDETERMINATE`), compresión de Bollinger Bandwidth (`BBW < percentil 20` sobre ventana de 90 días) y viabilidad económica frente a costos totales ida y vuelta (`rango >= 3 × costo ida y vuelta`).

## Decisiones
- Stack: Next.js + TS (front), FastAPI (back), PostgreSQL con esquema en `backend/db/schema.sql` y persistencia OHLCV mediante `psycopg 3`, MCP de InvertirOnline y fallbacks de Yahoo Finance, Binance, FRED y calendario FOMC.
- Contratos Pydantic v2 en `backend/app/schemas/contracts.py` y mocks en `backend/mocks/`. Conector OAuth2 IOL API v2 con sandbox por defecto.
- `backend/app/quant/regime.py` es un módulo puro (solo biblioteca estándar de Python, sin dependencias externas ni `__init__.py` compartidos) sobre indicadores y costos ya calculados.
- Unidades canónicas en **fracción decimal** (`0.01` = 1 %) para `bbw`, rango esperado y costos (`commission`, `market_fees`, `vat`/`vat_rate`, `slippage`), con helpers explícitos (`from_percent`, `from_bps`, `percent_to_fraction`, `bps_to_fraction`).
- Umbrales del plan (Sección 10.A): `SIDEWAYS` exige simultáneamente `ADX < 20`, `Choppiness > 61.8` y `BBW < percentil 20`; `TRENDING` exige `ADX >= 25` y `Choppiness < 38.2`. Indicadores faltantes/no finitos, historial insuficiente, señales contradictorias o valores en zona de transición (`20 <= ADX < 25` o `38.2 <= CHOP <= 61.8`) se clasifican como `INDETERMINATE`.
- En `SIDEWAYS`, el bloqueo de tendencia es automático; `MEAN_REVERSION` solo se habilita si los costos confirman cobertura `>= 3×` (de lo contrario sugiere `NO_OPERAR`). Sin score ponderado ni ejecución de órdenes.
- Sin tests por falta de tiempo; validado manualmente con `python -B -c` (`doctest` + escenarios de tendencia, lateralidad, compresión BBW, bloqueo por comisiones y casos indeterminados/faltantes). La tarea 10 permanece pendiente hasta integrar `regime.py` con el pipeline de indicadores (tarea 7), `contracts.py` y FastAPI/FastMCP.

## Próximos pasos
Ver `PENDING.md` (ítems 🔴 bloqueantes, warm start de tarea 7 e integración de `backend/app/quant/regime.py` con `IndicatorSnapshot` y FastAPI/FastMCP rumbo al Sync Point 1).
