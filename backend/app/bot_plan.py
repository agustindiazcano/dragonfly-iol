"""Plan de inversión del bot: modelos, validación, persistencia y mapeo al monitor.

El agente (IA) solo configura el plan y prende o apaga el bot. Abrir y cerrar
operaciones lo hace el bot (monitor) según este plan. Solo PAPER.
"""
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .monitor import LOCAL, store

# Estrategias del plan -> estrategia del scorer del monitor ("Todas" = elige la mejor).
STRATEGY_MAP = {
    "WEIGHTED_SCORE": "Todas",
    "QUANT_MOMENTUM": "Impulso",
    "MEAN_REVERSION": "Reversión",
}
UNSUPPORTED = {"CUSTOM_DSL", "FIXED"}  # el monitor no las ejecuta todavía: se usan señales "Todas"
MARKET_OF_EXCHANGE = {"bcba": "AR", "nyse": "US", "nasdaq": "US"}
EXCHANGE_NAME = {"bcba": "BCBA", "nyse": "NYSE", "nasdaq": "NASDAQ"}
CURRENCY_OF_MARKET = {"AR": "ARS", "US": "USD"}


class Capital(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    mode: Literal["ALL_IN", "FRACTION", "AMOUNT"] | None = None
    value: float | None = None
    currency: Literal["ARS", "USD"] = "ARS"


class Asset(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    symbol: str
    market: Literal["bcba", "nyse", "nasdaq", "crypto"]
    weight: float | None = Field(default=None, ge=0, le=1)


class Strategy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Literal["WEIGHTED_SCORE", "QUANT_MOMENTUM", "MEAN_REVERSION", "CUSTOM_DSL", "FIXED"] | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class Risk(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    max_position_pct: float | None = None
    stop_loss_pct: float | None = None
    take_profit_pct: float | None = None
    max_drawdown_pct: float | None = None


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capital: Capital = Field(default_factory=Capital)
    assets: list[Asset] = Field(default_factory=list)
    allocation_method: Literal["EQUAL", "MANUAL", "SCORE", "VOL_PARITY"] | None = None
    strategy: Strategy = Field(default_factory=Strategy)
    sizing: Literal["FIXED", "VOL_TARGET", "QUARTER_KELLY"] = "FIXED"
    risk: Risk = Field(default_factory=Risk)
    daytrading: bool = False
    mode: str = "PAPER"  # str a propósito: un valor distinto de PAPER se rechaza en /start con 403


def analyze(plan: Plan) -> dict:
    """Devuelve {"plan", "valid", "missing_fields", "warnings"}."""
    from .scanner import UNIVERSE

    missing, warnings = [], []
    c, r = plan.capital, plan.risk
    if c.mode is None:
        missing.append("capital.mode")
    elif c.mode in ("FRACTION", "AMOUNT"):
        if c.value is None:
            missing.append("capital.value")
        elif c.mode == "FRACTION" and not 0 < c.value <= 1:
            missing.append("capital.value (fracción entre 0 y 1)")
        elif c.mode == "AMOUNT" and c.value <= 0:
            missing.append("capital.value (monto mayor a 0)")
    if not plan.assets:
        missing.append("assets")
    if len(plan.assets) > 20:
        missing.append("assets (máximo 20)")
    seen = set()
    for i, a in enumerate(plan.assets):
        if a.symbol in seen:
            missing.append(f"assets[{i}].symbol (repetido)")
        seen.add(a.symbol)
        if a.market == "crypto":
            missing.append(f"assets[{i}] ({a.symbol}: cripto no está soportado por el monitor)")
        elif UNIVERSE.get(a.symbol) != EXCHANGE_NAME[a.market]:
            missing.append(f"assets[{i}] ({a.symbol} no está en el universo del monitor para {a.market})")
    if plan.allocation_method is None:
        missing.append("allocation_method")
    elif plan.allocation_method == "MANUAL" and plan.assets:
        weights = [a.weight for a in plan.assets]
        if any(w is None for w in weights):
            missing.append("assets[].weight (obligatorio con allocation_method=MANUAL)")
        elif abs(sum(weights) - 1) > 0.01:
            missing.append("assets[].weight (deben sumar 1)")
    if plan.strategy.id is None:
        missing.append("strategy.id")
    elif plan.strategy.id in UNSUPPORTED:
        warnings.append(f"{plan.strategy.id} todavía no la ejecuta el monitor: se usan las señales WEIGHTED_SCORE.")
    for name, value, top in (("max_position_pct", r.max_position_pct, 100), ("stop_loss_pct", r.stop_loss_pct, 99),
                             ("max_drawdown_pct", r.max_drawdown_pct, 100)):
        if value is None:
            missing.append(f"risk.{name}")
        elif not 0 < value <= top:
            missing.append(f"risk.{name} (entre 0 y {top})")
    if r.take_profit_pct is not None and not 0 < r.take_profit_pct < 100:
        missing.append("risk.take_profit_pct (entre 0 y 100, o null)")
    if r.take_profit_pct is None:
        warnings.append("Sin take profit: el bot solo sale por stop, trailing o señal.")
    if plan.mode != "PAPER":
        warnings.append("Solo se opera en PAPER: el modo real no está habilitado.")
    if (r.max_position_pct and plan.assets and c.mode is not None
            and 100 / len(plan.assets) > r.max_position_pct and plan.allocation_method == "EQUAL"):
        warnings.append("Con tope por posición tan bajo parte del capital quedará sin invertir.")
    if c.mode == "ALL_IN":
        warnings.append("ALL_IN usa todo el capital simulado: exige confirm_all_in=true al prender.")
    if c.mode == "AMOUNT":
        market = "AR" if c.currency == "ARS" else "US"
        if any(MARKET_OF_EXCHANGE.get(a.market) not in (None, market) for a in plan.assets):
            warnings.append(f"Con monto en {c.currency} solo se invierte en activos de ese mercado.")
    return {"plan": plan.model_dump(), "valid": not missing, "missing_fields": missing, "warnings": warnings}


def _path(user_id: str):
    return LOCAL / f"bot-plan-{re.sub(r'[^A-Za-z0-9_-]', '', user_id)}.json"


def load_plan(user_id: str) -> Plan:
    path = _path(user_id)
    if path.exists():
        try:
            return Plan(**json.loads(path.read_text(encoding="utf8")))
        except (ValueError, OSError):
            pass
    return Plan()


def save_plan(user_id: str, plan: Plan) -> None:
    store(_path(user_id).name, plan.model_dump())


def merge_plan(current: Plan, patch: dict) -> Plan:
    """Merge parcial: los objetos se fusionan campo a campo; listas y escalares se reemplazan."""
    def merge(a, b):
        if isinstance(a, dict) and isinstance(b, dict):
            return {**a, **{k: merge(a.get(k), v) for k, v in b.items()}}
        return b
    return Plan(**merge(current.model_dump(), patch))


def validation_message(exc: ValidationError) -> str:
    return "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors())


def budgets(plan: Plan, cash: dict) -> dict:
    """Capital a invertir por mercado ("AR"/"US") según capital.mode, sobre el efectivo del monitor."""
    c = plan.capital
    out = {}
    for m, available in cash.items():
        if c.mode == "ALL_IN":
            out[m] = available
        elif c.mode == "FRACTION":
            out[m] = available * c.value
        else:  # AMOUNT: solo el mercado de la moneda indicada
            out[m] = min(available, c.value) if CURRENCY_OF_MARKET[m] == c.currency else 0.0
    return out


def build_allocation(plan: Plan, cash: dict, fee_pct: float) -> dict[str, float]:
    """{símbolo: monto} usando app.execution.allocation (lo implementa P2, feat/bot-allocation)."""
    try:
        from .execution.allocation import allocate_portfolio
    except ImportError as exc:
        raise RuntimeError(
            "Falta app.execution.allocation.allocate_portfolio (PR feat/bot-allocation). "
            "El bot no puede repartir el portfolio hasta que esté en main."
        ) from exc
    result = {}
    for market, budget in budgets(plan, cash).items():
        group = [a.model_dump() for a in plan.assets if MARKET_OF_EXCHANGE.get(a.market) == market]
        if not group or budget <= 0:
            continue
        for item in allocate_portfolio(
            method=plan.allocation_method, cash=budget, assets=group,
            max_position_pct=plan.risk.max_position_pct, one_way_total_rate=fee_pct / 100,
        ):
            if item.amount > 0:
                result[item.symbol] = float(item.amount)
    return result


def rules_for(plan: Plan, current_rules, allocation: dict[str, float], positions: int):
    """Traduce el plan a las Rules del monitor (siempre auto, sin cortos, apalancamiento ni opciones)."""
    from .monitor import Rules
    from .scanner import region

    r = plan.risk
    caps = {"AR": 1.0, "US": 1.0}
    for symbol, amount in allocation.items():
        m = region(symbol)
        caps[m] = max(caps[m], amount)
    take = r.take_profit_pct
    data = current_rules.model_dump()
    data.update(
        mode="auto", entries=True, short=False, leverage=False, options=False, rotate=False, overrides={},
        strategy=STRATEGY_MAP.get(plan.strategy.id, "Todas"), fast=plan.daytrading,
        slots=min(20, max(len(plan.assets), positions, 1)),
        ars=min(caps["AR"], 10_000_000), usd=min(caps["US"], 10_000),
        stop=r.stop_loss_pct, target=take if take is not None else 99.0,
        protect=take is not None and data["giveback"] < take,
    )
    data["trail"] = min(data["trail"], 99.0)
    return Rules(**data)
