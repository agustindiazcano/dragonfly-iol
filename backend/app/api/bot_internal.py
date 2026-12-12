"""Endpoint interno del bot en la nube. Lo llama Cloud Scheduler; nunca un usuario ni el navegador."""
import asyncio
import hmac
import logging

from fastapi import APIRouter, Header, HTTPException

from app import bot_cloud
from app.config import get_settings

log = logging.getLogger("wiel.bot_internal")
router = APIRouter(prefix="/internal/bot", tags=["Interno"], include_in_schema=False)


def _verify_oidc(token: str) -> bool:
    """Token OIDC de Google emitido para la service account del Scheduler y para esta audiencia."""
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    s = get_settings()
    try:
        claims = id_token.verify_oauth2_token(token, google_requests.Request(), audience=s.bot_tick_audience or s.public_api_url)
    except Exception:
        return False
    return bool(claims.get("email_verified")) and hmac.compare_digest(str(claims.get("email", "")), s.bot_tick_sa_email)


async def authorize(authorization: str | None, secret: str | None) -> None:
    """Falla cerrado: sin credencial válida (o sin configuración) no se opera. 401 sin credencial, 403 inválida."""
    s = get_settings()
    if not s.bot_tick_secret and not s.bot_tick_sa_email:
        raise HTTPException(503, "El tick no está configurado en el servidor.")
    if not secret and not authorization:
        raise HTTPException(401, "Falta la credencial.", headers={"WWW-Authenticate": "Bearer"})
    if secret and s.bot_tick_secret and hmac.compare_digest(secret, s.bot_tick_secret):
        return
    if authorization and authorization.lower().startswith("bearer ") and s.bot_tick_sa_email:
        if await asyncio.to_thread(_verify_oidc, authorization[7:].strip()):
            return
    bot_cloud.jlog("tick_denied", "WARNING")
    raise HTTPException(403, "Credencial no autorizada.")


@router.post("/tick")
async def tick(authorization: str | None = Header(default=None), x_tick_secret: str | None = Header(default=None)) -> dict:
    await authorize(authorization, x_tick_secret)
    if not bot_cloud.enabled():
        raise HTTPException(503, "El modo nube del bot está desactivado.")
    try:
        return await bot_cloud.tick()
    except Exception as exc:
        bot_cloud.jlog("tick_failed", "ERROR", error=type(exc).__name__)
        raise HTTPException(500, "Falló el tick.") from None
