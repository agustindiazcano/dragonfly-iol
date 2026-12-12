# Sesiones intradiarias para el simulador (`session.py`)

Adapta `quant/daytrading.py` a una secuencia de velas de `5m` o `15m`. Es una función pura: no usa base de datos, red, reloj ni órdenes. Solo simulación (PAPER, `dry_run=True`). Entrega para el integrador de `feat/backtest-integracion`; no modifica `runner.py`.

## Firma

```python
from app.backtest.session import evaluate_session

decisiones = evaluate_session(
    *,
    bars,            # Sequence[OHLCBar], una sola sesión local, orden cronológico
    snapshots,       # Sequence[IndicatorSnapshot], uno por vela, mismo timestamp
    session_open,    # datetime con zona horaria (ej. 11:00 Buenos Aires)
    session_close,   # datetime con zona horaria (ej. 17:00 Buenos Aires)
    rank,            # int >= 1, objeto con .rank (VolumeRank) o None
    commission_bps,  # comisión total IDA Y VUELTA en puntos básicos
    slippage_bps=0.0,                  # opcional, ida y vuelta, bps
    daytrading=None,                   # opcional, DaytradingConfig
    has_open_position_by_bar=None,     # opcional, Sequence[bool]
) -> tuple[SessionBarEvaluation, ...]  # una por vela
```

## Unidades

| Dato | Unidad |
|---|---|
| `timestamp` de velas y snapshots | datetime aware; se compara en UTC. Es el instante en que la vela cerró y el snapshot estaba disponible |
| `commission_bps`, `slippage_bps` | puntos básicos de ida y vuelta (`50` = 0,50 %) |
| `round_trip_cost_pct` | puntos porcentuales (`0.5`); `round_trip_cost_rate` es decimal (`0.005`) |
| `adr_pct` (del snapshot) | puntos porcentuales (`2.5` = 2,5 %) |
| `rvol` (del snapshot) | ratio (`1.3` = 130 % del promedio de esa franja) |
| `rank` | posición 1-indexada en el ranking previo a la sesión; pasa si `rank <= 20` (configurable en `DaytradingConfig.top_volume_limit`) |

Reglas aplicadas: bloqueo de entradas los primeros 15 minutos, `RVOL >= 1.3`, `ADR% >= 4 x costo ida y vuelta`, Top N por volumen y cierre EOD 15 minutos antes del cierre. Si falta `rank`, `rvol` o `adr_pct`, la entrada se bloquea (`MISSING_*`).

## Resultado por vela

`SessionBarEvaluation` incluye `timestamp_utc`, `timestamp_local`, `phase` (`PRE_SESSION`, `OPENING_BLACKOUT`, `ACTIVE`, `EOD_FLAT`, `CLOSED`), `round_trip_cost_bps/pct/rate`, `block_reasons` y estos campos para el simulador:

| Campo | Significado |
|---|---|
| `allow_entry` | la vela actual permite entrar |
| `can_schedule_next_bar_entry` | se puede abrir en la apertura de la vela siguiente (señal en `i`, fill en `i+1`) |
| `must_close_if_open` / `force_close` | cerrar al `close` de ESTA vela (`close_execution = BAR_CLOSE`), nunca en la siguiente |
| `executable` | `False` si la vela cae antes de la apertura o desde el cierre |
| `is_truncated_session`, `missing_eod_window` | la serie termina antes de la ventana EOD |

## Cómo evitar ejecutar después del cierre

1. Operar con señal en el cierre de la vela `i` y fill en la apertura de `i+1` solo si `can_schedule_next_bar_entry` es `True`. Esto bloquea la entrada si `i+1` cae en `EOD_FLAT`, es de otra sesión o no existe.
2. Con posición abierta, cerrar en el `close` de la primera vela con `must_close_if_open=True`, sin esperar la vela siguiente.
3. Si falta la vela de la ventana EOD (media jornada, corte de datos), la última vela disponible se marca `TRUNCATED_SESSION_LAST_BAR` y fuerza el cierre allí, para no arrastrar posiciones overnight. Ojo: la última vela de la serie recibida siempre se trata como última de la sesión; si el integrador parte la serie, debe pasar la sesión completa.
4. Ignorar velas con `executable=False`.
5. Llamar una vez por sesión local: velas de otra fecha local lanzan `ValueError`. Para varias sesiones, agrupar antes con `group_bars_by_local_session`.

## Ejemplo mínimo

```python
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from app.backtest.session import evaluate_session
from app.execution.risk import OHLCBar
from app.schemas.contracts import IndicatorSnapshot

art = ZoneInfo("America/Argentina/Buenos_Aires")
ts = datetime(2026, 11, 2, 14, 15, tzinfo=timezone.utc)   # 11:15 Buenos Aires
bars = [OHLCBar(10, 11, 9, 10, timestamp=ts)]
snaps = [IndicatorSnapshot(symbol="GGAL", timestamp=ts, timeframe="5m", rvol=1.5, adr_pct=3.0)]
r = evaluate_session(
    bars=bars, snapshots=snaps,
    session_open=datetime(2026, 11, 2, 11, 0, tzinfo=art),
    session_close=datetime(2026, 11, 2, 17, 0, tzinfo=art),
    rank=3, commission_bps=50,
)[0]
# r.phase == ACTIVE, r.round_trip_cost_pct == 0.5. Con una sola vela la serie
# termina ahí, así que r queda marcada como última (TRUNCATED_SESSION_LAST_BAR).
```

## Validación manual (local, sin tests automáticos)

Con `PYTHONPATH=backend`, BCBA 2026-11-02 (UTC-3) y NYSE 2026-11-02 (EST) y 2026-03-09 (EDT), velas de 5m/15m, costo 50 bps:

| Caso | Resultado |
|---|---|
| 11:00 y 11:10 ART (14:00Z, 14:10Z) | `OPENING_BLACKOUT`, entrada bloqueada |
| 11:15 ART con RVOL 1,5 y ADR 3,0 | `ACTIVE`, entrada permitida |
| 16:40 ART | entrada bloqueada por `NEXT_BAR_IN_EOD_FLAT` |
| 16:45 ART con posición | `FORCE_CLOSE_EOD` en `BAR_CLOSE` |
| 17:00 ART en adelante | `CLOSED`, `executable=False` |
| NYSE 09:30/09:45 | 14:30Z/14:45Z en EST y 13:30Z/13:45Z en EDT (cambio de horario correcto) |
| RVOL 1,29 / 1,30 | `LOW_RVOL` / pasa |
| ADR 1,99 / 2,00 con 50 bps (4 x 0,5) | `LOW_ADR` / pasa |
| `rank` 20 / 21 / `None` | pasa / `NOT_IN_TOP_VOLUME` / `MISSING_TOP_VOLUME` |
| Datos hasta 16:30 con posición | última vela: `TRUNCATED_SESSION_LAST_BAR`, cierre en su `close` |
| `session_open` naive, bps negativos, velas de otro día | `ValueError` |

## Limitaciones

- No decide la señal de entrada ni el tamaño: solo compuertas de sesión, actividad y costos.
- Los horarios de feriados o medias jornadas deben llegar en `session_open`/`session_close`.
- Si la ingesta etiqueta las velas con la hora de apertura y no la de cierre, el integrador debe correr el timestamp una vela para evitar sesgo de futuro.
- No integrado todavía en `runner.py` (intradía sigue devolviendo 422).
