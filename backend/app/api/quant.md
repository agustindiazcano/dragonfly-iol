# Lecturas históricas de indicadores y volumen

La [entrada local](../../../README.md#ver-la-cuenta-iol-desde-la-terminal-local) registra `app.api.quant.router` al iniciar `app.local:app` fuera de Cloud Run. Las consultas usan la conexión del backend en modo de solo lectura. Requieren el [esquema](../../db/schema.sql), [snapshots](../ingestion/snapshots.md) y [rankings](../ingestion/rankings.md) cargados en la misma base. No consultan IOL, recalculan rankings ni activan seguimiento.

## Contrato para la interfaz

Ambas consultas reciben `before=AAAA-MM-DD`, fecha **exclusiva** en UTC. Por defecto se usa hoy en UTC. Para consultar lo conocido al comienzo del 10 de noviembre, usar `before=2026-11-10`. La sesión del día 10 queda excluida, incluso para velas intradiarias. El filtro usa fechas de sesión, sin reconstruir cuándo se cargó o corrigió cada dato. Los símbolos y mercados se normalizan a mayúsculas y admiten hasta 64 caracteres.

- `GET /quant/indicators?symbol=GGAL&timeframe=1d&limit=30&before=2026-11-10` devuelve una lista de [IndicatorSnapshot](../schemas/contracts.py), del más reciente al más antiguo. Requiere `symbol`. El intervalo predeterminado es `1d`. Los otros admitidos son `5m`, `15m` y `1h`, según el histórico cargado. Para 5m y 15m se dispone de [snapshots intradiarios](../ingestion/intraday_snapshots.md). El límite va de 1 a 500 y por defecto es 1. El timestamp se devuelve en UTC. `bb_width` y `adr_pct` son puntos porcentuales. `beta_us_rates` es retorno decimal por punto básico. Los indicadores, betas, R² y régimen ausentes se conservan como `null`.
- `GET /quant/rankings?market=BCBA&window_days=30&top_n=10&before=2026-11-10` requiere `market`. La ventana de días calendario es un entero positivo, por defecto 30. El límite va de 1 a 20 y por defecto es 10. Devuelve una lista ordenada por `rank` con `ranking_date`, `market`, `window_days`, `rank`, `symbol`, `total_volume` y `avg_daily_volume` en nominales. Solo se usa la última fecha **con filas** del mercado y ventana pedidos. Puede haber menos de N resultados. Revisar siempre `ranking_date` porque la tabla no registra corridas vacías.

Sin filas se obtiene HTTP 200 y `[]`. Parámetros inválidos o fechas futuras devuelven 422. Un error de PostgreSQL devuelve 503 sin exponer datos de conexión.

## Reutilización desde MCP

Desde `backend/`, con las dependencias instaladas y la base configurada, el cliente Python puede compartir una conexión psycopg y elegir el mismo corte para las dos consultas.

```python
from datetime import date

from app.db import get_connection
from app.quant.readings import IndicatorQuery, RankingQuery, read_indicators, read_rankings

cutoff = date(2026, 11, 10)
with get_connection() as conn:
    conn.read_only = True
    ranking = read_rankings(conn, RankingQuery(market="BCBA", before=cutoff))
    if ranking:
        rows = read_indicators(conn, IndicatorQuery(symbol=ranking[0].symbol, before=cutoff))
        latest = rows[0].model_dump(mode="json") if rows else None
```

Estas funciones devuelven modelos Pydantic y dejan la conexión a cargo del llamador. La operación MCP que actualice el seguimiento debe invocar por separado el servicio de ingesta.
