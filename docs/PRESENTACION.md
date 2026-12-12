# Wiel — Presentación

**Wiel** es una app de inversiones para el mercado argentino y de EE. UU. que une datos de mercado, tu cuenta de InvertirOnline (IOL) y un agente de inteligencia artificial que te responde con tus propios datos.

- App: https://agustindiazcano.github.io/dragonfly-iol/
- Recorrido guiado: https://agustindiazcano.github.io/dragonfly-iol/recorrido/

## El problema
Operar bien exige mirar gráficos, indicadores, tu cartera y las reglas de tu broker en pantallas distintas. Wiel lo junta y deja que lo consultes hablando.

## Qué hace

| Área | Qué ofrece |
|---|---|
| Mercado | Cotizaciones cada 30 segundos, velas de 5 minutos a 1 día, MACD, Bollinger, volumen, ranking, betas y régimen de mercado. |
| Cuenta de IOL | Un clic en «Conectar IOL», autenticás en IOL y Wiel guarda la conexión cifrada en tu cuenta. Ves saldo, cartera, operaciones y stops. |
| Agente (texto y voz) | Responde con tus datos reales, cita la ayuda oficial de IOL, avisa cuando no hay operaciones abiertas y comparte contexto entre chat y voz. |
| Simulador | Comprar, cerrar, poner o sacar stops y cambiar de estrategia, siempre con confirmación en pantalla. |
| Bot | Hasta 20 operaciones a la vez con estrategias genéricas, stops, objetivo y trailing, y alertas por Telegram. |
| Cuenta de Wiel | Registro con email y contraseña. Bot, estrategias y chats se guardan y se recuperan en cualquier equipo. |
| MCP | Conectá Claude, ChatGPT, Gemini u otras herramientas a los datos y análisis de Wiel. |

## Cómo se usa
1. Registrate con email y contraseña. No hace falta verificar el email.
2. Tocá **Conectar IOL** y autenticá en InvertirOnline.
3. Abrí el agente (botón flotante abajo a la derecha) y preguntá: «¿Cuál es mi saldo?», «¿Tengo operaciones abiertas?».
4. Pedí una operación: el agente la propone y vos confirmás en 60 segundos.
5. Para repartir el capital, el bot trabaja con hasta 20 posiciones y vos elegís el modo: manual, agente o automático.

## Límites
- Las operaciones del chat y del bot son simuladas: Wiel no envía órdenes reales a IOL por ahora.
- Todo cambio pide confirmación explícita.
- Máximo 20 operaciones simultáneas y 10 por mercado. Apalancamiento y opciones vienen apagados.
- La conexión con IOL usa el permiso que elegís al autenticar.
- El monitor del bot y las alertas corren en la terminal local.
- Wiel es una herramienta educativa y de análisis; no es asesoramiento financiero.

## Tecnología
Frontend Next.js y TypeScript en GitHub Pages. Backend FastAPI en Google Cloud Run con Cloud SQL. Integración con el MCP de InvertirOnline mediante OAuth con PKCE, con tokens cifrados. Despliegue con GitHub Actions y Terraform.

## Próximos pasos
Órdenes reales con confirmación explícita, bot en la nube para el sitio público, y perfil de inversor para sugerir estrategias.

## Recorrido sobre la app real
Desde el botón «Recorrido» (o `/recorrido`) se lanzan tres recorridos de un minuto: la app, el agente y el bot. Wieli maneja la aplicación de verdad, con subtítulos en texto negro. Todo es simulación PAPER y no es asesoramiento financiero; el recorrido nunca compra, vende ni enciende el bot. Sin cuenta, el modo demostración DEMO / PAPER muestra la terminal real sin datos de usuario.
