"""Terminal opcional por stdio. El único destino HTTP es Wiel local."""

import ctypes
import os
import threading
from typing import Annotated, Literal

import httpx
from fastmcp import FastMCP
from pydantic import Field

mcp = FastMCP(
    "Wiel local",
    instructions="IOL es de solo lectura. Toda operación es simulada en Wiel.",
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
}
_PAPER = {"manual", "start", "pause", "close_all", "alerts"}
Symbol = Annotated[str, Field(pattern=r"^[A-Z0-9]{1,16}$")]
Limit = Annotated[int, Field(ge=1, le=100)]
Country = Literal["argentina", "estados_Unidos"]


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


def _request(path: str, *, params=None, command=None):
    if path not in _READ or (
        command is not None
        and (path != "/monitor" or command.get("action") not in _PAPER)
    ):
        raise ValueError("Operación fuera de la lista permitida.")
    try:
        with httpx.Client(
            base_url=_HOST, trust_env=False, follow_redirects=False, timeout=45
        ) as client:
            if command is None:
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


@mcp.tool()
def control_paper_monitor(
    action: Literal["open", "close", "start", "pause", "close_all"],
    symbol: Symbol | None = None,
) -> dict:
    """Solo simulación. Abre/cierra un símbolo, inicia con reglas vigentes, pausa o vende todo virtualmente."""
    single = action in {"open", "close"}
    if single != (symbol is not None):
        raise ValueError("Indicá un símbolo únicamente para open o close.")
    with _LOCK:
        if action == "pause":
            _confirm(
                "Pausar toda la simulación de Wiel, incluidas salidas automáticas. Se conservan las posiciones virtuales y el seguimiento."
            )
            return _apply({"action": "pause"})
        if action == "close_all":
            _confirm(
                "Cerrar TODAS las posiciones simuladas al último precio registrado en Wiel. Pueden emitirse los avisos configurados. Sin órdenes a IOL."
            )
            return _apply({"action": "close_all", "confirmed": True})

        _confirm(
            "Leer el monitor local para preparar una acción simulada. Esto activa el seguimiento y los avisos configurados. El cambio requiere una segunda confirmación."
        )
        state = _request("/monitor")
        rules = state["rules"]
        if action == "start":
            detail = f"Iniciar el simulador en modo {rules['mode']} con sus reglas actuales y hasta {rules['slots']} posiciones."
            command = {"action": "start", "rules": rules}
        else:
            opening = action == "open"
            row = (
                next((r for r in state["rows"] if r["symbol"] == symbol), None)
                if opening
                else state["positions"].get(symbol)
            )
            if not row or not row.get("price") or not row.get("time"):
                raise ValueError(
                    "No hay posición o cotización disponible para ese símbolo."
                )
            side = "COMPRA" if opening else "VENTA"
            size = (
                f"hasta ARS {rules['ars']} o USD {rules['usd']} según mercado"
                if opening
                else f"{row['qty']} unidades (posición completa)"
            )
            detail = f"{side} simulada de {symbol} a {row['price']}, {size}."
            command = {
                "action": "manual",
                "side": side,
                "symbol": symbol,
                "time": row["time"],
            }
        _confirm(
            f"{detail}\nSin órdenes a IOL. Pueden emitirse los avisos configurados."
        )
        return {**_apply(command), "action": action, "symbol": symbol}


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
