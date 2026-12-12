# API del bot (`/api/bot`)

Principio: el agente (IA) **no abre ni cierra operaciones**. Lo hace el bot (el monitor). El agente solo configura el plan y prende o apaga el bot. Si el usuario dice «invertí toda la plata», el agente debe pedir activos, estrategia, reparto y límites de riesgo antes de prender. Solo PAPER.

Todos los endpoints exigen sesión (`Authorization: Bearer`, igual que el resto de `/api`). El bot corre en la terminal local (monitor global en memoria) y en la nube (Cloud Run, modo tick, por usuario; ver más abajo). En Cloud Run (`K_SERVICE`) el modo nube está activo por defecto; `WIEL_BOT_CLOUD=0` lo desactiva (y `/start` vuelve a dar 503).

## Plan (JSON)
```json
{"capital":{"mode":"ALL_IN|FRACTION|AMOUNT","value":null,"currency":"ARS|USD"},
 "assets":[{"symbol":"GGAL","market":"bcba|nyse|nasdaq|crypto","weight":null}],
 "allocation_method":"EQUAL|MANUAL|SCORE|VOL_PARITY",
 "strategy":{"id":"WEIGHTED_SCORE|QUANT_MOMENTUM|MEAN_REVERSION|CUSTOM_DSL|FIXED","params":{}},
 "sizing":"FIXED|VOL_TARGET|QUARTER_KELLY",
 "risk":{"max_position_pct":50,"stop_loss_pct":3,"take_profit_pct":8,"max_drawdown_pct":10},
 "daytrading":false,"mode":"PAPER"}
```
Los `*_pct` van en porcentaje (10 = 10 %). `weight` va de 0 a 1. `capital.value` es una fracción 0..1 con `FRACTION` y un monto con `AMOUNT`; con `ALL_IN` es `null`.
Respuesta de plan: `{"plan", "valid", "missing_fields", "warnings"}`.

## Endpoints
| Método y ruta | Qué hace |
|---|---|
| `GET /api/bot/plan` | Plan del usuario con `valid`, `missing_fields` y `warnings`. |
| `PUT /api/bot/plan` | Merge parcial (objetos se fusionan; `assets` y escalares se reemplazan). 422 si un valor no cumple el contrato. |
| `POST /api/bot/start` `{"confirm_all_in":bool}` | 403 si `mode != PAPER`. 409 con `missing_fields` si el plan es inválido. Con `ALL_IN` y sin `confirm_all_in=true`: 409 con `missing_fields:["confirm_all_in"]`. 503 si falta `allocate_portfolio` o hay apagado global en la nube. 409 si no hay conexión IOL del usuario (nube), si el bot está bloqueado por riesgo o (local) corre con el plan de otro usuario. En la nube el reparto se calcula en el primer ciclo. |
| `POST /api/bot/stop` | Pausa las decisiones. No cierra posiciones. |
| `GET /api/bot/status` | `{"running","plan","positions":[...],"pnl"}`. En la nube suma `cloud`: `stop_reason`, `last_status`, `last_error`, `consecutive_errors`, `last_tick_at`, `allocation`, `locked`, `orders`, `events`. |
| `GET /api/bot/cloud-check` | Diagnóstico del modo nube: base, esquema, apagado global, autenticación del tick configurada, último tick, cantidad de bots encendidos (agregado) y estado propio. Sin datos de otros usuarios ni credenciales. |
| `POST /internal/bot/tick` | Solo Cloud Scheduler (OIDC) o secreto compartido en `X-Tick-Secret`. 401 sin credencial, 403 inválida, 503 sin configuración. No es para usuarios ni para el front. |

No existe endpoint para abrir o cerrar posiciones a mano.

## Cómo se aplica el plan en el monitor
- **Persistencia:** el plan por usuario se guarda en `backend/.iol/bot-plan-<user_id>.json` (store del monitor, sin esquema SQL). El plan activo (`plan`, `plan_owner`, `plan_alloc`) se guarda también en `simulation.json`.
- **Capital:** se toma del efectivo virtual del monitor (AR en ARS, US en USD). `ALL_IN` = todo, `FRACTION` = fracción, `AMOUNT` = monto solo en el mercado de esa moneda.
- **Reparto:** `app.execution.allocation.allocate_portfolio` (P2), una vez por mercado (AR en ARS, US en USD) con assets `{symbol, price, weight, score:null, vol:null}`. El precio es el último del monitor (filas y posiciones); no se inventa: un activo sin precio queda fuera con warning y, si ninguno tiene precio, `/start` responde 503 («esperá a que el monitor cotice», y dispara `watch()`). `max_position_pct` va en puntos porcentuales y se aplica sobre la caja de cada mercado; `one_way_total_rate = fee/100` (decimal). Los montos son netos de costos y limitan cada compra (`plan_alloc`). En MANUAL los pesos se renormalizan dentro de cada mercado. `SCORE` y `VOL_PARITY` marcan el plan inválido (aún no hay fuente de score/vol); usá `EQUAL` o `MANUAL`.
- **Reglas:** `mode=auto`, sin cortos, apalancamiento ni opciones. `stop_loss_pct`→`stop`, `take_profit_pct`→`target` (sin take profit: `protect` apagado), `daytrading`→`fast`. Estrategias: `WEIGHTED_SCORE`→Todas, `QUANT_MOMENTUM`→Impulso, `MEAN_REVERSION`→Reversión; `CUSTOM_DSL` y `FIXED` aún no se ejecutan (aviso y se usan señales Todas).
- **Límites:** con el bot corriendo el monitor bloquea entradas fuera de los activos del plan y, si el P&L de un mercado cae bajo `-max_drawdown_pct`, bloquea nuevas entradas (se reutiliza el bloqueo `locked`). Las posiciones abiertas siguen con stop/trailing.
- Cripto no está soportado: el plan queda inválido.

## Validación manual (PAPER)
`uvicorn` local con auth sobrescrita y precios sembrados en `monitor.rows` (sin red), con la `allocation` real de `main`. Resultados: plan vacío → 409 con `missing_fields`; `SCORE` → 409 por falta de fuente; sin precios → 503; `ALL_IN` sin confirmar → 409; `mode=LIVE` → 403; EQUAL y MANUAL con precios → 200 con montos > 0 (p. ej. FRACTION 0.5 y tope 40 %: GGAL 2.000.000); activo sin precio → warning y queda fuera; stop → `running=false`.


## Bot en la nube (modo tick)
Cloud Scheduler llama cada minuto a `/internal/bot/tick`; cada tick corre UNA iteración del mismo `Monitor` de la terminal (`app/monitor.py`, ahora con `state=`/`sink=` opcionales para no usar `.iol/`) por cada usuario con el bot encendido. Estado, órdenes simuladas, P&L y auditoría viven en Cloud SQL (`app/bot_cloud.sql`, tablas `bot_cloud_*` creadas al primer uso; no se toca `backend/db/schema.sql`). Código: `app/bot_cloud.py`, `app/api/bot_internal.py`. Infra y costos: `infra/terraform/README-bot-cloud.md`.

- **Datos:** velas diarias (caché compartida de 6 h, solo mercado público) y cotizaciones con la conexión IOL del usuario (`iol_connections`, solo lecturas `get_price_history`, `get_intraday_prices`, `get_asset_quote`). Sin conexión IOL no se prende. No hay fallback a fuentes públicas todavía.
- **Horarios:** AR 11:00-17:00 y US 9:30-16:00 (hora local de cada mercado), lun-vie, sin feriados (una cotización vencida deja el ciclo en `cotizacion_pendiente`). Fuera de rueda no se opera. Daytrading: sin entradas en los primeros 15 min y se cierra todo 5 min antes del cierre.
- **Límites:** tope por posición (`plan_alloc` + `max_position_pct`), stop, take profit y trailing del monitor. `max_drawdown_pct` o la pérdida máxima del monitor cierran todo al último precio simulado y apagan el bot (`stop_reason`).
- **Idempotencia:** bloqueo asesor de Postgres por usuario, ventana mínima de 20 s entre ticks del mismo usuario y clave `símbolo:lado:barra` única por usuario en `bot_cloud_orders`; el estado y las órdenes se guardan en una sola transacción.
- **Kill switches:** por usuario (`POST /stop`); global por variable `BOT_CLOUD_DISABLED=1`, por fila `bot_cloud_config('global_off','1')` o pausando el job; automático tras 5 errores seguidos (`errores_repetidos`) o por riesgo. `mode != PAPER` sigue dando 403.
- **Presupuesto de tiempo:** 45 s por tick, 25 s por usuario, 3 usuarios en paralelo; un usuario con error no frena a los demás.
- **Límites conocidos:** el reparto usa el último cierre diario (no el precio en vivo); `SCORE`/`VOL_PARITY` siguen sin soporte; `CUSTOM_DSL` y `FIXED` usan señales `Todas`; el ranking es Top 10 por mercado entre los activos del plan; con muchos usuarios (más de unos 20) conviene subir `max-instances` o dividir el tick.

## Usos de `K_SERVICE` (backend/app) clasificados
(a) bloqueo de capacidad: se resolvió para que funcione en la nube. (b) control de seguridad: se mantiene.
| Lugar | Qué hace | Clase | Decisión |
|---|---|---|---|
| `api/bot.py` (/start) | 503 «el bot corre solo en la terminal local» | (a) | Reemplazado por el modo nube por usuario. Solo queda 503 si `WIEL_BOT_CLOUD=0`. |
| `main.py` lifespan | No arranca el `monitor` global al iniciar en Cloud Run | (a), resuelto de otro modo | Se mantiene: el monitor global es un singleton en memoria compartido; en la nube lo reemplaza el tick por usuario. |
| `ai/tools.py` `_iol_quote` (245, 247) | En la nube solo usa la conexión IOL del usuario; el fallback a la conexión local solo existe sin `K_SERVICE` | (b) | Se mantiene: la conexión local es de una sola cuenta en un archivo y no se debe ofrecer a usuarios de la web. En la nube ya funciona con `iol_connections`. |
| `ai/tools.py` get_quotes (301) | Consulta IOL en la nube solo con sesión Wiel vinculada | (b) | Se mantiene (evita usar credenciales ajenas). Con sesión funciona; sin sesión hay referencia pública. |
| `ai/tools.py` get_portfolio_composition (886) | Sin sesión Wiel, en la nube no se lee la cartera local autorizada | (b) | Se mantiene. Con sesión funciona por `iol_connections` (solo lectura, filtrado por usuario). |
| `ai/orders.py` (215, 254) — P8 | Caja base y bloqueo de riesgo: en la nube usa el estado guardado del usuario (`user_state`), no el monitor global | (a), ya resuelto por P8 | Se mantiene. El tope por posición ya lee el plan de Cloud SQL vía `bot_plan.load_plan`. |
| `ai/live.py` (72) | Quita los orígenes de desarrollo (localhost) en la nube | (b) | Se mantiene: es un control de CORS/orígenes de la voz. |
| `auth.py` (54) | Sin `JWT_SECRET` en la nube responde 503; no usa el secreto efímero de desarrollo | (b) | Se mantiene: evita sesiones forjables o inválidas entre instancias. |
| `local.py` (7) | Los routers `/quant` y `/backtest` solo se registran localmente | (b) | Se mantiene: son endpoints sin autenticación sobre una base que en la nube no tiene los datos cargados (pendiente aparte). Habilitarlos exigiría autenticación y carga de datos. |
| `main.py` (513) | El router `local_iol` (cartera, monitor y vinculación de la cuenta local) solo se monta localmente | (b) | Se mantiene: expone la cuenta IOL local, tokens y comandos del monitor global sin sesión de usuario. |
| `mcp_server/local_terminal.py` (48) | La confirmación nativa de Windows exige escritorio local | (b) | Se mantiene: es la confirmación humana de acciones del MCP local. |
| `portfolio_local.py` (60, 73) | El guardado cifrado con DPAPI de Windows solo existe localmente | (b) | Se mantiene: guarda credenciales/cartera en el equipo del titular. En la nube la cartera va por `iol_connections` (cifrada con Fernet). |

El agente de la web ya funcionaba de punta a punta con la sesión del usuario (`get_bot_plan`, `set_bot_plan`, `start_bot`, `stop_bot`, `get_bot_status` llaman a `/api/bot/*` en proceso; `get_portfolio_composition` y `get_iol_connection` usan `iol_cloud` con `iol_connections`). Lo único que lo impedía era el 503 de `/start`. `start_bot` sigue exigiendo `user_confirmed=true` y el agente nunca abre ni cierra operaciones a mano.

## Validación manual del modo nube (PostgreSQL 16 local)
`backend/scripts/manual_bot_cloud_check.py` (no es una suite de tests): simula `K_SERVICE=1`, crea 3 usuarios, sustituye solo las lecturas de IOL por datos sintéticos y llama al tick con el cliente ASGI. Verifica: 401 sin credencial, 403 con credencial inválida o JWT de usuario, `/start` 200 en la nube y 403 con `mode=LIVE`, órdenes solo en activos del plan, tope por posición y monto, aislamiento entre usuarios, ticks repetidos y concurrentes sin duplicar, persistir dos veces los mismos eventos inserta 0, apagado por usuario, drawdown (cierra y apaga), errores repetidos, apagado global por variable y por fila, `cloud-check` y auditoría. No prueba IOL real ni Cloud Scheduler real.
