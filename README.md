# Wiel

App de inversiones que usa el MCP de [InvertirOnline](https://www.invertironline.com/).

## Stack
- **Frontend:** Next.js + TypeScript (`frontend/`)
- **Backend:** Python + FastAPI (`backend/`)
- **Deploy:** Google Cloud con Terraform
- **CI/CD:** GitHub Actions

## Estructura
```
backend/    API FastAPI
frontend/   App Next.js
AGENTS.md   Reglas de trabajo
PENDING.md  Tareas pendientes
LASTCONTEXT.md  Último contexto de trabajo
```

## Flujo de trabajo
Una rama por tarea, commits atómicos y PR hacia `main`. Detalles en [AGENTS.md](AGENTS.md).

## Ver la cuenta IOL desde la terminal local

Desde la raíz, instalá el backend con Python 3.12 o posterior.

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1
```

Usá esta configuración en una máquina local de un único usuario. El SDK guarda los tokens en `backend/.iol/`, excluido de Git. El backend también acepta un token OAuth del MCP mediante la variable `IOL_MCP_ACCESS_TOKEN`.

En otra terminal, desde la raíz:

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev -- --hostname 127.0.0.1
```

Abrí `http://127.0.0.1:3000` y entrá en **Cuenta IOL** dentro de la cartera. Pulsá **Vincular IOL** y elegí **Solo lectura** en IOL. El consentimiento es independiente del de Codex y usa el puerto local 8765 durante cinco minutos. Volvé a Wiel, elegí Argentina o Estados Unidos y pulsá **Actualizar**. Esta vista local consulta `get_portfolio` del [MCP oficial de IOL](https://mcp.invertironline.com/documentacion-tecnica).

### Datos de la terminal

La terminal local usa exclusivamente el MCP de IOL para los datos financieros. El backend admite únicamente las consultas enumeradas en `ReadTool`. No acepta nombres de herramientas desde el navegador. Las rutas de IOL se excluyen de Cloud Run y el proxy de Next.js se limita al desarrollo local.

- `get_asset_quote` trae el último precio T+1, la variación diaria, el volumen nominal y los niveles del libro. Se consulta cada 30 segundos después de la respuesta. El detalle del activo muestra la fecha y hora informadas por IOL en horario argentino. Las minigráficas acumulan observaciones de esta sesión.
- `get_options_chain` selecciona hasta cuatro contratos vigentes de GGAL del vencimiento más próximo, ordenados por cercanía al precio del subyacente. Se omiten los instrumentos sin cotización.
- `get_price_history` trae velas diarias de los últimos 240 días. Las velas intradiarias se calculan a partir de las transacciones del día de `get_intraday_prices`. Los intervalos sin transacciones quedan vacíos. Se actualizan cada minuto.
- `get_portfolio` devuelve saldos, posiciones y valuaciones por país. `get_access_mode` informa el permiso otorgado en IOL. Wiel solo consulta, incluso si la conexión tiene permisos más amplios. `get_activities` devuelve los movimientos y operaciones de los últimos 30 días.
- Los indicadores, alertas, consultas del chat y cálculos hipotéticos son locales. La terminal no genera órdenes, no mueve fondos y no cambia el permiso de la cuenta.

El directorio de OAuth se puede indicar mediante `WIEL_AUTH_DIR` para reutilizar una autorización local entre worktrees del mismo usuario. Usar un único proceso de FastAPI por directorio.

## Bot multiactivo de Wiel

En `/trading-system#monitor` se consulta el seguimiento y se inicia o pausa la simulación. El bot es local, para un usuario y un proceso. Funciona mientras el backend permanezca encendido y tenga autorización. Tras reiniciar FastAPI se recuperan la configuración, las tenencias y las últimas 200 ejecuciones virtuales, y se debe reanudar el bot. Ninguna acción envía órdenes a IOL. Si cambiás el puerto de FastAPI, indicá el mismo en `frontend/.env.local` mediante `NEXT_PUBLIC_WIEL_PORT`.

- **Datos.** El MCP permite consultas por símbolo. El universo de `backend/app/scanner.py` contiene 21 acciones argentinas y 40 de EE. UU. El ranking por país usa los últimos 30 días calendario de volumen nominal de IOL con al menos cinco sesiones. Es una selección parcial del mercado. El historial se renueva cada 30 ciclos y se consultan precios T+1 en cada ciclo. Hay 30 segundos de espera entre ciclos, más el tiempo de red. Se excluyen de la ejecución precios de más de cinco minutos. Las posiciones abiertas siguen bajo observación si salen del ranking.
- **Puntaje.** Tendencia, ruptura, reversión, impulso y volumen ponderan MACD, ADX direccional, posición entre bandas, volumen relativo con signo e impulso de cinco ruedas. Los pesos y filtros están en `scanner.py`. El modo Todas elige la estrategia elegible con mayor puntaje y conserva esa estrategia para evaluar el cierre. Los umbrales iniciales son 60 y 10. Las reglas son experimentales, sin calibración de rentabilidad. Si falta la vela de hoy se muestra la fecha de referencia del indicador.
- **Capital virtual.** Diez millones de ARS y diez mil USD independientes de la cuenta del broker. Se permiten hasta diez posiciones largas por mercado y una por símbolo. El límite de cada compra incluye la comisión configurada, inicialmente cero. Se redondea hacia abajo a unidades enteras. Una señal puede quedar sin ejecutar por efectivo, precio o cupos. Los precios corresponden a observaciones, sin modelar deslizamiento, profundidad ni ejecución intraperíodo.
- **Salidas.** Stop inicial 2 %, trailing 3 % desde el máximo. Tras ganar 5 % se activa un seguimiento de ganancias a 1,5 % del máximo. Al desactivar este último se toma ganancia en el objetivo. Los pisos nunca bajan. Se evalúan sobre los precios observados. Pausar detiene también los cierres automáticos.
- **Modos.** El automático abre y cierra según las reglas. En modo agente las propuestas se confirman en el panel o el chat y pueden caducar. El manual permite elegir entradas y cierres virtuales. Las acciones se registran solo en Wiel. La pestaña de operaciones IOL muestra los registros del broker. El laboratorio por activo usa otro libro de simulación en memoria del navegador y tres estrategias locales. Su backtest al cierre ejecuta en la apertura siguiente y valúa la posición final al último cierre. No representa un backtest conjunto del bot multiactivo.

### Avisos opcionales

En **Alertas** se puede configurar caída diaria (2 % por defecto), silencio por tipo de evento y activo (60 min), operaciones y salidas. Se distinguen posiciones virtuales y de IOL. El panel funciona sin canales externos.

- **Telegram.** Creá un bot dedicado con `/newbot` en [BotFather](https://t.me/BotFather). Pegá el token en el formulario local, generá el código y enviá el comando mostrado al bot en privado. Vinculá, guardá y probá el envío. Requiere un bot sin webhook activo. Los avisos envían símbolo y motivo a Telegram. El token y el identificador del chat se guardan en texto local en `backend/.iol/telegram.json`, excluido de Git. Usar solo en un equipo de confianza.
- **ChatGPT Dots.** Guardá la opción y copiá la instrucción generada a tu dot. Configurá el acceso al equipo y la revisión programada desde ChatGPT, y habilitá notificaciones móviles. Esta integración exporta únicamente avisos a `backend/.iol/dot-alerts.json`. No hay una llamada saliente ni una tarea creada automáticamente. Al desactivar la opción se vacía el archivo. Detené también la tarea en ChatGPT si la creaste.

## Tests
No hay tests por el momento.
