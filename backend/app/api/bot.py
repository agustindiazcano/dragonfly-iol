"""Plan de inversión y control del bot. El agente configura y prende/apaga; el bot opera."""
import os
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, ValidationError

from app.auth import CurrentUser
from app import bot_plan

router = APIRouter(prefix="/api/bot", tags=["Bot"])


class StartBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm_all_in: bool = False


def _monitor():
    from app.main import monitor  # import diferido: main.py registra este router
    return monitor


def _reject(status: int, message: str, result: dict | None = None, missing: list[str] | None = None) -> JSONResponse:
    body = {**(result or {}), "detail": message}
    if missing is not None:
        body["missing_fields"] = missing
    return JSONResponse(body, status_code=status)


@router.get("/plan", summary="Plan de inversión del usuario")
def get_plan(user: CurrentUser) -> dict:
    return bot_plan.analyze(bot_plan.load_plan(user.id))


@router.put("/plan", summary="Actualiza el plan (merge parcial)")
def put_plan(user: CurrentUser, patch: dict[str, Any] = Body(...)) -> dict:
    try:
        plan = bot_plan.merge_plan(bot_plan.load_plan(user.id), patch)
    except ValidationError as exc:
        raise HTTPException(422, bot_plan.validation_message(exc)) from exc
    bot_plan.save_plan(user.id, plan)
    return bot_plan.analyze(plan)


@router.post("/start", summary="Prende el bot con el plan guardado")
async def start(user: CurrentUser, body: StartBody | None = None):
    body = body or StartBody()
    plan = bot_plan.load_plan(user.id)
    result = bot_plan.analyze(plan)
    if plan.mode != "PAPER":
        raise HTTPException(403, "Solo se opera en PAPER.")
    if not result["valid"]:
        return _reject(409, "El plan está incompleto.", result, result["missing_fields"])
    if plan.capital.mode == "ALL_IN" and not body.confirm_all_in:
        return _reject(409, "ALL_IN usa todo el capital simulado: pedí confirmación al usuario y reenviá confirm_all_in=true.",
                       result, ["confirm_all_in"])
    if os.getenv("K_SERVICE"):
        raise HTTPException(503, "El bot corre solo en la terminal local.")
    m = _monitor()
    if m.running and m.plan_owner not in (None, user.id):
        raise HTTPException(409, "El bot ya está corriendo con el plan de otro usuario.")
    if m.rules.short and m.positions:
        raise HTTPException(409, "Hay posiciones de cortos abiertas: cerralas antes de prender el bot.")
    if m.locked:
        raise HTTPException(409, "El monitor está bloqueado por un límite de riesgo.")
    prices = bot_plan.market_prices(m.rows, m.positions)
    if not any(a.symbol in prices for a in plan.assets):
        m.watch()
        raise HTTPException(503, "Todavía no hay precios de los activos del plan. Esperá unos segundos a que el monitor cotice y reintentá.")
    try:
        allocation, alloc_warnings = bot_plan.build_allocation(plan, m.cash, m.rules.fee, prices)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    except (ValueError, TypeError) as exc:
        return _reject(409, f"No se pudo repartir el portfolio: {exc}", result)
    result["warnings"] = [*result["warnings"], *alloc_warnings]
    if not allocation:
        return _reject(409, "El reparto no asignó capital a ningún activo (revisá precios y topes).", result)
    try:
        rules = bot_plan.rules_for(plan, m.rules, allocation, len(m.positions))
    except ValidationError as exc:
        return _reject(409, "El plan no es compatible con el monitor: " + bot_plan.validation_message(exc), result)
    if m.rules.short:
        m.rows, m.deadline = [], None
    m.rules = rules
    m.plan, m.plan_owner, m.plan_alloc = plan.model_dump(), user.id, allocation
    m.deadline = datetime.now(timezone.utc) + timedelta(hours=3) if rules.fast else None
    m.proposals.clear()
    m.running = True
    m.watch()
    m.save()
    return {**result, "running": True, "allocation": allocation}


@router.post("/stop", summary="Pausa las decisiones del bot (no cierra posiciones)")
def stop(user: CurrentUser) -> dict:
    m = _monitor()
    if m.plan_owner not in (None, user.id):
        raise HTTPException(403, "El bot corre con el plan de otro usuario.")
    m.running = False
    m.proposals.clear()
    m.save()
    return {"running": False, "positions": len(m.positions)}


@router.get("/status", summary="Estado del bot")
def status(user: CurrentUser) -> dict:
    m = _monitor()
    own = m.plan_owner == user.id and m.plan
    plan = m.plan if own else bot_plan.load_plan(user.id).model_dump()
    return {
        "running": bool(m.running and own),
        "plan": plan,
        "positions": [{"symbol": s, **p} for s, p in m.positions.items()] if own or not m.plan_owner else [],
        "pnl": m.pnl() if own or not m.plan_owner else None,
    }
