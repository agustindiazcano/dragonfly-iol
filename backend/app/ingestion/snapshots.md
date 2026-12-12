# Snapshots diarios de indicadores

Desde `backend/`, con las dependencias instaladas y la conexión configurada
para PostgreSQL local, ejecutá:

```powershell
python -m app.ingestion.snapshots --symbol GGAL --start 2026-11-01 --end 2026-12-01
```

El rango usa fechas UTC, incluye el inicio y excluye el fin. El fin puede
ser como máximo la fecha UTC de hoy. El esquema de
[`backend/db/schema.sql`](../../db/schema.sql) tiene que estar aplicado y
las velas `1d` cerradas del activo y de los benchmarks tienen que estar
cargadas en `ohlcv_candles`. El proceso reutiliza la configuración de
conexión del backend (`DATABASE_URL` o `DB_*`).

- Se consulta todo el historial disponible anterior al fin para calentar
  EMA, Wilder y las ventanas móviles con el mismo punto de partida al
  materializar distintos rangos. Solo se escriben sesiones del rango
  solicitado que tengan vela del activo. Un rango sin velas procesa cero
  filas.
- Cada combinación de símbolo y fecha UTC debe tener una sola vela diaria.
  La clave del snapshot conserva el timestamp de la vela del activo. Ese
  timestamp identifica la sesión y sus indicadores están disponibles a
  partir del siguiente día UTC, cuando cerraron las velas de los tres
  factores, incluido BTC. Para consumo intradiario, usá snapshots de días
  UTC anteriores.
- MACD, DEA, Bollinger, ADX, +DI/-DI, Choppiness, RVOL diario y ADR% usan las
  ventanas predeterminadas de sus módulos. BBW y ADR% se guardan en puntos
  porcentuales (`2.5` equivale a 2.5 %). El detector recibe BBW en fracción
  decimal y un historial de hasta 90 anchos válidos anteriores a la sesión.
  El régimen indeterminado se guarda como `NULL`. El contrato almacena el
  régimen, con la evaluación de costos pendiente de la integración que
  disponga de costos de operación.
- Las betas y R² usan 60 retornos alineados por fechas UTC comunes entre el
  activo y cada factor (`^TNX`, `^GSPC` y `BTCUSDT`). Se calculan los
  retornos sobre las mismas fechas para ambos lados del par. Para `^TNX`,
  el nivel se lee en puntos porcentuales y se mide el cambio en puntos
  básicos. Su beta representa el retorno decimal del activo por punto
  básico. Los otros dos factores usan retornos de precio decimales.
  Si falta la vela del factor en una sesión, quedan nulos su beta y R² para
  esa sesión. Las ventanas incompletas y las métricas indefinidas también
  se guardan como `NULL`.
- Cada fila se valida con `IndicatorSnapshot` y el lote se actualiza en una
  transacción. Repetir el comando recalcula las mismas claves
  `(symbol, timeframe, timestamp)` sin duplicar filas. El CLI informa la
  cantidad procesada, incluidas las filas que ya existían.
