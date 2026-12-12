# Simulación auditada desde FastMCP local

Usar una base PostgreSQL local con el esquema de [Wiel](../../db/schema.sql). El símbolo debe existir en `assets`. Si se indica `strategy_id`, debe existir en `strategies`. Con las dependencias de FastMCP instaladas, desde `backend/` se puede inyectar el adaptador de esta forma.

```python
from app.mcp_server.paper_adapter import PaperOrderAdapter
from app.mcp_server.server import create_mcp_server

server = create_mcp_server(order_executor=PaperOrderAdapter(max_order_notional=1000))
server.run(transport="stdio")
```

Llamar a `execute_deterministic_order` con un símbolo de la base local y una clave única por intento lógico, sin datos personales ni secretos.

```json
{"symbol":"SYN","price":100,"quantity":2,"dry_run":true,"idempotency_key":"demo-01"}
```

El campo `result.status` devuelve `SIMULATED` para la primera apertura y `DUPLICATE` al repetir la misma clave. Verificar que `duplicate_of_audit_id` coincida con el primer `audit_id` y que haya una sola fila en `execution_audit` para `paper:demo-01`. Sin clave explícita, el motor genera una con la hora UTC de cada solicitud y no puede deduplicar reintentos posteriores.

Con otra clave y 11 unidades, el nocional de 1100 supera el límite de ejemplo y produce `REJECTED` auditado. El límite por orden se configura al construir el adaptador y queda sin definir si se omite. Los costos predeterminados de `PaperOrderRequest` son 20 puntos básicos de comisión y 10 de deslizamiento por ida y vuelta. La herramienta simula una apertura larga con precio y cantidad explícitos. No calcula señales ni consumo diario, ni envía órdenes a IOL.

Se rechazan antes de escribir las llamadas con `dry_run=False`, sin precio o sin cantidad. Si falla la base, el adaptador informa el error y no simula éxito en memoria.
