"""Bot en la nube (Cloud Run) en modo «tick». Solo PAPER.

Un Cloud Scheduler llama cada minuto a POST /internal/bot/tick. Cada tick toma los usuarios con el bot
encendido (Cloud SQL), y para cada uno corre UNA iteración del mismo Monitor de la terminal local
(app.monitor) con un estado propio guardado en la base. No hay loop en el proceso web: la instancia puede
dormir entre ticks. Las órdenes son simuladas; no se envía nada a IOL (solo lecturas de mercado).

Garantías:
- Un bloqueo asesor de Postgres por usuario evita ticks concurrentes sobre el mismo usuario.
- Cada orden se guarda con clave idempotente (símbolo:lado:barra) y único (user_id, idem_key).
- Todo el estado se lee y escribe filtrado por user_id.
"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from app import bot_plan
from app.config import get_settings
from app.db import get_connection
from app.monitor import Monitor, now as monitor_now

log = logging.getLogger("wiel.bot_cloud")
READ_TOOLS = {"get_asset_quote", "get_price_history", "get_intraday_prices"}
HISTORY_TTL = timedelta(hours=6)
MIN_TICK_GAP = timedelta(seconds=20)  # dos ticks seguidos sobre un usuario dentro de esta ventana se ignoran
MARKET_HOURS = {  # mercado: (zona, apertura, cierre) en hora local; sin feriados (cotización vencida = sin operar)
    "AR": (ZoneInfo("America/Argentina/Buenos_Aires"), (11, 0), (17, 0)),
    "US": (ZoneInfo("America/New_York"), (9, 30), (16, 0)),
}
WARMUP_MINUTES = 15  # daytrading: sin entradas en los primeros minutos de la rueda
EOD_MARGIN = timedelta(minutes=5)  # daytrading: cierra todo antes del cierre

_schema_ready = False


# ---------------------------------------------------------------- utilidades
def enabled() -> bool:
    """Modo nube: por defecto activo en Cloud Run (K_SERVICE). WIEL_BOT_CLOUD=1/0 fuerza el valor."""
    import os
    forced = os.getenv("WIEL_BOT_CLOUD")
    if forced is not None:
        return forced.strip() == "1"
    return bool(os.getenv("K_SERVICE"))


def jlog(event: str, severity: str = "INFO", **fields: Any) -> None:
    """Log estructurado (una línea JSON; Cloud Logging la indexa). Nunca incluir tokens ni datos de cuentas."""
    print(json.dumps({"severity": severity, "message": event, "component": "bot_cloud", **fields},
                     default=str), file=sys.stdout, flush=True)


def _json(value: Any) -> Jsonb:
    return Jsonb(value, dumps=lambda o: json.dumps(o, allow_nan=False, default=str))


def ensure_schema() -> None:
    global _schema_ready
    if _schema_ready:
        return
    from app import auth
    auth.ensure_schema()  # users debe existir
    from pathlib import Path
    with get_connection() as conn:
        conn.execute(Path(__file__).with_name("bot_cloud.sql").read_text(encoding="utf8"))
    _schema_ready = True


def global_off() -> str | None:
    """Motivo del apagado global (variable BOT_CLOUD_DISABLED o fila global_off en la base) o None."""
    if get_settings().bot_cloud_disabled:
        return "variable BOT_CLOUD_DISABLED"
    try:
        ensure_schema()
        with get_connection() as conn:
            row = conn.execute("SELECT value FROM bot_cloud_config WHERE key = 'global_off'").fetchone()
        if row and row[0].strip() in ("1", "true", "on"):
            return "fila global_off en bot_cloud_config"
    except Exception as exc:  # sin base no se opera: falla cerrado
        return f"base no disponible ({type(exc).__name__})"
    return None


def audit(user_id: str | None, kind: str, **detail: Any) -> None:
    with get_connection() as conn:
        conn.execute("INSERT INTO bot_cloud_audit (user_id, kind, detail) VALUES (%s, %s, %s)",
                     (user_id, kind, _json(detail)))


# ---------------------------------------------------------------- plan y estado por usuario
def load_plan(user_id: str) -> bot_plan.Plan:
    ensure_schema()
    with get_connection() as conn:
        row = conn.execute("SELECT plan FROM bot_cloud_state WHERE user_id = %s", (user_id,)).fetchone()
    try:
        return bot_plan.Plan(**row[0]) if row else bot_plan.Plan()
    except ValueError:
        return bot_plan.Plan()


def save_plan(user_id: str, plan: bot_plan.Plan) -> None:
    ensure_schema()
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO bot_cloud_state (user_id, plan) VALUES (%s, %s) "
            "ON CONFLICT (user_id) DO UPDATE SET plan = EXCLUDED.plan, updated_at = now()",
            (user_id, _json(plan.model_dump())))


def has_iol(user_id: str) -> bool:
    with get_connection() as conn:
        return conn.execute("SELECT 1 FROM iol_connections WHERE user_id = %s", (user_id,)).fetchone() is not None


def _blank_monitor(state: dict | None = None) -> Monitor:
    async def _unused():  # nunca se usa: las lecturas se hacen con el monitor de cada tick
        raise RuntimeError("sin conexión")
    return Monitor(_unused, None, state=state if state is not None else {}, sink=lambda *_: None)


def start(user_id: str, plan: bot_plan.Plan) -> dict:
    """Enciende el bot del usuario. La asignación de capital se calcula en el primer tick (con precios)."""
    ensure_schema()
    with get_connection() as conn:
        row = conn.execute("SELECT state FROM bot_cloud_state WHERE user_id = %s", (user_id,)).fetchone()
        state = (row[0] if row else None) or {}
        if state.get("locked"):
            return {"error": "locked"}
        if state.get("rules", {}).get("short") and state.get("positions"):
            return {"error": "short"}
        conn.execute(
            "INSERT INTO bot_cloud_state (user_id, plan, running, started_at, stop_reason, consecutive_errors, last_status) "
            "VALUES (%s, %s, true, now(), NULL, 0, 'encendido') "
            "ON CONFLICT (user_id) DO UPDATE SET plan = EXCLUDED.plan, running = true, started_at = now(), "
            "stop_reason = NULL, consecutive_errors = 0, last_error = NULL, last_status = 'encendido', updated_at = now()",
            (user_id, _json(plan.model_dump())))
        conn.execute("INSERT INTO bot_cloud_audit (user_id, kind, detail) VALUES (%s, 'start', %s)",
                     (user_id, _json({"mode": plan.mode, "assets": [a.symbol for a in plan.assets]})))
    return {"running": True}


def stop(user_id: str, reason: str = "usuario") -> None:
    ensure_schema()
    with get_connection() as conn:
        conn.execute("UPDATE bot_cloud_state SET running = false, stop_reason = %s, last_status = 'apagado', "
                     "updated_at = now() WHERE user_id = %s", (reason, user_id))
        conn.execute("INSERT INTO bot_cloud_audit (user_id, kind, detail) VALUES (%s, 'stop', %s)",
                     (user_id, _json({"reason": reason})))


def status(user_id: str) -> dict:
    ensure_schema()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT plan, running, state, stop_reason, last_status, last_error, consecutive_errors, last_tick_at "
            "FROM bot_cloud_state WHERE user_id = %s", (user_id,)).fetchone()
        orders = conn.execute("SELECT count(*) FROM bot_cloud_orders WHERE user_id = %s", (user_id,)).fetchone()[0]
    if not row:
        plan, running, state, reason, last_status, last_error, errors, last = bot_plan.Plan().model_dump(), False, {}, None, None, None, 0, None
    else:
        plan, running, state, reason, last_status, last_error, errors, last = row
    m = _blank_monitor(state)
    return {
        "running": bool(running), "plan": plan,
        "positions": [{"symbol": s, **p} for s, p in m.positions.items()],
        "pnl": m.pnl(),
        "cloud": {"stop_reason": reason, "last_status": last_status, "last_error": last_error,
                  "consecutive_errors": errors, "last_tick_at": last.isoformat() if last else None,
                  "allocation": m.plan_alloc, "locked": m.locked, "orders": orders, "events": m.events[:20]},
    }


# ---------------------------------------------------------------- horarios de mercado
def market_status(plan: bot_plan.Plan, at: datetime | None = None) -> dict:
    """Mercados del plan abiertos ahora, minutos desde la apertura y el cierre más próximo."""
    at = at or datetime.now(timezone.utc)
    wanted = {bot_plan.MARKET_OF_EXCHANGE[a.market] for a in plan.assets if a.market in bot_plan.MARKET_OF_EXCHANGE}
    out: dict[str, dict] = {}
    for market in wanted:
        zone, (oh, om), (ch, cm) = MARKET_HOURS[market]
        local = at.astimezone(zone)
        opens = local.replace(hour=oh, minute=om, second=0, microsecond=0)
        closes = local.replace(hour=ch, minute=cm, second=0, microsecond=0)
        if local.weekday() < 5 and opens <= local < closes:
            out[market] = {"since_open_min": (local - opens).total_seconds() / 60, "close": closes}
    return out


def market_open_now(plan: bot_plan.Plan) -> dict:  # función aparte para poder sustituirla en la validación manual
    return market_status(plan)


# ---------------------------------------------------------------- datos de mercado (solo lectura)
@asynccontextmanager
async def _session(user_id: str):
    from app import iol_cloud
    async with iol_cloud.iol_session(user_id) as session:
        yield session


async def _query(session, tool: str, **params) -> dict:
    """Lecturas de mercado del MCP de IOL con la conexión del usuario. Lista cerrada de herramientas de lectura."""
    if tool not in READ_TOOLS:
        raise ValueError("Consulta no permitida")
    from mcp.types import TextContent
    result = await session.call_tool(tool, params)
    if result.isError:
        raise ValueError(tool)
    payload = result.structuredContent
    if payload is None:
        payload = json.loads(next(c.text for c in result.content if isinstance(c, TextContent)))
    if not isinstance(payload, dict) or payload.get("error"):
        raise ValueError(tool)
    return payload


async def _history(m: Monitor, user_id: str, symbols: list[str]) -> dict[str, list]:
    """Velas diarias de los activos: caché compartida en Cloud SQL (6 h); lo que falta se pide a IOL."""
    from app.scanner import UNIVERSE

    def read():
        with get_connection() as conn:
            return {s: (b, t) for s, b, t in conn.execute(
                "SELECT symbol, bars, fetched_at FROM bot_cloud_history WHERE symbol = ANY(%s)", (symbols,)).fetchall()}

    cached = await asyncio.to_thread(read)
    limit = datetime.now(timezone.utc) - HISTORY_TTL
    out = {s: b for s, (b, t) in cached.items() if t >= limit}
    missing = [s for s in symbols if s not in out]
    if missing:
        today = monitor_now().date()

        async def one(session, s):
            data = await m.query(session, "get_price_history", symbol=s, market=UNIVERSE[s],
                                 from_date=str(today - timedelta(days=180)), to_date=str(today))
            bars = sorted(data["bars"], key=lambda b: b["date"])
            if len(bars) < 36 or bars[-1]["date"] < str(today - timedelta(days=7)):
                raise ValueError(s)
            return bars

        fetched = {}
        for i in range(0, len(missing), 6):
            async with m.connection() as session:
                res = await asyncio.gather(*(one(session, s) for s in missing[i:i + 6]), return_exceptions=True)
            fetched.update({s: r for s, r in zip(missing[i:i + 6], res) if not isinstance(r, Exception)})

        def write():
            with get_connection() as conn:
                for s, bars in fetched.items():
                    conn.execute("INSERT INTO bot_cloud_history (symbol, bars, fetched_at) VALUES (%s, %s, now()) "
                                 "ON CONFLICT (symbol) DO UPDATE SET bars = EXCLUDED.bars, fetched_at = now()",
                                 (s, _json(bars)))
        if fetched:
            await asyncio.to_thread(write)
        out.update(fetched)
        for s in missing:  # una caché vieja es mejor que nada (el monitor rechaza lo muy viejo con sus propias reglas)
            if s not in out and s in cached:
                out[s] = cached[s][0]
    return out


# ---------------------------------------------------------------- una iteración para un usuario
class Skip(Exception):
    """El usuario no se procesa en este tick (no es un error)."""


def _event_key(e: dict) -> tuple:
    return (e.get("symbol"), e.get("side"), e.get("executed"), e.get("time"))


async def _iterate(user_id: str, plan: bot_plan.Plan, state: dict) -> tuple[Monitor, dict]:
    """Corre UNA iteración del monitor para el usuario. Devuelve (monitor, info). No escribe en la base."""
    open_markets = market_open_now(plan)
    if not open_markets:
        raise Skip("mercado_cerrado")
    from app.scanner import UNIVERSE, ranking

    @asynccontextmanager
    async def connection():
        async with _session(user_id) as session:
            yield session

    m = Monitor(connection, _query, state=state or {}, sink=lambda *_: None)
    symbols = [a.symbol for a in plan.assets if a.symbol in UNIVERSE]
    history = await _history(m, user_id, symbols)
    if not history:
        raise Skip("sin_historia")
    m.history = history
    previous = {r["symbol"]: r for r in m.rows}
    rows = ranking(history, monitor_now().date())
    if not rows:
        raise Skip("sin_historia")
    m.rows = [{**previous.get(r["symbol"], {}), **r} for r in rows]
    m.last_history = monitor_now().isoformat()
    m.running = True
    # Plan nuevo, cambiado o sin asignación: repartir con el último cierre conocido (real, no inventado).
    if m.plan != plan.model_dump() or not m.plan_alloc:
        prices = bot_plan.market_prices([{"symbol": s, "price": b[-1]["close"]} for s, b in history.items()], m.positions)
        allocation, _ = bot_plan.build_allocation(plan, m.cash, m.rules.fee, prices)
        if not allocation and not m.positions:
            raise Skip("sin_asignacion")
        m.rules = bot_plan.rules_for(plan, m.rules, allocation, len(m.positions))
        m.plan, m.plan_owner, m.plan_alloc = plan.model_dump(), user_id, allocation
    # Daytrading: sin entradas al abrir y todo cerrado antes del cierre.
    if plan.daytrading:
        warmup = min(v["since_open_min"] for v in open_markets.values()) < WARMUP_MINUTES
        m.rules = m.rules.model_copy(update={"entries": not warmup})
        m.deadline = min(v["close"] for v in open_markets.values()) - EOD_MARGIN
    else:
        m.rules = m.rules.model_copy(update={"entries": True})
        m.deadline = None
    known = {_event_key(e) for e in m.events}
    info: dict[str, Any] = {"status": "ok"}
    try:
        await asyncio.wait_for(m.scan(), timeout=get_settings().bot_user_timeout_seconds)
    except ValueError as exc:  # cotizaciones vencidas o posición sin precio: normal fuera de rueda o en feriados
        info["status"] = "cotizacion_pendiente"
        info["detail"] = str(exc)[:80]
        if not m.rows or str(exc) == "No hay cotizaciones actuales":
            raise Skip("cotizacion_pendiente") from exc
    info["new_events"] = [e for e in m.events if _event_key(e) not in known]
    # Apagado automático por límite de riesgo (drawdown o pérdida máxima): cierra todo al último precio.
    if m.check_limit():
        try:
            info["closed"] = m.close_all()
        except ValueError:
            info["closed"] = 0
        info["new_events"] = [e for e in m.events if _event_key(e) not in known]
        info["auto_stop"] = "max_drawdown" if _drawdown_hit(m) else "limite_de_riesgo"
    return m, info


def _drawdown_hit(m: Monitor) -> bool:
    limit = (m.plan or {}).get("risk", {}).get("max_drawdown_pct")
    return bool(limit and any(v["percent"] <= -limit for v in m.pnl().values()))


def _persist(user_id: str, m: Monitor | None, info: dict, *, error: str | None, stop_reason: str | None,
             status_text: str) -> int:
    """Una transacción: estado, órdenes (idempotentes) y auditoría del tick del usuario."""
    inserted = 0
    with get_connection() as conn, conn.transaction():
        if m is not None:
            m.running = stop_reason is None and not info.get("auto_stop")
            conn.execute("UPDATE bot_cloud_state SET state = %s WHERE user_id = %s", (_json(m.dump()), user_id))
            for e in reversed(info.get("new_events", [])):
                key = f"{e['symbol']}:{e['side']}:{e['time']}"
                cur = conn.execute(
                    "INSERT INTO bot_cloud_orders (user_id, idem_key, symbol, side, price, qty, pnl, strategy, reason, bar_time) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (user_id, idem_key) DO NOTHING",
                    (user_id, key, e["symbol"], e["side"], e["price"], e["qty"], e.get("pnl"),
                     e.get("strategy"), e.get("reason"), e["time"]))
                inserted += cur.rowcount
                conn.execute("INSERT INTO bot_cloud_audit (user_id, kind, detail) VALUES (%s, 'order', %s)",
                             (user_id, _json({"key": key, "pnl": e.get("pnl"), "reason": e.get("reason"), "paper": True})))
        auto = info.get("auto_stop")
        reason = stop_reason or auto
        if auto:
            conn.execute("INSERT INTO bot_cloud_audit (user_id, kind, detail) VALUES (%s, 'auto_stop', %s)",
                         (user_id, _json({"reason": auto, "closed": info.get("closed", 0)})))
        if error is None:
            conn.execute(
                "UPDATE bot_cloud_state SET last_tick_at = now(), last_status = %s, last_error = NULL, "
                "consecutive_errors = 0, running = %s, stop_reason = COALESCE(%s, stop_reason), updated_at = now() "
                "WHERE user_id = %s", (status_text, reason is None, reason, user_id))
        else:
            conn.execute(
                "UPDATE bot_cloud_state SET last_tick_at = now(), last_status = %s, last_error = %s, "
                "consecutive_errors = consecutive_errors + 1, updated_at = now() WHERE user_id = %s",
                (status_text, error, user_id))
            conn.execute(
                "UPDATE bot_cloud_state SET running = false, stop_reason = 'errores_repetidos' "
                "WHERE user_id = %s AND consecutive_errors >= %s AND running", (user_id, get_settings().bot_max_errors))
            stopped = conn.execute("SELECT running, stop_reason FROM bot_cloud_state WHERE user_id = %s", (user_id,)).fetchone()
            if stopped and not stopped[0] and stopped[1] == "errores_repetidos":
                conn.execute("INSERT INTO bot_cloud_audit (user_id, kind, detail) VALUES (%s, 'auto_stop', %s)",
                             (user_id, _json({"reason": "errores_repetidos"})))
    return inserted


def _touch(user_id: str, status_text: str) -> None:
    with get_connection() as conn:
        conn.execute("UPDATE bot_cloud_state SET last_tick_at = now(), last_status = %s WHERE user_id = %s",
                     (status_text, user_id))


async def process_user(user_id: str) -> dict:
    """Un tick de un usuario, con bloqueo asesor (si otro tick lo tiene, se omite)."""
    lock = await asyncio.to_thread(get_connection)
    t0 = time.monotonic()
    try:
        await asyncio.to_thread(lambda: lock.execute("SELECT 1"))
        locked = (await asyncio.to_thread(
            lambda: lock.execute("SELECT pg_try_advisory_lock(hashtextextended(%s, 7732))", (user_id,)).fetchone()))[0]
        if not locked:
            return {"status": "ocupado"}

        def load():
            with get_connection() as conn:
                return conn.execute(
                    "SELECT plan, running, state, last_tick_at FROM bot_cloud_state WHERE user_id = %s", (user_id,)).fetchone()

        row = await asyncio.to_thread(load)
        if not row or not row[1]:
            return {"status": "apagado"}
        if row[3] and datetime.now(timezone.utc) - row[3] < MIN_TICK_GAP:
            return {"status": "reciente"}
        try:
            plan = bot_plan.Plan(**row[0])
            if plan.mode != "PAPER":
                raise ValueError("modo no PAPER")
            m, info = await _iterate(user_id, plan, row[2] or {})
        except Skip as skip:
            await asyncio.to_thread(_touch, user_id, str(skip))
            return {"status": str(skip)}
        except Exception as exc:  # error real: IOL caído, conexión vencida, datos inválidos...
            name = getattr(exc, "detail", None) or type(exc).__name__
            text = f"{type(exc).__name__}: {str(name)[:120]}"
            await asyncio.to_thread(partial_persist_error, user_id, text)
            jlog("user_error", "WARNING", user=user_id, error=type(exc).__name__)
            return {"status": "error", "error": type(exc).__name__}
        await asyncio.to_thread(_persist, user_id, m, info, error=None, stop_reason=None, status_text=info["status"])
        jlog("user_ok", user=user_id, status=info["status"], orders=len(info["new_events"]),
             auto_stop=info.get("auto_stop"), ms=int((time.monotonic() - t0) * 1000))
        return {"status": info["status"], "orders": len(info["new_events"]), "auto_stop": info.get("auto_stop")}
    finally:
        try:
            await asyncio.to_thread(lambda: lock.execute("SELECT pg_advisory_unlock_all()"))
        finally:
            await asyncio.to_thread(lock.close)


def partial_persist_error(user_id: str, text: str) -> None:
    _persist(user_id, None, {}, error=text, stop_reason=None, status_text="error")


# ---------------------------------------------------------------- tick global
async def tick() -> dict:
    """Procesa todos los bots encendidos dentro del presupuesto de tiempo. Idempotente y apto para reintentos."""
    settings = get_settings()
    started = datetime.now(timezone.utc)
    t0 = time.monotonic()
    off = await asyncio.to_thread(global_off)
    if off:
        jlog("tick_global_off", "WARNING", reason=off)
        return {"status": "apagado_global", "reason": off}

    def users():
        with get_connection() as conn:
            return [str(r[0]) for r in conn.execute(
                "SELECT user_id FROM bot_cloud_state WHERE running ORDER BY last_tick_at NULLS FIRST LIMIT 200").fetchall()]

    ensure_schema()
    ids = await asyncio.to_thread(users)
    sem = asyncio.Semaphore(3)  # pocas conexiones a la base y a IOL a la vez
    results: dict[str, dict] = {}

    async def run(uid: str):
        remaining = settings.bot_tick_budget_seconds - (time.monotonic() - t0)
        if remaining <= 1:
            results[uid] = {"status": "sin_tiempo"}
            return
        async with sem:
            try:
                results[uid] = await asyncio.wait_for(process_user(uid), timeout=min(remaining, settings.bot_user_timeout_seconds + 5))
            except asyncio.TimeoutError:
                await asyncio.to_thread(partial_persist_error, uid, "TimeoutError: el usuario excedió el tiempo del tick")
                results[uid] = {"status": "error", "error": "timeout"}
            except Exception as exc:  # un usuario nunca rompe el tick de los demás
                results[uid] = {"status": "error", "error": type(exc).__name__}

    await asyncio.gather(*(run(u) for u in ids))
    counts = {"ok": 0, "skipped": 0, "error": 0}
    for r in results.values():
        s = r["status"]
        counts["error" if s == "error" else "ok" if s in ("ok", "cotizacion_pendiente") else "skipped"] += 1
    ms = int((time.monotonic() - t0) * 1000)

    def record():
        with get_connection() as conn:
            conn.execute(
                "INSERT INTO bot_cloud_ticks (started_at, finished_at, duration_ms, users_total, users_ok, users_skipped, users_error) "
                "VALUES (%s, now(), %s, %s, %s, %s, %s)",
                (started, ms, len(ids), counts["ok"], counts["skipped"], counts["error"]))
            conn.execute("DELETE FROM bot_cloud_ticks WHERE started_at < now() - interval '7 days'")
    await asyncio.to_thread(record)
    jlog("tick", users=len(ids), ok=counts["ok"], skipped=counts["skipped"], errors=counts["error"], ms=ms)
    return {"status": "ok", "users": len(ids), **counts, "ms": ms}


# ---------------------------------------------------------------- diagnóstico
def diagnostics(user_id: str) -> dict:
    """Estado del modo nube sin datos sensibles: solo agregados y el estado del propio usuario."""
    s = get_settings()
    out: dict[str, Any] = {"cloud_mode": enabled(), "mode": "PAPER", "db": False, "schema": False,
                           "tick_auth_configured": bool(s.bot_tick_secret or s.bot_tick_sa_email)}
    try:
        with get_connection() as conn:
            conn.execute("SELECT 1")
        out["db"] = True
        ensure_schema()
        out["schema"] = True
        with get_connection() as conn:
            tick = conn.execute("SELECT started_at, duration_ms, users_total, users_ok, users_error FROM bot_cloud_ticks "
                                "ORDER BY started_at DESC LIMIT 1").fetchone()
            out["users_running"] = conn.execute("SELECT count(*) FROM bot_cloud_state WHERE running").fetchone()[0]
            out["ticks_last_10min"] = conn.execute(
                "SELECT count(*) FROM bot_cloud_ticks WHERE started_at > now() - interval '10 minutes'").fetchone()[0]
            mine = conn.execute("SELECT running, last_tick_at, last_status, consecutive_errors, stop_reason "
                                "FROM bot_cloud_state WHERE user_id = %s", (user_id,)).fetchone()
        out["last_tick"] = ({"at": tick[0].isoformat(), "ms": tick[1], "users": tick[2], "ok": tick[3], "errors": tick[4],
                             "age_seconds": int((datetime.now(timezone.utc) - tick[0]).total_seconds())} if tick else None)
        out["you"] = ({"running": mine[0], "last_tick_at": mine[1].isoformat() if mine[1] else None,
                       "last_status": mine[2], "consecutive_errors": mine[3], "stop_reason": mine[4]} if mine else None)
        out["iol_connected"] = has_iol(user_id)
    except Exception as exc:
        out["error"] = type(exc).__name__
    out["global_off"] = global_off()
    # ok = configuración operativa. El último tick puede ser viejo fuera del horario del Scheduler (lun a vie, rueda).
    out["ok"] = bool(out["cloud_mode"] and out["db"] and out["schema"] and not out["global_off"]
                     and out["tick_auth_configured"] and out.get("last_tick"))
    return out
