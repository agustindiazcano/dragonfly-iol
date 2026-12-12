import asyncio
import json
import os
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent
from pydantic import BaseModel

from .iol_auth import IOL_MCP_URL, LocalTokenStorage, authorize, iol_oauth

app = FastAPI(title="Wiel · Cuenta IOL")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
oauth_lock = asyncio.Lock()
storage = LocalTokenStorage()
login: asyncio.Task[None] | None = None


@app.post("/iol/connect")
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
    total_valuation: float
    balances: Balances
    positions: list[Position]


@app.get("/portfolio", response_model=Portfolio)
async def portfolio(
    response: Response,
    country: Literal["argentina", "estados_Unidos"] = "argentina",
) -> Portfolio:
    token = os.getenv("IOL_MCP_ACCESS_TOKEN", "").strip()
    try:
        async with asyncio.timeout(12):
            async with oauth_lock:
                if not token and await storage.get_tokens() is None:
                    raise HTTPException(401, "Vinculá tu cuenta y elegí Solo lectura en IOL.")
                async with httpx.AsyncClient(
                    auth=None if token else iol_oauth(storage),
                    headers={"Authorization": f"Bearer {token}"} if token else None,
                ) as client:
                    async with streamable_http_client(IOL_MCP_URL, http_client=client) as streams:
                        async with ClientSession(streams[0], streams[1]) as session:
                            await session.initialize()
                            result = await session.call_tool(
                                "get_portfolio",
                                {
                                    "country": country,
                                    "currency": "ARS" if country == "argentina" else "USD_MEP",
                                },
                            )
        if result.isError:
            raise ValueError("Error en get_portfolio")
        payload = result.structuredContent
        if payload is None:
            content = next(item.text for item in result.content if isinstance(item, TextContent))
            payload = json.loads(content)
        account = Portfolio.model_validate(payload)
    except HTTPException:
        raise
    except TimeoutError:
        raise HTTPException(504, "IOL tardó demasiado en responder.") from None
    except Exception:
        raise HTTPException(502, "No se pudo consultar IOL. Verificá la autorización.") from None

    response.headers["Cache-Control"] = "no-store"
    return account
