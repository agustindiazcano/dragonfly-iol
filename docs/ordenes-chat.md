# Órdenes puntuales simuladas desde el chat y la voz

Solo PAPER (`dry_run=True`). No se envía nada a IOL. El **bot** (monitor) sigue 100 % autónomo y no pasa por este flujo.

## Herramientas del agente
| Herramienta | Qué hace |
|---|---|
| `propose_order(symbol, side, quantity \| amount, order_type=market\|limit, limit_price?)` | Valida y devuelve una propuesta con `proposal_id`, resumen y vencimiento (60 s). No ejecuta. |
| `confirm_order(proposal_id)` | Ejecuta la orden simulada solo si el servidor verifica la confirmación. No tiene parámetro de aprobación. |

Validaciones de `propose_order`: símbolo con precio actual (IOL o Data912; una vela histórica no alcanza), cantidad entera > 0 (o monto que alcance para 1 unidad), mercado abierto (lun-vie, 11-17 BCBA, 9:30-16 NYSE/NASDAQ; sin feriados), límite alcanzable, caja suficiente, venta solo de lo comprado desde el chat, tope `risk.max_position_pct` del plan del bot y bloqueo de riesgo del monitor local.

## Confirmación (lado del servidor)
- `chat.py` y `live.py` registran el último mensaje real del usuario con `orders.note_user_message` (texto, o transcripción de voz).
- `confirm_order` ejecuta solo si: el último mensaje es exactamente «confirmar» (sin importar mayúsculas, acentos, espacios ni puntuación final), llegó **después** de la propuesta, la propuesta es del mismo usuario y sesión, está pendiente y no venció.
- «sí», «dale», «ok», «cancelar» o cualquier otro mensaje invalida las propuestas pendientes. Una sola propuesta pendiente por sesión.
- Idempotente: clave `paper:chat-<id>` en `execution/audit.py`; repetir «confirmar» devuelve `already_executed`.
- Registro: usuario, propuesta, texto de confirmación y hora UTC en `OrderStore.confirmations` y en el log; la ejecución en `execution_audit` (repositorio de `execution/audit.py`).
- Voz: las transcripciones parciales no invalidan; sí lo hace la transcripción final de un turno distinto de «confirmar».
- No hay botón Confirmar/Cancelar para estas propuestas: el front actual solo lo tiene para el simulador del navegador (cliente). Se confirma escribiendo o diciendo «confirmar».

## Persistencia y dependencias
`app/ai/orders.py::OrderStore` guarda propuestas, libro de caja/posiciones del chat y confirmaciones **en memoria del proceso**. Para la nube por usuario (P7, Cloud SQL) se reemplaza con `orders.set_store()` sin tocar el flujo. Mientras tanto, con varias instancias de Cloud Run la confirmación debe caer en la misma instancia que la propuesta; si no, responde `not_found` y se pide de nuevo. La caja base sale del monitor local o, en la nube, del estado `monitor` del usuario (si no existe, el capital inicial del simulador); las órdenes del chat se llevan en un libro aparte y no tocan las posiciones del bot.
