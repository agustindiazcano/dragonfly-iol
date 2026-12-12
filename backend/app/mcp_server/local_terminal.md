# MCP opcional de la terminal local

El cliente de IA inicia un proceso por `stdio` en el mismo equipo que Wiel. No hay una URL pública para este servidor. No lo publiques detrás de un proxy. Los datos que autorices llegarán al cliente de IA, que podría procesarlos en la nube.

## Arranque en Windows

1. Iniciá una única instancia del [backend local](../../../README.md) en `127.0.0.1:8000`. Para consultar la cuenta, vinculá IOL en la terminal de Wiel en modo de solo lectura. No copies credenciales en el cliente MCP.
2. Desde `backend/`, instalá las dependencias opcionales con Python 3.12 en el entorno local.
3. Configurá el cliente con el ejecutable Python de ese entorno, directorio de trabajo `backend/` y argumentos `-m app.mcp_server.local_terminal`. El siguiente comando también permite comprobar el arranque manual. Espera mensajes MCP por la entrada estándar.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-mcp.txt
.\.venv\Scripts\python.exe -m app.mcp_server.local_terminal
```

## Qué puede pedir el cliente

| Herramienta | Alcance |
|---|---|
| `read_market` | Cotización y puntas por símbolo en mayúsculas. Con `timeframe` devuelve las últimas velas disponibles. |
| `read_iol` | `balances` o `positions` por país (`argentina` o `estados_Unidos`), `operations`, `movements`, `stops` y `order_status` con `order_id`. La actividad se limita a los campos conocidos. Un registro vacío indica que no se reconocieron campos. |
| `read_paper_monitor` | Estado virtual, reglas, cartera simulada, resultados, propuestas y configuración de avisos. Consultar el monitor activa el seguimiento local. |
| `get_bot_plan` | Lee el plan del bot (capital, activos, estrategia, reparto, riesgo) con `valid`, `missing_fields` y `warnings`. |
| `set_bot_plan` | Cambia solo los campos indicados (merge parcial, siempre PAPER). Si la respuesta trae `missing_fields`, el agente debe preguntar al usuario por cada uno en vez de inventarlos. Ante «invertir toda la plata» debe pedir activos, estrategia, reparto y límites de riesgo. |
| `start_bot` | Prende el bot con el plan guardado. Con capital `ALL_IN` exige `confirm_all_in=true` (solo si el usuario lo aceptó expresamente) y la ventana muestra el resumen del plan (activos, estrategia, reparto, riesgo). Si el backend responde 409, devuelve `missing_fields` con la instrucción de preguntar. |
| `stop_bot` | Apaga el bot sin cerrar posiciones. |
| `get_bot_status` | Estado del bot: si corre, posiciones y resultado simulados. |
| `control_paper_monitor` | Solo emergencia: `close_all` solicita vender toda la cartera virtual al último precio registrado y requiere la versión del backend que admite esa acción. El agente ya no abre ni cierra operaciones sueltas (`open`, `close`) ni usa `start` y `pause`: lo hace el bot. |
| `set_paper_alerts` | Configura caída porcentual (`decline`), minutos de silencio (`cooldown`), avisos de operaciones (`trades`) y de stops (`stops`). Conserva los canales existentes. |

Cada lectura privada y cada cambio requiere aceptar una ventana nativa de Windows. La opción predeterminada es **No**. Si el cambio necesita consultar el monitor primero, hay dos confirmaciones. Sin escritorio interactivo de Windows o con `K_SERVICE` se rechazan estas solicitudes. El modelo no recibe un parámetro para aprobarlas.

Las únicas escrituras permitidas (`PUT /api/bot/plan`, `POST /api/bot/start`, `POST /api/bot/stop` y el monitor local) se dirigen al backend local de Wiel. `start_bot` pide dos confirmaciones: una para leer el plan y otra con el resumen. El servidor no vincula cuentas, no cambia permisos, no configura destinos ni envía mensajes de prueba. El seguimiento y las operaciones virtuales pueden activar los avisos ya configurados. Si hay un error de comunicación, revisá el estado en Wiel antes de repetir una acción.

## Validación manual

Sin suites de tests. Se probó con un backend simulado del contrato en `127.0.0.1:8000` (`http.server` con `GET/PUT /api/bot/plan`, `POST /api/bot/start` con 409 y `missing_fields`, `POST /api/bot/stop`, `GET /api/bot/status`), un cliente `fastmcp.Client` en memoria y `_confirm` reemplazado para registrar los textos de las ventanas. Verificado: merge parcial, rechazo de enums inválidos, bloqueo de `start_bot` ALL_IN sin `confirm_all_in`, resumen en la ventana, y que `open` ya no es una acción válida. Falta probar con el backend real (`feat/bot-plan-api`) y las ventanas nativas.
