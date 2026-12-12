"""Compras de la terminal local. El modelo no recibe credenciales ni permisos de envío."""
import asyncio
import hashlib
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from .auth import CurrentUser
from .scanner import UNIVERSE

CEDEARS = "SPY QQQ AAPL NVDA AMD TSLA AMZN META MSFT MELI KO GOOGL JPM DIS INTC PFE XOM BAC NFLX AVGO V".split()


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["plan", "validate", "place"]
    account: Literal["arg_ars", "arg_usd", "eeuu_usd"] = "arg_ars"
    count: int = Field(default=20, ge=1, le=20)
    session: str = Field(min_length=1, max_length=128)
    authorized: bool
    ticket: str = Field(default="", max_length=128)
    confirmed: bool = False


@dataclass
class Ticket:
    owner: tuple[str, str, bytes]
    action: str
    params: dict
    expires: float


async def credential(storage) -> bytes:
    token = os.getenv("IOL_MCP_ACCESS_TOKEN", "").strip()
    if not token:
        tokens = await storage.get_tokens()
        if not tokens:
            raise HTTPException(401, "Volvé a vincular IOL.")
        token = tokens.access_token
    return hashlib.sha256(token.encode()).digest()


def candidates(account):
    if account == "arg_usd":
        return {s + "D": "BCBA" for s in CEDEARS}
    if account == "eeuu_usd":
        return {s: m for s, m in UNIVERSE.items() if m != "BCBA"}
    return {**{s: m for s, m in UNIVERSE.items() if m == "BCBA"}, **dict.fromkeys(CEDEARS, "BCBA")}


async def rank(session, query, cmd, budget):
    limit = asyncio.Semaphore(6)
    currency = cmd.account[-3:].upper()

    async def quote(symbol, market):
        async with limit:
            data = await query(session, "get_asset_quote", market=market, symbol=symbol, term="t1")
        trade = data["trade"]
        age = datetime.now(timezone.utc) - datetime.fromisoformat(trade["timestamp"])
        if not -30 <= age.total_seconds() <= 300 or trade["lot_price"]["currency"] != currency:
            return None
        if trade["units_per_lot"] != 1 or not data.get("asks") or not data.get("bids"):
            return None
        ask = data["asks"][0]
        price = Decimal(str(ask["price"]))
        bid = Decimal(str(data["bids"][0]["price"]))
        if not 0 < bid <= price or price > budget:
            return None
        qty = min(int(budget // price), int(ask["size"]))
        volume = float(trade["cash_volume"]["value"])
        if qty < 1 or volume <= 0:
            return None
        change = float(trade["variation"])
        high = float(trade["maximum"]["value"])
        last = float(trade["lot_price"]["value"])
        opening = float(trade["opening_lot_price"]["value"])
        metrics = {
            "Volumen": volume, "Impulso": change, "Menor spread": float(bid / price),
            "Cercanía al máximo": last / high, "Avance desde apertura": last / opening,
        }
        params = dict(asset=symbol, market=market, quantity=qty, type="limit",
                      limit_price=float(price), settlement_term="t1", side="buy", rationale="unspecified")
        return metrics, params, float(price * qty), trade["timestamp"]

    results = await asyncio.gather(*(quote(s, m) for s, m in candidates(cmd.account).items()),
                                   return_exceptions=True)
    pool = [r for r in results if isinstance(r, tuple)]
    rows = []
    while pool and len(rows) < cmd.count:
        names = list(pool[0][0])
        strategy = names[len(rows) % len(names)]
        best = max(pool, key=lambda row: row[0][strategy])
        pool.remove(best)
        metrics, params, cost, stamp = best
        rows.append(dict(params=params, strategy=strategy, value=metrics[strategy],
                         cost=cost, timestamp=stamp))
    return rows, sum(isinstance(r, Exception) for r in results)


def order_router(connection, query, broker_call, storage):
    router = APIRouter()
    tickets: dict[str, Ticket] = {}

    def issue(owner, action, params, ttl):
        key = secrets.token_urlsafe(32)
        tickets[key] = Ticket(owner, action, params, monotonic() + ttl)
        return key

    @router.post("/orders")
    async def orders(cmd: Command, request: Request, response: Response, user: CurrentUser):
        response.headers["Cache-Control"] = "no-store"
        if (not request.client or request.client.host not in {"127.0.0.1", "::1"}
                or request.headers.get("origin") not in {"http://127.0.0.1:3000", "http://localhost:3000"}):
            raise HTTPException(403, "Solo desde la terminal local.")
        if not cmd.authorized or (cmd.action == "place" and not cmd.confirmed):
            raise HTTPException(403, "Falta autorización o confirmación.")
        for key, item in list(tickets.items()):
            if item.expires <= monotonic():
                del tickets[key]
        async with connection() as session:
            owner = (user.id, cmd.session, await credential(storage))
            mode = (await query(session, "get_access_mode")).get("mode")
            if cmd.action == "plan":
                account = (await query(session, "get_balance"))[cmd.account]
                cash = max(Decimal(0), Decimal(str(account["available"]["t1"])))
                budget = (cash * Decimal("0.99") / cmd.count).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
                rows, errors = await rank(session, query, cmd, budget) if budget else ([], 0)
                for row in rows:
                    row["ticket"] = issue(owner, "validate", row["params"], 180)
                return dict(rows=rows, cash=float(cash), budget=float(budget), mode=mode, errors=errors)

            if not mode or mode in {"read_only", "readonly"}:
                raise HTTPException(403, "Revisá el permiso para operar en IOL.")
            item = tickets.get(cmd.ticket)
            if not item or item.owner != owner or item.action != cmd.action or item.expires <= monotonic():
                raise HTTPException(409, "Propuesta vencida, ya utilizada o de otra sesión. Revisá IOL.")
            if cmd.action == "place" and mode != "automatic":
                raise HTTPException(409, "Cambió el permiso de IOL. Volvé a validar.")
            del tickets[cmd.ticket]
            tool = "validate_order" if cmd.action == "validate" else "place_order"
            result = (await broker_call(session, tool, item.params))["result"]
            status = result["status"]
            if status == "rejected":
                return dict(status=status, messages=[m.get("message") or m.get("code") for m in result["messages"]])
            if cmd.action == "place":
                if status != "placed" or not result.get("order_id"):
                    raise HTTPException(502, "Envío sin verificar. Revisá IOL antes de reintentar.")
                return dict(status=status, order_id=result["order_id"])
            warnings = result.get("warnings", [])
            if status == "requires_confirmation":
                url = result["confirmation_url"]
                parts = urlsplit(url)
                if parts.scheme == "https" and parts.netloc in {"mcp.invertironline.com", "www.invertironline.com", "invertironline.com"}:
                    return dict(status=status, url=url, expires=result["expires_at"], warnings=warnings)
            if status == "requires_ddjj":
                return dict(status=status, messages=[result["message"]])
            if status == "validated" and result.get("validation_id") and mode == "automatic":
                params = {**item.params, "validation_id": result["validation_id"]}
                return dict(status=status, ticket=issue(owner, "place", params, 60), warnings=warnings)
            raise HTTPException(409, "Completá la autorización en IOL. No se envió la orden.")

    return router
