# Carga histórica local de velas

Ejecutá los comandos desde `backend/` con Python 3.12 o superior. La CLI usa
los adaptadores públicos de Yahoo Finance y Binance Spot y la tabla
`ohlcv_candles` de PostgreSQL.

```powershell
python -m pip install -r requirements-fallbacks.txt "psycopg[binary]>=3.2.0"
```

Para persistir, configurá `DATABASE_URL` con la conexión a tu PostgreSQL local
y aplicá [el esquema](../../db/schema.sql) antes de la primera carga. Si ya
tenés `psql`, podés aplicarlo con `psql $env:DATABASE_URL -v ON_ERROR_STOP=1 -f db/schema.sql`
en PowerShell. Para consultar las fuentes y ver cuántas velas se cargarían
sin abrir una conexión a PostgreSQL, agregá `--dry-run`.

## Carga diaria

La CLI pide una ventana móvil de 180 días corridos, con inicio inclusivo y
fin exclusivo, calculada al arrancar. Las sesiones disponibles determinan
el número de velas que devuelve cada fuente.

```powershell
python -m app.ingestion.warm_start --benchmarks
python -m app.ingestion.warm_start --source yahoo --symbol AAPL --market US --asset-type equity
```

`--benchmarks` usa Yahoo para `^TNX` y `^GSPC`, y Binance Spot para
`BTCUSDT`. Los precios de Yahoo son sin ajustar. `^TNX` se guarda en la
escala porcentual que publica Yahoo.

## Carga intradiaria

Para `5m`, `15m` o `1h`, indicá ambos extremos con hora y zona horaria en
formato ISO 8601. El rango se aplica a las aperturas e incluye `--start` y
excluye `--end`. Estos ejemplos usan el mismo rango de un día reciente en UTC.

```powershell
$inicio = [DateTime]::UtcNow.Date.AddDays(-1).ToString("yyyy-MM-ddTHH:mm:ssZ")
$fin = [DateTime]::UtcNow.Date.ToString("yyyy-MM-ddTHH:mm:ssZ")
python -m app.ingestion.warm_start --source yahoo --symbol AAPL --market US --asset-type equity --timeframe 15m --start $inicio --end $fin
python -m app.ingestion.warm_start --source binance --symbol BTCUSDT --market BINANCE --asset-type crypto --timeframe 5m --start $inicio --end $fin
```

Yahoo limita el inicio a los últimos 60 días en `5m` y `15m`, y a los
últimos 730 días en `1h`. Esos límites habilitan el pedido, y cada símbolo
puede tener una cobertura menor. [Ventanas en yfinance 1.8.0](https://github.com/ranaroussi/yfinance/blob/1.8.0/yfinance/scrapers/history.py#L218-L231)

Binance pagina el rango solicitado. La cobertura depende del par, de su
fecha de listado y de las velas que publica Binance Spot. La CLI conserva
los huecos de las fuentes. [Documentación de velas de Binance Spot](https://developers.binance.com/docs/binance-spot-api-docs/rest-api/market-data-endpoints#klinecandlestick-data)

## Qué se guarda

La CLI conserva los timestamps en UTC y descarta las velas abiertas al
inicio de la ejecución. Para Yahoo intradiario se usa la duración del
intervalo desde la apertura. Para Yahoo diario se esperan 25 horas desde la
medianoche de la sesión como margen conservador ante el cambio de hora.
Esto puede posponer una vela diaria ya cerrada hasta la próxima ejecución.

Los valores se convierten a `Decimal` desde la representación que entregan
los adaptadores, cuyos modelos ya usan `float`. Por símbolo, se registra el
activo si es nuevo y se guardan las velas en una sola transacción. Un activo
existente conserva sus metadatos y su estado de seguimiento. Las velas se
actualizan por `(symbol, timeframe, timestamp)`. Usá un proveedor por símbolo
en la base porque la clave de la vela no incluye el proveedor.

La salida informa la cantidad para cada símbolo. Un rango sin velas cerradas
devuelve cero y omite el alta. Un error devuelve estado 1 y conserva las
cargas de otros símbolos que se hayan completado.
