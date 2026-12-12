# Persistencia OHLCV

El repositorio de velas usa psycopg 3 y el esquema PostgreSQL de
[`backend/db/schema.sql`](../../db/schema.sql) ([PR #6](https://github.com/agustindiazcano/dragonfly-iol/pull/6)).
Aplicá el esquema y registrá cada símbolo en `assets` antes de guardar sus
velas. Desde `backend/`, con `DATABASE_URL` configurada, se puede escribir un
lote y consultar un rango para el warm start:

```python
from datetime import UTC, datetime
from decimal import Decimal
from os import environ

import psycopg

from app.ingestion.candles import CandleRow, read_candles, upsert_candles

start = datetime(2026, 12, 1, tzinfo=UTC)
end = datetime(2026, 12, 2, tzinfo=UTC)
candle = CandleRow(
    symbol="GGAL",
    timeframe="1d",
    timestamp=start,
    open=Decimal("100"),
    high=Decimal("105"),
    low=Decimal("98"),
    close=Decimal("103"),
    volume=Decimal("1250"),
)

with psycopg.connect(environ["DATABASE_URL"]) as connection:
    upsert_candles(connection, [candle])
    history = read_candles(connection, "GGAL", "1d", start, end)
```

El lote es atómico y volver a enviarlo actualiza las mismas claves
`(symbol, timeframe, timestamp)`. La última vela del lote gana si una clave se
repite. La consulta incluye el inicio y excluye el fin, con resultados
ordenados por fecha. Usá fechas con zona horaria y valores `Decimal` para
mantener la precisión de PostgreSQL.

Para convertir una vela Pydantic de un adaptador, convert? sus valores
`float` a `Decimal` mediante `Decimal(str(valor))`. La conversi?n conserva
la representaci?n decimal del valor recibido.

```python
fields = provider_candle.model_dump()
for name in ("open", "high", "low", "close", "volume"):
    fields[name] = Decimal(str(fields[name]))
candle = CandleRow(**fields)
```
