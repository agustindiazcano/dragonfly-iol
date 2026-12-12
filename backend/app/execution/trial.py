"""Contabilidad de riesgo exclusiva del simulador local de Wiel."""
from datetime import datetime, timezone, timedelta
from math import isfinite

TZ = timezone(timedelta(hours=-3))
LOT = 100


def marked_value(pos, price, fee=0):
    if pos.get("short"):
        return max(0.0, pos["margin"] + (pos["entry"]-price*(1+fee/100))*pos["qty"])
    # Margen aislado sin recurso. El préstamo se cancela antes de liberar efectivo.
    return max(0.0, price * pos["qty"] * (1 - fee / 100) - pos.get("debt", 0))


def exposure(capital, owned, spent, fee):
    limit = capital / 10
    trial = [p for p in owned if p.get("multiple",1)>1 or p.get("option") or p.get("debt", 0) > 0]
    reserved = sum(p["cost"] for p in trial)
    floating_loss = sum(max(0.0, p["cost"] - marked_value(p, p["price"], fee)) for p in trial)
    return dict(limit=limit, spent=spent, reserved=reserved, loss=spent + floating_loss,
                available=max(0.0, limit - spent - reserved))


def option_book(chain, stamp):
    """Primas por unidad. Las compras toman la oferta y los cierres la demanda."""
    book = {}
    for contract in chain["options"]:
        if contract.get("is_stale", True) or contract.get("option_type") not in ("C", "P"):
            continue
        try:
            expiry = datetime.fromisoformat(contract["expiration"])
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=TZ)
            bid = float(contract["bid_price"])
            ask = float(contract.get("ask_price") or 0)
            strike = float(contract["strike_price"])
            symbol = contract["symbol"]
        except (TypeError, ValueError, KeyError):
            continue
        if (not all(isfinite(n) for n in (bid, ask, strike)) or bid <= 0 or strike <= 0
                or expiry <= stamp or not symbol or (ask and ask < bid)):
            continue
        book[symbol] = dict(symbol=symbol, kind=contract["option_type"], strike=strike,
                            expiry=expiry.isoformat(), bid=bid, ask=ask, time=stamp.isoformat())
    return book


def settlement(option, history):
    """Liquidación virtual por valor intrínseco al último tick previo al vencimiento."""
    expiry = datetime.fromisoformat(option["expiry"]).timestamp()
    ticks = [(tick["time"], tick["price"]) for day in history["sessions"] for tick in day["trades"]
             if expiry - 300 <= tick["time"] <= expiry and tick["price"] > 0]
    if not ticks:
        raise ValueError("Falta el precio de GGAL al vencimiento")
    spot = max(ticks)[1]
    direction = 1 if option["kind"] == "C" else -1
    return max(0.0, direction * (spot - option["strike"]))
