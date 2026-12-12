"""Validación MANUAL del bot en la nube (no es una suite de tests). Solo PAPER, sin red ni IOL real.

Requiere un PostgreSQL 16 local (docker-compose) y corre en el repo, desde backend/:
  DATABASE_URL=postgresql://wiel_app:...@127.0.0.1:55432/wiel python scripts/manual_bot_cloud_check.py

Simula K_SERVICE=1, crea usuarios, sustituye SOLO las lecturas de mercado de IOL por datos sintéticos y
llama al endpoint /internal/bot/tick varias veces. Imprime OK/FALLO por cada comprobación.
"""
import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone

os.environ.setdefault("K_SERVICE", "1")
os.environ.setdefault("JWT_SECRET", "validacion-local-no-usar-en-produccion")
os.environ["BOT_TICK_SECRET"] = "secreto-de-validacion-local"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402

from app import bot_cloud  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import get_connection  # noqa: E402
from app.main import app  # noqa: E402
from app.monitor import TZ  # noqa: E402
from app.scanner import UNIVERSE  # noqa: E402

PRICE = {"factor": 1.0}      # sube o baja todas las cotizaciones sintéticas
BROKEN = set()               # símbolos de usuarios cuya lectura falla (por user_id)
CURRENT = {"user": None}
FAILS = []


def check(name, cond, extra=""):
    print(("OK    " if cond else "FALLO ") + name + (f"  [{extra}]" if extra else ""))
    if not cond:
        FAILS.append(name)


BASE = {"GGAL": 5000, "YPFD": 30000, "AAPL": 200, "MSFT": 400}


def bars(symbol):
    base, out, day = BASE.get(symbol, 100), [], datetime.now(TZ).date() - timedelta(days=1)
    dates = []
    while len(dates) < 70:
        if day.weekday() < 5:
            dates.append(day)
        day -= timedelta(days=1)
    for i, d in enumerate(reversed(dates)):
        close = base * (1 + 0.006 * i) * (1 + (0.004 if i % 2 else -0.004))
        out.append(dict(date=str(d), open=close, high=close * 1.01, low=close * 0.99, close=close,
                        volume=1_000_000 * (1 + (i % 5) / 10) * (2.5 if i == 69 else 1)))
    return out


async def fake_query(session, tool, **p):
    s = p.get("symbol")
    if tool == "get_price_history":
        return {"bars": bars(s)}
    if tool == "get_asset_quote":
        last = bars(s)[-1]["close"] * 1.01 * PRICE["factor"]
        return {"trade": {"lot_price": {"value": last, "currency": "ARS" if UNIVERSE[s] == "BCBA" else "USD"},
                          "timestamp": datetime.now(TZ).isoformat(), "variation": 1.0, "total_nominal_volume": 1000}}
    raise ValueError(tool)


def install_fakes():
    @asynccontextmanager
    async def session(user_id):
        if user_id in BROKEN:
            from fastapi import HTTPException
            raise HTTPException(502, "IOL sin datos (simulado)")
        yield None
    bot_cloud._session, bot_cloud._query = session, fake_query
    bot_cloud.market_open_now = lambda plan: bot_cloud.market_status(
        plan, datetime(2026, 12, 8, 17, 0, tzinfo=timezone.utc))  # martes 14:00 en Buenos Aires: rueda abierta


def sql(q, *a):
    with get_connection() as c:
        cur = c.execute(q, a)
        return cur.fetchall() if cur.description else None


PLAN_A = {"capital": {"mode": "FRACTION", "value": 0.5, "currency": "ARS"}, "allocation_method": "EQUAL",
          "assets": [{"symbol": "GGAL", "market": "bcba"}, {"symbol": "YPFD", "market": "bcba"}],
          "strategy": {"id": "WEIGHTED_SCORE"}, "risk": {"max_position_pct": 40, "stop_loss_pct": 3,
          "take_profit_pct": 8, "max_drawdown_pct": 10}}
PLAN_B = {"capital": {"mode": "AMOUNT", "value": 2000, "currency": "USD"}, "allocation_method": "EQUAL",
          "assets": [{"symbol": "AAPL", "market": "nasdaq"}, {"symbol": "MSFT", "market": "nasdaq"}],
          "strategy": {"id": "WEIGHTED_SCORE"}, "risk": {"max_position_pct": 50, "stop_loss_pct": 2,
          "take_profit_pct": 5, "max_drawdown_pct": 3}}


async def main():
    install_fakes()
    bot_cloud.ensure_schema()
    sql("TRUNCATE bot_cloud_state, bot_cloud_orders, bot_cloud_audit, bot_cloud_ticks, bot_cloud_history, bot_cloud_config CASCADE")
    tag = datetime.now().strftime("%H%M%S")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as c:
        users = {}
        for name in ("a", "b", "c"):
            r = await c.post("/api/auth/register", json={"email": f"{name}{tag}@bot.test", "password": "clave-larga-123"})
            assert r.status_code == 201, (r.status_code, r.text)
            users[name] = (r.json()["user"]["id"], {"Authorization": "Bearer " + r.json()["token"]})
            sql("INSERT INTO iol_connections (user_id, tokens_enc) VALUES (%s, 'x') ON CONFLICT DO NOTHING", users[name][0])
        H = {n: v[1] for n, v in users.items()}
        tick = lambda: c.post("/internal/bot/tick", headers={"X-Tick-Secret": get_settings().bot_tick_secret})
        reset = lambda: sql("UPDATE bot_cloud_state SET last_tick_at = now() - interval '5 minutes'")

        # --- autenticación del tick
        check("tick sin credencial -> 401", (await c.post("/internal/bot/tick")).status_code == 401)
        check("tick con secreto malo -> 403", (await c.post("/internal/bot/tick", headers={"X-Tick-Secret": "x"})).status_code == 403)
        check("tick con JWT de usuario -> 403", (await c.post("/internal/bot/tick", headers=H["a"])).status_code == 403)
        check("cloud-check sin sesión -> 401", (await c.get("/api/bot/cloud-check")).status_code == 401)

        # --- planes y arranque
        check("start sin plan -> 409", (await c.post("/api/bot/start", headers=H["a"])).status_code == 409)
        for n, plan in (("a", PLAN_A), ("b", PLAN_B)):
            r = await c.put("/api/bot/plan", headers=H[n], json=plan)
            check(f"plan {n} guardado y válido", r.status_code == 200 and r.json()["valid"], str(r.json().get("missing_fields")))
        check("plan de a no se ve desde b", (await c.get("/api/bot/plan", headers=H["b"])).json()["plan"]["assets"][0]["symbol"] == "AAPL")
        await c.put("/api/bot/plan", headers=H["c"], json={**PLAN_A, "mode": "LIVE"})
        check("start con mode LIVE -> 403", (await c.post("/api/bot/start", headers=H["c"])).status_code == 403)
        await c.put("/api/bot/plan", headers=H["c"], json={**PLAN_A, "mode": "PAPER"})
        for n in ("a", "b", "c"):
            r = await c.post("/api/bot/start", headers=H[n])
            check(f"start {n} en la nube (sin 503 por K_SERVICE)", r.status_code == 200 and r.json().get("cloud"), r.text[:120])
        BROKEN.add(users["c"][0])  # c: IOL siempre falla

        # --- ticks
        r = await tick()
        check("tick autenticado responde ok", r.status_code == 200 and r.json()["status"] == "ok", r.text[:200])
        orders = lambda n: sql("SELECT symbol, side, price, qty, idem_key FROM bot_cloud_orders WHERE user_id = %s ORDER BY id", users[n][0])
        oa, ob = orders("a"), orders("b")
        check("a operó solo activos de su plan", oa and {o[0] for o in oa} <= {"GGAL", "YPFD"}, str([o[:2] for o in oa]))
        check("b operó solo activos de su plan", ob and {o[0] for o in ob} <= {"AAPL", "MSFT"}, str([o[:2] for o in ob]))
        st = (await c.get("/api/bot/status", headers=H["a"])).json()
        cap = 10_000_000 * 0.5 * 0.40
        check("a respeta tope por posición (40% de 5M)", st["positions"] and all(p["qty"] * p["entry"] <= cap + 1 for p in st["positions"]),
              str([round(p["qty"] * p["entry"]) for p in st["positions"]]))
        stb = (await c.get("/api/bot/status", headers=H["b"])).json()
        check("b respeta monto USD 2000", stb["positions"] and sum(p["cost"] for p in stb["positions"]) <= 2000 + 1, str(sum(p["cost"] for p in stb["positions"])))
        check("aislamiento: status de a no tiene activos de b", not {p["symbol"] for p in st["positions"]} & {"AAPL", "MSFT"})
        check("aislamiento: status de b no tiene activos de a", not {p["symbol"] for p in stb["positions"]} & {"GGAL", "YPFD"})
        n_before = (len(orders("a")), len(orders("b")))
        r = await tick()  # inmediato: dentro de la ventana mínima
        check("tick repetido inmediato no crea órdenes", (len(orders("a")), len(orders("b"))) == n_before)
        reset()
        rs = await asyncio.gather(tick(), tick(), tick())  # ticks concurrentes
        check("3 ticks concurrentes no duplican órdenes", (len(orders("a")), len(orders("b"))) == n_before or
              len({o[4] for o in orders("a")}) == len(orders("a")), str((len(orders("a")), len(orders("b")))))
        keys = [o[4] for o in orders("a")] + [o[4] for o in orders("b")]
        check("claves idempotentes únicas", len(keys) == len(set(keys)))
        ev = (await c.get("/api/bot/status", headers=H["a"])).json()["cloud"]["events"]
        dup = bot_cloud._persist(users["a"][0], None, {"new_events": []}, error=None, stop_reason=None, status_text="ok")
        m = bot_cloud._blank_monitor(sql("SELECT state FROM bot_cloud_state WHERE user_id = %s", users["a"][0])[0][0])
        again = bot_cloud._persist(users["a"][0], m, {"new_events": [dict(e) for e in m.events]}, error=None, stop_reason=None, status_text="ok")
        check("re-persistir los mismos eventos inserta 0 órdenes", again == 0, str(again))

        # --- errores repetidos de c
        for _ in range(6):
            reset()
            await tick()
        rowc = sql("SELECT running, stop_reason, consecutive_errors FROM bot_cloud_state WHERE user_id = %s", users["c"][0])[0]
        check("c se apaga solo tras errores repetidos", rowc[0] is False and rowc[1] == "errores_repetidos", str(rowc))
        rowa = sql("SELECT running FROM bot_cloud_state WHERE user_id = %s", users["a"][0])[0]
        check("el fallo de c no apaga a a", rowa[0] is True)

        # --- apagado por usuario
        r = await c.post("/api/bot/stop", headers=H["a"])
        check("stop de a", r.status_code == 200 and r.json()["running"] is False)
        na = len(orders("a"))
        PRICE["factor"] = 1.05
        reset()
        await tick()
        check("a apagado no opera ni cambia", len(orders("a")) == na)
        check("status de a apagado", (await c.get("/api/bot/status", headers=H["a"])).json()["running"] is False)

        # --- drawdown de b (máx 3 %): caída fuerte -> cierra y se apaga solo
        PRICE["factor"] = 0.6
        reset()
        await tick()
        rowb = sql("SELECT running, stop_reason FROM bot_cloud_state WHERE user_id = %s", users["b"][0])[0]
        stb = (await c.get("/api/bot/status", headers=H["b"])).json()
        check("b se apaga por drawdown/limite y sin posiciones abiertas", rowb[0] is False and rowb[1] in ("max_drawdown", "limite_de_riesgo")
              and not stb["positions"], str((rowb, len(stb["positions"]))))
        check("b: ventas registradas", any(o[1] == "VENTA" for o in orders("b")))
        check("b no puede reencenderse bloqueado", (await c.post("/api/bot/start", headers=H["b"])).status_code == 409)

        # --- apagado global
        await c.post("/api/bot/start", headers=H["a"])
        PRICE["factor"] = 1.0
        reset()
        get_settings().bot_cloud_disabled = True
        r = await tick()
        check("apagado global por variable: tick no opera", r.json()["status"] == "apagado_global")
        check("apagado global: start -> 503", (await c.post("/api/bot/start", headers=H["a"])).status_code == 503)
        get_settings().bot_cloud_disabled = False
        sql("INSERT INTO bot_cloud_config (key, value) VALUES ('global_off', '1')")
        check("apagado global por fila en la base", (await tick()).json()["status"] == "apagado_global")
        sql("DELETE FROM bot_cloud_config WHERE key = 'global_off'")
        check("sin apagado global el tick vuelve", (await tick()).json()["status"] == "ok")

        # --- diagnóstico
        d = (await c.get("/api/bot/cloud-check", headers=H["a"])).json()
        check("cloud-check operativo y sin datos sensibles", d["ok"] and d["db"] and "users_running" in d and "@" not in str(d), str(d)[:300])
        check("audit registró start/orders/auto_stop", {r[0] for r in sql("SELECT DISTINCT kind FROM bot_cloud_audit")} >= {"start", "order", "auto_stop"})
        check("ningún secreto en logs de estado", "token" not in str(sql("SELECT state::text FROM bot_cloud_state")).lower())
    print("\nRESULTADO:", "TODO OK" if not FAILS else f"{len(FAILS)} FALLOS: {FAILS}")
    sys.exit(1 if FAILS else 0)


asyncio.run(main())
