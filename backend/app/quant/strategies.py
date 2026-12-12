"""Señales y fracciones de capital para simulación. Sin acceso a IOL ni a la DB.

`as_of` es el índice inclusivo de la última vela cerrada. Ver strategies.md.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from math import ceil, isfinite, log
from statistics import fmean, linear_regression, pstdev, stdev

Price = float | Decimal | None


def _finite(value: Price) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if isfinite(number) else None


def _window(series: Sequence[Price], as_of: int, size: int) -> list[float] | None:
    if type(as_of) is not int or as_of < 0:
        raise ValueError("as_of debe ser un índice entero no negativo")
    start = as_of + 1 - size
    if start < 0 or as_of >= len(series):
        return None
    prices = []
    for raw in series[start : as_of + 1]:
        price = _finite(raw)
        if price is None or price <= 0:
            return None
        prices.append(price)
    return prices


@dataclass(frozen=True, slots=True)
class MomentumRank:
    symbol: str
    score: float
    weight: float


def cross_sectional_momentum(
    top20: Mapping[str, Sequence[Price]], *, as_of: int, days: int = 60
) -> list[MomentumRank]:
    """Ordena el Top 20 histórico por retorno acumulado / volatilidad diaria."""
    if type(days) is not int or not 20 <= days <= 120:
        raise ValueError("days debe estar entre 20 y 120")
    if len(top20) > 20:
        raise ValueError("Se admite como máximo el Top 20 por volumen")
    scores = []
    for symbol, series in top20.items():
        prices = _window(series, as_of, days + 1)
        if prices is None:
            continue
        returns = [b / a - 1 for a, b in zip(prices, prices[1:])]
        if not all(map(isfinite, returns)):
            continue
        sigma = stdev(returns)
        if sigma <= 1e-12:
            continue
        score = (prices[-1] / prices[0] - 1) / sigma
        if isfinite(score):
            scores.append((symbol, score))
    scores.sort(key=lambda item: (-item[1], item[0]))
    count = ceil(len(scores) / 4)
    return [
        MomentumRank(symbol, score, 1 / count if i < count else 0.0)
        for i, (symbol, score) in enumerate(scores)
    ]


@dataclass(frozen=True, slots=True)
class MeanReversion:
    z_score: float
    hurst: float | None
    half_life: float | None

    @property
    def enter_long(self) -> bool:
        return (
            self.z_score < -2
            and self.hurst is not None
            and self.hurst < 0.45
            and self.half_life is not None
        )

    @property
    def time_stop_bars(self) -> int | None:
        """Congelar al abrir la posición simulada."""
        return ceil(self.half_life) if self.half_life is not None else None


def _hurst(prices: list[float]) -> float | None:
    """Pendiente log-log del desvío de incrementos contra el rezago."""
    lags = range(1, min(20, len(prices) // 4) + 1)
    deviations = []
    for lag in lags:
        delta = [b - a for a, b in zip(prices, prices[lag:])]
        sigma = pstdev(delta)
        if sigma <= 0:
            return None
        deviations.append(log(sigma))
    slope = linear_regression([log(lag) for lag in lags], deviations).slope
    return slope if 0 <= slope <= 1 else None


def mean_reversion(
    closes: Sequence[Price], *, as_of: int, window: int = 60
) -> MeanReversion | None:
    """Z del cierre, Hurst y semivida AR(1) estimados en una misma ventana."""
    if type(window) is not int or window < 20:
        raise ValueError("window debe ser un entero de al menos 20 barras")
    prices = _window(closes, as_of, window)
    if prices is None:
        return None
    # El cambio de escala preserva Z, H y la pendiente autorregresiva.
    scale = max(prices)
    prices = [price / scale for price in prices]
    sigma = pstdev(prices)
    if sigma <= 1e-12:
        return None
    z = (prices[-1] - fmean(prices)) / sigma
    half_life = None
    if pstdev(prices[:-1]) > 1e-12:
        phi = linear_regression(prices[:-1], prices[1:]).slope
        if 0 < phi < 1:
            half_life = -log(2) / log(phi)
    return MeanReversion(z, _hurst(prices), half_life)


def volatility_targeting(target_vol: float, realized_vol: float) -> float:
    """Fracción sin apalancamiento. Ambas volatilidades usan la misma frecuencia."""
    target, sigma = _finite(target_vol), _finite(realized_vol)
    if target is None or sigma is None or target <= 0 or sigma <= 0:
        return 0.0
    return min(1.0, target / sigma)


def quarter_kelly(win_rate: float, payoff_ratio: float) -> float:
    """Kelly largo a un cuarto, con p y ganancia media / pérdida media absoluta."""
    p, b = _finite(win_rate), _finite(payoff_ratio)
    if p is None or b is None or not 0 <= p <= 1 or b <= 0:
        return 0.0
    return max(0.0, (p - (1 - p) / b) / 4)
