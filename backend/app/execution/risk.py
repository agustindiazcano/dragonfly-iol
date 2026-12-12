"""Motor puro de riesgo, paradas y costos de operación para simulación en Wiel.

Implementa de forma determinística (únicamente biblioteca estándar de Python más
:mod:`app.quant.regime`, sin I/O, base de datos, red ni órdenes reales) las reglas
de costos y gestión de salidas de las secciones 10, 11 y 12 de ``PLANIFICACION.md``
(Tarea 13 en ``PENDING.md``).

Responsabilidades
-----------------
1. **Costos de ida y vuelta sin duplicación** (:class:`TradingCostModel`,
   :func:`compute_leg_cost`, :func:`compute_round_trip_cost`):
   - Reutiliza :class:`~app.quant.regime.TradingCostBreakdown` y los helpers de
     conversión de ``app.quant.regime``.
   - Acepta ``commission_bps`` y ``slippage_bps`` expresados **ida y vuelta**
     (alineado con :class:`~app.schemas.contracts.BacktestConfig`) o un
     ``TradingCostBreakdown`` ya construido.
   - Si ``is_round_trip=True``, **nunca multiplica por 2**; cada pata (entrada y
     salida) recibe exactamente ``round_trip_rate / 2``. Si ``is_round_trip=False``,
     cada pata usa la tasa de un solo lado directamente y la suma equivale al
     costo total ida y vuelta: ``entry_cost + exit_cost == round_trip_cost``.
   - Separa el deslizamiento (*slippage*, aplicado adversamente al precio de
     ejecución ``effective_price``) de las comisiones/derechos/IVA explícitos
     (``commission``), evitando contar el deslizamiento dos veces en el ``net_pnl``.
2. **Stop loss, Take profit y Trailing stop estrictamente causales**
   (:func:`open_position`, :func:`evaluate_bar`, :func:`simulate_position`):
   - Soporta posiciones ``LONG`` (regla principal de la Sección 11) y ``SHORT``
     de forma simétrica.
   - Porcentajes de salida en **puntos porcentuales** ``(0, 100]``
     (p. ej. ``stop_loss_pct=2.0``, ``trailing_stop_pct=1.5``), alineado con
     ``BacktestConfig.ExitPercent``.
   - Trailing stop porcentual, basado en ATR (``atr * trailing_atr_multiplier``,
     p. ej. ``1.5 · ATR14``) o combinación de ambos (toma el nivel más protector)
     con trinquete monotónico (*ratchet*) para que el trailing nunca retroceda.
   - **Causalidad estricta (sin máximos futuros)**: cada vela se evalúa contra el
     nivel de trailing stop vigente calculado a partir de observaciones **previas**
     a esa vela. Solo si la posición continúa abierta al finalizar la vela se
     actualiza ``peak_price`` con el extremo observado en la barra (``high`` en
     ``LONG`` o ``low`` en ``SHORT``) para las velas posteriores. Nunca se supone
     que el ``high`` ocurrió antes que el ``low`` dentro de la misma barra.
3. **Resolución determinista de gaps y colisiones intra-vela** (:class:`CollisionPolicy`):
   - **Gaps en apertura**: la apertura (``bar.open``) es el único precio con orden
     temporal garantizado al inicio de la vela. Si ``bar.open`` abre en o más
     allá de un nivel activo, la salida se ejecuta al precio de apertura
     (``triggered_by_gap=True``) antes de evaluar ``high``/``low``.
   - **Colisión intra-vela**: si la apertura no dispara salida pero el rango
     ``[bar.low, bar.high]`` toca simultáneamente un nivel adverso
     (``STOP_LOSS`` / ``TRAILING_STOP``) y ``TAKE_PROFIT``, la política por
     defecto (:attr:`CollisionPolicy.CONSERVATIVE`) prioriza la salida adversa
     sobre ``TAKE_PROFIT``. Si se tocan ``STOP_LOSS`` y ``TRAILING_STOP`` en la
     misma barra, dispara primero el nivel más cercano al precio de apertura
     (el stop más ceñido; empate resuelto como ``STOP_LOSS``).

Convención de unidades
----------------------
- ``stop_loss_pct``, ``trailing_stop_pct``, ``take_profit_pct``: puntos
  porcentuales en ``(0.0, 100.0]`` (``1.5`` equivale a ``1.5 %``).
- ``commission_bps``, ``slippage_bps``: puntos básicos (``20.0`` = ``0.20 %`` =
  ``0.002`` en fracción decimal). Por defecto representan el total **ida y vuelta**.
- ``atr`` y precios: mismas unidades monetarias del activo (estrictamente ``> 0``).
- ``timestamp``: ``datetime`` con zona horaria (*timezone-aware*) cuando se
  informa; los ``datetime`` ingenuos (*naive*) se rechazan con ``ValueError``.

Ejemplos
--------
>>> from datetime import UTC, datetime
>>> from app.execution.risk import (
...     CollisionPolicy,
...     OHLCBar,
...     RiskConfig,
...     TradingCostModel,
...     compute_round_trip_cost,
...     evaluate_bar,
...     open_position,
... )
>>> rt = compute_round_trip_cost(
...     100.0, 102.0, 50.0, commission_bps=20.0, slippage_bps=0.0
... )
>>> round(rt.entry_cost + rt.exit_cost - rt.round_trip_cost, 12)
0.0
>>> round(rt.round_trip_cost, 4)
10.1
>>> cfg = RiskConfig(stop_loss_pct=2.0, trailing_stop_pct=1.5, take_profit_pct=4.0)
>>> costos = TradingCostModel.from_bps(commission_bps=20.0, slippage_bps=0.0)
>>> state = open_position(
...     entry_price=100.0,
...     quantity=10.0,
...     config=cfg,
...     cost_model=costos,
...     entry_timestamp=datetime(2026, 11, 2, 11, 0, tzinfo=UTC),
... )
>>> # Vela con colisión intra-vela: toca trailing (98.5) y take profit (104.0).
>>> ev = evaluate_bar(
...     state,
...     OHLCBar(
...         open=100.0,
...         high=104.5,
...         low=98.2,
...         close=103.0,
...         timestamp=datetime(2026, 11, 2, 11, 15, tzinfo=UTC),
...     ),
...     cfg,
... )
>>> (ev.should_exit, ev.exit_reason.value, ev.exit_price, ev.had_collision)
(True, 'TRAILING_STOP', 98.5, True)
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from enum import Enum
from typing import Any

if __package__:
    from ..quant.regime import (
        TradingCostBreakdown,
        fraction_to_percent,
        percent_to_fraction,
    )
else:  # pragma: no cover - soporte directo sin paquete padre
    from app.quant.regime import (
        TradingCostBreakdown,
        fraction_to_percent,
        percent_to_fraction,
    )

__all__ = [
    "BarRiskEvaluation",
    "CollisionPolicy",
    "ExitReason",
    "LegExecutionCost",
    "OHLCBar",
    "PeakSource",
    "PositionSide",
    "PositionSimulationResult",
    "PositionState",
    "RiskConfig",
    "RoundTripCostResult",
    "SimulatedTrade",
    "TradeLeg",
    "TradingCostModel",
    "close_position",
    "compute_breakeven_exit_price",
    "compute_leg_cost",
    "compute_round_trip_cost",
    "compute_stop_loss_level",
    "compute_take_profit_level",
    "compute_trailing_stop_level",
    "estimate_net_expected_edge",
    "evaluate_bar",
    "open_position",
    "resolve_cost_model",
    "simulate_position",
]


class PositionSide(str, Enum):
    """Dirección de la posición simulada.

    ``PLANIFICACION.md`` (Sección 11) define reglas operativas ``LONG`` por
    defecto; ``SHORT`` se soporta de forma simétrica para backtests y estrategias
    que vendan en corto.
    """

    LONG = "LONG"
    SHORT = "SHORT"


class ExitReason(str, Enum):
    """Motivo determinístico de cierre de una posición simulada."""

    STOP_LOSS = "STOP_LOSS"
    TRAILING_STOP = "TRAILING_STOP"
    TAKE_PROFIT = "TAKE_PROFIT"
    SIGNAL = "SIGNAL"
    EOD_FLAT = "EOD_FLAT"
    END_OF_DATA = "END_OF_DATA"


class CollisionPolicy(str, Enum):
    """Política de desempate cuando una misma vela toca dos o más límites.

    - ``CONSERVATIVE`` (predeterminada): los stops adversos (``STOP_LOSS`` y
      ``TRAILING_STOP``) siempre prevalecen sobre ``TAKE_PROFIT``. Entre
      ``STOP_LOSS`` y ``TRAILING_STOP``, dispara primero el stop más protector
      al moverse adversamente desde la entrada/apertura (``max`` en ``LONG``,
      ``min`` en ``SHORT``; en empate exacto gana ``STOP_LOSS``).
    - ``CONSERVATIVE_WORST_PRICE``: los stops adversos prevalecen sobre
      ``TAKE_PROFIT``, y entre ``STOP_LOSS`` y ``TRAILING_STOP`` elige el peor
      precio de salida posible dentro de la barra (``min`` en ``LONG``, ``max``
      en ``SHORT``; en empate exacto gana ``STOP_LOSS``).
    - ``CLOSEST_TO_OPEN``: elige el umbral más cercano en valor absoluto a
      ``bar.open``; en empate exacto desempata ``STOP_LOSS > TRAILING_STOP >
      TAKE_PROFIT``.
    - ``OPTIMISTIC``: ``TAKE_PROFIT`` prevalece sobre los stops adversos en
      colisiones intra-vela (nunca altera un gap en ``bar.open``).
    """

    CONSERVATIVE = "CONSERVATIVE"
    CONSERVATIVE_WORST_PRICE = "CONSERVATIVE_WORST_PRICE"
    CLOSEST_TO_OPEN = "CLOSEST_TO_OPEN"
    OPTIMISTIC = "OPTIMISTIC"


class PeakSource(str, Enum):
    """Precio utilizado al cierre de la barra para actualizar el pico del trailing.

    - ``HIGH_LOW`` (predeterminada): usa ``bar.high`` en ``LONG`` y ``bar.low`` en
      ``SHORT``, aplicado **después** de evaluar la vela contra el trailing previo.
    - ``CLOSE``: actualiza el extremo favorable usando ``bar.close``.
    """

    HIGH_LOW = "HIGH_LOW"
    CLOSE = "CLOSE"


class TradeLeg(str, Enum):
    """Pata de la operación sobre la cual se imputa el costo de un lado."""

    ENTRY = "ENTRY"
    EXIT = "EXIT"


def _require_finite(value: float, name: str) -> float:
    """Valida que ``value`` sea numérico finito (rechaza ``bool``, ``NaN``, ``inf``)."""
    if isinstance(value, bool):
        raise TypeError(f"{name} debe ser numérico, no bool ({value!r}).")
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError(f"{name} debe ser un número finito; se recibió {value!r}.")
    return numeric


def _require_positive(value: float, name: str) -> float:
    """Valida que ``value`` sea un número finito estrictamente mayor que cero."""
    numeric = _require_finite(value, name)
    if numeric <= 0.0:
        raise ValueError(f"{name} debe ser > 0; se recibió {numeric}.")
    return numeric


def _require_non_negative(value: float, name: str) -> float:
    """Valida que ``value`` sea un número finito mayor o igual que cero."""
    numeric = _require_finite(value, name)
    if numeric < 0.0:
        raise ValueError(f"{name} no puede ser negativo; se recibió {numeric}.")
    return numeric


def _require_exit_percent(value: float | None, name: str) -> float | None:
    """Valida porcentajes de salida en puntos porcentuales ``(0.0, 100.0]``."""
    if value is None:
        return None
    numeric = _require_finite(value, name)
    if numeric <= 0.0 or numeric > 100.0:
        raise ValueError(
            f"{name} debe estar en (0, 100] puntos porcentuales; se recibió {numeric}."
        )
    return numeric


def _validate_aware_datetime(value: datetime | None, name: str) -> datetime | None:
    """Valida que un timestamp opcional sea ``datetime`` con zona horaria explícita."""
    if value is None:
        return None
    if not isinstance(value, datetime):
        raise TypeError(f"{name} debe ser datetime; se recibió {type(value).__name__}.")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(
            f"{name} debe incluir zona horaria (timezone-aware); se recibió {value!r}."
        )
    return value


def _split_breakdown_rates(breakdown: TradingCostBreakdown) -> tuple[float, float, float, float]:
    """Extrae tasas decimales ``(rt_fee, ow_fee, rt_slippage, ow_slippage)`` sin duplicar.

    Respeta ``breakdown.is_round_trip``:
    - Si ``True``, las tasas de ``breakdown`` ya son ida y vuelta y se dividen por
      ``2.0`` para cada pata.
    - Si ``False``, las tasas de ``breakdown`` son de un lado y se multiplican por
      ``2.0`` para obtener el equivalente ida y vuelta.
    """
    fee_subtotal = breakdown.commission + breakdown.market_fees + breakdown.vat_component
    slip_subtotal = breakdown.slippage
    if breakdown.is_round_trip:
        return (
            fee_subtotal,
            fee_subtotal / 2.0,
            slip_subtotal,
            slip_subtotal / 2.0,
        )
    return (
        fee_subtotal * 2.0,
        fee_subtotal,
        slip_subtotal * 2.0,
        slip_subtotal,
    )


@dataclass(frozen=True, slots=True)
class TradingCostModel:
    """Modelo normalizado de costos de transacción sin duplicación ida y vuelta.

    Envuelve :class:`~app.quant.regime.TradingCostBreakdown` manteniendo
    separados los rubros de **comisiones/derechos/IVA** (impacto monetario
    explícito) y **slippage** (ajuste adverso de precio de ejecución), ambos
    expresados como fracción decimal (``0.01`` = ``1 %``).

    Invariante garantizada:
    ``one_way_fee_rate * 2 == round_trip_fee_rate`` y
    ``one_way_slippage_rate * 2 == round_trip_slippage_rate``.
    """

    breakdown: TradingCostBreakdown
    round_trip_fee_rate: float
    one_way_fee_rate: float
    round_trip_slippage_rate: float
    one_way_slippage_rate: float

    def __post_init__(self) -> None:
        if not isinstance(self.breakdown, TradingCostBreakdown):
            raise TypeError(
                "breakdown debe ser una instancia de TradingCostBreakdown."
            )
        if self.one_way_slippage_rate >= 1.0:
            raise ValueError(
                "El slippage por lado debe ser < 1.0 (< 100 %) para evitar precios <= 0."
            )
        if self.one_way_total_rate >= 1.0:
            raise ValueError(
                "El costo total por lado debe ser < 1.0 (< 100 %)."
            )

    @classmethod
    def from_breakdown(cls, breakdown: TradingCostBreakdown) -> TradingCostModel:
        """Construye un modelo de costos a partir de un :class:`TradingCostBreakdown`.

        No vuelve a multiplicar por 2 cuando ``breakdown.is_round_trip`` ya es
        ``True``.
        """
        rt_fee, ow_fee, rt_slip, ow_slip = _split_breakdown_rates(breakdown)
        return cls(
            breakdown=breakdown,
            round_trip_fee_rate=rt_fee,
            one_way_fee_rate=ow_fee,
            round_trip_slippage_rate=rt_slip,
            one_way_slippage_rate=ow_slip,
        )

    @classmethod
    def from_bps(
        cls,
        *,
        commission_bps: float = 0.0,
        slippage_bps: float = 0.0,
        market_fees_bps: float = 0.0,
        vat_bps: float = 0.0,
        vat_rate: float = 0.0,
        is_round_trip: bool = True,
    ) -> TradingCostModel:
        """Construye un modelo de costos a partir de puntos básicos (``100 bps = 1 %``).

        Por defecto ``is_round_trip=True`` para alinearse con ``BacktestConfig``.
        """
        breakdown = TradingCostBreakdown.from_bps(
            commission_bps=_require_non_negative(commission_bps, "commission_bps"),
            market_fees_bps=_require_non_negative(market_fees_bps, "market_fees_bps"),
            vat_bps=_require_non_negative(vat_bps, "vat_bps"),
            vat_rate=_require_non_negative(vat_rate, "vat_rate"),
            slippage_bps=_require_non_negative(slippage_bps, "slippage_bps"),
            is_round_trip=is_round_trip,
        )
        return cls.from_breakdown(breakdown)

    @classmethod
    def from_backtest_config(cls, config: Any) -> TradingCostModel:
        """Extrae ``commission_bps`` y ``slippage_bps`` (ida y vuelta) de ``BacktestConfig``."""
        return cls.from_bps(
            commission_bps=getattr(config, "commission_bps", 0.0),
            slippage_bps=getattr(config, "slippage_bps", 0.0),
            is_round_trip=True,
        )

    @classmethod
    def zero(cls) -> TradingCostModel:
        """Devuelve un modelo sin comisiones ni slippage."""
        return cls.from_breakdown(TradingCostBreakdown(is_round_trip=True))

    @property
    def is_round_trip_source(self) -> bool:
        """Indica si el ``TradingCostBreakdown`` original fue informado ida y vuelta."""
        return self.breakdown.is_round_trip

    @property
    def round_trip_total_rate(self) -> float:
        """Tasa total ida y vuelta (fees + slippage) en fracción decimal."""
        return self.round_trip_fee_rate + self.round_trip_slippage_rate

    @property
    def one_way_total_rate(self) -> float:
        """Tasa total por lado (``round_trip_total_rate / 2``) en fracción decimal."""
        return self.one_way_fee_rate + self.one_way_slippage_rate

    @property
    def round_trip_total_bps(self) -> float:
        """Tasa total ida y vuelta expresada en puntos básicos."""
        return self.round_trip_total_rate * 10_000.0

    @property
    def round_trip_total_pct(self) -> float:
        """Tasa total ida y vuelta expresada en puntos porcentuales."""
        return fraction_to_percent(self.round_trip_total_rate)


def resolve_cost_model(
    *,
    cost_model: TradingCostModel | None = None,
    costs: TradingCostBreakdown | None = None,
    commission_bps: float | None = None,
    slippage_bps: float | None = None,
    is_round_trip: bool = True,
) -> TradingCostModel:
    """Resuelve un :class:`TradingCostModel` único validando no duplicar fuentes.

    Acepta exactamente una fuente de costos entre ``cost_model``, ``costs`` o el
    par ``(commission_bps, slippage_bps)``. Si no se informa ninguna, devuelve
    :meth:`TradingCostModel.zero`.

    Parametros
    ----------
    cost_model:
        Instancia ya normalizada de :class:`TradingCostModel`.
    costs:
        Desglose :class:`~app.quant.regime.TradingCostBreakdown`.
    commission_bps:
        Comisión en puntos básicos (por defecto ida y vuelta si ``is_round_trip=True``).
    slippage_bps:
        Slippage en puntos básicos (por defecto ida y vuelta si ``is_round_trip=True``).
    is_round_trip:
        Escala de ``commission_bps`` y ``slippage_bps`` cuando no se pasa
        ``cost_model`` ni ``costs``.
    """
    has_bps = commission_bps is not None or slippage_bps is not None
    sources = int(cost_model is not None) + int(costs is not None) + int(has_bps)
    if sources > 1:
        raise ValueError(
            "Especifique solo una fuente de costos ('cost_model', 'costs' o "
            "'commission_bps'/'slippage_bps') para evitar duplicación."
        )
    if cost_model is not None:
        return cost_model
    if costs is not None:
        return TradingCostModel.from_breakdown(costs)
    if has_bps:
        return TradingCostModel.from_bps(
            commission_bps=0.0 if commission_bps is None else commission_bps,
            slippage_bps=0.0 if slippage_bps is None else slippage_bps,
            is_round_trip=is_round_trip,
        )
    return TradingCostModel.zero()


@dataclass(frozen=True, slots=True)
class LegExecutionCost:
    """Detalle de ejecución y costos de una sola pata (entrada o salida).

    Convención de signos para ``effective_price`` (solo slippage de un lado) y
    ``all_in_effective_price`` (slippage + comisiones/derechos/IVA de un lado):
    - ``LONG`` + ``ENTRY`` o ``SHORT`` + ``EXIT`` (compra): precio efectivo sube.
    - ``LONG`` + ``EXIT`` o ``SHORT`` + ``ENTRY`` (venta): precio efectivo baja.
    """

    leg: TradeLeg
    side: PositionSide
    raw_price: float
    effective_price: float
    all_in_effective_price: float
    quantity: float
    raw_notional: float
    effective_notional: float
    fee_cost: float
    slippage_cost: float
    total_cost: float


@dataclass(frozen=True, slots=True)
class RoundTripCostResult:
    """Resultado contable completo de costos y PnL para una operación ida y vuelta.

    Invariantes exactas (sin duplicación de costos):
    - ``round_trip_cost == entry_cost + exit_cost == total_fees + total_slippage``
    - ``gross_pnl_after_slippage == gross_pnl - total_slippage``
    - ``net_pnl == gross_pnl_after_slippage - total_fees == gross_pnl - round_trip_cost``
    """

    side: PositionSide
    quantity: float
    entry_leg: LegExecutionCost
    exit_leg: LegExecutionCost
    entry_cost: float
    exit_cost: float
    total_fees: float
    total_slippage: float
    round_trip_cost: float
    gross_pnl: float
    gross_pnl_after_slippage: float
    net_pnl: float
    gross_return_pct: float
    net_return_pct: float


def compute_leg_cost(
    price: float,
    quantity: float,
    *,
    leg: TradeLeg,
    side: PositionSide = PositionSide.LONG,
    cost_model: TradingCostModel | None = None,
    costs: TradingCostBreakdown | None = None,
    commission_bps: float | None = None,
    slippage_bps: float | None = None,
    is_round_trip: bool = True,
) -> LegExecutionCost:
    """Calcula precio efectivo y costos de una sola pata (``one_way = round_trip / 2``).

    Parametros
    ----------
    price:
        Precio de mercado de la pata (``> 0``).
    quantity:
        Cantidad operada (``> 0``).
    leg:
        Pata evaluada (:attr:`TradeLeg.ENTRY` o :attr:`TradeLeg.EXIT`).
    side:
        Dirección de la posición (:attr:`PositionSide.LONG` o :attr:`PositionSide.SHORT`).
    cost_model / costs / commission_bps / slippage_bps:
        Modelo o parámetros de costo (una sola fuente). Si ``is_round_trip=True``
        (default), divide exactamente por 2 para imputar solo la pata indicada.

    Ejemplo
    -------
    >>> from app.execution.risk import TradeLeg, compute_leg_cost
    >>> leg = compute_leg_cost(100.0, 10.0, leg=TradeLeg.ENTRY, commission_bps=20.0, slippage_bps=10.0)
    >>> (leg.effective_price, round(leg.fee_cost, 4), round(leg.slippage_cost, 4), round(leg.total_cost, 4))
    (100.05, 1.0, 0.5, 1.5)
    """
    raw_price = _require_positive(price, "price")
    qty = _require_positive(quantity, "quantity")
    model = resolve_cost_model(
        cost_model=cost_model,
        costs=costs,
        commission_bps=commission_bps,
        slippage_bps=slippage_bps,
        is_round_trip=is_round_trip,
    )

    is_buying = (side == PositionSide.LONG and leg == TradeLeg.ENTRY) or (
        side == PositionSide.SHORT and leg == TradeLeg.EXIT
    )
    direction = 1.0 if is_buying else -1.0

    effective_price = raw_price * (1.0 + direction * model.one_way_slippage_rate)
    all_in_effective_price = raw_price * (1.0 + direction * model.one_way_total_rate)

    raw_notional = raw_price * qty
    effective_notional = effective_price * qty
    fee_cost = raw_notional * model.one_way_fee_rate
    slippage_cost = raw_notional * model.one_way_slippage_rate
    total_cost = fee_cost + slippage_cost

    return LegExecutionCost(
        leg=leg,
        side=side,
        raw_price=raw_price,
        effective_price=effective_price,
        all_in_effective_price=all_in_effective_price,
        quantity=qty,
        raw_notional=raw_notional,
        effective_notional=effective_notional,
        fee_cost=fee_cost,
        slippage_cost=slippage_cost,
        total_cost=total_cost,
    )


def compute_round_trip_cost(
    entry_price: float,
    exit_price: float,
    quantity: float,
    *,
    side: PositionSide = PositionSide.LONG,
    cost_model: TradingCostModel | None = None,
    costs: TradingCostBreakdown | None = None,
    commission_bps: float | None = None,
    slippage_bps: float | None = None,
    is_round_trip: bool = True,
) -> RoundTripCostResult:
    """Calcula los costos de entrada, salida y PnL neto sin duplicar costos.

    Aplica exactamente la mitad del costo ida y vuelta sobre el nocional de
    entrada (``entry_cost``) y la otra mitad sobre el nocional de salida
    (``exit_cost``), garantizando ``entry_cost + exit_cost == round_trip_cost``.
    Cuando ``entry_price == exit_price``, ``entry_cost == exit_cost`` y la suma
    coincide exactamente con ``nocional * round_trip_total_rate``.

    Ejemplo
    -------
    >>> from app.quant.regime import TradingCostBreakdown
    >>> from app.execution.risk import compute_round_trip_cost
    >>> c_rt = TradingCostBreakdown.from_bps(commission_bps=20.0, slippage_bps=10.0, is_round_trip=True)
    >>> c_ow = TradingCostBreakdown.from_bps(commission_bps=10.0, slippage_bps=5.0, is_round_trip=False)
    >>> r1 = compute_round_trip_cost(100.0, 100.0, 10.0, costs=c_rt)
    >>> r2 = compute_round_trip_cost(100.0, 100.0, 10.0, costs=c_ow)
    >>> (round(r1.round_trip_cost, 6), round(r2.round_trip_cost, 6))
    (3.0, 3.0)
    >>> round(r1.entry_cost + r1.exit_cost - r1.round_trip_cost, 12)
    0.0
    """
    model = resolve_cost_model(
        cost_model=cost_model,
        costs=costs,
        commission_bps=commission_bps,
        slippage_bps=slippage_bps,
        is_round_trip=is_round_trip,
    )
    entry_leg = compute_leg_cost(
        entry_price,
        quantity,
        leg=TradeLeg.ENTRY,
        side=side,
        cost_model=model,
    )
    exit_leg = compute_leg_cost(
        exit_price,
        quantity,
        leg=TradeLeg.EXIT,
        side=side,
        cost_model=model,
    )

    sign = 1.0 if side == PositionSide.LONG else -1.0
    qty = entry_leg.quantity
    gross_pnl = sign * (exit_leg.raw_price - entry_leg.raw_price) * qty
    gross_pnl_after_slippage = sign * (exit_leg.effective_price - entry_leg.effective_price) * qty

    entry_cost = entry_leg.total_cost
    exit_cost = exit_leg.total_cost
    total_fees = entry_leg.fee_cost + exit_leg.fee_cost
    total_slippage = entry_leg.slippage_cost + exit_leg.slippage_cost
    round_trip_cost = entry_cost + exit_cost
    net_pnl = gross_pnl_after_slippage - total_fees

    entry_notional = entry_leg.raw_notional
    gross_return_pct = (gross_pnl / entry_notional) * 100.0
    net_return_pct = (net_pnl / entry_notional) * 100.0

    return RoundTripCostResult(
        side=side,
        quantity=qty,
        entry_leg=entry_leg,
        exit_leg=exit_leg,
        entry_cost=entry_cost,
        exit_cost=exit_cost,
        total_fees=total_fees,
        total_slippage=total_slippage,
        round_trip_cost=round_trip_cost,
        gross_pnl=gross_pnl,
        gross_pnl_after_slippage=gross_pnl_after_slippage,
        net_pnl=net_pnl,
        gross_return_pct=gross_return_pct,
        net_return_pct=net_return_pct,
    )


def compute_breakeven_exit_price(
    entry_price: float,
    *,
    side: PositionSide = PositionSide.LONG,
    cost_model: TradingCostModel | None = None,
    costs: TradingCostBreakdown | None = None,
    commission_bps: float | None = None,
    slippage_bps: float | None = None,
    is_round_trip: bool = True,
) -> float:
    """Devuelve el precio de salida exacto donde ``net_pnl == 0.0`` tras costos ida y vuelta.

    Ejemplo
    -------
    >>> from app.execution.risk import compute_breakeven_exit_price, compute_round_trip_cost
    >>> be = compute_breakeven_exit_price(100.0, commission_bps=20.0, slippage_bps=10.0)
    >>> res = compute_round_trip_cost(100.0, be, 10.0, commission_bps=20.0, slippage_bps=10.0)
    >>> round(res.net_pnl, 10)
    0.0
    """
    entry = _require_positive(entry_price, "entry_price")
    model = resolve_cost_model(
        cost_model=cost_model,
        costs=costs,
        commission_bps=commission_bps,
        slippage_bps=slippage_bps,
        is_round_trip=is_round_trip,
    )
    ow = model.one_way_total_rate
    if side == PositionSide.LONG:
        return entry * (1.0 + ow) / (1.0 - ow)
    return entry * (1.0 - ow) / (1.0 + ow)


def estimate_net_expected_edge(
    entry_price: float,
    target_exit_price: float,
    quantity: float,
    *,
    side: PositionSide = PositionSide.LONG,
    cost_model: TradingCostModel | None = None,
    costs: TradingCostBreakdown | None = None,
    commission_bps: float | None = None,
    slippage_bps: float | None = None,
    is_round_trip: bool = True,
) -> float:
    """Estima el beneficio neto esperado en moneda (``net_expected_edge`` para auditoría)."""
    result = compute_round_trip_cost(
        entry_price,
        target_exit_price,
        quantity,
        side=side,
        cost_model=cost_model,
        costs=costs,
        commission_bps=commission_bps,
        slippage_bps=slippage_bps,
        is_round_trip=is_round_trip,
    )
    return result.net_pnl


@dataclass(frozen=True, slots=True)
class OHLCBar:
    """Vela OHLC validada para evaluación causal de riesgo.

    Cumple la restricción de ``backend/db/schema.sql``:
    ``0 < low <= min(open, close)`` y ``max(open, close) <= high``.
    Si se informa ``timestamp``, debe incluir zona horaria (*timezone-aware*).
    """

    open: float
    high: float
    low: float
    close: float
    timestamp: datetime | None = None

    def __post_init__(self) -> None:
        o = _require_positive(self.open, "open")
        h = _require_positive(self.high, "high")
        l_val = _require_positive(self.low, "low")
        c = _require_positive(self.close, "close")
        _validate_aware_datetime(self.timestamp, "timestamp")
        if l_val > min(o, c):
            raise ValueError(
                f"Vela OHLC inválida: low ({l_val}) > min(open={o}, close={c})."
            )
        if h < max(o, c):
            raise ValueError(
                f"Vela OHLC inválida: high ({h}) < max(open={o}, close={c})."
            )
        object.__setattr__(self, "open", o)
        object.__setattr__(self, "high", h)
        object.__setattr__(self, "low", l_val)
        object.__setattr__(self, "close", c)


@dataclass(frozen=True, slots=True)
class RiskConfig:
    """Parámetros de gestión de salidas para simulación.

    Unidades alineadas con ``BacktestConfig`` (``backend/app/schemas/contracts.py``)
    y ``PLANIFICACION.md`` (Sección 11):
    - ``stop_loss_pct``: ``2.0`` por defecto (``2.0 %``, en ``(0, 100]``).
    - ``trailing_stop_pct``: ``1.5`` por defecto (``1.5 %``, en ``(0, 100]``).
    - ``take_profit_pct``: ``None`` por defecto (si se informa, en ``(0, 100]``).
    - ``trailing_atr_multiplier``: multiplicador opcional de ATR (p. ej. ``1.5``
      para ``1.5 · ATR14`` en daytrading o ``2.0`` en tendencia).
    - ``collision_policy``: ``CONSERVATIVE`` por defecto (adverse-first).
    - ``peak_source``: ``HIGH_LOW`` por defecto (actualizado post-evaluación).
    - ``ratchet_trailing_stop``: ``True`` por defecto (el trailing nunca retrocede).
    """

    stop_loss_pct: float | None = 2.0
    trailing_stop_pct: float | None = 1.5
    take_profit_pct: float | None = None
    trailing_atr_multiplier: float | None = None
    collision_policy: CollisionPolicy = CollisionPolicy.CONSERVATIVE
    peak_source: PeakSource = PeakSource.HIGH_LOW
    ratchet_trailing_stop: bool = True

    def __post_init__(self) -> None:
        sl = _require_exit_percent(self.stop_loss_pct, "stop_loss_pct")
        ts = _require_exit_percent(self.trailing_stop_pct, "trailing_stop_pct")
        tp = _require_exit_percent(self.take_profit_pct, "take_profit_pct")
        atr_mult = (
            _require_positive(self.trailing_atr_multiplier, "trailing_atr_multiplier")
            if self.trailing_atr_multiplier is not None
            else None
        )
        if not isinstance(self.collision_policy, CollisionPolicy):
            raise TypeError("collision_policy debe ser CollisionPolicy.")
        if not isinstance(self.peak_source, PeakSource):
            raise TypeError("peak_source debe ser PeakSource.")
        object.__setattr__(self, "stop_loss_pct", sl)
        object.__setattr__(self, "trailing_stop_pct", ts)
        object.__setattr__(self, "take_profit_pct", tp)
        object.__setattr__(self, "trailing_atr_multiplier", atr_mult)

    @classmethod
    def from_backtest_config(
        cls,
        config: Any,
        *,
        trailing_atr_multiplier: float | None = None,
        collision_policy: CollisionPolicy = CollisionPolicy.CONSERVATIVE,
        peak_source: PeakSource = PeakSource.HIGH_LOW,
        ratchet_trailing_stop: bool = True,
    ) -> RiskConfig:
        """Crea un :class:`RiskConfig` desde ``BacktestConfig`` u objeto compatible."""
        return cls(
            stop_loss_pct=getattr(config, "stop_loss_pct", 2.0),
            trailing_stop_pct=getattr(config, "trailing_stop_pct", 1.5),
            take_profit_pct=getattr(config, "take_profit_pct", None),
            trailing_atr_multiplier=trailing_atr_multiplier,
            collision_policy=collision_policy,
            peak_source=peak_source,
            ratchet_trailing_stop=ratchet_trailing_stop,
        )


def compute_stop_loss_level(
    entry_price: float,
    stop_loss_pct: float,
    *,
    side: PositionSide = PositionSide.LONG,
) -> float:
    """Calcula el precio de stop loss fijo a partir de ``stop_loss_pct`` en ``(0, 100]``."""
    entry = _require_positive(entry_price, "entry_price")
    pct = _require_exit_percent(stop_loss_pct, "stop_loss_pct")
    assert pct is not None
    frac = percent_to_fraction(pct)
    if side == PositionSide.LONG:
        return entry * (1.0 - frac)
    return entry * (1.0 + frac)


def compute_take_profit_level(
    entry_price: float,
    take_profit_pct: float,
    *,
    side: PositionSide = PositionSide.LONG,
) -> float:
    """Calcula el precio de take profit fijo a partir de ``take_profit_pct`` en ``(0, 100]``."""
    entry = _require_positive(entry_price, "entry_price")
    pct = _require_exit_percent(take_profit_pct, "take_profit_pct")
    assert pct is not None
    frac = percent_to_fraction(pct)
    if side == PositionSide.LONG:
        return entry * (1.0 + frac)
    return entry * (1.0 - frac)


def compute_trailing_stop_level(
    peak_price: float,
    *,
    side: PositionSide = PositionSide.LONG,
    trailing_stop_pct: float | None = None,
    atr: float | None = None,
    trailing_atr_multiplier: float | None = None,
    previous_level: float | None = None,
    ratchet: bool = True,
) -> float | None:
    """Calcula el nivel vigente de trailing stop para ``peak_price`` sin usar datos futuros.

    Si tanto ``trailing_stop_pct`` como ``trailing_atr_multiplier`` (con ``atr > 0``)
    están activos, adopta el límite más protector (``max`` en ``LONG``, ``min`` en
    ``SHORT``). Con ``ratchet=True`` (default), garantiza que el trailing nunca
    retroceda respecto a ``previous_level``.
    """
    peak = _require_positive(peak_price, "peak_price")
    pct = _require_exit_percent(trailing_stop_pct, "trailing_stop_pct")
    mult = (
        _require_positive(trailing_atr_multiplier, "trailing_atr_multiplier")
        if trailing_atr_multiplier is not None
        else None
    )
    atr_val = _require_positive(atr, "atr") if atr is not None else None
    prev = (
        _require_non_negative(previous_level, "previous_level")
        if previous_level is not None
        else None
    )

    candidates: list[float] = []
    if pct is not None:
        frac = percent_to_fraction(pct)
        if side == PositionSide.LONG:
            candidates.append(peak * (1.0 - frac))
        else:
            candidates.append(peak * (1.0 + frac))

    if mult is not None and atr_val is not None:
        distance = mult * atr_val
        if side == PositionSide.LONG:
            candidates.append(max(0.0, peak - distance))
        else:
            candidates.append(peak + distance)

    if not candidates:
        return prev

    candidate = max(candidates) if side == PositionSide.LONG else min(candidates)
    if ratchet and prev is not None:
        return max(prev, candidate) if side == PositionSide.LONG else min(prev, candidate)
    return candidate


@dataclass(frozen=True, slots=True)
class PositionState:
    """Estado inmutable y estrictamente causal de una posición simulada abierta."""

    side: PositionSide
    entry_price: float
    quantity: float
    entry_timestamp: datetime | None
    stop_loss_level: float | None
    take_profit_level: float | None
    peak_price: float
    trailing_stop_level: float | None
    bars_held: int
    last_evaluated_timestamp: datetime | None
    last_atr: float | None
    cost_model: TradingCostModel
    entry_leg_cost: LegExecutionCost
    symbol: str | None = None


@dataclass(frozen=True, slots=True)
class SimulatedTrade:
    """Operación simulada cerrada con precios efectivos, costos sin duplicación y PnL."""

    symbol: str | None
    side: PositionSide
    quantity: float
    entry_timestamp: datetime | None
    exit_timestamp: datetime | None
    raw_entry_price: float
    raw_exit_price: float
    effective_entry_price: float
    effective_exit_price: float
    all_in_entry_price: float
    all_in_exit_price: float
    entry_cost: float
    exit_cost: float
    commission: float
    slippage_cost: float
    round_trip_cost: float
    gross_pnl: float
    net_pnl: float
    gross_return_pct: float
    net_return_pct: float
    exit_reason: ExitReason
    bars_held: int
    peak_price: float
    had_collision: bool
    triggered_by_gap: bool


@dataclass(frozen=True, slots=True)
class BarRiskEvaluation:
    """Resultado determinístico de evaluar una vela contra el estado de riesgo."""

    should_exit: bool
    exit_reason: ExitReason | None
    exit_price: float | None
    exit_timestamp: datetime | None
    triggered_by_gap: bool
    had_collision: bool
    triggered_reasons: tuple[ExitReason, ...]
    evaluated_trailing_stop_level: float | None
    updated_state: PositionState
    trade: SimulatedTrade | None


@dataclass(frozen=True, slots=True)
class PositionSimulationResult:
    """Resultado agregado de simular una posición sobre una secuencia de velas."""

    closed: bool
    final_state: PositionState
    trade: SimulatedTrade | None
    last_evaluation: BarRiskEvaluation | None


def open_position(
    entry_price: float,
    quantity: float,
    *,
    config: RiskConfig | None = None,
    side: PositionSide = PositionSide.LONG,
    entry_timestamp: datetime | None = None,
    entry_atr: float | None = None,
    cost_model: TradingCostModel | None = None,
    costs: TradingCostBreakdown | None = None,
    commission_bps: float | None = None,
    slippage_bps: float | None = None,
    is_round_trip: bool = True,
    symbol: str | None = None,
) -> PositionState:
    """Inicializa una posición simulada con niveles iniciales y costo de entrada.

    Parametros
    ----------
    entry_price:
        Precio de entrada de mercado (``> 0``).
    quantity:
        Cantidad de unidades (``> 0``).
    config:
        Reglas de stop/take-profit/trailing (:class:`RiskConfig`). Por defecto
        usa ``stop_loss_pct=2.0`` y ``trailing_stop_pct=1.5``.
    side:
        ``PositionSide.LONG`` (default) o ``PositionSide.SHORT``.
    entry_timestamp:
        Timestamp *timezone-aware* de apertura (opcional).
    entry_atr:
        ATR vigente al momento de entrada (opcional, necesario si se usa
        ``trailing_atr_multiplier`` desde la primera vela).
    cost_model / costs / commission_bps / slippage_bps:
        Fuente única de costos de simulación (opcional; cero costos si se omite).
    """
    cfg = config or RiskConfig()
    entry = _require_positive(entry_price, "entry_price")
    qty = _require_positive(quantity, "quantity")
    ts = _validate_aware_datetime(entry_timestamp, "entry_timestamp")
    atr_val = _require_positive(entry_atr, "entry_atr") if entry_atr is not None else None
    resolved_costs = resolve_cost_model(
        cost_model=cost_model,
        costs=costs,
        commission_bps=commission_bps,
        slippage_bps=slippage_bps,
        is_round_trip=is_round_trip,
    )

    sl_level = (
        compute_stop_loss_level(entry, cfg.stop_loss_pct, side=side)
        if cfg.stop_loss_pct is not None
        else None
    )
    tp_level = (
        compute_take_profit_level(entry, cfg.take_profit_pct, side=side)
        if cfg.take_profit_pct is not None
        else None
    )
    ts_level = compute_trailing_stop_level(
        entry,
        side=side,
        trailing_stop_pct=cfg.trailing_stop_pct,
        atr=atr_val,
        trailing_atr_multiplier=cfg.trailing_atr_multiplier,
        previous_level=None,
        ratchet=cfg.ratchet_trailing_stop,
    )
    entry_leg = compute_leg_cost(
        entry,
        qty,
        leg=TradeLeg.ENTRY,
        side=side,
        cost_model=resolved_costs,
    )

    return PositionState(
        side=side,
        entry_price=entry,
        quantity=qty,
        entry_timestamp=ts,
        stop_loss_level=sl_level,
        take_profit_level=tp_level,
        peak_price=entry,
        trailing_stop_level=ts_level,
        bars_held=0,
        last_evaluated_timestamp=None,
        last_atr=atr_val,
        cost_model=resolved_costs,
        entry_leg_cost=entry_leg,
        symbol=symbol,
    )


def _select_adverse_trigger(
    triggers: list[tuple[ExitReason, float]],
    *,
    side: PositionSide,
    worst_price: bool,
) -> tuple[ExitReason, float]:
    """Desempata entre ``STOP_LOSS`` y ``TRAILING_STOP`` del mismo lado adverso.

    - ``worst_price=False``: elige el stop más cercano al precio de entrada/apertura
      (``max`` en ``LONG``, ``min`` en ``SHORT``).
    - ``worst_price=True``: elige el peor precio de salida posible (``min`` en
      ``LONG``, ``max`` en ``SHORT``).
    - En empate de nivel, ``STOP_LOSS`` tiene prioridad determinista.
    """
    if len(triggers) == 1:
        return triggers[0]
    pick_min = (side == PositionSide.SHORT) if not worst_price else (side == PositionSide.LONG)
    return min(
        triggers,
        key=lambda item: (
            item[1] if pick_min else -item[1],
            0 if item[0] == ExitReason.STOP_LOSS else 1,
        ),
    )


def _resolve_triggers(
    hits: list[tuple[ExitReason, float]],
    *,
    side: PositionSide,
    bar_open: float,
    policy: CollisionPolicy,
    is_gap: bool,
) -> tuple[ExitReason, float]:
    """Resuelve colisiones determinísticamente según ``CollisionPolicy``."""
    if len(hits) == 1:
        return hits[0]

    adverse = [
        item for item in hits if item[0] in (ExitReason.STOP_LOSS, ExitReason.TRAILING_STOP)
    ]
    favorable = [item for item in hits if item[0] == ExitReason.TAKE_PROFIT]

    if policy == CollisionPolicy.OPTIMISTIC and not is_gap and favorable:
        return favorable[0]

    if policy == CollisionPolicy.CLOSEST_TO_OPEN and not is_gap:
        priority = {
            ExitReason.STOP_LOSS: 0,
            ExitReason.TRAILING_STOP: 1,
            ExitReason.TAKE_PROFIT: 2,
        }
        return min(
            hits,
            key=lambda item: (abs(item[1] - bar_open), priority[item[0]]),
        )

    if adverse:
        worst_price = policy == CollisionPolicy.CONSERVATIVE_WORST_PRICE
        return _select_adverse_trigger(adverse, side=side, worst_price=worst_price)

    return favorable[0]


def _collect_triggers(
    state: PositionState,
    *,
    adverse_price: float,
    favorable_price: float,
) -> list[tuple[ExitReason, float]]:
    """Detecta límites tocados usando ``adverse_price`` para stops y ``favorable_price`` para TP."""
    triggers: list[tuple[ExitReason, float]] = []
    if state.side == PositionSide.LONG:
        if state.stop_loss_level is not None and adverse_price <= state.stop_loss_level:
            triggers.append((ExitReason.STOP_LOSS, state.stop_loss_level))
        if state.trailing_stop_level is not None and adverse_price <= state.trailing_stop_level:
            triggers.append((ExitReason.TRAILING_STOP, state.trailing_stop_level))
        if state.take_profit_level is not None and favorable_price >= state.take_profit_level:
            triggers.append((ExitReason.TAKE_PROFIT, state.take_profit_level))
    else:
        if state.stop_loss_level is not None and adverse_price >= state.stop_loss_level:
            triggers.append((ExitReason.STOP_LOSS, state.stop_loss_level))
        if state.trailing_stop_level is not None and adverse_price >= state.trailing_stop_level:
            triggers.append((ExitReason.TRAILING_STOP, state.trailing_stop_level))
        if state.take_profit_level is not None and favorable_price <= state.take_profit_level:
            triggers.append((ExitReason.TAKE_PROFIT, state.take_profit_level))
    return triggers


def _build_exit_evaluation(
    state: PositionState,
    *,
    bar: OHLCBar,
    triggers: list[tuple[ExitReason, float]],
    policy: CollisionPolicy,
    is_gap: bool,
    cost_model: TradingCostModel,
) -> BarRiskEvaluation:
    """Construye una evaluación de cierre causal para triggers en gap o intra-vela."""
    reason, level = _resolve_triggers(
        triggers,
        side=state.side,
        bar_open=bar.open,
        policy=policy,
        is_gap=is_gap,
    )
    exit_price = bar.open if is_gap else level
    had_collision = len(triggers) > 1
    next_bars_held = state.bars_held + 1
    frozen_state = replace(
        state,
        bars_held=next_bars_held,
        last_evaluated_timestamp=bar.timestamp or state.last_evaluated_timestamp,
    )
    trade = _build_simulated_trade(
        frozen_state,
        exit_price=exit_price,
        exit_reason=reason,
        exit_timestamp=bar.timestamp,
        cost_model=cost_model,
        bars_held=next_bars_held,
        had_collision=had_collision,
        triggered_by_gap=is_gap,
    )
    return BarRiskEvaluation(
        should_exit=True,
        exit_reason=reason,
        exit_price=exit_price,
        exit_timestamp=bar.timestamp,
        triggered_by_gap=is_gap,
        had_collision=had_collision,
        triggered_reasons=tuple(item[0] for item in triggers),
        evaluated_trailing_stop_level=state.trailing_stop_level,
        updated_state=frozen_state,
        trade=trade,
    )


def _validate_bar_chronology(state: PositionState, bar_ts: datetime | None) -> None:
    """Rechaza velas fuera de orden temporal cuando hay timestamps disponibles."""
    if bar_ts is None:
        return
    if state.last_evaluated_timestamp is not None and bar_ts <= state.last_evaluated_timestamp:
        raise ValueError(
            f"La vela ({bar_ts.isoformat()}) debe ser posterior a la última "
            f"evaluada ({state.last_evaluated_timestamp.isoformat()})."
        )
    if state.entry_timestamp is not None and bar_ts < state.entry_timestamp:
        raise ValueError(
            f"La vela ({bar_ts.isoformat()}) no puede ser anterior a la apertura "
            f"({state.entry_timestamp.isoformat()})."
        )


def _build_simulated_trade(
    state: PositionState,
    *,
    exit_price: float,
    exit_reason: ExitReason,
    exit_timestamp: datetime | None,
    cost_model: TradingCostModel,
    bars_held: int,
    had_collision: bool,
    triggered_by_gap: bool,
) -> SimulatedTrade:
    """Construye :class:`SimulatedTrade` aplicando costos ida y vuelta sin duplicar."""
    rt = compute_round_trip_cost(
        state.entry_price,
        exit_price,
        state.quantity,
        side=state.side,
        cost_model=cost_model,
    )
    return SimulatedTrade(
        symbol=state.symbol,
        side=state.side,
        quantity=state.quantity,
        entry_timestamp=state.entry_timestamp,
        exit_timestamp=exit_timestamp,
        raw_entry_price=rt.entry_leg.raw_price,
        raw_exit_price=rt.exit_leg.raw_price,
        effective_entry_price=rt.entry_leg.effective_price,
        effective_exit_price=rt.exit_leg.effective_price,
        all_in_entry_price=rt.entry_leg.all_in_effective_price,
        all_in_exit_price=rt.exit_leg.all_in_effective_price,
        entry_cost=rt.entry_cost,
        exit_cost=rt.exit_cost,
        commission=rt.total_fees,
        slippage_cost=rt.total_slippage,
        round_trip_cost=rt.round_trip_cost,
        gross_pnl=rt.gross_pnl,
        net_pnl=rt.net_pnl,
        gross_return_pct=rt.gross_return_pct,
        net_return_pct=rt.net_return_pct,
        exit_reason=exit_reason,
        bars_held=bars_held,
        peak_price=state.peak_price,
        had_collision=had_collision,
        triggered_by_gap=triggered_by_gap,
    )


def _resolve_override_cost_model(
    default_model: TradingCostModel,
    *,
    cost_model: TradingCostModel | None = None,
    costs: TradingCostBreakdown | None = None,
    commission_bps: float | None = None,
    slippage_bps: float | None = None,
    is_round_trip: bool = True,
) -> TradingCostModel:
    """Devuelve un modelo de costos explícito o ``default_model`` si no hubo override."""
    has_override = (
        cost_model is not None
        or costs is not None
        or commission_bps is not None
        or slippage_bps is not None
    )
    if not has_override:
        return default_model
    return resolve_cost_model(
        cost_model=cost_model,
        costs=costs,
        commission_bps=commission_bps,
        slippage_bps=slippage_bps,
        is_round_trip=is_round_trip,
    )


def close_position(
    state: PositionState,
    *,
    exit_price: float,
    exit_reason: ExitReason = ExitReason.SIGNAL,
    exit_timestamp: datetime | None = None,
    cost_model: TradingCostModel | None = None,
    costs: TradingCostBreakdown | None = None,
    commission_bps: float | None = None,
    slippage_bps: float | None = None,
    is_round_trip: bool = True,
) -> SimulatedTrade:
    """Cierra manualmente una posición abierta (p. ej. ``SIGNAL``, ``EOD_FLAT``, ``END_OF_DATA``).

    Parametros
    ----------
    state:
        Estado actual de la posición abierta.
    exit_price:
        Precio de salida de mercado (``> 0``).
    exit_reason:
        Motivo del cierre (default :attr:`ExitReason.SIGNAL`).
    exit_timestamp:
        Timestamp *timezone-aware* del cierre (opcional).
    cost_model / costs / commission_bps / slippage_bps:
        Fuente opcional de costos para sobrescribir ``state.cost_model``.
    """
    price = _require_positive(exit_price, "exit_price")
    ts = _validate_aware_datetime(exit_timestamp, "exit_timestamp")
    if ts is not None:
        if state.last_evaluated_timestamp is not None and ts < state.last_evaluated_timestamp:
            raise ValueError(
                f"exit_timestamp ({ts.isoformat()}) no puede preceder a la última "
                f"vela evaluada ({state.last_evaluated_timestamp.isoformat()})."
            )
        if state.entry_timestamp is not None and ts < state.entry_timestamp:
            raise ValueError(
                f"exit_timestamp ({ts.isoformat()}) no puede preceder a "
                f"entry_timestamp ({state.entry_timestamp.isoformat()})."
            )

    resolved_costs = _resolve_override_cost_model(
        state.cost_model,
        cost_model=cost_model,
        costs=costs,
        commission_bps=commission_bps,
        slippage_bps=slippage_bps,
        is_round_trip=is_round_trip,
    )
    return _build_simulated_trade(
        state,
        exit_price=price,
        exit_reason=exit_reason,
        exit_timestamp=ts,
        cost_model=resolved_costs,
        bars_held=state.bars_held,
        had_collision=False,
        triggered_by_gap=False,
    )


def evaluate_bar(
    state: PositionState,
    bar: OHLCBar,
    config: RiskConfig | None = None,
    *,
    atr: float | None = None,
    cost_model: TradingCostModel | None = None,
    costs: TradingCostBreakdown | None = None,
    commission_bps: float | None = None,
    slippage_bps: float | None = None,
    is_round_trip: bool = True,
) -> BarRiskEvaluation:
    """Evalúa una vela de forma estrictamente causal contra ``state``.

    Orden causal de ejecución (sin fuga de máximos futuros):
    1. **Gap en apertura**: verifica si ``bar.open`` cruza ``stop_loss_level``,
       ``trailing_stop_level`` (calculado con el pico **previo**) o
       ``take_profit_level``. Si dispara, cierra al precio ``bar.open``.
    2. **Evaluación intra-vela**: si la apertura no disparó, verifica si
       ``[bar.low, bar.high]`` toca algún límite contra los niveles vigentes
       **antes** de la barra actual y aplica ``config.collision_policy`` si hay
       colisión múltiple.
    3. **Actualización causal post-barra**: únicamente si la vela **no** cerró la
       posición, actualiza ``peak_price`` usando ``bar`` (``bar.high`` en ``LONG``,
       ``bar.low`` en ``SHORT``, o ``bar.close`` si ``peak_source=CLOSE``) y
       recalcula ``trailing_stop_level`` (con ``atr`` si se proveyó) para la
       próxima vela.

    Parametros
    ----------
    state:
        Estado actual de la posición.
    bar:
        Vela OHLC a evaluar.
    config:
        Configuración de riesgo (:class:`RiskConfig`).
    atr:
        ATR observado hasta el cierre de ``bar`` (``> 0``) para actualizar el
        trailing stop de la **próxima** barra si la posición sigue abierta.
    cost_model / costs / commission_bps / slippage_bps:
        Fuente opcional de costos para sobrescribir ``state.cost_model``.
    """
    cfg = config or RiskConfig()
    _validate_bar_chronology(state, bar.timestamp)
    atr_val = _require_positive(atr, "atr") if atr is not None else None

    resolved_costs = _resolve_override_cost_model(
        state.cost_model,
        cost_model=cost_model,
        costs=costs,
        commission_bps=commission_bps,
        slippage_bps=slippage_bps,
        is_round_trip=is_round_trip,
    )

    evaluated_ts_level = state.trailing_stop_level
    next_bars_held = state.bars_held + 1

    # 1. Gap de apertura: primer precio conocido de la vela -> ejecución a bar.open.
    gap_triggers = _collect_triggers(state, adverse_price=bar.open, favorable_price=bar.open)
    if gap_triggers:
        return _build_exit_evaluation(
            state,
            bar=bar,
            triggers=gap_triggers,
            policy=cfg.collision_policy,
            is_gap=True,
            cost_model=resolved_costs,
        )

    # 2. Evaluación intra-vela contra los niveles vigentes previos a esta vela.
    adverse_price = bar.low if state.side == PositionSide.LONG else bar.high
    favorable_price = bar.high if state.side == PositionSide.LONG else bar.low
    intra_triggers = _collect_triggers(
        state,
        adverse_price=adverse_price,
        favorable_price=favorable_price,
    )
    if intra_triggers:
        return _build_exit_evaluation(
            state,
            bar=bar,
            triggers=intra_triggers,
            policy=cfg.collision_policy,
            is_gap=False,
            cost_model=resolved_costs,
        )

    # 3. Sin salida: recién ahora actualizamos pico y trailing stop para velas futuras.
    if cfg.peak_source == PeakSource.CLOSE:
        observed_extreme = bar.close
    elif state.side == PositionSide.LONG:
        observed_extreme = bar.high
    else:
        observed_extreme = bar.low

    if state.side == PositionSide.LONG:
        new_peak = max(state.peak_price, observed_extreme)
    else:
        new_peak = min(state.peak_price, observed_extreme)

    new_ts_level = compute_trailing_stop_level(
        new_peak,
        side=state.side,
        trailing_stop_pct=cfg.trailing_stop_pct,
        atr=atr_val,
        trailing_atr_multiplier=cfg.trailing_atr_multiplier,
        previous_level=state.trailing_stop_level,
        ratchet=cfg.ratchet_trailing_stop,
    )

    updated_state = replace(
        state,
        peak_price=new_peak,
        trailing_stop_level=new_ts_level,
        bars_held=next_bars_held,
        last_evaluated_timestamp=bar.timestamp or state.last_evaluated_timestamp,
        last_atr=atr_val if atr_val is not None else state.last_atr,
    )

    return BarRiskEvaluation(
        should_exit=False,
        exit_reason=None,
        exit_price=None,
        exit_timestamp=None,
        triggered_by_gap=False,
        had_collision=False,
        triggered_reasons=(),
        evaluated_trailing_stop_level=evaluated_ts_level,
        updated_state=updated_state,
        trade=None,
    )


def simulate_position(
    *,
    entry_price: float,
    quantity: float,
    bars: Sequence[OHLCBar],
    config: RiskConfig | None = None,
    side: PositionSide = PositionSide.LONG,
    entry_timestamp: datetime | None = None,
    entry_atr: float | None = None,
    atrs: Sequence[float | None] | None = None,
    cost_model: TradingCostModel | None = None,
    costs: TradingCostBreakdown | None = None,
    commission_bps: float | None = None,
    slippage_bps: float | None = None,
    is_round_trip: bool = True,
    symbol: str | None = None,
    close_at_end: bool = True,
) -> PositionSimulationResult:
    """Simula el ciclo de vida de una posición sobre una secuencia de velas OHLC.

    Si ``atrs`` se provee, debe tener la misma longitud que ``bars``; cada
    ``atrs[i]`` se utiliza **después** de evaluar ``bars[i]`` para actualizar el
    trailing stop aplicable a ``bars[i + 1]``, manteniendo causalidad estricta.
    """
    if atrs is not None and len(atrs) != len(bars):
        raise ValueError(
            f"atrs ({len(atrs)}) debe tener la misma longitud que bars ({len(bars)})."
        )

    cfg = config or RiskConfig()
    state = open_position(
        entry_price,
        quantity,
        config=cfg,
        side=side,
        entry_timestamp=entry_timestamp,
        entry_atr=entry_atr,
        cost_model=cost_model,
        costs=costs,
        commission_bps=commission_bps,
        slippage_bps=slippage_bps,
        is_round_trip=is_round_trip,
        symbol=symbol,
    )

    last_eval: BarRiskEvaluation | None = None
    for idx, bar in enumerate(bars):
        bar_atr = atrs[idx] if atrs is not None else None
        evaluation = evaluate_bar(state, bar, cfg, atr=bar_atr)
        last_eval = evaluation
        state = evaluation.updated_state
        if evaluation.should_exit:
            return PositionSimulationResult(
                closed=True,
                final_state=state,
                trade=evaluation.trade,
                last_evaluation=evaluation,
            )

    if close_at_end and bars:
        last_bar = bars[-1]
        end_trade = close_position(
            state,
            exit_price=last_bar.close,
            exit_reason=ExitReason.END_OF_DATA,
            exit_timestamp=last_bar.timestamp,
        )
        return PositionSimulationResult(
            closed=True,
            final_state=state,
            trade=end_trade,
            last_evaluation=last_eval,
        )

    return PositionSimulationResult(
        closed=False,
        final_state=state,
        trade=None,
        last_evaluation=last_eval,
    )
