"""Motor puro de reparto de capital entre activos (solo PAPER, sin órdenes).

Sin red, base de datos, IOL ni I/O. Sin lookahead: usa únicamente los datos
pasados por argumento. Ver ``allocation.md``.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

METHODS = ("EQUAL", "MANUAL", "SCORE", "VOL_PARITY")
_EPS = 1e-12


@dataclass(frozen=True)
class Allocation:
    symbol: str
    weight: float      # fracción de la caja (0-1) comprometida, incluye costos
    amount: float      # monto neto tras costos de ida (moneda de la cuenta)
    quantity: float    # fraccionaria: amount / price (0 si no es válida)
    reason: str | None = None  # motivo si quantity == 0 o fue recortada


@dataclass(frozen=True)
class AllocationSummary:
    cash: float
    allocated_gross: float     # caja comprometida (neto + costos)
    unallocated_cash: float    # caja que queda sin asignar
    total_costs: float
    warnings: tuple[str, ...] = ()


class AllocationList(list):
    """``list[Allocation]`` con el resumen en ``.summary``."""

    summary: AllocationSummary


def _num(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _water_fill(raw: dict[int, float], cap: float) -> dict[int, float]:
    """Escala ``raw`` (pesos que suman <= 1) a suma 1 con tope ``cap`` por activo.

    Reparte proporcionalmente; el excedente de los topeados se redistribuye entre
    el resto. Si todos topean, la suma queda < 1 (el resto va a caja).
    """
    w: dict[int, float] = {}
    free = dict(raw)
    budget = 1.0
    while free:
        total = sum(free.values())
        if total <= _EPS:
            break
        over = [i for i, r in free.items() if budget * r / total > cap + _EPS]
        if not over:
            for i, r in free.items():
                w[i] = budget * r / total
            break
        for i in over:
            w[i] = cap
            budget -= cap
            del free[i]
        if budget <= _EPS:
            break
    return w


def allocate_portfolio(
    *,
    method: str,
    cash: float,
    assets: Sequence[Mapping[str, Any]],
    max_position_pct: float,
    one_way_total_rate: float,
) -> AllocationList:
    """Reparte ``cash`` entre ``assets``. Ver ``allocation.md`` para unidades.

    ``max_position_pct`` en puntos porcentuales (40 = 40 % de la caja por activo).
    ``one_way_total_rate`` decimal de UN lado (0.0025 = 25 bps).
    Lanza ``ValueError`` ante parámetros o pesos MANUAL inválidos.
    """
    m = str(method).upper()
    if m not in METHODS:
        raise ValueError(f"method inválido: {method!r}; use {', '.join(METHODS)}")
    c = _num(cash)
    if c is None or c < 0:
        raise ValueError("cash debe ser un número >= 0")
    cap_pct = _num(max_position_pct)
    if cap_pct is None or not 0 < cap_pct <= 100:
        raise ValueError("max_position_pct debe estar en (0, 100] (puntos porcentuales)")
    rate = _num(one_way_total_rate)
    if rate is None or rate < 0:
        raise ValueError("one_way_total_rate debe ser un decimal >= 0")
    if not assets:
        raise ValueError("assets vacío")
    symbols = [str(a.get("symbol", "")) for a in assets]
    if any(not s for s in symbols) or len(set(symbols)) != len(symbols):
        raise ValueError("cada activo necesita un symbol único y no vacío")
    cap = cap_pct / 100.0

    reasons: dict[int, str] = {}
    raw: dict[int, float] = {}
    for i, a in enumerate(assets):
        price = _num(a.get("price"))
        if price is None or price <= 0:
            reasons[i] = "precio inválido o faltante"
            continue
        if m == "EQUAL":
            raw[i] = 1.0
        elif m == "MANUAL":
            wt = _num(a.get("weight"))
            if wt is None:
                raise ValueError(f"MANUAL: falta weight para {symbols[i]}")
            if wt < 0 or wt > 1:
                raise ValueError(f"MANUAL: weight de {symbols[i]} fuera de [0, 1]")
            raw[i] = wt
        elif m == "SCORE":
            s = _num(a.get("score"))
            if s is None:
                reasons[i] = "score faltante"
            elif s < 0:
                reasons[i] = "score negativo"
            elif s == 0:
                reasons[i] = "score 0: sin asignación"
            else:
                raw[i] = s
        else:  # VOL_PARITY
            v = _num(a.get("vol"))
            if v is None or v <= 0:
                reasons[i] = "vol faltante o <= 0"
            else:
                raw[i] = 1.0 / v

    warnings: list[str] = []
    if m == "MANUAL":
        # El total declarado incluye activos con precio inválido: se valida completo.
        declared = [_num(a.get("weight")) for a in assets]
        if any(d is None for d in declared):
            missing = [s for s, d in zip(symbols, declared) if d is None]
            raise ValueError(f"MANUAL: falta weight para {', '.join(missing)}")
        if any(d < 0 or d > 1 for d in declared):  # type: ignore[operator]
            raise ValueError("MANUAL: cada weight debe estar en [0, 1]")
        total = sum(declared)  # type: ignore[arg-type]
        if total > 1 + 1e-9:
            raise ValueError(f"MANUAL: los pesos suman {total:.4f} > 1")
        # Se respetan los pesos dados (el resto queda en caja); solo se aplica el tope.
        weights = {}
        for i, r in raw.items():
            if r > cap + _EPS:
                weights[i] = cap
                reasons[i] = f"recortado al tope {cap_pct:g}% (excedente a caja)"
                warnings.append(f"{symbols[i]}: peso {r:.2%} recortado al tope {cap_pct:g}%")
            else:
                weights[i] = r
    else:
        weights = _water_fill(raw, cap)
        for i in weights:
            if abs(weights[i] - cap) <= 1e-9 and len(raw) > 1:
                reasons.setdefault(i, f"limitado al tope {cap_pct:g}%")

    for i, why in list(reasons.items()):
        if i not in weights and i in range(len(assets)):
            warnings.append(f"{symbols[i]}: sin asignación ({why})")
    if not weights and m != "MANUAL":
        warnings.append("ningún activo asignable con los datos recibidos")
    if m != "MANUAL" and weights and sum(weights.values()) < 1 - 1e-9:
        warnings.append(
            f"el tope de {cap_pct:g}% impide colocar todo: "
            f"{(1 - sum(weights.values())):.2%} de la caja queda sin asignar"
        )

    out = AllocationList()
    gross_total = costs = 0.0
    for i, a in enumerate(assets):
        w = weights.get(i, 0.0)
        gross = min(w * c, c - gross_total)  # nunca superar la caja
        gross = max(gross, 0.0)
        net = gross / (1.0 + rate)
        price = _num(a.get("price"))
        qty = net / price if (price and price > 0 and net > 0) else 0.0
        gross_total += gross
        costs += gross - net
        out.append(Allocation(symbols[i], w if gross > 0 else 0.0, net, qty, reasons.get(i)))
    out.summary = AllocationSummary(
        cash=c,
        allocated_gross=gross_total,
        unallocated_cash=max(c - gross_total, 0.0) if c - gross_total > 1e-9 else 0.0,
        total_costs=costs,
        warnings=tuple(warnings),
    )
    return out
