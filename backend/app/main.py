import asyncio
import json
import os
from time import monotonic
from typing import Any, Literal, get_args
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from collections.abc import AsyncIterator

import httpx
from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.ai.chat import router as ai_chat_router
from app.ai.live import router as ai_live_router
from app.auth import router as auth_router
from app.ai.binding import router as ai_binding_router
from app.iol_cloud import router as iol_cloud_router
from app.config import get_settings
from app.db import check_postgres_health
from app.llm.vertex import get_llm_config_summary
from app.mcp_server.http_server import mcp as wiel_mcp

from .iol_auth import IOL_MCP_URL, LocalTokenStorage, authorize, iol_oauth
from .portfolio_local import save_latest

settings = get_settings()
wiel_mcp_app = wiel_mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    async with wiel_mcp.session_manager.run():
        if not os.getenv("K_SERVICE") and (
            monitor.running or monitor.positions or monitor.alerts.telegram or monitor.alerts.dots
        ):
            monitor.watch()
        yield


app = FastAPI(
    title="Wiel API",
    version="0.1.0",
    description="Backend FastAPI de Wiel con PostgreSQL, Vertex AI (Gemini 4 Neon/Carbon/Hydrogen), FastMCP (/mcp) e IOL MCP.",
    lifespan=lifespan,
)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["127.0.0.1", "localhost", "*.run.app", "*.a.run.app"],
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

local_iol = APIRouter()
oauth_lock = asyncio.Lock()
storage = LocalTokenStorage()
login: asyncio.Task[None] | None = None


@app.get("/")
def root() -> dict[str, str]:
    return {"service": settings.service_name, "status": "running"}


def _health_response() -> JSONResponse:
    vertex_info = get_llm_config_summary()
    try:
        postgres_info = check_postgres_health()
        return JSONResponse(
            status_code=200,
            content={
                "status": "ok",
                "service": settings.service_name,
                "postgres": postgres_info,
                "vertex_ai": vertex_info,
            },
        )
    except Exception:  # noqa: BLE001
        return JSONResponse(
            status_code=503,
            content={
                "status": "degraded",
                "service": settings.service_name,
                "postgres": {
                    "status": "error",
                    "error": "PostgreSQL no está disponible.",
                },
                "vertex_ai": vertex_info,
            },
        )


@app.get("/health")
def health() -> JSONResponse:
    return _health_response()


@app.get("/api/health")
def api_health() -> JSONResponse:
    return _health_response()


@local_iol.post("/iol/connect")
async def connect(request: Request) -> RedirectResponse:
    global login
    if request.headers.get("origin") not in {"http://127.0.0.1:3000", "http://localhost:3000"}:
        raise HTTPException(403, "Iniciá la vinculación desde Wiel local.")
    if login and not login.done():
        raise HTTPException(409, "Ya hay una vinculación en curso. Vence en cinco minutos.")
    redirect = asyncio.get_running_loop().create_future()
    login = asyncio.create_task(authorize(redirect))
    login.add_done_callback(lambda task: None if task.cancelled() else task.exception())
    await asyncio.wait({redirect, login}, timeout=20, return_when=asyncio.FIRST_COMPLETED)
    if not redirect.done():
        login.cancel()
        raise HTTPException(502, "No se pudo iniciar la vinculación con IOL.")
    return RedirectResponse(redirect.result(), status_code=303, headers={"Cache-Control": "no-store"})


class Cash(BaseModel):
    available: dict[Literal["t0", "t1", "t2", "t3"], float]


class Balances(BaseModel):
    arg_ars: Cash | None
    arg_usd: Cash | None
    eeuu_usd: Cash | None


class Asset(BaseModel):
    currency: str | None = None
    type: str | None = None
    symbol: str
    description: str
    market: str


class Position(BaseModel):
    asset: Asset
    quantity: float
    unit_price: float
    daily_change_pct: float
    valuation: float | None


class Portfolio(BaseModel):
    currency: Literal["ARS", "USD"]
    exchange_rate: float | None = None
    access_mode: str | None = None
    total_valuation: float
    portfolio_gain_amount: float | None = None
    portfolio_gain_pct: float | None = None
    balances: Balances
    positions: list[Position]


@asynccontextmanager
async def connection() -> AsyncIterator[ClientSession]:
    token = os.getenv("IOL_MCP_ACCESS_TOKEN", "").strip()
    try:
        async with asyncio.timeout(35), oauth_lock:
            if not token and await storage.renew() is None:
                raise HTTPException(401, "Vinculá tu cuenta y elegí Solo lectura en IOL.")
            async with httpx.AsyncClient(
                auth=None if token else iol_oauth(storage),
                headers={"Authorization": f"Bearer {token}"} if token else None,
                timeout=20,
            ) as client:
                async with streamable_http_client(IOL_MCP_URL, http_client=client) as streams:
                    async with ClientSession(streams[0], streams[1]) as session:
                        await session.initialize()
                        yield session
    except HTTPException:
        raise
    except TimeoutError:
        raise HTTPException(504, "IOL tardó demasiado en responder.") from None
    except Exception:
        raise HTTPException(502, "IOL sin datos. Revisá la vinculación.") from None


ReadTool = Literal["get_asset_quote", "get_options_chain", "get_portfolio",
                   "get_price_history", "get_intraday_prices", "get_activities", "get_access_mode",
                   "get_stop_loss_and_take_profit", "get_order_status"]


async def query(session: ClientSession, tool: ReadTool, **params) -> dict:
    if tool not in get_args(ReadTool):
        raise ValueError("Consulta no permitida")
    result = await session.call_tool(tool, params)
    if result.isError:
        raise ValueError(tool)
    payload = result.structuredContent
    if payload is None:
        payload = json.loads(next(c.text for c in result.content if isinstance(c, TextContent)))
    if not isinstance(payload, dict) or payload.get("error"):
        raise ValueError(tool)
    return payload


@local_iol.get("/portfolio")
async def portfolio(response: Response, country: Literal["argentina", "estados_Unidos"] = "argentina") -> Portfolio:
    response.headers["Cache-Control"] = "no-store"
    async with connection() as session:
        account = Portfolio.model_validate(await query(
            session, "get_portfolio", country=country,
            currency="ARS" if country == "argentina" else "USD_MEP",
        ))
        try:
            account.access_mode = (await query(session, "get_access_mode")).get("mode")
        except ValueError:
            pass
        save_latest(country, account)
        return account


@local_iol.get("/activities")
async def activities(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    async with connection() as session:
        data = await query(session, "get_activities")
        return {key: data[key] for key in ("movements", "operations")}


MARKETS = {
    "GGAL": "BCBA", "YPFD": "BCBA", "PAMP": "BCBA", "BMA": "BCBA",
    "NVDA": "NASDAQ", "AAPL": "NASDAQ", "MSFT": "NASDAQ", "MELI": "NASDAQ",
    "SPY": "NYSE", "QQQ": "NASDAQ", "DIA": "NYSE",
}


class Level(BaseModel):
    price: float
    size: float


class Quote(BaseModel):
    symbol: str
    currency: Literal["USD", "ARS"]
    price: float
    change24h: float
    volume: float | None
    timestamp: datetime
    bids: list[Level]
    asks: list[Level]


async def option_symbols(session: ClientSession) -> list[str]:
    chain = await query(session, "get_options_chain", symbol="GGAL")
    active = [o for o in chain["options"] if not o.get("is_stale")]
    active.sort(key=lambda o: (o["expiration"], abs(o["strike_price"] - chain["spot_price"])))
    return [o["symbol"] for o in active[:4]]


# Sólo datos de mercado. Las pestañas comparten una consulta en curso.
class QuoteBatch:
    def __init__(self) -> None:
        self.prices: dict[str, Quote] = {}
        self.finished = 0.0
        self.task = asyncio.create_task(self.load())
        self.task.add_done_callback(lambda t: None if t.cancelled() else t.exception())

    async def load(self) -> None:
        try:
            await fetch_quotes(self.prices)
        finally:
            self.finished = monotonic()


batch: QuoteBatch | None = None


@local_iol.get("/quotes")
async def quotes(response: Response, progressive: bool = False) -> list[Quote]:
    global batch
    response.headers["Cache-Control"] = "no-store"
    if batch is None or (batch.task.done() and monotonic() - batch.finished >= 15):
        batch = QuoteBatch()
    current = batch
    if progressive and not current.task.done():
        response.status_code = 202
    else:
        await asyncio.shield(current.task)
    symbols = dict.fromkeys([*MARKETS, *current.prices])
    return [current.prices[s] for s in symbols if s in current.prices]


async def fetch_quotes(prices: dict[str, Quote]) -> None:
    async with connection() as session:
        limit = asyncio.Semaphore(4)

        async def quote(symbol: str) -> None:
            async with limit:
                data = await query(session, "get_asset_quote", market=MARKETS.get(symbol, "BCBA"),
                                   symbol=symbol, term="t1")
            trade = data["trade"]
            prices[symbol] = Quote(symbol=symbol, price=trade["lot_price"]["value"],
                         currency=trade["lot_price"]["currency"], change24h=trade["variation"],
                         volume=trade.get("total_nominal_volume"), timestamp=trade["timestamp"],
                         bids=data.get("bids") or [], asks=data.get("asks") or [])

        async def options() -> None:
            symbols = await option_symbols(session)
            await asyncio.gather(*(quote(s) for s in symbols), return_exceptions=True)

        await asyncio.gather(*(quote(s) for s in MARKETS), options(), return_exceptions=True)
        if not prices:
            raise ValueError("Sin cotizaciones disponibles")


class Candle(BaseModel):
    time: int
    open: float
    high: float
    low: float
    close: float
    volume: float


@local_iol.get("/history")
async def history(response: Response, symbol: str, timeframe: Literal["5m", "15m", "1h", "4h", "1D"]) -> list[Candle]:
    response.headers["Cache-Control"] = "no-store"
    if symbol not in MARKETS and not (symbol.startswith("GFG") and symbol.isalnum() and len(symbol) <= 16):
        raise HTTPException(400, "Símbolo no disponible.")
    today = datetime.now(timezone(timedelta(hours=-3))).date()
    daily = timeframe == "1D"
    async with connection() as session:
        data = await query(session, "get_price_history" if daily else "get_intraday_prices",
                           symbol=symbol, market=MARKETS.get(symbol, "BCBA"),
                           from_date=str(today - timedelta(days=240 if daily else 0)), to_date=str(today))
        if daily:
            return sorted([Candle.model_validate({**b, "time": b["time"] * 1000})
                           for b in data["bars"]], key=lambda c: c.time)
        interval = {"5m": 300, "15m": 900, "1h": 3600, "4h": 14400}[timeframe]
        bars: dict[int, Candle] = {}
        ticks = [t for day in data["sessions"] for t in day["trades"]]
        for tick in sorted(ticks, key=lambda t: t["time"]):
            start = (tick["time"] - (tick["time"] - 10800) % interval) * 1000
            price = tick["price"]
            if start not in bars:
                bars[start] = Candle(time=start, open=price, high=price, low=price, close=price, volume=0)
            bar = bars[start]
            bar.high = max(bar.high, price)
            bar.low = min(bar.low, price)
            bar.close = price
            bar.volume += tick["volume"]
        return list(bars.values())


from .monitor import Monitor, Rules, Alerts, LOCAL, store
from pydantic import SecretStr, Field

monitor = Monitor(connection, query)


@local_iol.get("/stops")
async def stops(response: Response) -> list[dict]:
    response.headers["Cache-Control"] = "no-store"
    async with connection() as session:
        return (await query(session, "get_stop_loss_and_take_profit"))["result"]


@local_iol.get("/status")
async def order_status(order_id: int, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    async with connection() as session:
        return await query(session, "get_order_status", order_id=order_id)


@local_iol.get("/monitor")
async def monitor_view(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    monitor.watch()
    return monitor.snapshot()


class Command(BaseModel):
    action: Literal["start","pause","close_all","configure","alerts","confirm","manual","link","test","buy_option","restore"]
    minutes: int = Field(default=50, ge=1, le=180, strict=True)
    lots: int = Field(default=1, ge=1, le=10000, strict=True)
    confirmed: bool = Field(default=False, strict=True)
    rules: Rules | None = None
    alerts: Alerts | None = None
    symbol: str = ""
    time: str = ""
    side: Literal["COMPRA","VENTA"] | None = None
    token: SecretStr | None = None
    code: str = Field(default="",max_length=32)
    state: dict[str, Any] | None = None


@local_iol.post("/monitor")
async def command(cmd: Command, request: Request, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    if request.headers.get("origin") not in {"http://127.0.0.1:3000","http://localhost:3000"}:
        raise HTTPException(403,"Solo desde la terminal local")
    m = monitor
    if cmd.action == "close_all":
        if not cmd.confirmed:
            raise HTTPException(400, "Confirmá el cierre total de posiciones simuladas.")
        try:
            closed = m.close_all()
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        m.save()
        return {**m.snapshot(), "closed": closed}
    if cmd.action == "restore":
        if cmd.state is None:
            raise HTTPException(400, "Falta el estado a restaurar.")
        try:
            restored = m.restore(cmd.state)
        except (ValueError, TypeError) as exc:
            raise HTTPException(409, str(exc)) from exc
        m.save()
        return {**m.snapshot(), "restored": restored}
    if cmd.action == "pause":
        m.running=False
        m.proposals.clear()
    elif cmd.action in ("start","configure") and cmd.rules:
        if cmd.rules.slots < len(m.positions):
            raise HTTPException(400,"Cerrá posiciones antes de reducir el límite.")
        if m.rules.short != cmd.rules.short:
            if m.positions:
                raise HTTPException(409,"Cerrá las posiciones antes de cambiar de dirección.")
            m.rows = []
            m.deadline = None
        if cmd.rules.short and cmd.action=="start" and (not m.deadline or m.deadline <= datetime.now(timezone.utc)):
            if m.positions or m.locked:
                raise HTTPException(409,"Revisá el bloqueo y los cierres pendientes.")
            m.session_balance = m.cash.copy()
            m.deadline = datetime.now(timezone.utc)+timedelta(minutes=cmd.minutes)
            m.rows = []
        if not cmd.rules.short and cmd.rules.fast and cmd.action=="start" and (not m.deadline or m.deadline <= datetime.now(m.deadline.tzinfo)):
            m.deadline=datetime.now(timezone.utc)+timedelta(hours=3)
        if not cmd.rules.fast:
            m.deadline=None
        for symbol, pos in m.positions.items():
            if cmd.rules.overrides.get(symbol) != m.rules.overrides.get(symbol):
                selected = cmd.rules.overrides.get(symbol)
                row = next((x for x in m.rows if x["symbol"]==symbol), {})
                pos["strategy"] = selected or row.get("strategy",pos["strategy"])
                pos.pop("previous_score",None)
        m.rules=cmd.rules
        m.proposals.clear()
        m.running=cmd.action=="start"
        m.watch()
    elif cmd.action=="alerts" and cmd.alerts:
        if cmd.alerts.telegram and not (LOCAL/"telegram.json").exists():
            raise HTTPException(400,"Vinculá Telegram primero.")
        m.alerts=cmd.alerts
        m.watch()
    elif cmd.action=="buy_option":
        if not m.buy_option(cmd.symbol, cmd.time, cmd.lots):
            raise HTTPException(409, "Opción no disponible. Revisá la prima, el límite de riesgo, el saldo y los cupos.")
        m.watch()
    elif cmd.action in ("confirm","manual"):
        s=cmd.symbol
        item=None
        if cmd.action=="confirm" and m.running and m.rules.mode=="agent":
            item=m.proposals.get(s)
        elif cmd.action=="manual" and (cmd.side=="VENTA" or m.rules.mode=="manual"):
            row=next((r for r in m.rows if r["symbol"]==s and r.get("price")),None)
            if cmd.side=="VENTA":
                row=m.positions.get(s)
            if row and cmd.side:
                item=dict(symbol=s,side=cmd.side,price=row["price"],time=row["time"],
                          strategy=row.get("strategy","Tendencia"),reason="Manual")
        if not item or item["time"]!=cmd.time or not m.fill(item):
            raise HTTPException(409,"Revisá precio, cupos, monto y posición. La señal pudo vencer.")
        m.proposals.pop(s,None)
    elif cmd.action=="link" and cmd.token:
        token=cmd.token.get_secret_value().strip()
        import re
        if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]{20,}",token) or not re.fullmatch(r"[a-f0-9]{12}",cmd.code):
            raise HTTPException(400,"Revisá el token y el código.")
        try:
            async with httpx.AsyncClient(timeout=8) as client:
                updates=(await client.get("https://api.telegram.org/bot"+token+"/getUpdates")).json()["result"]
            chat=next(u["message"]["chat"]["id"] for u in reversed(updates)
                      if u.get("message",{}).get("text")=="/start "+cmd.code
                      and u["message"]["chat"]["type"]=="private")
        except Exception:
            raise HTTPException(400,"Mandá el código desde tu chat privado al bot y revisá el token.") from None
        store("telegram.json",dict(token=token,chat=chat))
    elif cmd.action=="test" and m.alerts.telegram:
        if not await m.telegram("Wiel · Prueba de notificaciones. Sin envío de órdenes a IOL."):
            raise HTTPException(502,"Telegram no confirmó la entrega.")
    else:
        raise HTTPException(400,"Configuración incompleta.")
    m.save()
    return m.snapshot()


app.include_router(auth_router)
app.include_router(iol_cloud_router)
app.include_router(ai_binding_router)
app.include_router(ai_chat_router)
app.include_router(ai_live_router)
from app.api.bot import router as bot_router  # noqa: E402
app.include_router(bot_router)
from app.api.bot_internal import router as bot_internal_router  # noqa: E402
app.include_router(bot_internal_router)

# Las rutas de cartera usan el almacenamiento OAuth compartido del backend local.
if not os.getenv("K_SERVICE"):
    app.include_router(local_iol)

# Importar únicamente las rutas de MCP. Un montaje en "/" oculta los routers
# históricos que app.local registra después de importar esta aplicación.
app.router.routes.extend(wiel_mcp_app.routes)
