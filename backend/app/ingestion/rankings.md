# Ranking local por volumen

El ranking acumula el volumen en nominales de las velas diarias de un mercado. Excluye los índices de referencia identificados con `asset_type = 'index'`, como `^TNX` y `^GSPC`. La ventana por defecto abarca 30 días calendario hasta el día de corte inclusive. Los límites corresponden a medianoche UTC. El cálculo y los desempates están en [quant/volume.py](../quant/volume.py).

## Ejecutar

Usá PostgreSQL local con [schema.sql](../../db/schema.sql) aplicado y con activos y velas cargados. El CLI conecta a `127.0.0.1` y lee la configuración de conexión de libpq, por ejemplo `PGPORT`, `PGDATABASE` y `PGUSER`. Para autenticación, podés usar el archivo de contraseñas de libpq fuera del repositorio.

Desde `backend/`, con las dependencias instaladas:

```powershell
python -m app.ingestion.rankings --market BCBA --cutoff-date 2026-04-30
python -m app.ingestion.rankings --market BCBA --cutoff-date 2026-04-30 --window-days 30 --top-n 20
```

El CLI imprime JSON con el resultado del cálculo y `newly_tracked`, que enumera los activos dados de alta en esa ejecución.

## Persistencia

Cada corrida reemplaza el ranking de la combinación de mercado, ventana y fecha de corte, y activa el seguimiento de los activos seleccionados en la misma transacción. El tamaño del Top N se elige en cada corrida. El esquema guarda una sola versión por combinación, así que ejecutar Top 10 después de Top 20 elimina las posiciones 11 a 20 de ese ranking. Una corrida sin velas válidas guarda un ranking vacío. El seguimiento es acumulativo y conserva las altas anteriores, incluso cuando un activo sale del ranking.

Las ejecuciones concurrentes de este servicio para un mismo mercado se serializan con un bloqueo de transacción. Si lo invocás desde Python, pasá una conexión psycopg 3 a `refresh_volume_ranking` con el aislamiento habitual `READ COMMITTED`. Si la conexión ya tiene una transacción abierta, el llamador controla el commit externo.
