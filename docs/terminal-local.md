# Guía técnica de Wiel

[Volver al README](../README.md)

## Ver la cuenta IOL desde la terminal local

Desde la raíz, instalá el backend con Python 3.12 o posterior.

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:ALLOWED_ORIGINS = "http://127.0.0.1:3000,http://localhost:3000"
.\.venv\Scripts\python.exe -m uvicorn app.local:app --host 127.0.0.1
```

La entrada local conserva la terminal y suma [indicadores, rankings y backtest](integracion-demo.md) en [Swagger](http://127.0.0.1:8000/docs). Estas tres rutas requieren PostgreSQL con históricos para responder con datos. Podés usar la terminal de IOL sin cargarlos. El despliegue sigue usando `app.main:app`.

Usá esta configuración en una máquina local de un único usuario. El SDK guarda los tokens en `backend/.iol/`, excluido de Git. El backend también acepta un token OAuth del MCP mediante la variable `IOL_MCP_ACCESS_TOKEN`.

En otra terminal, desde la raíz:

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev -- --hostname 127.0.0.1
```

Abrí `http://127.0.0.1:3000` y pulsá **Vincular IOL** y elegí los permisos en IOL. Para consultar alcanza con **Solo lectura**. El consentimiento es independiente del de Codex y usa el puerto local 8765 durante cinco minutos. Volvé a Wiel, pulsá **Reintentar** si aparece y, desde la cartera, elegí Argentina o Estados Unidos y pulsá **Actualizar**. Esta vista local consulta `get_portfolio` del [MCP oficial de IOL](https://mcp.invertironline.com/documentacion-tecnica).

### Datos de la terminal

La terminal local usa exclusivamente el MCP de IOL para los datos financieros. El backend admite únicamente las consultas enumeradas en `ReadTool`. No acepta nombres de herramientas desde el navegador. Las rutas de IOL se excluyen de Cloud Run y el proxy de Next.js se limita al desarrollo local.

- `get_asset_quote` trae el último precio T+1, la variación diaria, el volumen nominal y los niveles del libro. Se consulta cada 30 segundos después de la respuesta. El detalle del activo muestra la fecha y hora informadas por IOL en horario argentino. Las minigráficas acumulan observaciones de esta sesión.
- `get_options_chain` selecciona hasta cuatro contratos vigentes de GGAL del vencimiento más próximo, ordenados por cercanía al precio del subyacente. Se omiten los instrumentos sin cotización.
- `get_price_history` trae velas diarias de los últimos 240 días. Las velas intradiarias se calculan a partir de las transacciones del día de `get_intraday_prices`. Los intervalos sin transacciones quedan vacíos. Se actualizan cada minuto.
- `get_portfolio` devuelve saldos, posiciones y valuaciones por país. `get_access_mode` informa el permiso otorgado en IOL. Wiel solo consulta, incluso si la conexión tiene permisos más amplios. `get_activities` devuelve los movimientos y operaciones de los últimos 30 días.
- La simulación y el monitor corren en tu equipo. El chat y la voz usan Gemini. El panel de compras del chat usa el MCP de IOL con los permisos vigentes.

El directorio de OAuth se puede indicar mediante `WIEL_AUTH_DIR` para reutilizar una autorización local entre worktrees del mismo usuario. Usar un único proceso de FastAPI por directorio.


## Bot multiactivo de Wiel

En `/trading-system#monitor` se consulta el seguimiento y se inicia o pausa la simulación. El bot es local, para un usuario y un proceso. Funciona mientras el backend permanezca encendido y tenga autorización. Tras reiniciar FastAPI se recuperan la configuración, las tenencias y las últimas 200 ejecuciones virtuales, y se reanuda el estado guardado, incluida una sesión automática activa. El monitor no envía órdenes a IOL. Si cambiás el puerto de FastAPI, indicá el mismo en `frontend/.env.local` mediante `NEXT_PUBLIC_WIEL_PORT`.

- **Datos.** El MCP permite consultas por símbolo. El universo de `backend/app/scanner.py` contiene 21 acciones argentinas y 40 de EE. UU. El ranking por país usa los últimos 30 días calendario de volumen nominal de IOL con al menos cinco sesiones. Es una selección parcial del mercado. El historial se renueva cada 30 minutos y se consultan precios T+1 en cada ciclo. Hay 30 segundos de espera entre ciclos, más el tiempo de red. Se excluyen de la ejecución precios de más de cinco minutos. Las posiciones abiertas siguen bajo observación si salen del ranking.
- **Puntaje.** Tendencia, ruptura, reversión, impulso y volumen ponderan MACD, ADX direccional, posición entre bandas, volumen relativo con signo e impulso de cinco ruedas. Los pesos y filtros están en `scanner.py`. El modo Todas elige la estrategia elegible con mayor puntaje y conserva esa estrategia para evaluar el cierre. Los umbrales iniciales son 60 y 10. Las reglas son experimentales, sin calibración de rentabilidad. Si falta la vela de hoy se muestra la fecha de referencia del indicador.
- **Capital virtual.** Diez millones de ARS y diez mil USD independientes de la cuenta del broker. Se permiten hasta diez posiciones largas por mercado y una por símbolo. El límite de cada compra incluye la comisión configurada, inicialmente cero. Se redondea hacia abajo a unidades enteras. Una señal puede quedar sin ejecutar por efectivo, precio o cupos. Los precios corresponden a observaciones, sin modelar deslizamiento, profundidad ni ejecución intraperíodo.
- **Salidas.** Stop inicial 2 %, trailing 3 % desde el máximo. Tras ganar 5 % se activa un seguimiento de ganancias a 1,5 % del máximo. Al desactivar este último se toma ganancia en el objetivo. Los pisos nunca bajan. Se evalúan sobre los precios observados. Pausar detiene también los cierres automáticos.
- **Modos.** El automático abre y cierra según las reglas. En modo agente las propuestas se confirman en el panel o el chat y pueden caducar. El manual permite elegir entradas y cierres virtuales. Las acciones se registran solo en Wiel. La pestaña de operaciones IOL muestra los registros del broker. El laboratorio por activo usa otro libro de simulación en memoria del navegador y tres estrategias locales. Su backtest al cierre ejecuta en la apertura siguiente y valúa la posición final al último cierre. No representa un backtest conjunto del bot multiactivo.

### Sesión rápida, aprendizaje y recuperación

- **Controles.** Automático, Con agente y Manual se aplican en el acto. Pausar compras conserva la política de salidas elegida. Pausar todo detiene las decisiones automáticas, incluidos los stops, y mantiene el monitoreo. Cada activo tiene un selector para fijar su estrategia. Al cambiar la estrategia de una tenencia cambia su regla de puntaje. Los pisos de protección se conservan.
- **Tres horas.** Con el modo rápido habilitado, iniciar fija una hora de fin. En automático, al vencer se bloquean entradas y se cierran las posiciones al siguiente precio disponible. Sin conexión el cierre puede demorarse. El monitor espera 8 segundos entre ciclos más el tiempo de las consultas. Agrupa operaciones intradiarias por minuto. Con 14 a 17 velas usa MACD 4/9/3 y ADX 5. Desde 18 velas usa MACD 5/13/4 y ADX 7. Si faltan velas solo evalúa la protección por precio. No sustituye la señal intradiaria por una diaria.
- **Rotación.** La opción para completar cupos permite entradas exploratorias incluso bajo el umbral y fuera de los filtros normales. La salida por puntaje requiere un cruce descendente del umbral de salida. La reposición exige otra evaluación y una cotización posterior. Puede haber menos de 20 abiertas. Las comisiones, el retraso de los precios y el deslizamiento afectan la interpretación del resultado.
- **Árbol de decisión.** RVOL ≥ 1,3 suma 8 puntos de prioridad a volumen y ruptura. En otro caso ADX ≥ 22 favorece tendencia e impulso. El resto favorece reversión. De los últimos 200 eventos se toman hasta 20 cierres por estrategia, con +3 por ganancia, −3 por pérdida y cero por empate, acotados a ±15. El ajuste ordena las nuevas entradas y no modifica el puntaje base ni garantiza rendimientos.
- **Persistencia.** En `backend/.iol/`, `simulation.json` guarda saldos virtuales, ejecuciones, máximos, stops, preferencias y estado. `indicators.json` conserva históricos, velas intradiarias e indicadores. Al reconectar se consultan primero las posiciones abiertas. Se revisan los ticks intradiarios disponibles desde la última observación y la salida se simula al precio actual, sin inventar precios de ejecución durante cortes. La renovación OAuth se intenta 75 segundos antes del vencimiento al abrir una conexión. Ante fallos el monitor reintenta con demoras crecientes de 2 a 30 segundos. Si IOL revoca el permiso, se requiere volver a vincular.
- **PnL.** Realizado = efectivo + costo de las posiciones abiertas − capital inicial. Abierto = valor de mercado − costo. El total convierte el resultado estadounidense a ARS al cambio de IOL. El panel conserva el último total confirmado con su hora en el backend y en el almacenamiento local del navegador. Las tarjetas se consultan cada 4 segundos en Trading System y cada 6 en la terminal. El cálculo depende de los datos disponibles en cada ciclo.

### Avisos opcionales

En **Alertas** se puede configurar caída diaria (2 % por defecto), silencio por tipo de evento y activo (60 min), operaciones y salidas. Se distinguen posiciones virtuales y de IOL. El panel funciona sin canales externos.

- **Telegram.** Creá un bot dedicado con `/newbot` en [BotFather](https://t.me/BotFather). Pegá el token en el formulario local, generá el código y enviá el comando mostrado al bot en privado. Vinculá, guardá y probá el envío. Requiere un bot sin webhook activo. Los avisos envían símbolo y motivo a Telegram. El token y el identificador del chat se guardan en texto local en `backend/.iol/telegram.json`, excluido de Git. Usar solo en un equipo de confianza.
- **ChatGPT Dots.** Guardá la opción y copiá la instrucción generada a tu dot. Configurá el acceso al equipo y la revisión programada desde ChatGPT, y habilitá notificaciones móviles. Esta integración exporta únicamente avisos a `backend/.iol/dot-alerts.json`. No hay una llamada saliente ni una tarea creada automáticamente. Al desactivar la opción se vacía el archivo. Detené también la tarea en ChatGPT si la creaste.

## Conectar el MCP de Wiel en 1 comando (Claude, ChatGPT, Gemini, Antigravity)

Wiel expone su propio servidor **FastMCP (Streamable HTTP)** en `/mcp` (en Cloud Run: `https://wiel-api-yuhr7hkc7q-uc.a.run.app/mcp`, o en local: `http://127.0.0.1:8000/mcp`).

- **Claude Code:**
  ```bash
  claude mcp add --transport http wiel https://wiel-api-yuhr7hkc7q-uc.a.run.app/mcp
  ```
- **Gemini CLI:**
  ```bash
  gemini mcp add --transport http wiel https://wiel-api-yuhr7hkc7q-uc.a.run.app/mcp
  ```
- **Antigravity (`~/.gemini/config/mcp_config.json`):**
  ```json
  {
    "mcpServers": {
      "wiel": {
        "url": "https://wiel-api-yuhr7hkc7q-uc.a.run.app/mcp"
      }
    }
  }
  ```
- **Claude Desktop / ChatGPT (Custom Connector / MCP remoto):** pegar la URL `https://wiel-api-yuhr7hkc7q-uc.a.run.app/mcp`.

Herramientas disponibles (determinísticas, solo lectura o simulación `dry_run=True`):
`analyze_asset`, `get_macro_betas`, `get_top_volume`, `run_configurable_backtest`, `evaluate_strategy_dsl`, `simulate_deterministic_order`, `get_system_capabilities`.

## Publicación de la demo

El flujo deploy-pages.yml publica únicamente frontend/out. Para reproducir la exportación usá un worktree temporal sin frontend/src/app/api y definí GITHUB_PAGES=true, NEXT_PUBLIC_BASE_PATH=/dragonfly-iol y NEXT_PUBLIC_API_URL con el origen HTTPS de la API. No cargues credenciales en variables públicas.

## Compras desde el chat local

Usá la terminal en desarrollo en el puerto 3000 en un equipo personal. La credencial IOL es compartida por el proceso local. Iniciá sesión en Wiel, conectá IOL y verificá qué cuenta está vinculada. **El permiso automático no identifica un entorno de prueba. Una confirmación puede enviar una orden con dinero real.**

1. Tocá **Compras IOL** o escribí «necesito levantar 20 operaciones, dividí mi capital y abrilas con estrategias genéricas». Elegí la cuenta y autorizá la lectura. La propuesta es temporal y no se guarda en el historial.
2. Revisá de 1 a 20 compras limitadas T+1. Wiel divide el 99% del efectivo disponible en esa moneda, redondea cantidades hacia abajo y limita cada una a la primera oferta. La reserva no garantiza cubrir las comisiones. Alterna cinco criterios sobre un universo predefinido con datos de hasta cinco minutos de antigüedad. No vende posiciones para financiar compras.
3. Elegí una compra y pulsá **Validar** antes de tres minutos. Si IOL pide confirmación externa, usá el enlace de IOL. Si la validación es directa en modo automático, revisá advertencias y pulsá **Confirmar y enviar** en 60 segundos. Una DDJJ pendiente requiere intervención en IOL.
4. Consultá el estado con el número de orden o en Movimientos. Una orden enviada puede seguir pendiente. Ante una interrupción, revisá IOL antes de volver a prepararla. No hay reintentos de envío ni validación en lote.
