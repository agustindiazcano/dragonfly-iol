# LASTCONTEXT

## Compras IOL del chat local

Se integró el botón Conectar IOL de main y se ajustaron los textos al permiso vigente. El atajo Compras IOL y los pedidos por cantidad abren una propuesta efímera independiente de Gemini y las tablas de rankings. El login de Wiel requiere su backend de autenticación. Se consultan saldo T+1 y puntas de IOL. Hay cinco criterios de selección y hasta 20 compras en una cuenta a elección. La validación es individual, con enlace externo o confirmación explícita para el envío directo. Los tickets de un uso quedan en memoria, asociados a usuario, chat y credencial. El bot local sigue simulado. Se corrige el texto repetido al finalizar la respuesta.

Pasaron el build de Next, la frase original y las comprobaciones en memoria de validación, rechazo de duplicados y envío con un doble de MCP. Sin órdenes externas. Esta copia no tiene OAuth vinculado. Falta comprobar el entorno paper y el estado devuelto por el broker. El conector disponible no expone validate_multiple_orders. No desplegado en Pages ni Cloud Run. La credencial es local y compartida por el proceso, para una sola persona.
