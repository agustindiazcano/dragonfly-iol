"""Conexión de InvertirOnline por usuario desde el front: OAuth con PKCE y tokens cifrados."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import RedirectResponse
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent

from app.auth import CurrentUser, ensure_schema
from app.config import get_settings
from app.db import get_connection

log = logging.getLogger("wiel.iol")
router = APIRouter(prefix="/api/iol")

IOL = "https://mcp.invertironline.com"
STATE_TTL = timedelta(minutes=10)
READ_TOOLS = {
    "get_portfolio", "get_activities", "get_access_mode", "get_stop_loss_and_take_profit",
    "get_order_status", "get_asset_quote",
}


def _fernet() -> Fernet:
    key = get_settings().iol_token_key
    if not key:
        raise HTTPException(503, "La conexión con IOL no está configurada en el servidor.")
    try:
        return Fernet(key.encode())
    except ValueError:
        raise HTTPException(503, "La conexión con IOL no está configurada en el servidor.") from None


def _encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def _decrypt(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken:
        raise HTTPException(409, "Volvé a conectar tu cuenta de IOL.") from None


def _redirect_uri() -> str:
    return get_settings().public_api_url.rstrip("/") + "/api/iol/callback"


def _app_url(result: str) -> str:
    base = get_settings().public_app_url
    return f"{base}{'&' if '?' in base else '?'}iol={result}"


def _db_error(exc: Exception) -> HTTPException:
    log.warning("Fallo de base de datos en IOL: %s", exc)
    return HTTPException(503, "El servicio de cuentas no está disponible. Probá más tarde.")


async def _client_id(redirect_uri: str) -> str:
    """Cliente OAuth de Wiel en IOL (registro dinámico, una sola vez)."""
    with get_connection() as conn:
        row = conn.execute("SELECT client_id, redirect_uri FROM iol_client WHERE id = 1").fetchone()
    if row and row[1] == redirect_uri:
        return row[0]
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(f"{IOL}/register", json={
            "client_name": "Wiel", "redirect_uris": [redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"], "token_endpoint_auth_method": "none",
        })
    if response.status_code >= 400 or not response.json().get("client_id"):
        raise HTTPException(502, "IOL no permitió iniciar la conexión. Probá de nuevo.")
    client_id = response.json()["client_id"]
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO iol_client (id, client_id, redirect_uri) VALUES (1, %s, %s) "
            "ON CONFLICT (id) DO UPDATE SET client_id = EXCLUDED.client_id, redirect_uri = EXCLUDED.redirect_uri",
            (client_id, redirect_uri),
        )
    return client_id


@router.post("/connect/start")
async def connect_start(user: CurrentUser) -> dict[str, str]:
    """Devuelve la URL de IOL a la que el front redirige al usuario para autenticarse."""
    _fernet()
    redirect_uri = _redirect_uri()
    try:
        await asyncio.to_thread(ensure_schema)
        client_id = await _client_id(redirect_uri)
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = secrets.token_urlsafe(32)
        with get_connection() as conn:
            conn.execute("DELETE FROM iol_oauth_state WHERE expires_at < now() OR user_id = %s", (user.id,))
            conn.execute(
                "INSERT INTO iol_oauth_state (state_hash, user_id, verifier_enc, expires_at) VALUES (%s, %s, %s, now() + %s)",
                (hashlib.sha256(state.encode()).hexdigest(), user.id, _encrypt(verifier), STATE_TTL),
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc) from exc
    query = urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri,
        "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
        "resource": IOL,
    })
    return {"url": f"{IOL}/authorize?{query}"}


async def _token_request(data: dict[str, str]) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(f"{IOL}/token", data=data)
    if response.status_code >= 400:
        raise HTTPException(401, "IOL rechazó la autorización.")
    return response.json()


def _expiry(tokens: dict[str, Any]) -> datetime | None:
    seconds = tokens.get("expires_in")
    return datetime.now(timezone.utc) + timedelta(seconds=int(seconds)) if seconds else None


@router.get("/callback")
async def callback(code: str = "", state: str = "", error: str = "") -> RedirectResponse:
    """IOL vuelve acá tras la autorización. El state ata la respuesta al usuario que la inició."""
    headers = {"Cache-Control": "no-store"}
    if error or not code or not state:
        return RedirectResponse(_app_url("error"), status_code=303, headers=headers)
    try:
        with get_connection() as conn:
            row = conn.execute(
                "DELETE FROM iol_oauth_state WHERE state_hash = %s AND expires_at > now() RETURNING user_id, verifier_enc",
                (hashlib.sha256(state.encode()).hexdigest(),),
            ).fetchone()
        if not row:
            return RedirectResponse(_app_url("error"), status_code=303, headers=headers)
        redirect_uri = _redirect_uri()
        tokens = await _token_request({
            "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
            "client_id": await _client_id(redirect_uri), "code_verifier": _decrypt(row[1]),
        })
        with get_connection() as conn:
            conn.execute(
                "INSERT INTO iol_connections (user_id, tokens_enc, expires_at) VALUES (%s, %s, %s) "
                "ON CONFLICT (user_id) DO UPDATE SET tokens_enc = EXCLUDED.tokens_enc, "
                "expires_at = EXCLUDED.expires_at, connected_at = now(), updated_at = now(), access_mode = NULL",
                (row[0], _encrypt(json.dumps(tokens)), _expiry(tokens)),
            )
    except Exception as exc:
        log.warning("Falló la conexión con IOL: %s", exc)
        return RedirectResponse(_app_url("error"), status_code=303, headers=headers)
    return RedirectResponse(_app_url("connected"), status_code=303, headers=headers)


async def _access_token(user_id: str) -> str:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT tokens_enc, expires_at FROM iol_connections WHERE user_id = %s", (user_id,)
        ).fetchone()
    if not row:
        raise HTTPException(409, "Conectá tu cuenta de IOL.")
    tokens = json.loads(_decrypt(row[0]))
    expires = row[1]
    if expires is None or expires > datetime.now(timezone.utc) + timedelta(seconds=75):
        return tokens["access_token"]
    if not tokens.get("refresh_token"):
        raise HTTPException(409, "La conexión con IOL venció. Volvé a conectarla.")
    try:
        fresh = await _token_request({
            "grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
            "client_id": await _client_id(_redirect_uri()),
        })
    except HTTPException:
        raise HTTPException(409, "La conexión con IOL venció. Volvé a conectarla.") from None
    fresh.setdefault("refresh_token", tokens["refresh_token"])
    with get_connection() as conn:
        conn.execute(
            "UPDATE iol_connections SET tokens_enc = %s, expires_at = %s, updated_at = now() WHERE user_id = %s",
            (_encrypt(json.dumps(fresh)), _expiry(fresh), user_id),
        )
    return fresh["access_token"]


@asynccontextmanager
async def iol_session(user_id: str) -> AsyncIterator[ClientSession]:
    token = await _access_token(user_id)
    try:
        async with asyncio.timeout(35):
            async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=20) as client:
                async with streamable_http_client(IOL, http_client=client) as streams:
                    async with ClientSession(streams[0], streams[1]) as session:
                        await session.initialize()
                        yield session
    except HTTPException:
        raise
    except TimeoutError:
        raise HTTPException(504, "IOL tardó demasiado en responder.") from None
    except Exception:
        raise HTTPException(502, "IOL sin datos. Revisá la conexión.") from None


async def read_tool(session: ClientSession, tool: str, **params: Any) -> dict:
    if tool not in READ_TOOLS:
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


async def read_account(session: ClientSession, country: str, section: str) -> dict[str, Any]:
    """Una lectura por pedido. La cartera no depende del historial ni de las alertas."""
    out: dict[str, Any] = {"status": "ok", "source": "iol_mcp", "is_simulated": False}
    if section == "activity":
        data = await read_tool(session, "get_activities")
        out["activity"] = {k: (data.get(k) or [])[:15] for k in ("operations", "movements")}
        return out
    if section == "stops":
        out["stops_and_take_profits"] = await read_tool(session, "get_stop_loss_and_take_profit")
        return out
    currency = "ARS" if country == "argentina" else "USD_MEP"
    try:
        account = await read_tool(session, "get_portfolio", country=country, currency=currency)
    except ValueError:
        return {**out, "status": "unavailable", "reason": "IOL no devolvió la cartera."}

    positions = account.get("positions")
    if not isinstance(positions, list):
        return {**out, "status": "unavailable", "reason": "IOL no informó la lista de posiciones."}
    # Totales primero para que voz y texto puedan responder sin procesar datos accesorios.
    out["country"] = country
    out["open_positions"] = len(positions)
    out["portfolio"] = {k: account[k] for k in (
        "currency", "total_valuation", "portfolio_valuation", "portfolio_gain_amount",
        "portfolio_gain_pct", "available_balance", "exchange_rate", "balances",
    ) if k in account}
    out["portfolio"]["positions"] = [
        {k: row[k] for k in (
            "asset", "quantity", "unit_price", "daily_change_pct", "valuation",
            "valuation_status", "gain_amount", "gain_pct", "weight_pct", "quoted_at",
            "average_entry_lot_price", "immediate_available", "committed",
        ) if k in row}
        for row in positions
    ]
    if not positions:
        out["note"] = "La cuenta no tiene posiciones abiertas en este mercado."
    return out


async def connection_check(user_id: str) -> dict[str, Any]:
    """Verifica que la conexión con IOL funciona y qué herramientas habilita el permiso elegido."""
    try:
        async with iol_session(user_id) as session:
            listing = await session.list_tools()
            try:
                mode = (await read_tool(session, "get_access_mode")).get("mode")
            except ValueError:
                mode = None
    except HTTPException as exc:
        return {"connected": False, "ok": False, "reason": exc.detail}
    names = sorted(t.name for t in listing.tools)
    return {"connected": True, "ok": True, "accessMode": mode, "tools": names,
            "readTools": [n for n in names if n in READ_TOOLS], "otherTools": [n for n in names if n not in READ_TOOLS]}


@router.get("/me/check")
async def my_check(user: CurrentUser) -> dict[str, Any]:
    return await connection_check(user.id)


@router.get("/connection")
def connection_status(user: CurrentUser) -> dict[str, Any]:
    try:
        ensure_schema()
        with get_connection() as conn:
            row = conn.execute(
                "SELECT connected_at, access_mode FROM iol_connections WHERE user_id = %s", (user.id,)
            ).fetchone()
    except Exception as exc:
        raise _db_error(exc) from exc
    return {"connected": row is not None, "connectedAt": row[0].isoformat() if row else None,
            "accessMode": row[1] if row else None}


@router.delete("/connection", status_code=204)
def disconnect(user: CurrentUser) -> None:
    try:
        with get_connection() as conn:
            conn.execute("DELETE FROM iol_connections WHERE user_id = %s", (user.id,))
    except Exception as exc:
        raise _db_error(exc) from exc


@router.get("/me/portfolio")
async def my_portfolio(response: Response, user: CurrentUser,
                       country: Literal["argentina", "estados_Unidos"] = "argentina") -> dict:
    from app.main import Portfolio  # import tardío: main incluye este router

    response.headers["Cache-Control"] = "no-store"
    async with iol_session(user.id) as session:
        try:
            account = Portfolio.model_validate(await read_tool(
                session, "get_portfolio", country=country,
                currency="ARS" if country == "argentina" else "USD_MEP",
            ))
        except ValueError:
            raise HTTPException(502, "IOL no devolvió la cartera.") from None
        try:
            account.access_mode = (await read_tool(session, "get_access_mode")).get("mode")
        except ValueError:
            pass
    if account.access_mode:
        with get_connection() as conn:
            conn.execute("UPDATE iol_connections SET access_mode = %s WHERE user_id = %s", (account.access_mode, user.id))
    return account.model_dump()


@router.get("/me/activities")
async def my_activities(response: Response, user: CurrentUser) -> dict:
    response.headers["Cache-Control"] = "no-store"
    async with iol_session(user.id) as session:
        try:
            data = await read_tool(session, "get_activities")
        except ValueError:
            raise HTTPException(502, "IOL no devolvió la actividad.") from None
    return {key: data.get(key, []) for key in ("movements", "operations")}


@router.get("/me/stops")
async def my_stops(response: Response, user: CurrentUser) -> list[dict]:
    response.headers["Cache-Control"] = "no-store"
    async with iol_session(user.id) as session:
        try:
            data = await read_tool(session, "get_stop_loss_and_take_profit")
        except ValueError:
            return []
    rows = data.get("result", [])
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


@router.get("/me/status")
async def my_order_status(order_id: int, response: Response, user: CurrentUser) -> dict:
    response.headers["Cache-Control"] = "no-store"
    async with iol_session(user.id) as session:
        try:
            return await read_tool(session, "get_order_status", order_id=order_id)
        except ValueError:
            raise HTTPException(502, "IOL no devolvió el estado de la orden.") from None


@router.get("/me/tools")
async def my_tools(user: CurrentUser) -> list[dict[str, Any]]:
    """Herramientas que IOL habilita para esta conexión (según el permiso elegido)."""
    async with iol_session(user.id) as session:
        listing = await session.list_tools()
    return [{"name": t.name, "description": (t.description or "")[:300]} for t in listing.tools]
