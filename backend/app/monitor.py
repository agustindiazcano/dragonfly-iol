"""Simulador local de una cuenta virtual, independiente del saldo del broker."""
import asyncio
import json
import logging
from math import isfinite
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .execution.trial import LOT, exposure, marked_value, option_book, settlement
from . import shorts
from .execution.risk import compute_stop_loss_level, compute_trailing_stop_level
from .scanner import UNIVERSE, WEIGHTS, analyze, ranking, region, feedback, choose, minute_bars

LOCAL = Path(__file__).resolve().parents[1] / ".iol"
TZ = timezone(timedelta(hours=-3))
CAPITAL = {"AR": 10_000_000, "US": 10_000}
logger = logging.getLogger(__name__)


def now():
    return datetime.now(TZ)


def store(name, data):
    LOCAL.mkdir(mode=0o700, exist_ok=True)
    path = LOCAL / name
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, allow_nan=False), encoding="utf8")
    temp.replace(path)


class Rules(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    mode: Literal["manual", "agent", "auto"] = "manual"
    strategy: str = "Todas"
    entries: bool = True
    overrides: dict[str,str] = Field(default_factory=dict)
    leverage: bool = Field(default=False, strict=True)
    options: bool = Field(default=False, strict=True)
    rotate: bool = False
    fast: bool = False
    short: bool = False
    slots: int = Field(default=20, ge=1, le=20)
    ars: float = Field(default=1_000_000, gt=0, le=10_000_000)
    usd: float = Field(default=1000, gt=0, le=10000)
    entry: float = Field(default=60, gt=0, le=100)
    exit: float = Field(default=10, ge=-100, lt=100)
    stop: float = Field(default=2, gt=0, lt=100)
    target: float = Field(default=5, gt=0, lt=100)
    trailing: bool = True
    trail: float = Field(default=3, gt=0, lt=100)
    protect: bool = True
    giveback: float = Field(default=1.5, gt=0, lt=100)
    fee: float = Field(default=0, ge=0, lt=100)

    @model_validator(mode="after")
    def validate_rules(self):
        if self.short and (not self.fast or self.rotate or self.options):
            raise ValueError("Cortos requieren modo rápido sin rotación ni opciones")
        if any(s not in UNIVERSE or v not in WEIGHTS for s,v in self.overrides.items()):
            raise ValueError("Activo o estrategia desconocidos")
        if self.strategy not in ["Todas", *WEIGHTS] or self.entry <= self.exit:
            raise ValueError("Revisá estrategia y umbrales")
        if self.protect and self.giveback >= self.target:
            raise ValueError("El retroceso debe ser menor que la ganancia de activación")
        return self


class Alerts(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    decline: float = Field(default=2, gt=0, le=100)
    cooldown: int = Field(default=60, ge=1, le=1440)
    telegram: bool = False
    dots: bool = False
    trades: bool = True
    stops: bool = True


class Monitor:
    def __init__(self, connection, query, state=None, sink=None):
        # state/sink: modo nube (un monitor por usuario, estado en Cloud SQL). Sin ellos, archivos en .iol/ como siempre.
        self.connection, self.query = connection, query
        self.sink = sink or store
        self.task = None
        self.history, self.rows = {}, []
        self.progress, self.phase = 0, "En espera"
        self.running = False
        self.deadline = None
        self.last = None
        self.confirmed = None
        self.proposals = {}
        self.rules = Rules()
        self.alerts = Alerts()
        self.cash = CAPITAL.copy()
        self.trial_losses = dict.fromkeys(CAPITAL, 0.0)
        self.locked = False
        self.option_quotes = {}
        self.option_error = None
        self.positions, self.events, self.notices = {}, [], []
        self.sent = {}
        self.cycle = 0
        self.session_balance = {}
        self.regimes = {}
        self.short_history = []
        self.genes = shorts.WEIGHTS
        self.failures = 0
        self.minutes = {}
        self.last_history = None
        self.auth_required = False
        self.account_status = "Sin consultar"
        self.plan, self.plan_owner, self.plan_alloc = None, None, {}
        path = LOCAL / "simulation.json"
        data = state if state is not None else (json.loads(path.read_text(encoding="utf8")) if path.exists() else None)
        if data:
            if data.get("deadline"):
                self.deadline = datetime.fromisoformat(data["deadline"])
            self.rules = Rules(**data["rules"])
            self.session_balance = data.get("session_balance",{})
            self.short_history = data.get("short_history",[])
            self.genes = shorts.evolve(self.short_history)
            self.regimes = data.get("regimes",{})
            self.alerts = Alerts(**data["alerts"])
            self.running = data.get("running", False)
            self.last = data.get("last")
            self.confirmed = data.get("confirmed")
            self.trial_losses = data.get("trial_losses", self.trial_losses)
            self.locked = data.get("locked", False)
            self.plan, self.plan_owner = data.get("plan"), data.get("plan_owner")
            self.plan_alloc = data.get("plan_alloc", {})
            self.rows = data.get("rows", [])
            cache = LOCAL / "indicators.json"
            if state is None and cache.exists():
                try:
                    saved = json.loads(cache.read_text(encoding="utf8"))
                    self.history = saved["daily"]
                    self.minutes = saved["minutes"]
                    self.last_history = saved["historyTime"]
                    self.progress = len(UNIVERSE)
                except (KeyError, ValueError, OSError):
                    self.history = {}
            for key in ("cash", "positions", "events", "notices"):
                setattr(self, key, data[key])

        self.check_limit()

    def market(self, symbol):
        if self.positions.get(symbol, {}).get("option"):
            return "AR"
        return region(symbol)

    def risk(self):
        return {m: exposure(capital, [p for s,p in self.positions.items() if self.market(s)==m],
                            self.trial_losses[m], self.rules.fee)
                for m, capital in CAPITAL.items()}

    def check_limit(self):
        totals = self.pnl()
        for m, risk in self.risk().items():
            session_base = self.session_balance.get(m) if self.rules.short else None
            session_loss = (session_base and CAPITAL[m]+totals[m]["total"] <= session_base*.9)
            drawdown = bool(self.plan and self.running and totals[m]["percent"] <= -self.plan["risk"]["max_drawdown_pct"])
            if (drawdown or session_loss or risk["loss"] >= risk["limit"] - 1e-8 or
                    totals[m]["total"] <= -risk["limit"]):
                self.locked = True
        if self.locked:
            self.proposals = {s:p for s,p in self.proposals.items() if p["side"] == "VENTA"}
        return self.locked

    def dump(self):
        return dict(session_balance=self.session_balance, short_history=self.short_history, regimes=self.regimes, locked=self.locked, trial_losses=self.trial_losses, confirmed=self.confirmed, running=self.running, last=self.last, rows=self.rows, deadline=self.deadline.isoformat() if self.deadline else None, rules=self.rules.model_dump(), alerts=self.alerts.model_dump(),
              plan=self.plan, plan_owner=self.plan_owner, plan_alloc=self.plan_alloc,
              cash=self.cash, positions=self.positions, events=self.events, notices=self.notices)

    def save(self):
        self.check_limit()
        self.sink("simulation.json", self.dump())
        self.sink("dot-alerts.json", self.notices if self.alerts.dots else [])

    def notify(self, key, message):
        if key in self.sent and now() - self.sent[key] < timedelta(minutes=self.alerts.cooldown):
            return
        self.sent[key] = now()
        self.notices = [dict(time=now().isoformat(), text=message), *self.notices[:99]]
        if self.alerts.telegram:
            asyncio.create_task(self.telegram(message))

    async def telegram(self, message):
        try:
            cfg = json.loads((LOCAL / "telegram.json").read_text())
            async with httpx.AsyncClient(timeout=8) as client:
                r = await client.post("https://api.telegram.org/bot" + cfg["token"] + "/sendMessage",
                                      json={"chat_id": cfg["chat"], "text": message})
                if not r.json().get("ok"):
                    raise ValueError()
        except Exception:
            self.notices.insert(0, dict(time=now().isoformat(), text="Error de entrega a Telegram. Revisá la conexión."))
            return False
        return True

    def pnl(self):
        result = {}
        for m, capital in CAPITAL.items():
            owned = [v for s,v in self.positions.items() if self.market(s)==m]
            realized = self.cash[m] + sum(v["cost"] for v in owned) - capital
            floating = sum(marked_value(v, v["price"]) - v["cost"] for v in owned)
            result[m] = dict(realized=round(realized,2), floating=round(floating,2),
                             total=round(realized+floating,2), count=len(owned),
                             percent=100*(realized+floating)/capital)
        return result

    def restore(self, state):
        """Recupera la configuración y el historial guardados en la cuenta del usuario.

        Solo se aplica sobre un monitor vacío. Nunca habilita apalancamiento ni opciones y
        solo repone posiciones al contado, para no esquivar los límites de riesgo.
        """
        if self.positions or self.events or self.rules != Rules():
            raise ValueError("El monitor local ya tiene actividad. No se pisa con datos de la cuenta.")
        number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and isfinite(v)
        plain = lambda v: isinstance(v, (str, int, float, bool, type(None))) and (not isinstance(v, float) or isfinite(v))
        rules = Rules(**{**state.get("rules", {}), "leverage": False, "options": False, "short": False})
        alerts = Alerts(**state.get("alerts", {}))
        if alerts.telegram and not (LOCAL / "telegram.json").exists():
            alerts.telegram = False
        events = [e for e in state.get("events", [])[:300] if isinstance(e, dict) and all(plain(v) for v in e.values())]
        notices = [dict(time=str(n["time"]), text=str(n["text"])[:500]) for n in state.get("notices", [])[:50]
                   if isinstance(n, dict) and "time" in n and "text" in n]
        cash, positions = None, {}
        raw_cash, raw_positions = state.get("cash"), state.get("positions", {})
        spot_keys = ("entry", "price", "peak", "qty", "cost", "floor", "target")
        if (isinstance(raw_cash, dict) and isinstance(raw_positions, dict)
                and all(number(raw_cash.get(k)) and 0 <= raw_cash[k] <= CAPITAL[k] * 10 for k in CAPITAL)
                and all(k in UNIVERSE and isinstance(v, dict) and v.get("debt") == 0 and not v.get("option") and not v.get("short")
                        and all(number(v.get(f)) for f in spot_keys)
                        and all(isinstance(v.get(f), str) for f in ("strategy", "time", "opened"))
                        and v["strategy"] in WEIGHTS and len(v) <= 20 and all(plain(x) for x in v.values())
                        for k, v in raw_positions.items())
                and len(raw_positions) <= rules.slots):
            cash, positions = {k: float(raw_cash[k]) for k in CAPITAL}, raw_positions
        previous = (self.rules, self.alerts, self.events, self.notices, self.cash, self.positions)
        self.rules, self.alerts, self.events, self.notices = rules, alerts, events, notices
        if cash is not None:
            self.cash, self.positions = cash, positions
        try:
            self.pnl()
            feedback(self.events)
        except Exception:
            self.rules, self.alerts, self.events, self.notices, self.cash, self.positions = previous
            raise ValueError("Los datos guardados no son válidos para este monitor.") from None
        return dict(positions=len(self.positions), events=len(self.events))

    def snapshot(self):
        return dict(session_balance=self.session_balance, regimes=self.regimes, generation=len(self.short_history)//10,
                    locked=self.locked, risk=self.risk(), optionError=self.option_error,
                    optionQuotes=list(self.option_quotes.values()) if self.rules.options else [],
                    confirmed=self.confirmed, markets={s:region(s) for s in UNIVERSE}, authRequired=self.auth_required, failures=self.failures, pnl=self.pnl(), rewards=feedback(self.short_history[::-1] if self.rules.short else self.events), deadline=self.deadline, rules=self.rules, alerts=self.alerts, running=self.running, phase=self.phase,
                    last=self.last, progress=self.progress, total=len(UNIVERSE), coverage=len(self.history),
                    rows=self.rows, weights=self.genes if self.rules.short else WEIGHTS, positions=self.positions, cash=self.cash,
                    events=self.events, notices=self.notices, account=self.account_status,
                    proposals=self.proposals, telegramReady=(LOCAL / "telegram.json").exists(),
                    dotPath=str(LOCAL / "dot-alerts.json") if self.alerts.dots else None)

    def watch(self):
        if not self.task or self.task.done():
            self.task = asyncio.create_task(self.loop())

    async def loop(self):
        while True:
            try:
                if not self.rules.short and not self.rows and not self.positions:
                    await self.load_history()
                await self.scan()
                await self.holdings()
                self.cycle += 1
                self.failures = 0
                self.auth_required = False
                self.save()
                self.phase = "Seguimiento activo"
                if not self.rules.short and (not self.rows or not self.last_history or (now()-datetime.fromisoformat(self.last_history)).total_seconds()>1800):
                    await self.load_history()
            except Exception as exc:
                self.failures += 1
                self.auth_required = getattr(exc,"status_code",None)==401
                logger.warning("Simulador: %s", type(exc).__name__)
            delay = 2 if self.rules.short and self.running else 8 if self.rules.fast else 30
            if self.failures:
                delay = min(30, 2 ** min(5,self.failures))
                reason = "Volvé a vincular IOL" if self.auth_required else "Datos incompletos"
                self.phase = f"{reason} · Reintento en {delay} s"
            await asyncio.sleep(delay)

    async def batch(self, symbols, function):
        results = {}
        width = 12 if self.rules.short else 6
        for i in range(0,len(symbols),width):
            chunk = symbols[i:i+width]
            async with self.connection() as session:
                data = await asyncio.gather(*(function(session,s) for s in chunk),return_exceptions=True)
            for s, value in zip(chunk,data):
                if not isinstance(value, Exception):
                    results[s] = value
            if function.__name__ == "daily":
                self.progress += len(chunk)
                if self.positions and (i+6)%18 == 0 and self.rows:
                    await self.scan()
                    self.phase = "Consultando velas diarias"
            await asyncio.sleep(0.1)
        return results

    async def load_history(self):
        self.phase, self.progress = "Consultando velas diarias", 0
        today = now().date()

        async def daily(session,s):
            data = await self.query(session,"get_price_history",symbol=s,market=UNIVERSE[s],
                                    from_date=str(today-timedelta(days=180)),to_date=str(today))
            bars = sorted(data["bars"],key=lambda b:b["date"])
            if len(bars)<36 or bars[-1]["date"] < str(today-timedelta(days=7)):
                raise ValueError()
            return bars

        history = await self.batch(list(UNIVERSE),daily)
        if not history:
            raise ValueError()
        rows = ranking(history,today)
        if not rows:
            raise ValueError()
        self.history = history
        self.last_history = now().isoformat()
        previous = {row["symbol"]:row for row in self.rows}
        self.rows = [{**previous.get(row["symbol"], {}), **row} for row in rows]
        self.cache()
        self.phase = "Ranking actualizado"

    def cache(self):
        self.sink("indicators.json", dict(historyTime=self.last_history, daily=self.history,
                                       minutes=self.minutes, evaluated=self.last, indicators=self.rows))

    async def holdings(self):
        try:
            async with self.connection() as session:
                for country in ("argentina","estados_Unidos"):
                    data = await self.query(session,"get_portfolio",country=country,
                                            currency="ARS" if country=="argentina" else "USD_MEP")
                    rate = data.get("exchange_rate")
                    if country == "argentina" and rate and rate > 0 and self.last:
                        totals = self.pnl()
                        self.confirmed = dict(value=totals["AR"]["total"] + totals["US"]["total"]*rate,
                                              rate=rate,time=self.last)
                    for pos in data["positions"]:
                        if pos["daily_change_pct"] <= -self.alerts.decline:
                            s = pos["asset"]["symbol"]
                            self.notify(country+s,f"IOL · {s} cayó {abs(pos['daily_change_pct']):.2f}% en el día.")
            self.account_status = now().isoformat()
        except Exception:
            self.account_status = "Consulta de cartera pendiente"

    async def option_prices(self):
        held = {s:p["option"] for s,p in self.positions.items() if p.get("option")}
        self.option_error = None
        prices = {}
        if not held and (not self.rules.options or self.locked):
            self.option_quotes = {}
            return prices
        try:
            async with self.connection() as session:
                stamp = now()
                expired = {s:o for s,o in held.items() if datetime.fromisoformat(o["expiry"]) <= stamp}
                for s,o in expired.items():
                    day = o["expiry"][:10]
                    raw = await self.query(session, "get_intraday_prices", market="BCBA",
                                           symbol="GGAL", from_date=day, to_date=day)
                    prices[s] = dict(price=settlement(o, raw), time=stamp.isoformat(),
                                     change=None, expired=True)
                if self.rules.options or held.keys() - expired.keys():
                    chain = await self.query(session, "get_options_chain", symbol="GGAL")
                    self.option_quotes = option_book(chain, stamp)
                    for s in held.keys() & self.option_quotes.keys():
                        quote = self.option_quotes[s]
                        prices[s] = dict(price=quote["bid"], time=quote["time"], change=None)
                if held.keys() - prices.keys() or (self.rules.options and not self.option_quotes):
                    self.option_error = "Faltan cotizaciones vigentes de opciones GGAL."
        except Exception:
            self.option_quotes = {}
            self.option_error = "Cadena GGAL no disponible. Revisá la conexión."
        return prices

    async def scan(self):
        self.phase = "Actualizando precios y señales"
        fast = self.rules.fast
        short_mode = self.rules.short
        async def quote(session,s):
            if fast:
                day=str(now().date())
                try:
                    raw=await self.query(session,"get_intraday_prices",symbol=s,market=UNIVERSE[s],
                                         from_date=day,to_date=day)
                    bars=minute_bars(raw["sessions"])
                    stamp=datetime.fromtimestamp(bars[-1]["time"],TZ)
                    price=bars[-1]["close"]
                    if len(bars)>=14 and price>0 and -30 <= (now()-stamp).total_seconds() <= 120:
                        previous=[b for b in self.history.get(s,[]) if b["date"]<day]
                        change=100*(price/previous[-1]["close"]-1) if previous else None
                        self.minutes[s] = bars
                        previous_time = self.positions.get(s,{}).get("time")
                        since = datetime.fromisoformat(previous_time).timestamp() if previous_time else stamp.timestamp()
                        path = sorted((t["time"],t["price"]) for day_row in raw["sessions"]
                                      for t in day_row["trades"] if since < t["time"] <= stamp.timestamp())
                        return dict(price=price,time=stamp.isoformat(),change=change,bars=bars,path=path)
                except (ValueError, IndexError, KeyError, TypeError):
                    pass
            data = await self.query(session,"get_asset_quote",symbol=s,market=UNIVERSE[s],term="t1")
            t = data["trade"]
            price = t["lot_price"]["value"]
            timestamp = datetime.fromisoformat(t["timestamp"])
            if price <= 0 or not -30 <= (now()-timestamp).total_seconds() <= (120 if fast else 300):
                raise ValueError()
            if t["lot_price"]["currency"] != ("ARS" if region(s)=="AR" else "USD"):
                raise ValueError()
            return dict(price=price, time=timestamp.isoformat(), change=t["variation"], nominal=t["total_nominal_volume"])

        symbols = list(dict.fromkeys(list(self.positions) + [r["symbol"] for r in self.rows]))
        if short_mode:
            symbols = list(dict.fromkeys([*self.positions, *UNIVERSE]))
        prices = await self.batch([s for s in symbols if s in UNIVERSE],quote)
        if short_mode != self.rules.short:
            return
        if short_mode:
            self.short_scan(prices)
            return
        prices.update(await self.option_prices())
        if not prices or fast != self.rules.fast:
            raise ValueError("No hay cotizaciones actuales")
        self.proposals = {}
        fresh = []
        for old in self.rows:
            s = old["symbol"]
            row = {k:old[k] for k in ("symbol","market","volume","rank","last","sessions")}
            if s in prices and prices[s]["time"] >= self.positions.get(s,{}).get("time",""):
                intraday=prices[s].pop("bars",None)
                row.update({k:v for k,v in prices[s].items() if k!="path"})
                try:
                    if intraday:
                        row["basis"]="1 min corta" if len(intraday)<18 else "1 min"
                        row.update(analyze(intraday,row["price"],fast=True))
                        fresh.append(row)
                        continue
                    if fast or s not in self.history:
                        row["basis"]="Esperando velas"
                        fresh.append(row)
                        continue
                    bars = self.history[s].copy()
                    row["basis"]="1D"
                    if bars[-1]["date"] != str(now().date()):
                        # Evaluar indicadores sobre la última rueda completa si falta la vela actual.
                        row["basis"] = bars[-1]["date"]
                    row.update(analyze(bars,bars[-1]["close"] if row["basis"]!="1D" else row["price"]))
                except (ValueError,TypeError,ZeroDivisionError,IndexError):
                    pass
            fresh.append(row)
        self.rows = fresh
        self.last = now().isoformat()
        self.decide(prices)
        self.save()
        self.cache()
        if set(self.positions) - prices.keys():
            raise ValueError("Posiciones con precio pendiente")

    def short_scan(self, prices):
        stamp = now()
        valid = {s:q for s,q in prices.items()
                 if -30 <= (stamp-datetime.fromisoformat(q["time"])).total_seconds() <= 120}
        if not valid:
            raise ValueError("Sin precios para cortos")
        rules = self.rules
        expired = not self.deadline or stamp >= self.deadline
        held = set(self.positions)
        self.proposals.clear()
        self.genes = shorts.evolve(self.short_history)
        rows = {}
        for s,q in valid.items():
            bars = q.get("bars", [])
            if len(bars)<15:
                continue
            try:
                info = shorts.signal(bars,self.genes)
            except (ValueError, ArithmeticError,TypeError):
                continue
            rows[s] = dict(symbol=s,market=region(s),volume=sum(b["volume"] for b in bars[-15:]),
                           price=q["price"],time=q["time"],basis="1 min",last=q["time"][:10],
                           sessions=1,**info)
        for s,pos in list(self.positions.items()):
            if s not in valid or valid[s]["time"] < pos["time"]:
                continue
            q = valid[s]
            score = rows.get(s,{}).get("scores",{}).get(pos["strategy"])
            cause = shorts.exit_reason(pos,q,rules,expired,score)
            if expired or marked_value(pos,pos["price"])<=0:
                self.fill(dict(symbol=s,side="VENTA",price=pos["price"],time=pos["time"],
                               strategy=pos["strategy"],reason=cause or "Margen agotado"))
            elif cause and self.running:
                self.propose(s,"VENTA",pos["price"],pos["strategy"],cause,pos["time"])
        self.regimes = shorts.rank(list(rows.values()),rules,self.short_history,str(self.deadline))
        self.rows = sorted(rows.values(), key=lambda x:(not x["accepted"],-x["priority"]))
        self.last = stamp.isoformat()
        if expired:
            self.running = False
        if not self.check_limit() and self.running and rules.entries and held.issubset(valid):
            for row in self.rows:
                s = row["symbol"]
                if not row["accepted"] or s in held:
                    continue
                if any(e["symbol"]==s and e["time"]>=row["time"] for e in self.short_history[-100:]):
                    continue
                self.propose(s,"COMPRA",row["price"],row["strategy"],
                             f"Corto · prioridad {row['priority']}",row["time"])
        self.save()
        self.cache()
        if set(self.positions) - valid.keys():
            raise ValueError("Pendiente cotización de corto")

    def decide(self, prices):
        r = self.rules
        rows = {row["symbol"]:row for row in self.rows}
        held = set(self.positions)
        expired = bool(r.fast and self.deadline and now() >= self.deadline)
        sold = {e["symbol"]: e["time"] for e in reversed(self.events) if e["side"]=="VENTA"}
        for s, pos in list(self.positions.items()):
            if s not in prices or prices[s]["time"] < pos["time"]:
                continue
            price = prices[s]["price"]
            if pos.get("debt") and any(observed * pos["qty"] <= pos["debt"]
                                       for _,observed in prices[s].get("path", []) or [(0,price)]):
                # Liquidación del margen aislado incluso si la cotización luego se recuperó.
                self.fill(dict(symbol=s, side="VENTA", price=pos["debt"]/pos["qty"],
                               time=prices[s]["time"], strategy=pos["strategy"],
                               reason="Liquidación simulada · margen agotado"))
                continue
            if prices[s].get("expired"):
                pos.update(price=price, time=prices[s]["time"])
                self.fill(dict(symbol=s, side="VENTA", price=price, time=pos["time"],
                               strategy=pos["strategy"], reason="Vencimiento · valor intrínseco"))
                continue
            crossed = False
            for _, observed in prices[s].get("path",[]) or [(0,price)]:
                pos["peak"] = max(pos["peak"],observed)
                if r.trailing:
                    pos["floor"] = max(pos["floor"],pos["peak"]*(1-r.trail/100))
                if r.protect and pos["peak"] >= pos["entry"]*(1+r.target/100):
                    pos["floor"] = max(pos["floor"],pos["peak"]*(1-r.giveback/100))
                crossed |= observed <= pos["floor"]
            pos["price"] = price
            pos["time"] = prices[s]["time"]
            if prices[s]["change"] is not None and prices[s]["change"] <= -self.alerts.decline:
                self.notify("paper"+s, f"Simulación · {s} cayó {abs(prices[s]['change']):.2f}% en el día.")
            floor = compute_stop_loss_level(pos["entry"],r.stop)
            target = pos["entry"]*(1+r.target/100)
            reason = "Stop loss"
            if r.trailing:
                level = compute_trailing_stop_level(pos["peak"],trailing_stop_pct=r.trail)
                if level > floor:
                    floor,reason = level,"Trailing stop"
            if r.protect and pos["peak"] >= target:
                level = pos["peak"]*(1-r.giveback/100)
                if level > floor:
                    floor,reason = level,"Trailing de ganancia"
            pos["floor"], pos["target"] = max(pos["floor"],floor),target
            scores = rows.get(s,{}).get("scores",{})
            current = scores.get(pos["strategy"])
            prior = pos.get("previous_score")
            if current is not None:
                pos["previous_score"] = current
            if expired:
                cause = "Fin de sesión"
            elif crossed and price > pos["floor"]:
                cause = "Cruce entre lecturas · precio actual"
            elif price <= pos["floor"]:
                cause = reason
            elif not r.protect and price >= target:
                cause = "Take profit"
            elif current is not None and current <= r.exit and (not r.rotate or (prior is not None and prior > r.exit)):
                cause = "Salida por puntaje"
            else:
                cause = ""
            if cause and self.alerts.stops:
                self.notify("stop"+s,f"Simulación · {s} · {cause}")
            if cause and self.running:
                self.propose(s,"VENTA",price,pos["strategy"],cause,prices[s]["time"])

        rewards = feedback(self.events)
        for row in self.rows:
            if row.get("scores"):
                choose(row, r, rewards, self.events)
        if expired and not self.positions:
            self.running = False
        if self.check_limit() or set(self.positions) - prices.keys():
            return
        if self.running and r.entries and not expired:
            for row in sorted(self.rows,key=lambda x:x.get("priority",-150),reverse=True):
                s = row["symbol"]
                if row.get("accepted") and s not in held and row["time"] > sold.get(s,""):
                    reason = "Rotación · cupo disponible" if row["exploratory"] else "Umbral superado"
                    learning = row["learning"]
                    reason += (f" · activo {learning['asset']['bonus']:+d}"
                               f" · estrategia {learning['strategy']:+d}"
                               f" · combinación {learning['pair']['bonus']:+d}"
                               f" · mercado {learning['branch']:+d}")
                    self.propose(s,"COMPRA",row["price"],row["strategy"],reason,row["time"])

    def planned(self, s):
        """Con un plan activo el bot solo entra en los activos del plan."""
        return not (self.plan and self.running) or s in self.plan_alloc

    def propose(self,s,side,price,strategy,reason,time):
        if side == "COMPRA" and not self.planned(s):
            return
        if side == "COMPRA" and not self.rules.short:
            if self.locked or (self.rules.leverage and self.risk()[region(s)]["available"] < price / 2):
                return
            if self.rules.leverage:
                reason += " · margen aislado 2×"
        if self.rules.mode == "manual":
            return
        item = dict(symbol=s,side=side,price=price,strategy=strategy,reason=reason,time=time)
        if self.rules.mode=="auto":
            self.fill(item)
        else:
            self.proposals[s]=item

    def close_all(self) -> int:
        """Pausa el bot y liquida la cartera virtual al último precio guardado."""
        positions = list(self.positions.items())
        if any(not isfinite(pos["price"]) or pos["price"] <= 0 for _, pos in positions):
            raise ValueError("Faltan precios válidos para cerrar todas las posiciones simuladas.")
        self.running = False
        self.proposals.clear()
        for symbol, pos in positions:
            self.fill(dict(symbol=symbol, side="VENTA", price=pos["price"], time=pos["time"],
                           strategy=pos["strategy"], reason="Cierre total · último precio registrado"),
                      close_all=True)
        return len(positions)

    def buy_option(self, symbol, time, lots):
        quote = self.option_quotes.get(symbol)
        if (not self.rules.options or not quote or quote["time"] != time
                or quote["ask"] <= 0 or symbol in UNIVERSE or lots < 1
                or datetime.fromisoformat(quote["expiry"]) <= now()):
            return False
        return self.fill(dict(symbol=symbol, side="COMPRA", price=quote["ask"], time=time,
                              strategy="Call" if quote["kind"] == "C" else "Put",
                              reason=f"GGAL · {lots} lote(s) × {LOT}"), option=quote, lots=lots)

    def fill(self,item, *, close_all=False, option=None, lots=0):
        s,price,side = item["symbol"],item["price"],item["side"]
        if side == "VENTA" and s not in self.positions:
            return False
        m,r = ("AR" if option else self.market(s)),self.rules
        if not (close_all and side=="VENTA") and (now()-datetime.fromisoformat(item["time"])).total_seconds()>(120 if r.fast else 300):
            return False
        if side=="COMPRA":
            if not r.entries or self.check_limit() or not isfinite(price) or price <= 0:
                return False
            if any((now()-datetime.fromisoformat(p["time"])).total_seconds() > (120 if r.fast else 300)
                   for p in self.positions.values()):
                return False
            if option and (not r.options or lots <= 0 or self.option_error):
                return False
            if r.fast and self.deadline and now() >= self.deadline:
                return False
            if s in self.positions or len(self.positions)>=r.slots or sum(self.market(x)==m for x in self.positions)>=10:
                return False
            if not self.planned(s):
                return False
            cap = r.ars if m=="AR" else r.usd
            if self.plan and self.running:
                cap = min(cap, self.plan_alloc[s])
            if r.short:
                if m not in self.session_balance or len(self.positions) >= r.slots:
                    return False
                row = next((x for x in self.rows if x["symbol"]==s and x.get("accepted")),None)
                if (not row or row["time"] != item["time"] or row["price"] != price
                        or row["strategy"] != item["strategy"] or not self.deadline or option):
                    return False
                base = self.session_balance[m]
                cap = min(cap,base/10)
                market_slots = sum(self.market(x)==m for x in self.positions)
                multiple = 1
                if (r.leverage and market_slots==9 and not any(
                    self.market(x)==m and p.get("multiple",1)>1 for x,p in self.positions.items()
                )):
                    multiple = 2 if m=="AR" else 3
                budget = min(cap,self.cash[m])
                if multiple>1:
                    budget = min(budget,self.risk()[m]["available"])
                qty = int(budget/(price*(1/multiple+r.fee/100)))
                if qty < 1:
                    return False
                margin = qty*price/multiple
                cost = margin + qty*price*r.fee/100
                if cost > budget+1e-8:
                    return False
                self.cash[m] -= cost
                self.positions[s] = dict(short=True, multiple=multiple, margin=margin,
                    opened=item["time"],entry=price,price=price,peak=price,qty=qty,cost=cost,
                    strategy=item["strategy"],time=item["time"],floor=price*(1+r.stop/100),
                    target=price*(1-r.target/100))
                self.events = [dict(**item,short=True,multiple=multiple,qty=qty,pnl=None,
                                    executed=now().isoformat()),*self.events[:199]]
                self.check_limit()
                return True
            leveraged = r.leverage and option is None
            budget = self.cash[m]
            if leveraged or option:
                budget = min(budget, self.risk()[m]["available"])
            margin = 0.5 if leveraged else 1.0
            if option:
                qty = lots * LOT
            elif leveraged:
                qty = int(min(cap/price, budget/(price*(margin+r.fee/100))))
            else:
                qty = int(min(cap, budget)/(price*(1+r.fee/100)))
            cost = qty*price*(margin+r.fee/100)
            if qty < 1 or cost > budget + 1e-8 or qty*price > cap + 1e-8:
                return False
            debt = qty*price*(1-margin)
            self.cash[m]-=cost
            row = next((row for row in self.rows if row["symbol"] == s), {})
            initial_score = row.get("scores", {}).get(item["strategy"])
            self.positions[s] = dict(
                debt=debt, option=option, previous_score=initial_score, opened=item["time"],
                entry=price, price=option["bid"] if option else price, peak=price, qty=qty,
                cost=cost, strategy=item["strategy"], time=item["time"],
                floor=price*(1-r.stop/100), target=price*(1+r.target/100),
            )
            pnl=None
        else:
            pos=self.positions.pop(s)
            item={**item,"strategy":pos["strategy"]}
            qty=pos["qty"]
            proceeds=marked_value(pos, price, r.fee)
            self.cash[m]+=proceeds
            pnl=proceeds-pos["cost"]
            if pos.get("short"):
                item.update(short=True,multiple=pos["multiple"],returnPct=100*pnl/pos["cost"])
                self.short_history.append(dict(**item,pnl=pnl))
            if pos.get("multiple",1)>1 or pos.get("debt") or pos.get("option"):
                self.trial_losses[m] += max(0.0, -pnl)
        self.check_limit()
        self.events=[dict(**item,qty=qty,pnl=pnl,executed=now().isoformat()),*self.events[:199]]
        if self.alerts.trades:
            self.notify(side+s, f"Simulación · {side} de {s} · {item['reason']}")
        return True
