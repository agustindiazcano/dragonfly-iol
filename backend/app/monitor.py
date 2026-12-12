"""Simulador local de una cuenta virtual, independiente del saldo del broker."""
import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .execution.risk import compute_stop_loss_level, compute_trailing_stop_level
from .scanner import UNIVERSE, WEIGHTS, analyze, ranking, region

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
    def __init__(self, connection, query):
        self.connection, self.query = connection, query
        self.task = None
        self.history, self.rows = {}, []
        self.progress, self.phase = 0, "En espera"
        self.running = False
        self.last = None
        self.proposals = {}
        self.rules = Rules()
        self.alerts = Alerts()
        self.cash = CAPITAL.copy()
        self.positions, self.events, self.notices = {}, [], []
        self.sent = {}
        self.cycle = 0
        self.account_status = "Sin consultar"
        path = LOCAL / "simulation.json"
        if path.exists():
            data = json.loads(path.read_text(encoding="utf8"))
            self.rules = Rules(**data["rules"])
            self.alerts = Alerts(**data["alerts"])
            for key in ("cash", "positions", "events", "notices"):
                setattr(self, key, data[key])

    def save(self):
        store("simulation.json", dict(rules=self.rules.model_dump(), alerts=self.alerts.model_dump(),
              cash=self.cash, positions=self.positions, events=self.events, notices=self.notices))
        store("dot-alerts.json", self.notices if self.alerts.dots else [])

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

    def snapshot(self):
        return dict(rules=self.rules, alerts=self.alerts, running=self.running, phase=self.phase,
                    last=self.last, progress=self.progress, total=len(UNIVERSE), coverage=len(self.history),
                    rows=self.rows, weights=WEIGHTS, positions=self.positions, cash=self.cash,
                    events=self.events, notices=self.notices, account=self.account_status,
                    proposals=self.proposals, telegramReady=(LOCAL / "telegram.json").exists(),
                    dotPath=str(LOCAL / "dot-alerts.json") if self.alerts.dots else None)

    def watch(self):
        if not self.task or self.task.done():
            self.task = asyncio.create_task(self.loop())

    async def loop(self):
        while True:
            try:
                if not self.history or self.cycle % 30 == 0:
                    await self.load_history()
                await self.scan()
                await self.holdings()
                self.cycle += 1
                self.save()
                self.phase = "Seguimiento activo"
            except Exception as exc:
                self.phase = "IOL sin datos suficientes. Reintento en 30 s"
                logger.warning("Simulador: %s", type(exc).__name__)
            await asyncio.sleep(30)

    async def batch(self, symbols, function):
        results = {}
        for i in range(0,len(symbols),6):
            chunk = symbols[i:i+6]
            async with self.connection() as session:
                data = await asyncio.gather(*(function(session,s) for s in chunk),return_exceptions=True)
            for s, value in zip(chunk,data):
                if not isinstance(value, Exception):
                    results[s] = value
            if self.phase == "Consultando velas diarias":
                self.progress += len(chunk)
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
        self.rows = rows

    async def holdings(self):
        try:
            async with self.connection() as session:
                for country in ("argentina","estados_Unidos"):
                    data = await self.query(session,"get_portfolio",country=country,
                                            currency="ARS" if country=="argentina" else "USD_MEP")
                    for pos in data["positions"]:
                        if pos["daily_change_pct"] <= -self.alerts.decline:
                            s = pos["asset"]["symbol"]
                            self.notify(country+s,f"IOL · {s} cayó {abs(pos['daily_change_pct']):.2f}% en el día.")
            self.account_status = now().isoformat()
        except Exception:
            self.account_status = "Consulta de cartera pendiente"

    async def scan(self):
        self.phase = "Actualizando precios y señales"
        async def quote(session,s):
            data = await self.query(session,"get_asset_quote",symbol=s,market=UNIVERSE[s],term="t1")
            t = data["trade"]
            price = t["lot_price"]["value"]
            timestamp = datetime.fromisoformat(t["timestamp"])
            if price <= 0 or not -30 <= (now()-timestamp).total_seconds() <= 300:
                raise ValueError()
            if t["lot_price"]["currency"] != ("ARS" if region(s)=="AR" else "USD"):
                raise ValueError()
            return dict(price=price, time=timestamp.isoformat(), change=t["variation"], nominal=t["total_nominal_volume"])

        symbols = list(dict.fromkeys([r["symbol"] for r in self.rows] + list(self.positions)))
        prices = await self.batch(symbols,quote)
        self.proposals = {}
        fresh = []
        for old in self.rows:
            s = old["symbol"]
            row = {k:old[k] for k in ("symbol","market","volume","rank","last","sessions")}
            if s in prices:
                row.update(prices[s])
                try:
                    bars = self.history[s].copy()
                    if bars[-1]["date"] != str(now().date()):
                        # Evaluar indicadores sobre la última rueda completa si falta la vela actual.
                        row["basis"] = bars[-1]["date"]
                    row.update(analyze(bars,bars[-1]["close"] if "basis" in row else row["price"]))
                except (ValueError,TypeError,ZeroDivisionError,IndexError):
                    pass
            fresh.append(row)
        self.rows = fresh
        self.last = now().isoformat()
        self.decide(prices)
        self.save()

    def decide(self, prices):
        r = self.rules
        rows = {row["symbol"]:row for row in self.rows}
        held = set(self.positions)
        for s, pos in list(self.positions.items()):
            if s not in prices:
                continue
            price = prices[s]["price"]
            pos["price"],pos["peak"] = price,max(price,pos["peak"])
            pos["time"] = prices[s]["time"]
            if prices[s]["change"] <= -self.alerts.decline:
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
            if price <= pos["floor"]:
                cause = reason
            elif not r.protect and price >= target:
                cause = "Take profit"
            elif scores.get(pos["strategy"],101) <= r.exit:
                cause = "Salida por puntaje"
            else:
                cause = ""
            if cause and self.alerts.stops:
                self.notify("stop"+s,f"Simulación · {s} · {cause}")
            if cause and self.running:
                self.propose(s,"VENTA",price,pos["strategy"],cause,prices[s]["time"])

        for row in self.rows:
            if not row.get("scores"):
                continue
            allowed = [k for k in WEIGHTS if r.strategy in ("Todas",k)]
            valid = [k for k in allowed if row["eligible"][k]]
            best = max(valid or allowed,key=row["scores"].get)
            row.update(strategy=best,score=row["scores"][best],accepted=bool(valid and row["scores"][best]>=r.entry))
        if self.running:
            for row in sorted(self.rows,key=lambda x:x.get("score",-101),reverse=True):
                s = row["symbol"]
                if row.get("accepted") and s not in held:
                    self.propose(s,"COMPRA",row["price"],row["strategy"],"Umbral superado",row["time"])

    def propose(self,s,side,price,strategy,reason,time):
        if self.rules.mode == "manual":
            return
        item = dict(symbol=s,side=side,price=price,strategy=strategy,reason=reason,time=time)
        if self.rules.mode=="auto":
            self.fill(item)
        else:
            self.proposals[s]=item

    def fill(self,item):
        s,price,side = item["symbol"],item["price"],item["side"]
        m,r = region(s),self.rules
        if (now()-datetime.fromisoformat(item["time"])).total_seconds()>300:
            return False
        if side=="COMPRA":
            if s in self.positions or len(self.positions)>=r.slots or sum(region(x)==m for x in self.positions)>=10:
                return False
            budget = min(self.cash[m],r.ars if m=="AR" else r.usd)
            qty = int(budget/(price*(1+r.fee/100)))
            if qty<1:
                return False
            cost=qty*price*(1+r.fee/100)
            self.cash[m]-=cost
            self.positions[s]=dict(entry=price,price=price,peak=price,qty=qty,cost=cost,
                                   strategy=item["strategy"],time=item["time"],
                                   floor=price*(1-r.stop/100),target=price*(1+r.target/100))
            pnl=None
        else:
            if s not in self.positions:
                return False
            pos=self.positions.pop(s)
            qty=pos["qty"]
            proceeds=price*qty*(1-r.fee/100)
            self.cash[m]+=proceeds
            pnl=proceeds-pos["cost"]
        self.events=[dict(**item,qty=qty,pnl=pnl,executed=now().isoformat()),*self.events[:199]]
        if self.alerts.trades:
            self.notify(side+s, f"Simulación · {side} de {s} · {item['reason']}")
        return True
