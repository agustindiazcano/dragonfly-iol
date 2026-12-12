"""Órdenes puntuales SIMULADAS (PAPER) pedidas desde el chat o la voz, con confirmación del lado del servidor.

Flujo: ``propose_order`` valida y guarda una propuesta pendiente (60 s). ``confirm_order`` solo ejecuta si
el ÚLTIMO mensaje real del usuario en esa sesión es exactamente «confirmar» (texto o transcripción final de voz).
Quien registra los mensajes es el servidor (``note_user_message``, llamado desde chat.py y live.py), nunca el
modelo: el modelo no tiene ningún parámetro que apruebe. Cualquier otro mensaje («cancelar», «sí», «dale», una
pregunta) invalida las propuestas pendientes de la sesión.

El bot autónomo (monitor) no pasa por acá. Todo es PAPER (dry_run=True); no se envía nada a IOL.

Persistencia: ``OrderStore`` vive en memoria del proceso. Para la nube por usuario (P7, Cloud SQL) basta con
reemplazar la instancia con ``set_store()`` por una que guarde propuestas, libro de caja y confirmaciones.
Mientras tanto, con varias instancias de Cloud Run una confirmación debe llegar a la misma instancia que la
propuesta (si no, responde que la propuesta no existe y hay que pedirla de nuevo).
"""

from __future__ import annotations

import logging
import math
import os
import threading
import unicodedata
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from app.execution.audit import InMemoryExecutionAuditRepository
from app.execution.paper import LiveExecutionNotAllowedError, execute_deterministic_order

logger = logging.getLogger(__name__)

PROPOSAL_TTL_SECONDS = 60
CONFIRM_WORD = "confirmar"
DEFAULT_CASH = {"AR": 10_000_000.0, "US": 10_000.0}  # mismo capital inicial que el simulador (monitor.CAPITAL)
_MAX_SESSIONS = 5000

QuoteFn = Callable[..., Awaitable[dict[str, Any]]]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_text(text: str | None) -> str:
    """Minúsculas, sin acentos, sin espacios sobrantes ni puntuación final."""
    if not isinstance(text, str):
        return ""
    plain = "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")
    return " ".join(plain.lower().split()).strip(" \t.,;:!¡?¿\"'`")


def is_confirmation(text: str | None) -> bool:
    return normalize_text(text) == CONFIRM_WORD


@dataclass
class Proposal:
    id: str
    owner: str
    session_key: tuple[str, str]
    created_seq: int
    created_at: datetime
    expires_at: datetime
    symbol: str
    market: str
    region: str
    side: str
    quantity: int
    order_type: str
    limit_price: float | None
    price: float
    currency: str
    notional: float
    commission: float
    cash_impact: float
    status: str = "pending"  # pending | executed | cancelled | expired | rejected
    reason: str | None = None
    confirmation_text: str | None = None
    confirmed_at: datetime | None = None
    result: dict[str, Any] | None = None

    def summary(self) -> dict[str, Any]:
        return {
            "proposal_id": self.id, "mode": "PAPER", "is_simulated": True,
            "symbol": self.symbol, "market": self.market, "side": self.side, "quantity": self.quantity,
            "order_type": self.order_type, "limit_price": self.limit_price,
            "estimated_price": self.price, "currency": self.currency, "notional": round(self.notional, 2),
            "estimated_costs": round(self.commission, 2),
            "cash_impact": round(self.cash_impact, 2),  # negativo = sale caja, positivo = entra
            "expires_at": self.expires_at.isoformat(), "expires_in_seconds": PROPOSAL_TTL_SECONDS,
        }


@dataclass
class _Session:
    seq: int = 0
    text: str = ""
    turn_key: Any = None


@dataclass
class _Ledger:
    cash_delta: dict[str, float] = field(default_factory=lambda: {"AR": 0.0, "US": 0.0})
    positions: dict[str, int] = field(default_factory=dict)


class OrderStore:
    """Estado en memoria. Reemplazable (ver ``set_store``) por una versión persistente por usuario."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.sessions: dict[tuple[str, str], _Session] = {}
        self.proposals: dict[str, Proposal] = {}
        self.ledgers: dict[str, _Ledger] = {}
        self.audit = InMemoryExecutionAuditRepository()
        self.confirmations: list[dict[str, Any]] = []  # auditoría: usuario, propuesta, texto y hora UTC


_store = OrderStore()


def set_store(store: OrderStore) -> None:
    global _store
    _store = store


def get_store() -> OrderStore:
    return _store


def note_user_message(
    user_id: str, session_id: str, text: str | None, *, turn_key: Any = None, final: bool = True
) -> None:
    """Registra el último mensaje real del usuario (lo llama el servidor, no el modelo).

    Texto: cada mensaje es un turno nuevo. Voz: ``turn_key`` identifica el turno y la transcripción puede
    completarse varias veces dentro del mismo turno sin contarlo dos veces. Todo mensaje que no sea
    «confirmar» invalida las propuestas pendientes creadas en turnos anteriores. En voz las transcripciones
    parciales (``final=False``) solo actualizan el texto: no invalidan (p. ej. «confirm» + «ar»).
    """
    key = (user_id, session_id)
    clean = (text or "").strip()
    with _store.lock:
        if len(_store.sessions) > _MAX_SESSIONS:
            _store.sessions.clear()
        sess = _store.sessions.setdefault(key, _Session())
        if turn_key is None or sess.turn_key != turn_key:
            sess.seq += 1
        sess.turn_key = turn_key
        sess.text = clean
        if final and clean and not is_confirmation(clean):
            for p in _store.proposals.values():
                if p.session_key == key and p.status == "pending" and p.created_seq < sess.seq:
                    p.status = "cancelled"
                    p.reason = "El usuario escribió otro mensaje en lugar de «confirmar»."


def _owner(ctx: Any) -> str | None:
    if ctx is None:
        return None
    return ctx.wiel_user_id or (f"anon:{ctx.user_id}" if ctx.user_id else None)


def _fail(status: str, reason: str, **extra: Any) -> dict[str, Any]:
    return {"status": status, "is_simulated": True, "mode": "PAPER", "executed": False, "reason": reason, **extra}


_SCHEDULES = {
    "BCBA": ("America/Argentina/Buenos_Aires", time(11, 0), time(17, 0)),
    "NYSE": ("America/New_York", time(9, 30), time(16, 0)),
    "NASDAQ": ("America/New_York", time(9, 30), time(16, 0)),
    "AMEX": ("America/New_York", time(9, 30), time(16, 0)),
}


def market_is_open(market: str, now: datetime | None = None) -> bool:
    """Sesión regular lun-vie (no contempla feriados)."""
    sched = _SCHEDULES.get(market)
    if not sched:
        return False
    local = (now or _now()).astimezone(ZoneInfo(sched[0]))
    return local.weekday() < 5 and sched[1] <= local.time() < sched[2]


def _region(symbol: str, market: str) -> str:
    try:
        from app.scanner import UNIVERSE, region

        if symbol in UNIVERSE:
            return region(symbol)
    except Exception:  # noqa: BLE001
        pass
    return "AR" if market == "BCBA" else "US"


def _market_of(symbol: str, market: str | None) -> str:
    if market:
        return market
    try:
        from app.scanner import UNIVERSE

        if symbol in UNIVERSE:
            return UNIVERSE[symbol]
    except Exception:  # noqa: BLE001
        pass
    return {"SPY": "NYSE", "DIA": "NYSE", "QQQ": "NASDAQ"}.get(symbol, "BCBA")


def _base_cash(owner: str, region: str) -> float:
    """Caja base del simulador: monitor local si existe; en la nube, el estado «monitor» guardado del usuario."""
    if not os.getenv("K_SERVICE"):
        try:
            from app.main import monitor

            return float(monitor.cash[region])
        except Exception:  # noqa: BLE001
            return DEFAULT_CASH[region]
    try:
        from app.db import get_connection

        with get_connection() as conn:
            row = conn.execute(
                "SELECT value FROM user_state WHERE user_id = %s AND key = 'monitor'", (owner,)
            ).fetchone()
        cash = (row[0] or {}).get("cash") if row else None
        if isinstance(cash, dict) and isinstance(cash.get(region), (int, float)):
            return float(cash[region])
    except Exception:  # noqa: BLE001
        pass
    return DEFAULT_CASH[region]


def _available_cash(owner: str, region: str) -> float:
    ledger = _store.ledgers.get(owner)
    return _base_cash(owner, region) + (ledger.cash_delta[region] if ledger else 0.0)


def _plan_limit(owner: str, region: str) -> tuple[float | None, str | None]:
    """Tope por posición (% de la caja base) del plan del bot del usuario, si lo definió. También el bloqueo de riesgo."""
    pct = None
    try:
        from app import bot_plan

        plan = bot_plan.load_plan(owner)
        if plan.risk.max_position_pct:
            pct = float(plan.risk.max_position_pct)
    except Exception:  # noqa: BLE001
        pass
    locked = None
    if not os.getenv("K_SERVICE"):
        try:
            from app.main import monitor

            if monitor.locked:
                locked = "El control de riesgo del simulador bloqueó nuevas entradas."
        except Exception:  # noqa: BLE001
            pass
    return (None if pct is None else pct / 100.0 * _base_cash(owner, region)), locked


def _positive_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return float(value)


def _cost_preview(symbol: str, side: str, price: float, qty: int, when: datetime) -> dict[str, float]:
    """Costos con el mismo modelo de paper.py, sin auditar ni guardar nada."""
    r = execute_deterministic_order(
        symbol=symbol, action=side, price=price, quantity=float(qty), timestamp=when, dry_run=True,
    )
    return {"commission": r.estimated_commission / 2, "slippage": r.slippage_cost / 2}


def _validate_funds(owner: str, p_side: str, symbol: str, region: str, qty: int, price: float,
                    cash_impact: float) -> str | None:
    if p_side == "BUY":
        cash = _available_cash(owner, region)
        if -cash_impact > cash + 1e-9:
            return f"Caja insuficiente: necesitás {-cash_impact:,.2f} y tenés {cash:,.2f} disponibles."
    else:
        ledger = _store.ledgers.get(owner)
        held = ledger.positions.get(symbol, 0) if ledger else 0
        if qty > held:
            return (f"Solo podés vender lo que compraste desde el chat: tenés {held} de {symbol}. "
                    "Las posiciones del bot las gestiona el bot.")
    return None


async def propose(
    ctx: Any,
    *,
    symbol: Any,
    side: Any,
    quantity: Any = None,
    amount: Any = None,
    order_type: Any = "market",
    limit_price: Any = None,
    market: Any = None,
    quote_fn: QuoteFn,
) -> dict[str, Any]:
    owner = _owner(ctx)
    if not owner:
        return _fail("unauthorized", "No hay sesión de usuario para operar.")
    sym = symbol.strip().upper() if isinstance(symbol, str) else ""
    if not sym or len(sym) > 24 or not all(c.isalnum() or c in "._$-" for c in sym):
        return _fail("invalid_arguments", "Símbolo inválido.")
    side_n = str(side or "").strip().upper()
    side_n = {"COMPRA": "BUY", "VENTA": "SELL"}.get(side_n, side_n)
    if side_n not in ("BUY", "SELL"):
        return _fail("invalid_arguments", "El lado debe ser BUY (compra) o SELL (venta).")
    otype = str(order_type or "market").strip().lower()
    if otype not in ("market", "limit"):
        return _fail("invalid_arguments", "order_type debe ser market o limit.")
    lim = None
    if otype == "limit":
        lim = _positive_number(limit_price)
        if lim is None:
            return _fail("invalid_arguments", "Una orden limit necesita limit_price mayor a 0.")
    if market is not None and market not in _SCHEDULES:
        return _fail("invalid_arguments", "Mercado desconocido.")
    venue = _market_of(sym, market)

    qty_f = _positive_number(quantity) if quantity is not None else None
    amt_f = _positive_number(amount) if amount is not None else None
    if (quantity is None) == (amount is None):
        return _fail("invalid_arguments", "Indicá la cantidad (quantity) o el monto (amount), solo uno de los dos.")
    if quantity is not None and (qty_f is None or qty_f != int(qty_f)):
        return _fail("invalid_arguments", "La cantidad debe ser un entero mayor a 0.")
    if amount is not None and amt_f is None:
        return _fail("invalid_arguments", "El monto debe ser mayor a 0.")

    q = await quote_fn(symbol=sym, market=venue, ctx=ctx)
    quote = q.get("quote") if isinstance(q, dict) else None
    price = _positive_number(quote.get("price")) if isinstance(quote, dict) else None
    if q.get("status") != "ok" or price is None or q.get("source") not in ("iol_mcp", "Data912"):
        return _fail("unavailable", f"No hay un precio actual de {sym} en IOL ni en la referencia pública; no se puede simular.")
    currency = str(quote.get("currency") or ("ARS" if venue == "BCBA" else "USD"))

    qty = int(qty_f) if qty_f is not None else int((amt_f or 0) // price)
    if qty < 1:
        return _fail("invalid_arguments", "El monto no alcanza para una unidad al precio actual.")

    when = _now()
    if not market_is_open(venue, when):
        return _fail("market_closed", f"El mercado {venue} está cerrado. Probá en horario de rueda.")
    if lim is not None and ((side_n == "BUY" and lim < price) or (side_n == "SELL" and lim > price)):
        return _fail("not_executable", f"El límite {lim} no se alcanza con el precio actual {price}; la orden no se ejecutaría ahora.")

    region = _region(sym, venue)
    notional = price * qty
    try:
        costs = _cost_preview(sym, side_n, price, qty, when)
    except Exception:  # noqa: BLE001
        return _fail("invalid_arguments", "No se pudieron calcular los costos de la orden.")
    total_cost = costs["commission"] + costs["slippage"]
    cash_impact = -(notional + total_cost) if side_n == "BUY" else (notional - total_cost)

    with _store.lock:
        err = _validate_funds(owner, side_n, sym, region, qty, price, cash_impact)
        if err:
            return _fail("rejected", err)
        cap, locked = _plan_limit(owner, region)
        if locked:
            return _fail("rejected", locked)
        if side_n == "BUY" and cap is not None and notional > cap + 1e-9:
            return _fail("rejected", f"Supera el máximo por posición de tu plan del bot ({cap:,.2f}).")
        key = (ctx.user_id, ctx.session_id)
        sess = _store.sessions.get(key)
        if sess is None:
            return _fail("unavailable", "No hay un mensaje del usuario registrado en esta sesión.")
        for old in _store.proposals.values():  # una sola propuesta pendiente por sesión
            if old.session_key == key and old.status == "pending":
                old.status, old.reason = "cancelled", "Reemplazada por una propuesta nueva."
        pid = uuid.uuid4().hex[:12]
        p = Proposal(
            id=pid, owner=owner, session_key=key, created_seq=sess.seq, created_at=when,
            expires_at=when + timedelta(seconds=PROPOSAL_TTL_SECONDS), symbol=sym, market=venue, region=region,
            side=side_n, quantity=qty, order_type=otype, limit_price=lim, price=price, currency=currency,
            notional=notional, commission=total_cost, cash_impact=cash_impact,
        )
        if len(_store.proposals) > 2000:
            for k in [k for k, v in _store.proposals.items() if v.status != "pending"][:1000]:
                _store.proposals.pop(k, None)
        _store.proposals[pid] = p
    return {
        "status": "pending_confirmation", "is_simulated": True, "mode": "PAPER", "executed": False,
        "proposal": p.summary(),
        "next_step": "Mostrale el resumen al usuario, aclarale que es SIMULADA (PAPER) y pedile que escriba «confirmar» para "
                     "ejecutarla o «cancelar» para descartarla. No digas que se ejecutó: todavía no pasó.",
    }


def confirm(ctx: Any, proposal_id: Any) -> dict[str, Any]:
    owner = _owner(ctx)
    if not owner or not isinstance(proposal_id, str):
        return _fail("unauthorized", "No hay sesión de usuario o falta el id de la propuesta.")
    with _store.lock:
        p = _store.proposals.get(proposal_id.strip())
        if p is None or p.owner != owner:
            return _fail("not_found", "No existe esa propuesta para este usuario. Pedí la operación de nuevo.")
        if p.status == "executed":
            return {"status": "already_executed", "is_simulated": True, "mode": "PAPER", "executed": False,
                    "reason": "La orden ya se ejecutó una vez; no se duplica.", "result": p.result}
        if p.status != "pending":
            return _fail(p.status, p.reason or "La propuesta ya no está pendiente.", proposal_id=p.id)
        now = _now()
        if now > p.expires_at:
            p.status, p.reason = "expired", "La propuesta venció (60 s). Pedí la operación de nuevo."
            return _fail("expired", p.reason, proposal_id=p.id)
        sess = _store.sessions.get(p.session_key)
        if (ctx.user_id, ctx.session_id) != p.session_key or sess is None:
            return _fail("rejected", "La propuesta pertenece a otra sesión.", proposal_id=p.id)
        if sess.seq <= p.created_seq or not is_confirmation(sess.text):
            return _fail("needs_confirmation",
                         "Falta la confirmación del usuario: el último mensaje debe ser exactamente «confirmar». "
                         "No se ejecutó nada.", proposal_id=p.id)
        # Revalida caja y posición con el estado actual.
        err = _validate_funds(owner, p.side, p.symbol, p.region, p.quantity, p.price, p.cash_impact)
        if err:
            p.status, p.reason = "rejected", err
            return _fail("rejected", err, proposal_id=p.id)
        try:
            res = execute_deterministic_order(
                symbol=p.symbol, action=p.side, price=p.price, quantity=float(p.quantity), timestamp=now,
                dry_run=True, idempotency_key=f"chat-{p.id}", audit_repo=_store.audit,
            )
        except LiveExecutionNotAllowedError:
            return _fail("unauthorized", "Solo se permite la simulación PAPER.", proposal_id=p.id)
        except Exception:  # noqa: BLE001
            logger.exception("Falló la simulación de la orden %s", p.id)
            return _fail("unavailable", "No se pudo registrar la simulación; no se ejecutó nada.", proposal_id=p.id)
        if res.status == "DUPLICATE":
            p.status = "executed"
            p.result = {"audit_id": res.duplicate_of_audit_id}
            return {"status": "already_executed", "is_simulated": True, "mode": "PAPER", "executed": False,
                    "reason": "La orden ya estaba registrada; no se duplica.", "result": p.result}
        if res.status == "REJECTED":
            p.status, p.reason = "rejected", "; ".join(res.reasons)
            return _fail("rejected", p.reason, proposal_id=p.id)
        ledger = _store.ledgers.setdefault(owner, _Ledger())
        ledger.cash_delta[p.region] += p.cash_impact
        ledger.positions[p.symbol] = ledger.positions.get(p.symbol, 0) + (p.quantity if p.side == "BUY" else -p.quantity)
        p.status, p.confirmed_at, p.confirmation_text = "executed", now, sess.text
        p.result = {
            "audit_id": res.audit_id, "effective_price": res.effective_price, "notional": round(res.notional, 2),
            "cash_after": round(_available_cash(owner, p.region), 2), "idempotency_key": res.idempotency_key,
        }
        _store.confirmations.append({
            "user": owner, "proposal_id": p.id, "session": p.session_key[1], "confirmation_text": sess.text,
            "confirmed_at_utc": now.isoformat(), "symbol": p.symbol, "side": p.side, "quantity": p.quantity,
            "audit_id": res.audit_id,
        })
        logger.info("Orden PAPER confirmada %s", _store.confirmations[-1])
        return {"status": "executed", "is_simulated": True, "mode": "PAPER", "executed": True,
                "proposal": p.summary(), "result": p.result,
                "next_step": "Informá que la orden SIMULADA (PAPER) se ejecutó, con los datos del resultado."}
