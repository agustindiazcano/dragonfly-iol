# Demo intradiaria local con PostgreSQL 16

La carga usa exclusivamente datos sintéticos. Genera 21 ruedas de lunes a viernes con el horario de BCBA, sin modelar feriados. El símbolo `SYN_INTRADAY` no representa un instrumento real. No se consulta IOL, la nube ni proveedores externos.

## Preparación

Desde `backend/`, con las dependencias de Python instaladas, PostgreSQL 16 local en ejecución y los comandos de PostgreSQL disponibles, crear una base exclusiva. Si la base de demo ya tiene el esquema, ejecutar solo el último comando.

```powershell
createdb -h 127.0.0.1 -p 5432 -U postgres wiel_demo
psql -h 127.0.0.1 -p 5432 -U postgres -d wiel_demo -v ON_ERROR_STOP=1 -f db/schema.sql
python -m app.ingestion.intraday_demo --port 5432 --database wiel_demo --user postgres
```

Ajustar el puerto y el usuario local en los tres comandos. Para autenticación con contraseña usar el archivo de contraseñas de PostgreSQL. El cargador fija la dirección en `127.0.0.1`, requiere el prefijo `wiel_demo` en la base y rechaza bases con otros activos. La carga es transaccional y se puede repetir. La conexión de la API o el simulador debe apuntar a esa misma base.

## Recorrido

Se generan 72 velas de cinco minutos por rueda, de 14:00 a 20:00 UTC. Cada vela de quince minutos agrega tres velas de cinco, incluyendo su volumen. La fecha y hora guardadas en velas y snapshots identifican la **apertura**. Solo se puede usar la señal después del cierre de la vela, cinco o quince minutos más tarde.

El ranking sintético del 5 de marzo de 2026 incluye un único activo con el volumen de las veinte ruedas previas disponibles en la ventana de treinta días. El 6 de marzo se duplica el volumen por franja, con RVOL de 2 y ADR de las catorce ruedas anteriores de 3,3695 puntos porcentuales. Los indicadores provienen del [materializador intradiario](intraday_snapshots.md). No se generan betas ni datos diarios.

Para el simulador que admita intradía, usar este `BacktestConfig` y repetir cambiando `timeframe` a `15m`.

```json
{
  "symbols": ["SYN_INTRADAY"],
  "start_date": "2026-03-06",
  "end_date": "2026-03-06",
  "timeframe": "5m",
  "mode": "WEIGHTED_SCORE",
  "daytrading_enabled": true,
  "initial_capital": 100000,
  "commission_bps": 20,
  "slippage_bps": 10
}
```

## Verificación manual

```sql
SELECT timeframe, count(*) AS velas_con_snapshot,
       count(*) FILTER (WHERE timestamp >= '2026-03-06 14:00:00+00') AS rueda_final
FROM ohlcv_candles JOIN indicators_snapshot USING (symbol, timeframe, timestamp)
WHERE symbol = 'SYN_INTRADAY' AND timeframe IN ('5m', '15m')
GROUP BY timeframe;
```

En PostgreSQL 16.16 se obtuvieron 1512 pares en 5m y 504 en 15m, de los cuales 72 y 24 corresponden a la última rueda. Dos cargas produjeron los mismos contenidos en ambas tablas y en el ranking. Un snapshot diario preexistente quedó intacto.

Al recalcular la última rueda con `as_of=2026-03-06T19:59:00Z` se procesaron 71 y 23 velas, porque la última seguía abierta en cada intervalo. El recálculo parcial no borra filas de una carga posterior. Al leer para una simulación histórica hay que aplicar también el corte de cierre a la consulta.
