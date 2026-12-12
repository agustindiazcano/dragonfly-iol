# LASTCONTEXT

## Markdown en el chat del agente (P9)
Los mensajes del agente (texto y transcripción de voz, que pasan por el mismo `ChatMessageBubble`) se renderizan con `frontend/src/components/terminal/MarkdownMessage.tsx`: `react-markdown` + `remark-gfm`, sin `rehype-raw` ni `dangerouslySetInnerHTML`. El HTML embebido se ve como texto inerte; las imágenes no se cargan (se muestra el enlace como texto); solo enlaces http/https/mailto, con `target="_blank"` y `rel="noopener noreferrer"`. Soporta encabezados, negrita/cursiva, listas (y de tareas), citas, código en línea y bloques con scroll horizontal, tablas con scroll horizontal y números tabulares, y saltos de línea. Componente y burbuja memoizados con `React.memo` (el historial no se re-renderiza por token); el Markdown incompleto en streaming se tolera. Los mensajes del usuario siguen siendo texto plano. Se reemplazó el autolink con regex anterior (remark-gfm autoenlaza).
Validación manual en Chrome local con una página temporal (no commiteada) a 400 px: negrita, listas mixtas con tareas, tabla ancha, bloque largo, enlace externo, `javascript:`/`data:`, `<script>`/`<img onerror>`, imagen remota, streaming truncado. No probado: tema NERV (el cajón usa colores heredados, sin estilos propios), voz real, respuestas reales del modelo.

## Lectura de inversiones por voz y texto

El agente usa get_portfolio directamente para cartera y rendimiento. Las operaciones y stops se consultan por separado. Se conserva la separación entre la sesión IOL del usuario y el acceso local autorizado. La interfaz borra ambas transcripciones provisionales en turn_complete. Prueba en memoria con 25 posiciones y acceso sin vínculo denegado. La consulta directa a IOL respondió por la conexión del asistente. No se verificó el token de la cuenta del navegador.

## Órdenes puntuales del chat (P8)
El agente puede proponer y ejecutar una compra/venta puntual SIMULADA (PAPER). `propose_order` valida (símbolo con precio actual, cantidad, caja, tope del plan, riesgo, mercado abierto) y devuelve una propuesta de 60 s; `confirm_order` solo ejecuta si el servidor comprueba que el último mensaje real del usuario es exactamente «confirmar» (texto, o transcripción de voz), posterior a la propuesta. «sí», «dale», «cancelar» u otro mensaje la invalidan; es idempotente y se audita con `execution/paper.py` y `execution/audit.py`. El bot sigue autónomo y sin confirmación. Código en `backend/app/ai/orders.py` (más bloques aditivos en `tools.py`, `chat.py`, `live.py`) y prompt reescrito (regla 9). Persistencia en memoria detrás de `OrderStore`/`set_store` hasta integrar la de P7. Detalle y validación en `docs/ordenes-chat.md`. Pendiente: probar voz real y varias instancias de Cloud Run.

## Inicio de voz

Se reprodujo upstream_unavailable en el WebSocket público con Aoede. Gemini Live ahora recibe un tipo único y nullable para take_profit_pct. Se omiten mapas libres opcionales y parámetros vacíos solo en voz. El contrato de texto y el plan del bot siguen intactos.

## Bot en la nube (P7, `feat/bot-cloud`)
El bot ahora corre en Cloud Run en modo «tick», por usuario y solo PAPER: Cloud Scheduler llama cada minuto (lun-vie en horario de mercado) a `POST /internal/bot/tick` (OIDC de la service account `wiel-scheduler`, o secreto compartido para pruebas); cada tick corre una iteración del `Monitor` existente por usuario encendido y guarda plan, estado, órdenes simuladas (clave idempotente), auditoría y P&L en Cloud SQL (`bot_cloud_*`, creadas al primer uso). `monitor.py` ganó `state=`/`sink=` opcionales; la terminal local no cambia. `/api/bot/start|stop|status|plan` usan la base cuando `K_SERVICE` está definido (`WIEL_BOT_CLOUD=0` lo desactiva); nuevo `GET /api/bot/cloud-check`. Kill switches: por usuario, global (`BOT_CLOUD_DISABLED`, fila `global_off` o pausa del job), 5 errores seguidos y drawdown/pérdida máxima. El agente Gemini ya funcionaba con estas rutas; solo las bloqueaba el 503. Tabla de usos de `K_SERVICE` clasificados en `backend/app/api/bot.md`.

Infra preparada y NO aplicada: `infra/terraform/scheduler.tf` (job y service account, apagado por defecto), variables, cambios de `deploy.sh` y guía con checklist, rollback y costos (~USD 0-3/mes) en `infra/terraform/README-bot-cloud.md`. Validación manual con PostgreSQL 16 y datos sintéticos: `backend/scripts/manual_bot_cloud_check.py` (todo OK). No probado: IOL real ni Cloud Scheduler real. Próximos pasos: aplicar infra (persona), probar con cuenta IOL real, fallback a precios públicos, feriados.

## Nombre de la aplicación

Se unificó el nombre Wiel en ambos temas, títulos, documentación, página MCP, pantalla de carga, ícono y componente WielLogo. No se modificaron claves de sesión ni almacenamiento.

## Cotizaciones del agente

La herramienta get_quotes de Gemini Live y chat consulta get_asset_quote T+1 del usuario de Wiel vinculado a IOL. En la terminal puede usar la conexión local. Si no hay precio, usa Data912, pantalla sin valores de demostración o una vela histórica identificada. Se verificaron GGAL con respuesta capturada de IOL y las referencias públicas de GGAL y AAPL. El vínculo de sesión sigue en memoria por instancia.

## Terminal sin banner de historial simulado

Se quitó el banner en los dos temas y su consulta al monitor cada diez segundos. El historial del simulador sigue disponible en Trading System.

## Panel del bot en el frontend
Nuevo panel plegable «Bot · plan de inversión» (`frontend/src/components/bot/BotPlanPanel.tsx`, cliente en `src/lib/botPlan.ts`) bajo el monitor de Trading System; se abre solo con `#bot-plan`. Siempre muestra el badge PAPER y no tiene compra/venta manual. Formulario: capital (ALL_IN/fracción/monto, moneda), activos con peso opcional, reparto, estrategia, sizing, riesgo y daytrading. Autoguarda con PUT parcial (700 ms), resalta en rojo los campos de `missing_fields` (locales + los del backend) y muestra `warnings`. «Encender» abre un diálogo con el resumen del plan; con ALL_IN exige tildar «Entiendo que se invierte todo el capital simulado» y envía `confirm_all_in`. Un 409 de start vuelve a marcar los campos faltantes. Estado (corriendo/pausado, posiciones, PnL) por `/api/bot/status`, refrescado cada 10 s si corre. Si el endpoint da 404/405/501 muestra «Backend sin soporte de plan del bot».

Validación manual en Chrome local contra un mock fuera del repo (el backend lo implementa P1 en `feat/bot-plan-api`): plan vacío marca capital, activos y riesgo; ALL_IN sin tilde deja deshabilitado «Confirmar»; encendido y apagado; error de backend sin soporte. Dependencia: el formato exacto de `missing_fields` del backend (se tolera prefijo por punto). Observación previa en main: abrir `/trading-system` directo sin caché de cotizaciones falla porque `Monitor` se renderiza fuera de `TerminalProvider`.

## Recorrido guiado

## Recorrido real (P6)
El recorrido ya no usa pantallas de mentira: `TourProvider` (montado en `layout.tsx`, sobrevive a los cambios de ruta) navega la app real con el router de Next. Wieli vuela hasta cada botón (posición con `getBoundingClientRect`, recalculada cada cuadro) y, si es seguro, lo «aprieta» con un clic programático. Subtítulo fijo abajo (negro sobre blanco, `aria-live="polite"`), barra de progreso con tiempo restante, pausa/reanudar, anterior/siguiente, selector de recorrido y de velocidad, Salir (Esc). Tres recorridos de ≈60 s en `tours.ts` (guion: ruta, selectores con alternativas, acción, subtítulo, duración).

Decisiones:
- Seguridad: solo se aprieta navegación y vistas de lectura. `canClick` exige un elemento clicable y rechaza textos como vender, comprar, confirmar, enviar, encender, iniciar bot, conectar, guardar, etc. Esas acciones (enviar chat, Encender bot, Conectar IOL, casilla Cartera IOL, voz) solo se señalan. El texto de ejemplo del chat se escribe en el campo, no se envía, y se borra al cambiar de paso.
- Un clic o tecla real de la persona pausa el recorrido; Esc lo cierra y devuelve el agente a su estado previo.
- Autenticación: con sesión se recorre la cuenta real. Sin sesión, `/recorrido` (público) ofrece iniciar sesión o el modo demostración: `DemoAuthProvider` monta la terminal real sin cuenta ni token, rotulada «DEMO / PAPER», sin escribir en el almacenamiento de sesión. Se guarda solo una marca en sessionStorage.
- Si un elemento no aparece en 4 s: si el paso tiene `softSub` se narra igual; si no, se salta. Tres saltos seguidos detienen el recorrido con un aviso.
- Dependencia con el panel Bot (P5, `#bot-plan`): los pasos del bot lo apuntan por `#bot-plan` y `aria-label`, con alternativas y subtítulo de respaldo si no existe. Sin el monitor local (`#monitor`) también se degrada a narración.
- Atributos `data-tour` agregados (aditivos) en Header, botón flotante y AgentDrawer. Se eliminaron `MockScreens.tsx` y `Mascot.tsx`.

## Recorrido guiado (versión anterior)
Nueva página `/recorrido` (botón «Recorrido» en el menú) con 3 recorridos: la app, el agente y el bot. Wieli, un robot volador, vuela a cada botón de una pantalla de ejemplo y lo aprieta; hay pausa, anterior, siguiente y lista de pasos, y se respeta `prefers-reduced-motion`. Incluye funcionalidades y límites. Documento de presentación en `docs/PRESENTACION.md`. Código en `frontend/src/components/tour/`.

Identidad: nueva mascota kawaii «Wieli» (`components/tour/Wieli.tsx`) animada, usada en el botón flotante, el encabezado del chat, el logo y el recorrido; se reemplazaron las estrellas genéricas. La W del logo se rediseñó (sólida y angular en el tema NERV; en el tema normal el logo es la mascota). El logo de IOL se muestra en blanco para contraste.

Detectado: en el sitio público el agente responde «El monitor del bot solo está disponible en la terminal local» al pedir abrir operaciones. Pendiente de resolver con un bot en la nube, siempre con confirmación.

## Altura del chat

El panel usa la altura dinámica de la ventana y todo el ancho en celulares. La voz ocupa una fila y la transcripción aparece en la conversación. Los accesos rápidos se desplazan horizontalmente y se ocultan hasta 480 px de altura. Compilación verificada y mediciones en Chrome con datos de prueba en cinco tamaños, de 320 × 568 a 1440 × 900. Queda comprobar el micrófono con una sesión de voz real.

## Conexión de IOL por usuario desde el front

«Conectar IOL» (header) pide a `POST /api/iol/connect/start` la URL de autenticación de IOL y redirige ahí (OAuth con PKCE; Wiel se registra una vez como cliente en IOL). `GET /api/iol/callback` canjea el código, valida el `state` contra el usuario que inició el flujo y guarda los tokens cifrados con Fernet (`wiel-iol-token-key` en Secret Manager) en `iol_connections`. Los tokens se renuevan solos. Con la cuenta conectada, el sitio público lee cartera, actividad y stops de `/api/iol/me/*` con la sesión del usuario, y el chat responde saldo, cartera y «no tenés operaciones abiertas». Al volver de IOL el agente verifica la conexión (`/api/iol/me/check`) y lista permiso y herramientas habilitadas. `POST /api/ai/bind` asocia cada sesión de chat y de voz con el usuario, así las herramientas del agente (`get_portfolio_composition`, `get_iol_connection`) usan su cuenta. Se reescribió la regla 6 del prompt, que prohibía hasta hablar de operar. Los botones flotantes del agente quedan fijos abajo a la derecha por encima de todo (`.border-beam-wrap` pisaba el `fixed`).

Límites actuales: las operaciones del chat siguen siendo simuladas con confirmación en pantalla. Enviar órdenes reales a IOL exige conocer las herramientas de órdenes que habilita el permiso del usuario; `/api/iol/me/check` las lista, y el MCP HTTP público de Wiel todavía no usa la cuenta conectada.

## Monitor y cartera IOL

Se integraron los cambios pendientes del monitor y del panel de IOL sobre la rama principal actualizada. Los cortos son una simulación local opcional, apagada por defecto e independiente de la cuenta IOL. El panel separa posiciones y operaciones de IOL del historial de Wiel. El resultado de cartera se toma de IOL cuando está disponible, sin saldos de referencia particulares en el código. La caché persistente del navegador se limita a datos de mercado. Verificados el build de Next y un escenario sintético aislado de apertura y cierre de 20 posiciones al vencimiento.

## Botón Conectar IOL

El header muestra «Conectar IOL» apenas se inicia sesión, sin exigir email verificado. En la terminal local envía al OAuth de solo lectura de IOL y pasa a «IOL conectado» cuando la cuenta responde. En el sitio público abre una explicación de cómo vincular desde la terminal local, porque el backend desplegado no guarda credenciales de IOL por usuario. Vincular IOL por usuario en la nube queda pendiente y exige diseñar el almacenamiento seguro de tokens.

## Chat del agente

El panel del agente pasó de ocupar toda la altura con la pantalla oscurecida a un widget anclado abajo a la derecha (400 × 680 px como máximo, se adapta a pantallas chicas) que no tapa la terminal. Suma una guía de uso (`AgentGuide`) que aparece sola en un chat nuevo y se abre con el botón «?»: mercado, ayuda de IOL, cuenta IOL y bot local (solo en la terminal local), simulador con confirmación, voz, historial y MCP. Los ejemplos reflejan la gramática real del simulador. Causa del defecto original: `.macos-glass` fija `position: relative` y pisaba al `fixed` del panel, que por eso se movía con el scroll; ahora se fuerza con `fixed!` y el fondo es casi opaco. Verificado en el navegador en local con una sesión simulada.

## Sincronización y recuperación de cuenta

El chat y la voz de Gemini siguen sin exigir sesión. Con la cuenta ahora se sincronizan también el historial de chats (el mismo ya filtrado, sin datos privados; local por usuario en el navegador) y el monitor local del bot (reglas, alertas, caja, eventos y avisos). El monitor se restaura al iniciar sesión solo si el local está vacío, sin apalancamiento ni opciones y solo con posiciones al contado; si ya tiene actividad, prevalece lo local. Verificación de email y recuperación de contraseña usan tokens de un solo uso (hash en `auth_tokens`, 3 días y 1 hora) enviados por SMTP (`backend/app/mailer.py`). Cambiar la contraseña invalida todas las sesiones. Sin SMTP configurado esos envíos responden 503. Para activarlo: variable de repositorio `SMTP_USER` (y opcional `SMTP_FROM`) y secreto `wiel-smtp-password` en Secret Manager (contraseña de aplicación de Gmail), y volver a desplegar. El login de Wiel es independiente de IOL, que se conecta aparte desde la terminal local.

## Cuentas de usuario

La terminal exige iniciar sesión con email y contraseña (mínimo 10 caracteres); `/mcp` sigue público. El backend (`backend/app/auth.py`) guarda usuarios con scrypt en Cloud SQL, emite JWT HS256 de 30 días con secreto `wiel-jwt-secret` en Secret Manager y limita a 10 intentos por 15 minutos por IP y email. La sesión queda en localStorage, se valida y renueva al abrir y se cierra solo ante un 401. Por usuario se guardan en `user_state` (`bot`, `strategy`, `preferences`) los libros del simulador, la estrategia y ajustes por activo y el modo; se cargan al entrar y se guardan con 1,5 s de espera. Las tablas se crean al primer uso. El monitor local del bot (`.iol/`), el chat y los permisos de IOL no se sincronizan con la cuenta.

## Acceso al panel de riesgo

Trading System muestra un botón de apalancamiento y opciones junto a Estrategia. El enlace /trading-system#riesgo abre el panel. Si el backend no incluye los datos de riesgo se indica la incompatibilidad sin ofrecer activación. Verificado en Chrome con el servicio anterior y con una captura de estado del nuevo monitor. No se activó margen ni opciones.

## Riesgo opcional en la simulación local

Trading System permite habilitar por separado margen virtual aislado 2× para compras nuevas y compra manual de calls y puts GGAL. Ambos controles quedan apagados de fábrica. El servidor bloquea todas las entradas tras una pérdida del 10% en cualquier moneda y conserva el bloqueo al reiniciar. Se verificaron cálculos, cierres, persistencia y lectura de contratos de la cadena de IOL en un entorno aislado. El proceso local activo no se reinició.

## Chat multiturno e historial

Texto y voz comparten contexto: antes de iniciar el audio se detiene el chat en curso, y el contexto restaurado se filtra para no reenviar propuestas, respuestas privadas ni errores. El historial local (hasta 20 chats, localStorage, opcional) permite abrir chats nuevos, cambiar entre ellos y borrarlos. Al cambiar de chat se revoca la autorización de cartera y se vuelve a consultar la cuenta con la nueva sesión; el panel muestra la hora de la última actualización. La última cartera se puede guardar cifrada en el equipo, por país y con consentimiento. Verificado con tsc y build de Next; no se probó con micrófono ni en Pages.

## Documentación del sitio

El README enlaza la demo, el simulador y el MCP. La instalación, el bot y la configuración de clientes están en [la guía técnica](docs/terminal-local.md). La cuenta IOL requiere autorización local de solo lectura. Se conserva el seguimiento de la verificación de la cuenta y las alertas.

## Chat de texto, biblioteca y simulación

Gemini 3.5 Flash responde y Flash Lite valida la entrada antes de crear historial. Las guías de IOL y la landing MCP tienen enlaces fijos. Los importes de saldo T0 y la variación estimada de las tenencias actuales se calculan en el navegador local con autorización. La voz usa Gemini Live y valida transcripciones para herramientas e historial, sin filtrar previamente el audio.

En el chat se confirma cada cambio del simulador por activo durante 60 segundos. El monitor del bot local es independiente. «Apagar bot» pausa entradas y stops y cancela propuestas. «Vender todo» cierra las posiciones simuladas de ese monitor al último precio disponible, aunque esté desactualizado. No modifica órdenes IOL. El MCP HTTP público sigue sin acceso privado. Consultar backend/app/mcp_server/local_terminal.md para control local.

Verificar el despliegue de Pages y Cloud Run, la cuenta local autorizada y los canales de alertas. Sin órdenes reales, cambios de permisos ni suites nuevas.

## Reparto del portfolio (feat/bot-allocation)
Nuevo módulo puro `backend/app/execution/allocation.py`: `allocate_portfolio` reparte la caja entre activos (EQUAL, MANUAL, SCORE, VOL_PARITY), aplica el tope `max_position_pct` (puntos porcentuales) redistribuyendo el excedente, deja en caja lo que no se puede colocar y descuenta costos de ida (`amount = gross / (1 + tasa)`, como `backtest/sizing.py`). Devuelve una lista de `Allocation` con `.summary` (caja sin asignar, costos, avisos). Datos faltantes dan cantidad 0 con motivo; MANUAL inválido lanza `ValueError`. En MANUAL el tope solo recorta, no reescribe los pesos del usuario. Validado a mano (ver `allocation.md`). Próximo paso: que el router del bot (P1) la importe.

## MCP local: control del bot (feat/mcp-bot-control)
El MCP local ya no deja que el agente abra o cierre operaciones: configura el plan (`get_bot_plan`, `set_bot_plan` con merge parcial) y prende o apaga el bot (`start_bot` con `confirm_all_in`, `stop_bot`, `get_bot_status`). Si faltan campos, la respuesta incluye `missing_fields` y una instrucción de preguntar al usuario. `start_bot` lee el plan (confirmación 1) y muestra el resumen en una segunda ventana; ALL_IN exige `confirm_all_in=true`. `control_paper_monitor` conserva solo `close_all` de emergencia. Probado con un backend simulado del contrato; depende de `feat/bot-plan-api` para el uso real. Próximos pasos: probar con el backend real y alinear el prompt del agente.

## Agente controla el bot (P4)
El agente de la web (`backend/app/ai/tools.py`) ya no abre ni cierra operaciones: configura el plan y prende/apaga el bot. Nuevas herramientas `get_bot_plan`, `set_bot_plan` (cambio parcial, fuerza `mode=PAPER`), `start_bot`, `stop_bot` y `get_bot_status`, que llaman en proceso (ASGI) a `/api/bot/*` con un JWT del usuario enlazado por `POST /api/ai/bind`. Si el backend responde 409 con `missing_fields`, la herramienta los devuelve como `status: "missing_fields"` para que el modelo pregunte. `start_bot` sin `user_confirmed=true` no llama al backend y devuelve `needs_confirmation` con el plan. El prompt (reglas 6 y 9-12) pide: preguntar activos, estrategia, reparto, tamaño y límites ante pedidos vagos; resumir y pedir confirmación explícita avisando PAPER; no prometer ganancias; no ejecutar operaciones puntuales. Dependencia: endpoints de `feat/bot-plan-api` (sin ellos las herramientas responden `unavailable`). Validación manual con el contrato simulado (sin LLM real).

## Plan de inversión y control del bot (API)
Nuevo `backend/app/bot_plan.py` (modelos, validación, `missing_fields`, persistencia por usuario en `.iol/` y mapeo a las `Rules` del monitor) y router `backend/app/api/bot.py` (`GET/PUT /api/bot/plan`, `POST /api/bot/start|stop`, `GET /api/bot/status`), registrado en `main.py`. En `monitor.py`: el plan activo se persiste, el bot solo entra en los activos del plan con tope por activo y se bloquean entradas si el P&L cae bajo `max_drawdown_pct`. El agente solo configura y prende/apaga; no hay endpoint para operar a mano. Usa `allocate_portfolio` real (P2) con el último precio del monitor (sin precio: el activo queda fuera; sin ningún precio `/start` da 503). EQUAL y MANUAL funcionan; SCORE y VOL_PARITY quedan inválidos hasta tener fuente de datos. Validado en local con auth y reparto simulados (ver `backend/app/api/bot.md`). Próximo: conectar el agente de chat a estas rutas.

