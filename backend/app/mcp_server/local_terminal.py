"""Terminal opcional por stdio. El único destino HTTP es Wiel local."""

import ctypes
import os
import threading
from typing import Annotated, Literal

import httpx
from fastmcp import FastMCP
from pydantic import BaseModel, Field

mcp = FastMCP(
    "Wiel local",
    instructions="IOL es de solo lectura. Toda operación es simulada en Wiel. El agente no abre ni cierra operaciones: configura el plan (set_bot_plan) y prende o apaga el bot (start_bot, stop_bot). Ante campos faltantes, preguntá al usuario; no los inventes.",
)
_LOCK = threading.Lock()
_HOST = "http://127.0.0.1:8000"
_READ = {
    "/portfolio",
    "/activities",
    "/stops",
    "/status",
    "/quotes",
    "/history",
    "/monitor",
    "/api/bot/plan",
    "/api/bot/status",
}
# Escrituras permitidas, siempre contra el backend local: (método, ruta).
_WRITE = {
    ("PUT", "/api/bot/plan"),
    ("POST", "/api/bot/start"),
    ("POST", "/api/bot/stop"),
}
# El agente no abre ni cierra operaciones sueltas: eso lo hace el bot.
_PAPER = {"close_all", "alerts"}
Symbol = Annotated[str, Field(pattern=r"^[A-Z0-9]{1,16}$")]
Limit = Annotated[int, Field(ge=1, le=100)]
Country = Literal["argentina", "estados_Unidos"]
_ASK = (
    "Preguntá al usuario por cada campo en missing_fields y por cada duda. "
    "No inventes valores ni uses los que te parezcan razonables."
)


def _confirm(detail: str) -> None:
    """Acepta únicamente el botón Sí en el escritorio interactivo de Windows."""
    if os.name != "nt" or os.getenv("K_SERVICE"):
        raise PermissionError("Se requiere un escritorio local de Windows.")
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.OpenInputDesktop.restype = ctypes.c_void_p
    desktop = user.OpenInputDesktop(0, False, 0x0001)
    if not desktop:
        raise PermissionError("No hay escritorio interactivo.")
    user.CloseDesktop(ctypes.c_void_p(desktop))
    message = f"{detail}\n\nEl cliente de IA recibirá el resultado. ¿Autorizás solo esta solicitud?"
    # MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2 | MB_SETFOREGROUND | MB_TOPMOST
    if user.MessageBoxW(None, message, "Wiel local · Confirmación", 0x50134) != 6:
        raise PermissionError("Solicitud denegada por el usuario.")


def _request(path: str, *, params=None, command=None, method=None):
    bot_write = method is not None
    if path not in _READ and (method, path) not in _WRITE:
        raise ValueError("Operación fuera de la lista permitida.")
    if command is not None and not bot_write and (
        path != "/monitor" or command.get("action") not in _PAPER
    ):
        raise ValueError("Operación fuera de la lista permitida.")
    try:
        with httpx.Client(
            base_url=_HOST, trust_env=False, follow_redirects=False, timeout=45
        ) as client:
            if bot_write:
                response = client.request(
                    method, path, json=command or {},
                    headers={"Origin": "http://127.0.0.1:3000"},
                )
                if response.status_code in (409, 422) and path.startswith("/api/bot"):
                    body = response.json()
                    body = body.get("detail", body) if isinstance(body, dict) else {}
                    return {"rejected": response.status_code, **_bot(body)}
            elif command is None:
                response = client.get(path, params=params)
            else:
                response = client.post(
                    path, json=command, headers={"Origin": "http://127.0.0.1:3000"}
                )
            response.raise_for_status()
            return response.json()
    except httpx.HTTPStatusError as exc:
        raise ValueError(
            f"Wiel local rechazó la solicitud (HTTP {exc.response.status_code})."
        ) from None
    except (httpx.HTTPError, ValueError):
        raise RuntimeError(
            "Respuesta no disponible. Verificá la terminal antes de reintentar."
        ) from None


def _bot(data) -> dict:
    """Respuesta del bot reducida a campos conocidos, con la orden de preguntar."""
    if not isinstance(data, dict):
        return {}
    out = _pick(
        data,
        "plan valid missing_fields warnings running started stopped status "
        "positions pnl equity open_positions last_run message",
    )
    if out.get("missing_fields"):
        out["instruction"] = _ASK
    return out


def _pick(data: dict, fields: str) -> dict:
    return {key: data[key] for key in fields.split() if key in data}


# Los endpoints de actividad y stops devuelven diccionarios sin modelo de salida.
_LEDGER = (
    "transaction_id order_id account_type movement_type_name trade_date settlement_date "
    "amount status symbol asset_quantity currency_short asset_price type side price quantity "
    "stop_loss take_profit stop_loss_price take_profit_price trigger_price expiration_date "
    "created_at date market currency executed_quantity executed_price operation_type"
)


def _record(row: dict) -> dict:
    return {
        k: v
        for k, v in _pick(row, _LEDGER).items()
        if isinstance(v, (int, float, str, bool))
    }


@mcp.tool()
def read_iol(
    section: Literal[
        "balances", "positions", "operations", "movements", "stops", "order_status"
    ],
    country: Country = "argentina",
    order_id: Annotated[int, Field(gt=0)] | None = None,
    limit: Limit = 30,
) -> dict:
    """Consulta datos privados con permiso en pantalla. País solo para saldo y posiciones."""
    if section == "order_status" and not order_id:
        raise ValueError("Falta order_id.")
    scope = {
        "balances": f"saldos y valuación de {country}",
        "positions": f"posiciones de {country}",
        "operations": "operaciones",
        "movements": "movimientos",
        "stops": "stops y alarmas",
        "order_status": f"estado de la orden {order_id}",
    }[section]
    with _LOCK:
        _confirm(f"Compartir con el cliente de IA datos privados de IOL: {scope}.")
        if section in {"balances", "positions"}:
            account = _request("/portfolio", params={"country": country})
            fields = (
                "currency balances total_valuation exchange_rate"
                if section == "balances"
                else "currency positions"
            )
            return {"country": country, **_pick(account, fields)}
        if section == "order_status":
            return {
                section: _record(_request("/status", params={"order_id": order_id}))
            }
        rows = (
            _request("/stops")
            if section == "stops"
            else _request("/activities")[section]
        )
        return {section: [_record(row) for row in rows[:limit]], "total": len(rows)}


@mcp.tool()
def read_market(
    symbol: Symbol,
    timeframe: Literal["5m", "15m", "1h", "4h", "1D"] | None = None,
    limit: Limit = 30,
) -> dict:
    """Cotización y puntas del símbolo, o últimas velas si se indica timeframe."""
    if timeframe:
        candles = _request(
            "/history", params={"symbol": symbol, "timeframe": timeframe}
        )
        return {"symbol": symbol, "timeframe": timeframe, "candles": candles[-limit:]}
    return {"quotes": [row for row in _request("/quotes") if row["symbol"] == symbol]}


@mcp.tool()
def read_paper_monitor() -> dict:
    """Consulta simulación, estrategias, alertas y posiciones virtuales de Wiel."""
    with _LOCK:
        _confirm(
            "Compartir el estado privado del simulador de Wiel, incluidas posiciones, resultados y alertas. Consultarlo activa el seguimiento local y los avisos configurados."
        )
        state = _request("/monitor")
        return {
            "simulation": True,
            **_pick(
                state,
                "running rules positions cash pnl alerts rows proposals deadline last",
            ),
        }


def _apply(command: dict) -> dict:
    state = _request("/monitor", command=command)
    return {
        "simulation": True,
        "action": command["action"],
        **_pick(state, "running closed"),
    }


def _summary(plan: dict) -> str:
    """Resumen legible del plan para la ventana de confirmación."""
    cap = plan.get("capital") or {}
    assets = ", ".join(
        f"{a.get('symbol')} ({a.get('market')}"
        + (f", {round(a['weight'] * 100)} %" if a.get("weight") is not None else "")
        + ")"
        for a in plan.get("assets") or []
    )
    strat = plan.get("strategy") or {}
    risk = plan.get("risk") or {}
    return (
        f"Capital: {cap.get('mode')} {cap.get('value') or ''} {cap.get('currency')}\n"
        f"Activos: {assets or 'ninguno'}\n"
        f"Estrategia: {strat.get('id')} {strat.get('params') or ''}\n"
        f"Reparto: {plan.get('allocation_method')} | Sizing: {plan.get('sizing')}\n"
        f"Riesgo: posición máx. {risk.get('max_position_pct')} %, stop {risk.get('stop_loss_pct')} %, "
        f"take profit {risk.get('take_profit_pct')} %, drawdown máx. {risk.get('max_drawdown_pct')} %\n"
        f"Daytrading: {'sí' if plan.get('daytrading') else 'no'} | Modo: PAPER (simulado)"
    )


@mcp.tool()
def control_paper_monitor(action: Literal["close_all"]) -> dict:
    """Emergencia, solo simulación: vende toda la cartera virtual. El agente no abre ni cierra operaciones sueltas; para iniciar o detener el bot usá start_bot y stop_bot."""
    with _LOCK:
        _confirm(
            "EMERGENCIA: cerrar TODAS las posiciones simuladas al último precio registrado en Wiel. Pueden emitirse los avisos configurados. Sin órdenes a IOL."
        )
        return _apply({"action": "close_all", "confirmed": True})


class _Capital(BaseModel):
    mode: Literal["ALL_IN", "FRACTION", "AMOUNT"] | None = None
    value: Annotated[float, Field(ge=0)] | None = None
    currency: Literal["ARS", "USD"] | None = None


class _Asset(BaseModel):
    symbol: Symbol
    market: Literal["bcba", "nyse", "nasdaq", "crypto"]
    weight: Annotated[float, Field(ge=0, le=1)] | None = None


class _Strategy(BaseModel):
    id: Literal["WEIGHTED_SCORE", "QUANT_MOMENTUM", "MEAN_REVERSION", "CUSTOM_DSL", "FIXED"]
    params: dict[str, str | int | float | bool | None] = {}


class _Risk(BaseModel):
    max_position_pct: Annotated[float, Field(gt=0, le=100)] | None = None
    stop_loss_pct: Annotated[float, Field(gt=0, le=100)] | None = None
    take_profit_pct: Annotated[float, Field(gt=0)] | None = None
    max_drawdown_pct: Annotated[float, Field(gt=0, le=100)] | None = None


def _dump(value):
    if isinstance(value, BaseModel):
        return value.model_dump(exclude_unset=True)
    if isinstance(value, list):
        return [_dump(v) for v in value]
    return value


@mcp.tool()
def get_bot_plan() -> dict:
    """Lee el plan actual del bot (capital, activos, estrategia, reparto, riesgo) y qué campos faltan."""
    with _LOCK:
        _confirm("Compartir con el cliente de IA el plan privado del bot de Wiel.")
        return _bot(_request("/api/bot/plan"))


@mcp.tool()
def set_bot_plan(
    capital: _Capital | None = None,
    assets: list[_Asset] | None = None,
    allocation_method: Literal["EQUAL", "MANUAL", "SCORE", "VOL_PARITY"] | None = None,
    strategy: _Strategy | None = None,
    sizing: Literal["FIXED", "VOL_TARGET", "QUARTER_KELLY"] | None = None,
    risk: _Risk | None = None,
    daytrading: bool | None = None,
) -> dict:
    """Actualiza solo los campos indicados del plan del bot (PAPER). Si el usuario pide invertir todo, NO completes nada por tu cuenta: preguntale activos, estrategia, reparto y límites de riesgo. Si la respuesta trae missing_fields, preguntá cada uno al usuario antes de seguir."""
    patch = {
        k: _dump(v)
        for k, v in {
            "capital": capital,
            "assets": assets,
            "allocation_method": allocation_method,
            "strategy": strategy,
            "sizing": sizing,
            "risk": risk,
            "daytrading": daytrading,
        }.items()
        if v is not None
    }
    if not patch:
        raise ValueError("Indicá al menos un campo del plan para cambiar.")
    with _LOCK:
        _confirm(
            f"Cambiar el plan del bot (simulado, PAPER) con estos campos: {patch}. El bot no se inicia."
        )
        return _bot(_request("/api/bot/plan", command=patch, method="PUT"))


@mcp.tool()
def start_bot(confirm_all_in: bool = False) -> dict:
    """Prende el bot simulado con el plan guardado; el bot abre y cierra las operaciones, no el agente. confirm_all_in solo debe ser true si el usuario aceptó expresamente invertir todo el capital. Si faltan campos, preguntaselos al usuario."""
    with _LOCK:
        _confirm(
            "Leer el plan del bot para preparar su inicio. El inicio requiere una segunda confirmación con el resumen."
        )
        plan = _request("/api/bot/plan").get("plan") or {}
        all_in = (plan.get("capital") or {}).get("mode") == "ALL_IN"
        if all_in and not confirm_all_in:
            return {
                "started": False,
                "instruction": "El plan usa todo el capital (ALL_IN). Pedile al usuario que lo confirme expresamente y recién ahí llamá con confirm_all_in=true.",
                "plan": plan,
            }
        _confirm(
            ("ATENCIÓN: el bot invertirá TODO el capital del plan (simulado).\n" if all_in else "")
            + f"Prender el bot en modo simulado con este plan:\n{_summary(plan)}\nSin órdenes a IOL."
        )
        return _bot(
            _request("/api/bot/start", command={"confirm_all_in": confirm_all_in}, method="POST")
        )


@mcp.tool()
def stop_bot() -> dict:
    """Apaga el bot simulado. No cierra posiciones; para emergencias existe control_paper_monitor con close_all."""
    with _LOCK:
        _confirm("Apagar el bot de Wiel. Las posiciones virtuales abiertas se conservan.")
        return _bot(_request("/api/bot/stop", command={}, method="POST"))


@mcp.tool()
def get_bot_status() -> dict:
    """Estado del bot: si está corriendo, posiciones y resultado simulados."""
    with _LOCK:
        _confirm("Compartir con el cliente de IA el estado privado del bot de Wiel.")
        return _bot(_request("/api/bot/status"))


@mcp.tool()
def set_paper_alerts(
    decline: Annotated[float, Field(gt=0, le=100)],
    cooldown: Annotated[int, Field(ge=1, le=1440)],
    trades: bool,
    stops: bool,
) -> dict:
    """Configura caída porcentual, minutos de silencio y avisos sin cambiar canales vinculados."""
    with _LOCK:
        _confirm(
            "Leer la configuración de alertas del monitor. Esto activa el seguimiento y los avisos configurados. El cambio requiere una segunda confirmación."
        )
        current = _request("/monitor")["alerts"]
        alerts = {
            "decline": decline,
            "cooldown": cooldown,
            "trades": trades,
            "stops": stops,
            "telegram": current["telegram"],
            "dots": current["dots"],
        }
        _confirm(
            f"Cambiar avisos de Wiel: caída {decline} %, silencio {cooldown} min, operaciones {'sí' if trades else 'no'}, stops {'sí' if stops else 'no'}. Se conservan Telegram y Dots con su configuración actual."
        )
        return _apply({"action": "alerts", "alerts": alerts})


if __name__ == "__main__":
    mcp.run(transport="stdio")
