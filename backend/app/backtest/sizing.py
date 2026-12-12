"""Dimensionamiento causal de posiciones para simulación y backtest en Wiel.

Módulo puro y determinístico (sin acceso a PostgreSQL, red, IOL ni órdenes
reales) que adapta las funciones puras de :mod:`app.quant.strategies`
(``volatility_targeting`` y ``quarter_kelly``) y el modo ``FIXED`` al motor de
backtest, respetando:

1. **Reutilización sin duplicación**: delega las fórmulas de fracción de
   capital en :func:`app.quant.strategies.volatility_targeting` y
   :func:`app.quant.strategies.quarter_kelly`, la anualización explícita en
   :func:`app.backtest.metrics.resolve_periods_per_year` y la tasa de costos
   de entrada en :class:`app.execution.risk.TradingCostModel`.
2. **Causalidad estricta**:
   - ``VOLATILITY_TARGETING`` usa únicamente cierres hasta ``as_of`` inclusive
     (última barra cerrada).
   - ``QUARTER_KELLY`` filtra explícitamente las operaciones cerradas previas
     con ``trade.exit_timestamp <= as_of``, descartando operaciones futuras o
     abiertas (``exit_timestamp is None``).
3. **Caja disponible y costos de entrada**: sin apalancamiento
   (``target_fraction in [0.0, 1.0]``) y garantizando
   ``quantity * entry_price * (1 + one_way_total_rate) <= available_cash``.
4. **Tamaño cero explícito**: devuelve ``quantity == 0.0`` y
   ``target_fraction == 0.0`` con código :class:`SizingReason` y explicación
   en español cuando no hay ventaja (``f* <= 0``), faltan datos históricos o
   trades cerrados, no hay pérdidas observadas, ``available_cash <= 0`` o
   ``entry_price <= 0``.

Convención de unidades
----------------------
- ``target_annual_vol`` y ``realized_annual_vol``: fracción decimal anualizada
  (ej. ``0.15`` equivale a 15 % anual).
- ``periods_per_year``: períodos por año explícitos (ej. ``252.0`` para diario
  BCBA/NYSE, ``365.0`` para cripto 24/7, ``6048.0`` para ``15m`` en BCBA).
  Nunca se asume ``252`` para marcos intradiarios.
- ``one_way_total_rate``: tasa de costos de un solo lado (entrada) en fracción
  decimal ``[0.0, 1.0)`` (``TradingCostModel.one_way_total_rate``).
- ``target_fraction``, ``raw_fraction``, ``max_fraction``: fracciones en
  ``[0.0, 1.0]``.
- ``available_cash``, ``entry_price``, ``target_notional``, ``gross_notional``,
  ``entry_cost``, ``total_cash_required``: moneda de la cuenta / activo.
- ``quantity``: cantidad de acciones/unidades (``>= 0.0``).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
import math
from statistics import fmean, stdev
from typing import Protocol, runtime_checkable

from app.backtest.metrics import resolve_periods_per_year
from app.execution.risk import TradingCostModel
from app.quant.strategies import Price, quarter_kelly, volatility_targeting
from app.schemas.contracts import SizingMethod, Timeframe

DEFAULT_TARGET_ANNUAL_VOL: float = 0.15
DEFAULT_VOL_WINDOW: int = 20
DEFAULT_MIN_CLOSED_TRADES: int = 10
DEFAULT_MIN_REALIZED_VOL: float = 1e-12

__all__ = [
    "ClosedTradeLike",
    "DEFAULT_MIN_CLOSED_TRADES",
    "DEFAULT_MIN_REALIZED_VOL",
    "DEFAULT_TARGET_ANNUAL_VOL",
    "DEFAULT_VOL_WINDOW",
    "PositionSizingResult",
    "RealizedVolatilityEstimate",
    "SizingConfig",
    "SizingReason",
    "compute_position_size",
    "position_size",
    "compute_realized_volatility",
    "size_fixed",
    "size_quarter_kelly",
    "size_volatility_targeting",
]


class SizingReason(str, Enum):
    """Motivo determinístico del resultado de dimensionamiento."""

    SIZED = "SIZED"
    INVALID_CASH = "INVALID_CASH"
    INVALID_ENTRY_PRICE = "INVALID_ENTRY_PRICE"
    ZERO_TARGET_FRACTION = "ZERO_TARGET_FRACTION"
    INSUFFICIENT_HISTORY = "INSUFFICIENT_HISTORY"
    INVALID_PRICE_HISTORY = "INVALID_PRICE_HISTORY"
    ZERO_REALIZED_VOLATILITY = "ZERO_REALIZED_VOLATILITY"
    INSUFFICIENT_CLOSED_TRADES = "INSUFFICIENT_CLOSED_TRADES"
    NO_OBSERVED_LOSSES = "NO_OBSERVED_LOSSES"
    NO_OBSERVED_WINS = "NO_OBSERVED_WINS"
    NO_POSITIVE_EDGE = "NO_POSITIVE_EDGE"
    INSUFFICIENT_CASH_FOR_ONE_UNIT = "INSUFFICIENT_CASH_FOR_ONE_UNIT"


@runtime_checkable
class ClosedTradeLike(Protocol):
    """Interfaz estructural compatible con ``BacktestTrade`` y ``SimulatedTrade``."""

    @property
    def symbol(self) -> str: ...

    @property
    def exit_timestamp(self) -> datetime | None: ...

    @property
    def net_pnl(self) -> float: ...


@dataclass(frozen=True, slots=True)
class SizingConfig:
    """Hiperparámetros de dimensionamiento para el simulador de backtest.

    Unidades
    --------
    - ``fixed_fraction``: fracción de caja disponible en ``[0.0, 1.0]`` para
      ``FIXED``.
    - ``max_fraction``: tope máximo sin apalancamiento en ``(0.0, 1.0]``.
    - ``target_annual_vol``: volatilidad objetivo anualizada en fracción
      decimal (ej. ``0.15`` = 15 % anual).
    - ``vol_window``: cantidad de retornos simples en la ventana móvil
      (``>= 2``; requiere ``vol_window + 1`` cierres consecutivos válidos).
    - ``min_closed_trades``: mínimo de operaciones cerradas previas requeridas
      para habilitar ``QUARTER_KELLY`` (``>= 2``).
    - ``kelly_lookback_trades``: opcional, limita Kelly a las últimas ``N``
      operaciones cerradas previas (``>= 1``).
    - ``allow_fractional``: si es ``True`` permite cantidades fraccionarias
      (consistente con ``runner.py``); si es ``False`` trunca a enteros con
      ``math.floor``.
    - ``min_realized_vol``: piso numérico para considerar no nula la
      volatilidad por período (``> 0``).
    """

    fixed_fraction: float = 1.0
    max_fraction: float = 1.0
    target_annual_vol: float = DEFAULT_TARGET_ANNUAL_VOL
    vol_window: int = DEFAULT_VOL_WINDOW
    min_closed_trades: int = DEFAULT_MIN_CLOSED_TRADES
    kelly_lookback_trades: int | None = None
    allow_fractional: bool = True
    min_realized_vol: float = DEFAULT_MIN_REALIZED_VOL

    def __post_init__(self) -> None:
        _require_fraction(self.fixed_fraction, "fixed_fraction", allow_zero=True)
        _require_fraction(self.max_fraction, "max_fraction", allow_zero=False)
        _require_positive_float(self.target_annual_vol, "target_annual_vol")
        _require_int_at_least(self.vol_window, "vol_window", 2)
        _require_int_at_least(self.min_closed_trades, "min_closed_trades", 2)
        if self.kelly_lookback_trades is not None:
            _require_int_at_least(
                self.kelly_lookback_trades, "kelly_lookback_trades", 1
            )
        if not isinstance(self.allow_fractional, bool):
            raise TypeError("allow_fractional debe ser bool.")
        _require_positive_float(self.min_realized_vol, "min_realized_vol")


@dataclass(frozen=True, slots=True)
class RealizedVolatilityEstimate:
    """Resultado de la estimación causal de volatilidad realizada."""

    realized_period_vol: float | None
    realized_annual_vol: float | None
    periods_per_year: float
    window: int
    as_of: int
    reason: SizingReason
    detail: str


@dataclass(frozen=True, slots=True)
class PositionSizingResult:
    """Resultado completo y auditable del cálculo de tamaño de posición.

    Invariantes garantizadas:
    - ``0.0 <= target_fraction <= 1.0``
    - ``quantity >= 0.0``
    - Si ``available_cash > 0``, ``total_cash_required <= available_cash`` y
      ``quantity * entry_price * (1.0 + one_way_total_rate) <= available_cash``.
    - Si ``quantity == 0.0``, entonces ``target_fraction == 0.0``,
      ``target_notional == 0.0``, ``gross_notional == 0.0``,
      ``entry_cost == 0.0``, ``total_cash_required == 0.0`` y
      ``reason != SizingReason.SIZED``.
    """

    method: SizingMethod
    target_fraction: float
    raw_fraction: float
    target_notional: float
    gross_notional: float
    entry_cost: float
    total_cash_required: float
    quantity: float
    entry_price: float
    one_way_total_rate: float
    reason: SizingReason
    detail: str
    realized_annual_vol: float | None = None
    periods_per_year: float | None = None
    win_rate: float | None = None
    payoff_ratio: float | None = None
    closed_trades_used: int = 0
    future_trades_ignored: int = 0
    open_trades_ignored: int = 0


def _to_finite_or_none(value: object, name: str) -> float | None:
    if isinstance(value, bool):
        raise TypeError(f"{name} debe ser numérico, no bool ({value!r}).")
    if value is None:
        return None
    if not isinstance(value, (int, float, Decimal)):
        raise TypeError(
            f"{name} debe ser numérico (int, float o Decimal); se recibió {type(value).__name__}."
        )
    try:
        numeric = float(value)
    except (ValueError, OverflowError):
        return None
    return numeric if math.isfinite(numeric) else None


def _require_finite_float(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise TypeError(
            f"{name} debe ser numérico (int, float o Decimal); se recibió {type(value).__name__}."
        )
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError(f"{name} debe ser un número finito; se recibió {value!r}.")
    return numeric


def _require_positive_float(value: object, name: str) -> float:
    numeric = _require_finite_float(value, name)
    if numeric <= 0.0:
        raise ValueError(f"{name} debe ser > 0; se recibió {numeric}.")
    return numeric


def _require_fraction(value: object, name: str, *, allow_zero: bool) -> float:
    numeric = _require_finite_float(value, name)
    if allow_zero:
        if numeric < 0.0 or numeric > 1.0:
            raise ValueError(f"{name} debe estar en [0.0, 1.0]; se recibió {numeric}.")
    else:
        if numeric <= 0.0 or numeric > 1.0:
            raise ValueError(f"{name} debe estar en (0.0, 1.0]; se recibió {numeric}.")
    return numeric


def _require_int_at_least(value: object, name: str, minimum: int) -> int:
    if type(value) is not int:
        raise ValueError(f"{name} debe ser un entero >= {minimum}; se recibió {value!r}.")
    if value < minimum:
        raise ValueError(f"{name} debe ser >= {minimum}; se recibió {value}.")
    return value


def _require_aware_datetime(value: object, name: str) -> datetime:
    if not isinstance(value, datetime):
        raise TypeError(
            f"{name} debe ser datetime con zona horaria; se recibió {type(value).__name__}."
        )
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(
            f"{name} debe incluir zona horaria (AwareDatetime); se recibió {value!r}."
        )
    return value


def _resolve_one_way_rate(
    *,
    cost_model: TradingCostModel | None = None,
    one_way_total_rate: float | None = None,
) -> float:
    """Resuelve la tasa de costo de entrada sin permitir fuentes duplicadas."""
    if cost_model is not None and one_way_total_rate is not None:
        raise ValueError(
            "Especifique solo 'cost_model' o 'one_way_total_rate', no ambos a la vez."
        )
    if cost_model is not None:
        if not isinstance(cost_model, TradingCostModel):
            raise TypeError(
                f"cost_model debe ser TradingCostModel; se recibió {type(cost_model).__name__}."
            )
        rate = float(cost_model.one_way_total_rate)
    elif one_way_total_rate is not None:
        rate = _require_finite_float(one_way_total_rate, "one_way_total_rate")
    else:
        rate = 0.0

    if rate < 0.0 or rate >= 1.0:
        raise ValueError(
            f"one_way_total_rate debe estar en [0.0, 1.0); se recibió {rate}."
        )
    return rate


def _zero_result(
    *,
    method: SizingMethod,
    reason: SizingReason,
    detail: str,
    entry_price: float = 0.0,
    one_way_total_rate: float = 0.0,
    raw_fraction: float = 0.0,
    realized_annual_vol: float | None = None,
    periods_per_year: float | None = None,
    win_rate: float | None = None,
    payoff_ratio: float | None = None,
    closed_trades_used: int = 0,
    future_trades_ignored: int = 0,
    open_trades_ignored: int = 0,
) -> PositionSizingResult:
    return PositionSizingResult(
        method=method,
        target_fraction=0.0,
        raw_fraction=raw_fraction,
        target_notional=0.0,
        gross_notional=0.0,
        entry_cost=0.0,
        total_cash_required=0.0,
        quantity=0.0,
        entry_price=entry_price,
        one_way_total_rate=one_way_total_rate,
        reason=reason,
        detail=detail,
        realized_annual_vol=realized_annual_vol,
        periods_per_year=periods_per_year,
        win_rate=win_rate,
        payoff_ratio=payoff_ratio,
        closed_trades_used=closed_trades_used,
        future_trades_ignored=future_trades_ignored,
        open_trades_ignored=open_trades_ignored,
    )


def _finalize_allocation(
    *,
    method: SizingMethod,
    raw_fraction: float,
    max_fraction: float,
    available_cash: float,
    entry_price: float,
    one_way_total_rate: float,
    allow_fractional: bool,
    detail_when_sized: str,
    realized_annual_vol: float | None = None,
    periods_per_year: float | None = None,
    win_rate: float | None = None,
    payoff_ratio: float | None = None,
    closed_trades_used: int = 0,
    future_trades_ignored: int = 0,
    open_trades_ignored: int = 0,
) -> PositionSizingResult:
    """Convierte la fracción objetivo en nocional y cantidad respetando caja y costos."""
    cash = _to_finite_or_none(available_cash, "available_cash")
    if cash is None or cash <= 0.0:
        return _zero_result(
            method=method,
            reason=SizingReason.INVALID_CASH,
            detail="Caja disponible <= 0 o no finita; tamaño de posición fijado en 0.",
            entry_price=0.0,
            one_way_total_rate=one_way_total_rate,
            raw_fraction=raw_fraction,
            realized_annual_vol=realized_annual_vol,
            periods_per_year=periods_per_year,
            win_rate=win_rate,
            payoff_ratio=payoff_ratio,
            closed_trades_used=closed_trades_used,
            future_trades_ignored=future_trades_ignored,
            open_trades_ignored=open_trades_ignored,
        )

    price = _to_finite_or_none(entry_price, "entry_price")
    if price is None or price <= 0.0:
        return _zero_result(
            method=method,
            reason=SizingReason.INVALID_ENTRY_PRICE,
            detail="Precio de entrada <= 0 o no finito; tamaño de posición fijado en 0.",
            entry_price=0.0,
            one_way_total_rate=one_way_total_rate,
            raw_fraction=raw_fraction,
            realized_annual_vol=realized_annual_vol,
            periods_per_year=periods_per_year,
            win_rate=win_rate,
            payoff_ratio=payoff_ratio,
            closed_trades_used=closed_trades_used,
            future_trades_ignored=future_trades_ignored,
            open_trades_ignored=open_trades_ignored,
        )

    clamped_fraction = min(max(0.0, raw_fraction), max_fraction, 1.0)
    if not math.isfinite(clamped_fraction) or clamped_fraction <= 0.0:
        return _zero_result(
            method=method,
            reason=SizingReason.ZERO_TARGET_FRACTION,
            detail="Fracción objetivo resultante <= 0; tamaño de posición fijado en 0.",
            entry_price=price,
            one_way_total_rate=one_way_total_rate,
            raw_fraction=raw_fraction,
            realized_annual_vol=realized_annual_vol,
            periods_per_year=periods_per_year,
            win_rate=win_rate,
            payoff_ratio=payoff_ratio,
            closed_trades_used=closed_trades_used,
            future_trades_ignored=future_trades_ignored,
            open_trades_ignored=open_trades_ignored,
        )

    target_notional = cash * clamped_fraction
    unit_all_in = price * (1.0 + one_way_total_rate)
    if not math.isfinite(unit_all_in) or unit_all_in <= 0.0:
        return _zero_result(
            method=method,
            reason=SizingReason.INVALID_ENTRY_PRICE,
            detail="Costo unitario de entrada no válido; tamaño fijado en 0.",
            entry_price=price,
            one_way_total_rate=one_way_total_rate,
            raw_fraction=raw_fraction,
            realized_annual_vol=realized_annual_vol,
            periods_per_year=periods_per_year,
            win_rate=win_rate,
            payoff_ratio=payoff_ratio,
            closed_trades_used=closed_trades_used,
            future_trades_ignored=future_trades_ignored,
            open_trades_ignored=open_trades_ignored,
        )

    quantity = target_notional / unit_all_in
    if not allow_fractional:
        quantity = float(math.floor(quantity))
        if quantity <= 0.0:
            return _zero_result(
                method=method,
                reason=SizingReason.INSUFFICIENT_CASH_FOR_ONE_UNIT,
                detail=(
                    "El presupuesto asignado no alcanza para adquirir 1 unidad entera "
                    "incluyendo costos de entrada."
                ),
                entry_price=price,
                one_way_total_rate=one_way_total_rate,
                raw_fraction=raw_fraction,
                realized_annual_vol=realized_annual_vol,
                periods_per_year=periods_per_year,
                win_rate=win_rate,
                payoff_ratio=payoff_ratio,
                closed_trades_used=closed_trades_used,
                future_trades_ignored=future_trades_ignored,
                open_trades_ignored=open_trades_ignored,
            )

    # Garantía estricta en IEEE 754: nunca superar available_cash ni por 1 ULP.
    while quantity > 0.0 and (
        quantity * unit_all_in > cash
        or (quantity * price) + (quantity * price * one_way_total_rate) > cash
    ):
        quantity = math.nextafter(quantity, 0.0) if allow_fractional else max(0.0, quantity - 1.0)

    if quantity <= 0.0 or not math.isfinite(quantity):
        return _zero_result(
            method=method,
            reason=SizingReason.INSUFFICIENT_CASH_FOR_ONE_UNIT,
            detail="Caja insuficiente tras costos de entrada; tamaño fijado en 0.",
            entry_price=price,
            one_way_total_rate=one_way_total_rate,
            raw_fraction=raw_fraction,
            realized_annual_vol=realized_annual_vol,
            periods_per_year=periods_per_year,
            win_rate=win_rate,
            payoff_ratio=payoff_ratio,
            closed_trades_used=closed_trades_used,
            future_trades_ignored=future_trades_ignored,
            open_trades_ignored=open_trades_ignored,
        )

    gross_notional = quantity * price
    entry_cost = gross_notional * one_way_total_rate
    total_cash_required = gross_notional + entry_cost
    effective_fraction = min(1.0, total_cash_required / cash) if not allow_fractional else clamped_fraction

    return PositionSizingResult(
        method=method,
        target_fraction=effective_fraction,
        raw_fraction=raw_fraction,
        target_notional=target_notional,
        gross_notional=gross_notional,
        entry_cost=entry_cost,
        total_cash_required=total_cash_required,
        quantity=quantity,
        entry_price=price,
        one_way_total_rate=one_way_total_rate,
        reason=SizingReason.SIZED,
        detail=detail_when_sized,
        realized_annual_vol=realized_annual_vol,
        periods_per_year=periods_per_year,
        win_rate=win_rate,
        payoff_ratio=payoff_ratio,
        closed_trades_used=closed_trades_used,
        future_trades_ignored=future_trades_ignored,
        open_trades_ignored=open_trades_ignored,
    )


def compute_realized_volatility(
    closes: Sequence[Price],
    *,
    as_of: int | None = None,
    window: int = DEFAULT_VOL_WINDOW,
    periods_per_year: float | None = None,
    timeframe: Timeframe | None = None,
    trading_days_per_year: float | None = None,
    bars_per_day: float | None = None,
    min_realized_vol: float = DEFAULT_MIN_REALIZED_VOL,
) -> RealizedVolatilityEstimate:
    """Estima la volatilidad realizada anualizada de forma estrictamente causal.

    Toma exactamente ``window + 1`` cierres consecutivos válidos terminando en
    el índice inclusivo ``as_of`` (última barra cerrada), calcula los
    ``window`` retornos simples ``p_t / p_{t-1} - 1``, obtiene el desvío
    muestral (``ddof=1``) y anualiza multiplicando por ``sqrt(periods_per_year)``.

    Nunca asume ``252`` para marcos intradiarios: delega la resolución de
    frecuencia en :func:`app.backtest.metrics.resolve_periods_per_year`.
    """
    _require_int_at_least(window, "window", 2)
    min_vol = _require_positive_float(min_realized_vol, "min_realized_vol")
    resolved_periods = resolve_periods_per_year(
        periods_per_year=periods_per_year,
        timeframe=timeframe,
        trading_days_per_year=trading_days_per_year,
        bars_per_day=bars_per_day,
    )

    if as_of is None:
        resolved_as_of = len(closes) - 1
    else:
        if type(as_of) is not int or as_of < 0:
            raise ValueError("as_of debe ser un índice entero no negativo.")
        resolved_as_of = as_of

    required_closes = window + 1
    if len(closes) == 0 or resolved_as_of >= len(closes) or resolved_as_of + 1 < required_closes:
        return RealizedVolatilityEstimate(
            realized_period_vol=None,
            realized_annual_vol=None,
            periods_per_year=resolved_periods,
            window=window,
            as_of=resolved_as_of,
            reason=SizingReason.INSUFFICIENT_HISTORY,
            detail=(
                f"Historial insuficiente para volatilidad realizada: se requieren "
                f"{required_closes} cierres hasta as_of={resolved_as_of}."
            ),
        )

    start = resolved_as_of + 1 - required_closes
    window_prices: list[float] = []
    for raw in closes[start : resolved_as_of + 1]:
        if isinstance(raw, bool) or not isinstance(raw, (int, float, Decimal)):
            return RealizedVolatilityEstimate(
                realized_period_vol=None,
                realized_annual_vol=None,
                periods_per_year=resolved_periods,
                window=window,
                as_of=resolved_as_of,
                reason=SizingReason.INVALID_PRICE_HISTORY,
                detail="La ventana de cierres contiene huecos (None) o valores no numéricos.",
            )
        price = float(raw)
        if not math.isfinite(price) or price <= 0.0:
            return RealizedVolatilityEstimate(
                realized_period_vol=None,
                realized_annual_vol=None,
                periods_per_year=resolved_periods,
                window=window,
                as_of=resolved_as_of,
                reason=SizingReason.INVALID_PRICE_HISTORY,
                detail="La ventana de cierres contiene precios <= 0 o no finitos.",
            )
        window_prices.append(price)

    returns = [b / a - 1.0 for a, b in zip(window_prices, window_prices[1:])]
    if not all(math.isfinite(r) for r in returns):
        return RealizedVolatilityEstimate(
            realized_period_vol=None,
            realized_annual_vol=None,
            periods_per_year=resolved_periods,
            window=window,
            as_of=resolved_as_of,
            reason=SizingReason.INVALID_PRICE_HISTORY,
            detail="Los retornos simples de la ventana contienen valores no finitos.",
        )

    period_vol = stdev(returns)
    if not math.isfinite(period_vol) or period_vol <= min_vol:
        return RealizedVolatilityEstimate(
            realized_period_vol=0.0,
            realized_annual_vol=0.0,
            periods_per_year=resolved_periods,
            window=window,
            as_of=resolved_as_of,
            reason=SizingReason.ZERO_REALIZED_VOLATILITY,
            detail="Volatilidad realizada nula o degenerada en la ventana evaluada.",
        )

    annual_vol = period_vol * math.sqrt(resolved_periods)
    if not math.isfinite(annual_vol) or annual_vol <= 0.0:
        return RealizedVolatilityEstimate(
            realized_period_vol=period_vol,
            realized_annual_vol=None,
            periods_per_year=resolved_periods,
            window=window,
            as_of=resolved_as_of,
            reason=SizingReason.ZERO_REALIZED_VOLATILITY,
            detail="Volatilidad anualizada no finita o nula.",
        )

    return RealizedVolatilityEstimate(
        realized_period_vol=period_vol,
        realized_annual_vol=annual_vol,
        periods_per_year=resolved_periods,
        window=window,
        as_of=resolved_as_of,
        reason=SizingReason.SIZED,
        detail="Volatilidad realizada estimada causalmente.",
    )


def size_fixed(
    *,
    available_cash: float,
    entry_price: float,
    fixed_fraction: float = 1.0,
    max_fraction: float = 1.0,
    cost_model: TradingCostModel | None = None,
    one_way_total_rate: float | None = None,
    allow_fractional: bool = True,
) -> PositionSizingResult:
    """Dimensiona una posición con fracción fija de caja disponible sin apalancamiento."""
    frac = _require_fraction(fixed_fraction, "fixed_fraction", allow_zero=True)
    cap = _require_fraction(max_fraction, "max_fraction", allow_zero=False)
    if not isinstance(allow_fractional, bool):
        raise TypeError("allow_fractional debe ser bool.")
    rate = _resolve_one_way_rate(
        cost_model=cost_model,
        one_way_total_rate=one_way_total_rate,
    )
    return _finalize_allocation(
        method="FIXED",
        raw_fraction=frac,
        max_fraction=cap,
        available_cash=available_cash,
        entry_price=entry_price,
        one_way_total_rate=rate,
        allow_fractional=allow_fractional,
        detail_when_sized=(
            f"Posición FIXED dimensionada con fracción {min(frac, cap):.4f} "
            f"sobre caja disponible."
        ),
    )


def size_volatility_targeting(
    closes: Sequence[Price],
    *,
    available_cash: float,
    entry_price: float,
    as_of: int | None = None,
    window: int = DEFAULT_VOL_WINDOW,
    target_annual_vol: float = DEFAULT_TARGET_ANNUAL_VOL,
    periods_per_year: float | None = None,
    timeframe: Timeframe | None = None,
    trading_days_per_year: float | None = None,
    bars_per_day: float | None = None,
    cost_model: TradingCostModel | None = None,
    one_way_total_rate: float | None = None,
    max_fraction: float = 1.0,
    allow_fractional: bool = True,
    min_realized_vol: float = DEFAULT_MIN_REALIZED_VOL,
) -> PositionSizingResult:
    """Dimensiona una posición mediante Volatility Targeting estrictamente causal.

    Reutiliza :func:`app.quant.strategies.volatility_targeting` con volatilidad
    objetivo y realizada en la misma frecuencia anualizada explícita.
    """
    target_vol = _require_positive_float(target_annual_vol, "target_annual_vol")
    cap = _require_fraction(max_fraction, "max_fraction", allow_zero=False)
    if not isinstance(allow_fractional, bool):
        raise TypeError("allow_fractional debe ser bool.")
    rate = _resolve_one_way_rate(
        cost_model=cost_model,
        one_way_total_rate=one_way_total_rate,
    )

    vol_est = compute_realized_volatility(
        closes,
        as_of=as_of,
        window=window,
        periods_per_year=periods_per_year,
        timeframe=timeframe,
        trading_days_per_year=trading_days_per_year,
        bars_per_day=bars_per_day,
        min_realized_vol=min_realized_vol,
    )
    if vol_est.realized_annual_vol is None or vol_est.reason != SizingReason.SIZED:
        return _zero_result(
            method="VOLATILITY_TARGETING",
            reason=vol_est.reason,
            detail=vol_est.detail,
            entry_price=_to_finite_or_none(entry_price, "entry_price") or 0.0,
            one_way_total_rate=rate,
            raw_fraction=0.0,
            realized_annual_vol=vol_est.realized_annual_vol,
            periods_per_year=vol_est.periods_per_year,
        )

    raw_fraction = volatility_targeting(target_vol, vol_est.realized_annual_vol)
    return _finalize_allocation(
        method="VOLATILITY_TARGETING",
        raw_fraction=raw_fraction,
        max_fraction=cap,
        available_cash=available_cash,
        entry_price=entry_price,
        one_way_total_rate=rate,
        allow_fractional=allow_fractional,
        detail_when_sized=(
            f"Volatility Targeting: target_annual_vol={target_vol:.4f}, "
            f"realized_annual_vol={vol_est.realized_annual_vol:.4f}, "
            f"fracción={min(raw_fraction, cap):.4f}."
        ),
        realized_annual_vol=vol_est.realized_annual_vol,
        periods_per_year=vol_est.periods_per_year,
    )


def size_quarter_kelly(
    trades: Sequence[ClosedTradeLike],
    *,
    as_of: datetime,
    available_cash: float,
    entry_price: float,
    symbol: str | None = None,
    min_closed_trades: int = DEFAULT_MIN_CLOSED_TRADES,
    lookback_trades: int | None = None,
    cost_model: TradingCostModel | None = None,
    one_way_total_rate: float | None = None,
    max_fraction: float = 1.0,
    allow_fractional: bool = True,
) -> PositionSizingResult:
    """Dimensiona una posición mediante Quarter-Kelly estrictamente causal.

    Considera **únicamente** operaciones cerradas con
    ``trade.exit_timestamp <= as_of`` (opcionalmente filtradas por ``symbol``),
    descartando cualquier operación abierta (``exit_timestamp is None``) o
    futura (``exit_timestamp > as_of``). Reutiliza
    :func:`app.quant.strategies.quarter_kelly` sobre ``net_pnl`` neto de costos.
    """
    cutoff = _require_aware_datetime(as_of, "as_of")
    min_trades = _require_int_at_least(min_closed_trades, "min_closed_trades", 2)
    if lookback_trades is not None:
        _require_int_at_least(lookback_trades, "lookback_trades", 1)
    cap = _require_fraction(max_fraction, "max_fraction", allow_zero=False)
    if not isinstance(allow_fractional, bool):
        raise TypeError("allow_fractional debe ser bool.")
    if symbol is not None and (not isinstance(symbol, str) or not symbol.strip()):
        raise ValueError("symbol debe ser una cadena no vacía cuando se informa.")
    rate = _resolve_one_way_rate(
        cost_model=cost_model,
        one_way_total_rate=one_way_total_rate,
    )

    eligible: list[tuple[datetime, float]] = []
    future_ignored = 0
    open_ignored = 0

    for idx, trade in enumerate(trades):
        if symbol is not None and trade.symbol != symbol:
            continue

        exit_ts = trade.exit_timestamp
        if exit_ts is None:
            open_ignored += 1
            continue
        exit_ts = _require_aware_datetime(exit_ts, f"trades[{idx}].exit_timestamp")

        entry_ts = getattr(trade, "entry_timestamp", None)
        if entry_ts is not None:
            entry_ts = _require_aware_datetime(entry_ts, f"trades[{idx}].entry_timestamp")
            if exit_ts < entry_ts:
                raise ValueError(
                    f"trades[{idx}].exit_timestamp ({exit_ts.isoformat()}) es anterior a "
                    f"entry_timestamp ({entry_ts.isoformat()})."
                )

        if exit_ts > cutoff:
            future_ignored += 1
            continue

        pnl = _require_finite_float(trade.net_pnl, f"trades[{idx}].net_pnl")
        eligible.append((exit_ts, pnl))

    if lookback_trades is not None and len(eligible) > lookback_trades:
        eligible.sort(key=lambda item: item[0])
        eligible = eligible[-lookback_trades:]

    closed_used = len(eligible)
    safe_price = _to_finite_or_none(entry_price, "entry_price") or 0.0

    if closed_used < min_trades:
        return _zero_result(
            method="QUARTER_KELLY",
            reason=SizingReason.INSUFFICIENT_CLOSED_TRADES,
            detail=(
                f"Historial causal insuficiente para Quarter-Kelly: "
                f"{closed_used} operaciones cerradas previas < mínimo {min_trades}."
            ),
            entry_price=safe_price,
            one_way_total_rate=rate,
            closed_trades_used=closed_used,
            future_trades_ignored=future_ignored,
            open_trades_ignored=open_ignored,
        )

    winners = [pnl for _, pnl in eligible if pnl > 0.0]
    losers = [abs(pnl) for _, pnl in eligible if pnl < 0.0]
    win_rate = len(winners) / closed_used

    if not losers:
        return _zero_result(
            method="QUARTER_KELLY",
            reason=SizingReason.NO_OBSERVED_LOSSES,
            detail=(
                "Sin pérdidas observadas en operaciones cerradas previas: "
                "payoff_ratio no estimable, tamaño fijado en 0."
            ),
            entry_price=safe_price,
            one_way_total_rate=rate,
            win_rate=win_rate,
            payoff_ratio=None,
            closed_trades_used=closed_used,
            future_trades_ignored=future_ignored,
            open_trades_ignored=open_ignored,
        )

    if not winners:
        return _zero_result(
            method="QUARTER_KELLY",
            reason=SizingReason.NO_OBSERVED_WINS,
            detail=(
                "Sin ganancias observadas en operaciones cerradas previas: "
                "sin ventaja positiva, tamaño fijado en 0."
            ),
            entry_price=safe_price,
            one_way_total_rate=rate,
            win_rate=win_rate,
            payoff_ratio=0.0,
            closed_trades_used=closed_used,
            future_trades_ignored=future_ignored,
            open_trades_ignored=open_ignored,
        )

    payoff_ratio = fmean(winners) / fmean(losers)
    raw_fraction = quarter_kelly(win_rate, payoff_ratio)
    if raw_fraction <= 0.0:
        return _zero_result(
            method="QUARTER_KELLY",
            reason=SizingReason.NO_POSITIVE_EDGE,
            detail=(
                f"Sin ventaja positiva para Quarter-Kelly (f* <= 0 con "
                f"win_rate={win_rate:.4f}, payoff_ratio={payoff_ratio:.4f})."
            ),
            entry_price=safe_price,
            one_way_total_rate=rate,
            raw_fraction=raw_fraction,
            win_rate=win_rate,
            payoff_ratio=payoff_ratio,
            closed_trades_used=closed_used,
            future_trades_ignored=future_ignored,
            open_trades_ignored=open_ignored,
        )

    return _finalize_allocation(
        method="QUARTER_KELLY",
        raw_fraction=raw_fraction,
        max_fraction=cap,
        available_cash=available_cash,
        entry_price=entry_price,
        one_way_total_rate=rate,
        allow_fractional=allow_fractional,
        detail_when_sized=(
            f"Quarter-Kelly causal ({closed_used} trades): "
            f"win_rate={win_rate:.4f}, payoff_ratio={payoff_ratio:.4f}, "
            f"fracción={min(raw_fraction, cap):.4f}."
        ),
        win_rate=win_rate,
        payoff_ratio=payoff_ratio,
        closed_trades_used=closed_used,
        future_trades_ignored=future_ignored,
        open_trades_ignored=open_ignored,
    )


def compute_position_size(
    method: SizingMethod,
    *,
    available_cash: float,
    entry_price: float,
    cost_model: TradingCostModel | None = None,
    one_way_total_rate: float | None = None,
    config: SizingConfig | None = None,
    closes: Sequence[Price] | None = None,
    as_of_index: int | None = None,
    periods_per_year: float | None = None,
    timeframe: Timeframe | None = None,
    trading_days_per_year: float | None = None,
    bars_per_day: float | None = None,
    trades: Sequence[ClosedTradeLike] | None = None,
    as_of_timestamp: datetime | None = None,
    symbol: str | None = None,
) -> PositionSizingResult:
    """Despachador único de dimensionamiento compatible con ``BacktestConfig.sizing_method``.

    Delega según ``method`` en :func:`size_fixed`, :func:`size_volatility_targeting`
    o :func:`size_quarter_kelly` usando los parámetros explícitos de ``config``
    (o los valores por defecto de :class:`SizingConfig`).
    """
    cfg = SizingConfig() if config is None else config
    if not isinstance(cfg, SizingConfig):
        raise TypeError(f"config debe ser SizingConfig; se recibió {type(cfg).__name__}.")

    if method == "FIXED":
        return size_fixed(
            available_cash=available_cash,
            entry_price=entry_price,
            fixed_fraction=cfg.fixed_fraction,
            max_fraction=cfg.max_fraction,
            cost_model=cost_model,
            one_way_total_rate=one_way_total_rate,
            allow_fractional=cfg.allow_fractional,
        )

    if method == "VOLATILITY_TARGETING":
        if closes is None:
            raise ValueError("VOLATILITY_TARGETING requiere 'closes'.")
        return size_volatility_targeting(
            closes,
            available_cash=available_cash,
            entry_price=entry_price,
            as_of=as_of_index,
            window=cfg.vol_window,
            target_annual_vol=cfg.target_annual_vol,
            periods_per_year=periods_per_year,
            timeframe=timeframe,
            trading_days_per_year=trading_days_per_year,
            bars_per_day=bars_per_day,
            cost_model=cost_model,
            one_way_total_rate=one_way_total_rate,
            max_fraction=cfg.max_fraction,
            allow_fractional=cfg.allow_fractional,
            min_realized_vol=cfg.min_realized_vol,
        )

    if method == "QUARTER_KELLY":
        if trades is None:
            raise ValueError("QUARTER_KELLY requiere 'trades'.")
        if as_of_timestamp is None:
            raise ValueError("QUARTER_KELLY requiere 'as_of_timestamp' (AwareDatetime).")
        return size_quarter_kelly(
            trades,
            as_of=as_of_timestamp,
            available_cash=available_cash,
            entry_price=entry_price,
            symbol=symbol,
            min_closed_trades=cfg.min_closed_trades,
            lookback_trades=cfg.kelly_lookback_trades,
            cost_model=cost_model,
            one_way_total_rate=one_way_total_rate,
            max_fraction=cfg.max_fraction,
            allow_fractional=cfg.allow_fractional,
        )

    raise ValueError(
        f"sizing_method inválido: {method!r}. "
        "Valores permitidos: 'FIXED', 'VOLATILITY_TARGETING', 'QUARTER_KELLY'."
    )


def position_size(
    *,
    method: SizingMethod,
    cash: float,
    price: float,
    one_way_total_rate: float,
    closes: Sequence[Price] | None,
    closed_trades: Sequence[ClosedTradeLike | float] | None,
    target_vol: float,
    window: int,
    min_trades: int,
) -> float:
    """Fachada acordada con ``feat/backtest-integracion``: devuelve la cantidad.

    Todos los argumentos son explícitos y con nombre. Unidades:

    - ``cash``: caja disponible en moneda de la cuenta (``> 0``).
    - ``price``: precio de entrada por unidad.
    - ``one_way_total_rate``: costo de un lado en fracción decimal ``[0, 1)``
      (50 bps ida y vuelta = ``0.0025``).
    - ``closes``: cierres hasta la última barra cerrada, ordenados; solo se usan
      los últimos ``window + 1``.
    - ``target_vol``: volatilidad objetivo **por período** en decimal, con la
      misma frecuencia que ``closes`` (sin anualizar; ``0.02`` = 2 % por barra).
    - ``closed_trades``: operaciones cerradas **previas a la decisión**; cada
      una con ``net_pnl`` (neto de costos) o directamente un ``float`` de PnL.
      Las que tengan ``exit_timestamp`` ``None`` se ignoran como abiertas.
      El llamador no debe incluir operaciones posteriores a la decisión.
    - ``window``: retornos usados para la volatilidad (``>= 2``).
    - ``min_trades``: mínimo de operaciones cerradas para Quarter-Kelly.

    Devuelve cantidad fraccionaria ``>= 0.0`` con
    ``quantity * price * (1 + one_way_total_rate) <= cash``. Devuelve ``0.0``
    sin ventaja, sin datos suficientes o con caja/precio inválidos.
    ``FIXED`` usa toda la caja disponible.
    """
    if method == "FIXED":
        return size_fixed(
            available_cash=cash,
            entry_price=price,
            one_way_total_rate=one_way_total_rate,
        ).quantity

    if method == "VOLATILITY_TARGETING":
        if closes is None:
            return 0.0
        return size_volatility_targeting(
            closes,
            available_cash=cash,
            entry_price=price,
            window=window,
            target_annual_vol=target_vol,
            periods_per_year=1.0,
            one_way_total_rate=one_way_total_rate,
        ).quantity

    if method == "QUARTER_KELLY":
        cutoff = datetime(2000, 1, 1, tzinfo=timezone.utc)
        shims: list[_PnlTrade] = []
        for item in closed_trades or ():
            if isinstance(item, (int, float)) and not isinstance(item, bool):
                shims.append(_PnlTrade(float(item), cutoff))
            elif getattr(item, "exit_timestamp", cutoff) is None:
                continue
            else:
                shims.append(_PnlTrade(item.net_pnl, cutoff))
        return size_quarter_kelly(
            shims,
            as_of=cutoff,
            available_cash=cash,
            entry_price=price,
            min_closed_trades=min_trades,
            one_way_total_rate=one_way_total_rate,
        ).quantity

    raise ValueError(
        f"method inválido: {method!r}. "
        "Valores permitidos: 'FIXED', 'VOLATILITY_TARGETING', 'QUARTER_KELLY'."
    )


@dataclass(frozen=True, slots=True)
class _PnlTrade:
    net_pnl: float
    exit_timestamp: datetime
    symbol: str = ""
