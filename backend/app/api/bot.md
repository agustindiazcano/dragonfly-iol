# API del bot (`/api/bot`)

Principio: el agente (IA) **no abre ni cierra operaciones**. Lo hace el bot (el monitor). El agente solo configura el plan y prende o apaga el bot. Si el usuario dice «invertí toda la plata», el agente debe pedir activos, estrategia, reparto y límites de riesgo antes de prender. Solo PAPER.

Todos los endpoints exigen sesión (`Authorization: Bearer`, igual que el resto de `/api`). El bot corre únicamente en la terminal local (con `K_SERVICE`, `/start` responde 503).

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
| `POST /api/bot/start` `{"confirm_all_in":bool}` | 403 si `mode != PAPER`. 409 con `missing_fields` si el plan es inválido. Con `ALL_IN` y sin `confirm_all_in=true`: 409 con `missing_fields:["confirm_all_in"]`. 503 si falta `allocate_portfolio` o se corre en la nube. 409 si el monitor está bloqueado por riesgo o corre con el plan de otro usuario. |
| `POST /api/bot/stop` | Pausa las decisiones. No cierra posiciones. |
| `GET /api/bot/status` | `{"running","plan","positions":[...],"pnl"}`. |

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
