import asyncio
import json
import os
from typing import Literal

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
from app.config import get_settings
from app.db import check_postgres_health
from app.llm.vertex import get_llm_config_summary

from .iol_auth import IOL_MCP_URL, LocalTokenStorage, authorize, iol_oauth

settings = get_settings()

app = FastAPI(
    title="Wiel API",
    version="0.1.0",
    description="Backend FastAPI de Wiel con PostgreSQL, Vertex AI (Gemini 4 Neon/Carbon/Hydrogen) e IOL MCP.",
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


@local_iol.get("/portfolio", response_model=Portfolio)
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


app.include_router(ai_chat_router)
app.include_router(ai_live_router)

# Las rutas de cartera usan el almacenamiento OAuth compartido del backend local.
if not os.getenv("K_SERVICE"):
    app.include_router(local_iol)
