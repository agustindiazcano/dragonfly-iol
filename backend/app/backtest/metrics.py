"""Cálculo puro de métricas de desempeño para reportes de backtest (`BacktestReport`).

Módulo puro y determinístico (sin efectos secundarios, E/S, base de datos ni
dependencias externas fuera de Pydantic y la biblioteca estándar de Python)
correspondiente a la parte de métricas de la Tarea 16 (`PLANIFICACION.md`,
Sección 12).

Construye :class:`app.schemas.contracts.BacktestReport` a partir de una curva de
capital (:class:`app.schemas.contracts.EquityPoint`) y operaciones ya simuladas
(:class:`app.schemas.contracts.BacktestTrade`), validando el orden cronológico
de la curva sin mutar las secuencias recibidas.

Convención de unidades
----------------------
- ``net_return_pct``: **puntos porcentuales** (``15.0`` equivale a ``+15 %``).
- ``sharpe``: **ratio anualizado adimensional** calculado sobre retornos simples
  por período respecto a una tasa libre de riesgo anualizada explícita, o
  ``None`` cuando no es definible.
- ``max_drawdown_pct``: **puntos porcentuales no negativos** (``>= 0.0``, p. ej.
  una caída de ``100`` a ``85`` produce ``15.0``), estrictamente causal sobre el
  pico acumulado hasta cada observación.
- ``win_rate``: proporción en ``[0.0, 1.0]`` (``ganadores / total_trades`` con
  ``net_pnl > 0``), o ``None`` si no hubo operaciones.
- ``profit_factor``: cociente no negativo ``gross_profit / abs(gross_loss)``, o
  ``None`` si no hubo operaciones o si hubo **ausencia de pérdidas**
  (``gross_loss == 0``), ya que el contrato :class:`BacktestReport` exige
  ``FiniteFloat >= 0`` y rechaza ``inf`` / ``NaN``. Si ``gross_profit == 0`` y
  ``gross_loss < 0``, devuelve ``0.0``.
- ``total_commissions``: suma de ``trade.commission`` (``>= 0.0``) en la moneda
  de la cuenta.

Frecuencia explícita de anualización para Sharpe
------------------------------------------------
El Sharpe **nunca** asume silenciosamente ``252`` para series intradiarias. El
llamador debe especificar explícitamente ``periods_per_year`` o un ``timeframe``
válido:

- ``timeframe="1d"``: ``bars_per_day = 1``; por defecto usa
  ``trading_days_per_year = 252.0`` (``periods_per_year = 252.0`` en renta
  variable, o ``365.0`` si se pasa explícitamente para cripto 24/7).
- ``timeframe`` intradiario (``"1h"``, ``"15m"``, ``"5m"``): exige informar
  explícitamente ``trading_days_per_year`` y ``bars_per_day`` (o usar
  ``periods_per_year`` directamente), ya que la cantidad de barras diarias
  depende del mercado operado:

  ==========  ====================  ====================  ====================
  Timeframe   BCBA / BYMA (6 h)     NYSE / NASDAQ (6.5 h) Cripto 24/7 (24 h)
              252 días/año          252 días/año          365 días/año
  ==========  ====================  ====================  ====================
  ``"1d"``    ``1 × 252 = 252``     ``1 × 252 = 252``     ``1 × 365 = 365``
  ``"1h"``    ``6 × 252 = 1512``    ``6.5 × 252 = 1638``  ``24 × 365 = 8760``
  ``"15m"``   ``24 × 252 = 6048``   ``26 × 252 = 6552``   ``96 × 365 = 35040``
  ``"5m"``    ``72 × 252 = 18144``  ``78 × 252 = 19656``  ``288 × 365 = 105120``
  ==========  ====================  ====================  ====================

Ejemplo rápido
--------------
>>> from datetime import datetime, timedelta, timezone
>>> from app.schemas.contracts import BacktestTrade, EquityPoint
>>> from app.backtest.metrics import build_backtest_report
>>> tz = timezone(timedelta(hours=-3))
>>> curve = [
...     EquityPoint(timestamp=datetime(2026, 11, 2, 17, 0, tzinfo=tz), equity=10000.0),
...     EquityPoint(timestamp=datetime(2026, 11, 3, 17, 0, tzinfo=tz), equity=10200.0),
...     EquityPoint(timestamp=datetime(2026, 11, 4, 17, 0, tzinfo=tz), equity=10098.0),
... ]
>>> trades = [
...     BacktestTrade(
...         symbol="GGAL",
...         entry_timestamp=datetime(2026, 11, 2, 11, 0, tzinfo=tz),
...         exit_timestamp=datetime(2026, 11, 3, 17, 0, tzinfo=tz),
...         entry_price=100.0,
...         exit_price=102.5,
...         quantity=100.0,
...         commission=50.0,
...         net_pnl=200.0,
...     ),
...     BacktestTrade(
...         symbol="GGAL",
...         entry_timestamp=datetime(2026, 11, 4, 11, 0, tzinfo=tz),
...         exit_timestamp=datetime(2026, 11, 4, 17, 0, tzinfo=tz),
...         entry_price=102.0,
...         exit_price=101.2,
...         quantity=100.0,
...         commission=22.0,
...         net_pnl=-102.0,
...     ),
... ]
>>> report = build_backtest_report(curve, trades, timeframe="1d")
>>> round(report.net_return_pct, 4)
0.98
>>> round(report.max_drawdown_pct, 4)
1.0
>>> report.win_rate
0.5
>>> round(report.profit_factor, 4)
1.9608
>>> report.total_commissions
72.0
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
import math

from app.schemas.contracts import BacktestReport, BacktestTrade, EquityPoint, Timeframe

DEFAULT_TRADING_DAYS_PER_YEAR: float = 252.0
CRYPTO_TRADING_DAYS_PER_YEAR: float = 365.0
VALID_TIMEFRAMES: frozenset[str] = frozenset({"5m", "15m", "1h", "1d"})
INTRADAY_TIMEFRAMES: frozenset[str] = frozenset({"5m", "15m", "1h"})

# Tolerancia relativa al tamaño de los retornos para detectar varianza nula sin
# confundir ruido IEEE 754 (p. ej. retornos constantes 0.010000000000000009)
# con volatilidad real.
_RELATIVE_VARIANCE_EPS: float = 1e-12

__all__ = [
    "CRYPTO_TRADING_DAYS_PER_YEAR",
    "DEFAULT_TRADING_DAYS_PER_YEAR",
    "INTRADAY_TIMEFRAMES",
    "VALID_TIMEFRAMES",
    "build_backtest_report",
    "compute_max_drawdown_pct",
    "compute_net_return_pct",
    "compute_profit_factor",
    "compute_sharpe_ratio",
    "compute_total_commissions",
    "compute_win_rate",
    "resolve_periods_per_year",
]


def _require_finite_float(value: object, field_name: str) -> float:
    """Valida que ``value`` sea numérico real finito (no ``bool``) y retorna ``float``."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(
            f"{field_name} debe ser un número real (int o float); "
            f"se recibió {type(value).__name__}."
        )
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError(f"{field_name} debe ser finito; se recibió {value!r}.")
    return numeric


def _require_positive_float(value: object, field_name: str) -> float:
    """Valida que ``value`` sea un número real finito estrictamente positivo (``> 0``)."""
    numeric = _require_finite_float(value, field_name)
    if numeric <= 0.0:
        raise ValueError(f"{field_name} debe ser > 0; se recibió {numeric}.")
    return numeric


def _require_aware_datetime(value: object, field_name: str) -> datetime:
    """Valida que ``value`` sea un ``datetime`` con zona horaria (``AwareDatetime``)."""
    if not isinstance(value, datetime):
        raise TypeError(
            f"{field_name} debe ser datetime; se recibió {type(value).__name__}."
        )
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(
            f"{field_name} debe ser timezone-aware (AwareDatetime); "
            f"se recibió {value!r}."
        )
    return value


def _validate_equity_curve(equity_curve: Sequence[EquityPoint]) -> list[float]:
    """Valida orden cronológico no decreciente y valores finitos sin mutar la entrada."""
    equities: list[float] = []
    prev_ts: datetime | None = None

    for idx, point in enumerate(equity_curve):
        if not isinstance(point, EquityPoint):
            raise TypeError(
                f"equity_curve[{idx}] debe ser EquityPoint; "
                f"se recibió {type(point).__name__}."
            )
        ts = _require_aware_datetime(
            point.timestamp, f"equity_curve[{idx}].timestamp"
        )
        if prev_ts is not None and ts < prev_ts:
            raise ValueError(
                "equity_curve debe estar ordenada cronológicamente con timestamps "
                f"no decrecientes (índice {idx}: {ts.isoformat()} < {prev_ts.isoformat()})."
            )
        prev_ts = ts
        eq = _require_finite_float(point.equity, f"equity_curve[{idx}].equity")
        equities.append(eq)

    return equities


def _validate_trades(
    trades: Sequence[BacktestTrade],
) -> tuple[list[float], list[float]]:
    """Valida campos clave de las operaciones y extrae ``(net_pnls, commissions)``."""
    net_pnls: list[float] = []
    commissions: list[float] = []

    for idx, trade in enumerate(trades):
        if not isinstance(trade, BacktestTrade):
            raise TypeError(
                f"trades[{idx}] debe ser BacktestTrade; "
                f"se recibió {type(trade).__name__}."
            )
        entry_ts = _require_aware_datetime(
            trade.entry_timestamp, f"trades[{idx}].entry_timestamp"
        )
        exit_ts = _require_aware_datetime(
            trade.exit_timestamp, f"trades[{idx}].exit_timestamp"
        )
        if exit_ts < entry_ts:
            raise ValueError(
                f"trades[{idx}].exit_timestamp ({exit_ts.isoformat()}) no puede ser "
                f"anterior a entry_timestamp ({entry_ts.isoformat()})."
            )
        pnl = _require_finite_float(trade.net_pnl, f"trades[{idx}].net_pnl")
        commission = _require_finite_float(
            trade.commission, f"trades[{idx}].commission"
        )
        if commission < 0.0:
            raise ValueError(
                f"trades[{idx}].commission no puede ser negativa; se recibió {commission}."
            )
        net_pnls.append(pnl)
        commissions.append(commission)

    return net_pnls, commissions


def _is_effectively_constant(
    returns: Sequence[float],
    sum_sq_dev: float,
    *,
    reference_scale: float = 0.0,
) -> bool:
    """Detecta varianza nula o meramente atribuible a ruido de punto flotante."""
    if not math.isfinite(sum_sq_dev) or sum_sq_dev <= 0.0:
        return True
    if min(returns) == max(returns):
        return True
    max_abs = max(max(abs(r) for r in returns), abs(reference_scale))
    if max_abs == 0.0:
        return True
    tolerance = len(returns) * ((_RELATIVE_VARIANCE_EPS * max_abs) ** 2)
    return sum_sq_dev <= tolerance


def resolve_periods_per_year(
    *,
    periods_per_year: float | None = None,
    timeframe: Timeframe | None = None,
    trading_days_per_year: float | None = None,
    bars_per_day: float | None = None,
) -> float:
    """Resuelve el factor explícito de anualización ``periods_per_year`` para Sharpe.

    Exige frecuencia explícita y rechaza cualquier ambigüedad entre modos:

    1. **Modo directo**: pasar ``periods_per_year > 0`` sin combinarlo con
       ``timeframe``, ``trading_days_per_year`` ni ``bars_per_day``.
    2. **Modo por timeframe**:
       - Para ``timeframe="1d"``: ``bars_per_day`` equivale a ``1.0`` (si se pasa,
         debe valer ``1.0``) y ``trading_days_per_year`` toma por defecto
         ``252.0`` (o el valor explícito, p. ej. ``365.0`` en cripto).
       - Para ``timeframe`` intradiario (``"1h"``, ``"15m"``, ``"5m"``): **no**
         asume ``252`` ni una duración de rueda fija; exige explícitamente
         ``trading_days_per_year > 0`` y ``bars_per_day > 0``.

    Factores de referencia habituales (``trading_days_per_year × bars_per_day``):
        - ``"1d"``: ``252`` (BCBA/NYSE), ``365`` (Cripto 24/7).
        - ``"1h"``: ``252 × 6 = 1512`` (BCBA 6h), ``252 × 6.5 = 1638`` (NYSE 6.5h),
          ``365 × 24 = 8760`` (Cripto).
        - ``"15m"``: ``252 × 24 = 6048`` (BCBA), ``252 × 26 = 6552`` (NYSE),
          ``365 × 96 = 35040`` (Cripto).
        - ``"5m"``: ``252 × 72 = 18144`` (BCBA), ``252 × 78 = 19656`` (NYSE),
          ``365 × 288 = 105120`` (Cripto).

    Ejemplos
    --------
    >>> resolve_periods_per_year(periods_per_year=252)
    252.0
    >>> resolve_periods_per_year(timeframe="1d")
    252.0
    >>> resolve_periods_per_year(timeframe="15m", trading_days_per_year=252, bars_per_day=26)
    6552.0
    """
    if periods_per_year is not None:
        if (
            timeframe is not None
            or trading_days_per_year is not None
            or bars_per_day is not None
        ):
            raise ValueError(
                "Especifique 'periods_per_year' o 'timeframe' (con "
                "'trading_days_per_year' y 'bars_per_day'), no ambos a la vez."
            )
        return _require_positive_float(periods_per_year, "periods_per_year")

    if timeframe is None:
        raise ValueError(
            "Debe especificar una frecuencia explícita de anualización mediante "
            "'periods_per_year' o 'timeframe' (para intradiario junto a "
            "'trading_days_per_year' y 'bars_per_day')."
        )

    if timeframe not in VALID_TIMEFRAMES:
        raise ValueError(
            f"timeframe inválido: {timeframe!r}. "
            "Valores permitidos: '5m', '15m', '1h', '1d'."
        )

    if timeframe == "1d":
        if bars_per_day is not None:
            resolved_bars = _require_positive_float(bars_per_day, "bars_per_day")
            if resolved_bars != 1.0:
                raise ValueError(
                    f"Para timeframe='1d', bars_per_day debe ser 1.0; se recibió {resolved_bars}."
                )
        else:
            resolved_bars = 1.0

        resolved_days = (
            DEFAULT_TRADING_DAYS_PER_YEAR
            if trading_days_per_year is None
            else _require_positive_float(trading_days_per_year, "trading_days_per_year")
        )
        result = resolved_days * resolved_bars
        return _require_positive_float(result, "periods_per_year")

    # Timeframe intradiario ("5m", "15m", "1h"): nunca asumir 252 ni rueda implícita.
    if trading_days_per_year is None or bars_per_day is None:
        raise ValueError(
            f"Para timeframe intradiario {timeframe!r} debe informar explícitamente "
            "'trading_days_per_year' y 'bars_per_day' (o pasar 'periods_per_year' "
            "directamente). Ejemplos: BCBA 6h (1h=6, 15m=24, 5m=72), "
            "NYSE 6.5h (1h=6.5, 15m=26, 5m=78), Cripto 24h (1h=24, 15m=96, 5m=288)."
        )

    resolved_days = _require_positive_float(
        trading_days_per_year, "trading_days_per_year"
    )
    resolved_bars = _require_positive_float(bars_per_day, "bars_per_day")
    result = resolved_days * resolved_bars
    return _require_positive_float(result, "periods_per_year")


def _net_return_pct_from_equities(
    equities: Sequence[float],
    initial_capital: float | None,
) -> float:
    if initial_capital is not None:
        initial_equity = _require_positive_float(initial_capital, "initial_capital")
        if not equities:
            return 0.0
    else:
        if not equities:
            return 0.0
        initial_equity = equities[0]
        if initial_equity <= 0.0:
            raise ValueError(
                f"El capital inicial (equity_curve[0].equity) debe ser > 0; "
                f"se recibió {initial_equity}."
            )

    final_equity = equities[-1]
    net_return = ((final_equity - initial_equity) / initial_equity) * 100.0
    if not math.isfinite(net_return):
        raise ValueError("El cálculo de net_return_pct produjo un valor no finito.")
    return net_return


def _sharpe_from_equities(
    equities: Sequence[float],
    *,
    periods_per_year: float,
    risk_free_rate_annual: float,
) -> float | None:
    rf_annual = _require_finite_float(risk_free_rate_annual, "risk_free_rate_annual")
    if rf_annual <= -1.0:
        raise ValueError(
            f"risk_free_rate_annual debe ser > -1.0; se recibió {rf_annual}."
        )

    # Con < 3 puntos de equity hay menos de 2 retornos por período (desvío muestral indefinido).
    if len(equities) < 3:
        return None

    for prev_eq in equities[:-1]:
        if prev_eq <= 0.0:
            return None

    returns: list[float] = []
    for idx in range(1, len(equities)):
        prev_eq = equities[idx - 1]
        curr_eq = equities[idx]
        ret = (curr_eq - prev_eq) / prev_eq
        if not math.isfinite(ret):
            return None
        returns.append(ret)

    rf_period = (1.0 + rf_annual) ** (1.0 / periods_per_year) - 1.0
    if not math.isfinite(rf_period):
        raise ValueError("La tasa libre de riesgo por período resultó no finita.")

    excess_returns = [ret - rf_period for ret in returns]
    n = len(excess_returns)
    mean_excess = math.fsum(excess_returns) / n
    sum_sq_dev = math.fsum((x - mean_excess) ** 2 for x in excess_returns)

    if _is_effectively_constant(returns, sum_sq_dev, reference_scale=rf_period):
        return None

    std_excess = math.sqrt(sum_sq_dev / (n - 1))
    if not math.isfinite(std_excess) or std_excess <= 0.0:
        return None

    sharpe = (mean_excess / std_excess) * math.sqrt(periods_per_year)
    return sharpe if math.isfinite(sharpe) else None


def _max_drawdown_pct_from_equities(
    equities: Sequence[float],
    initial_capital: float | None,
) -> float:
    if initial_capital is not None:
        peak = _require_positive_float(initial_capital, "initial_capital")
        if not equities:
            return 0.0
    else:
        if not equities:
            return 0.0
        peak = equities[0]
        if peak <= 0.0:
            raise ValueError(
                f"El capital inicial (equity_curve[0].equity) debe ser > 0 para "
                f"calcular max_drawdown_pct; se recibió {peak}."
            )

    max_drawdown = 0.0
    for eq in equities:
        if eq > peak:
            peak = eq
        drawdown = ((peak - eq) / peak) * 100.0
        if not math.isfinite(drawdown):
            raise ValueError("El cálculo de max_drawdown_pct produjo un valor no finito.")
        if drawdown > max_drawdown:
            max_drawdown = drawdown

    return max(0.0, max_drawdown)


def _win_rate_from_pnls(net_pnls: Sequence[float]) -> float | None:
    if not net_pnls:
        return None
    winners = sum(1 for pnl in net_pnls if pnl > 0.0)
    return winners / len(net_pnls)


def _profit_factor_from_pnls(net_pnls: Sequence[float]) -> float | None:
    if not net_pnls:
        return None
    gross_profit = math.fsum(pnl for pnl in net_pnls if pnl > 0.0)
    gross_loss_signed = math.fsum(pnl for pnl in net_pnls if pnl < 0.0)
    abs_loss = abs(gross_loss_signed)

    # Sin pérdidas (gross_loss == 0): el cociente sería infinito o 0/0.
    # BacktestReport.profit_factor es NonNegative | None (FiniteFloat >= 0),
    # por lo que inf es inválido en Pydantic y corresponde devolver None.
    if abs_loss == 0.0:
        return None

    if gross_profit == 0.0:
        return 0.0

    profit_factor = gross_profit / abs_loss
    return profit_factor if math.isfinite(profit_factor) else None


def _total_commissions_from_list(commissions: Sequence[float]) -> float:
    total = math.fsum(commissions) if commissions else 0.0
    if not math.isfinite(total) or total < 0.0:
        raise ValueError(
            f"total_commissions debe ser finito y >= 0; se obtuvo {total}."
        )
    return total


def compute_net_return_pct(
    equity_curve: Sequence[EquityPoint],
    *,
    initial_capital: float | None = None,
) -> float:
    """Calcula el retorno neto total de la curva de capital en puntos porcentuales.

    Fórmula:
        ``((final_equity - initial_equity) / initial_equity) * 100.0``

    Entradas:
        equity_curve: Secuencia cronológica (timestamps ``AwareDatetime`` no
            decrecientes) de puntos de capital. No se modifica.
        initial_capital: Capital inicial explícito (``> 0``). Si es ``None``,
            se usa ``equity_curve[0].equity``.

    Salidas y unidades:
        Retorno neto en **puntos porcentuales** (p. ej. ``12.5`` representa
        ``+12.5 %``).

    Casos borde:
        - Curva vacía (``[]``): devuelve ``0.0`` (si se pasa ``initial_capital``,
          se valida que sea finito y ``> 0``).
        - ``initial_equity <= 0``: lanza ``ValueError``.

    Ejemplo:
        >>> from datetime import datetime, timezone
        >>> from app.schemas.contracts import EquityPoint
        >>> curve = [
        ...     EquityPoint(timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc), equity=100.0),
        ...     EquityPoint(timestamp=datetime(2026, 1, 2, tzinfo=timezone.utc), equity=115.0),
        ... ]
        >>> compute_net_return_pct(curve)
        15.0
    """
    equities = _validate_equity_curve(equity_curve)
    return _net_return_pct_from_equities(equities, initial_capital)


def compute_sharpe_ratio(
    equity_curve: Sequence[EquityPoint],
    *,
    periods_per_year: float | None = None,
    timeframe: Timeframe | None = None,
    trading_days_per_year: float | None = None,
    bars_per_day: float | None = None,
    risk_free_rate_annual: float = 0.0,
) -> float | None:
    """Calcula el ratio de Sharpe anualizado con frecuencia explícita.

    Asume que los puntos consecutivos de ``equity_curve`` corresponden a
    intervalos regulares coherentes con la frecuencia informada. Para cada
    transición ``t`` calcula el retorno simple ``r_t = (E_t - E_{t-1}) / E_{t-1}``
    y descuenta la tasa libre de riesgo por período
    ``rf_p = (1 + risk_free_rate_annual) ** (1 / periods_per_year) - 1``:

        ``Sharpe = (media(r_t - rf_p) / desvio_muestral(r_t - rf_p)) * sqrt(periods_per_year)``

    donde el desvío muestral usa ``N - 1`` grados de libertad (``ddof=1``).

    Entradas:
        equity_curve: Secuencia cronológica de ``EquityPoint`` (timestamps
            ``AwareDatetime`` no decrecientes). No se modifica.
        periods_per_year: Cantidad explícita de períodos por año (``> 0``).
            Mutuamente excluyente con ``timeframe``, ``trading_days_per_year`` y
            ``bars_per_day``.
        timeframe: Marco temporal (``"5m"``, ``"15m"``, ``"1h"``, ``"1d"``).
            Para ``"1d"`` usa ``bars_per_day=1`` y ``trading_days_per_year=252``
            por defecto; para marcos intradiarios requiere informar
            explícitamente ``trading_days_per_year`` y ``bars_per_day``.
        trading_days_per_year: Días operativos anuales (p. ej. ``252`` o ``365``).
        bars_per_day: Barras por día de mercado (p. ej. ``6``, ``24``, ``72``
            en BCBA; ``6.5``, ``26``, ``78`` en NYSE; ``24``, ``96``, ``288``
            en cripto 24/7).
        risk_free_rate_annual: Tasa libre de riesgo anual en fracción decimal
            (default ``0.0``; p. ej. ``0.05`` equivale a 5 % anual).

    Salidas y bordes:
        ``float`` finito o ``None`` si:
        - Hay menos de 2 retornos válidos (``len(equity_curve) < 3``).
        - Algún capital previo (``equity_curve[:-1]``) es ``<= 0``.
        - La varianza / desvío estándar de los retornos es ``0`` (curva plana o
          retornos constantes dentro de la tolerancia numérica).

    Ejemplo:
        >>> from datetime import datetime, timezone
        >>> from app.schemas.contracts import EquityPoint
        >>> curve = [
        ...     EquityPoint(timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc), equity=100.0),
        ...     EquityPoint(timestamp=datetime(2026, 1, 2, tzinfo=timezone.utc), equity=102.0),
        ...     EquityPoint(timestamp=datetime(2026, 1, 3, tzinfo=timezone.utc), equity=103.02),
        ... ]
        >>> round(compute_sharpe_ratio(curve, timeframe="1d"), 4)
        33.6749
    """
    resolved_periods = resolve_periods_per_year(
        periods_per_year=periods_per_year,
        timeframe=timeframe,
        trading_days_per_year=trading_days_per_year,
        bars_per_day=bars_per_day,
    )
    equities = _validate_equity_curve(equity_curve)
    return _sharpe_from_equities(
        equities,
        periods_per_year=resolved_periods,
        risk_free_rate_annual=risk_free_rate_annual,
    )


def compute_max_drawdown_pct(
    equity_curve: Sequence[EquityPoint],
    *,
    initial_capital: float | None = None,
) -> float:
    """Calcula el Maximum Drawdown porcentual en puntos porcentuales no negativos.

    Métrica estrictamente causal: en cada punto ``t`` actualiza el pico histórico
    ``peak_t = max(peak_{t-1}, equity_t)`` (sin mirar valores futuros) y evalúa
    la caída ``((peak_t - equity_t) / peak_t) * 100.0``.

    Entradas:
        equity_curve: Secuencia cronológica de ``EquityPoint``. No se modifica.
        initial_capital: Capital inicial opcional (``> 0``) que establece el
            pico inicial previo a ``equity_curve[0]``. Si es ``None``, el pico
            arranca en ``equity_curve[0].equity``.

    Salidas y bordes:
        Valor no negativo (``>= 0.0``) en **puntos porcentuales** (p. ej. caída
        de ``100`` a ``85`` -> ``15.0``). Devuelve ``0.0`` para curva vacía o
        monótona no decreciente.

    Ejemplo:
        >>> from datetime import datetime, timezone
        >>> from app.schemas.contracts import EquityPoint
        >>> curve = [
        ...     EquityPoint(timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc), equity=100.0),
        ...     EquityPoint(timestamp=datetime(2026, 1, 2, tzinfo=timezone.utc), equity=85.0),
        ...     EquityPoint(timestamp=datetime(2026, 1, 3, tzinfo=timezone.utc), equity=95.0),
        ... ]
        >>> compute_max_drawdown_pct(curve)
        15.0
    """
    equities = _validate_equity_curve(equity_curve)
    return _max_drawdown_pct_from_equities(equities, initial_capital)


def compute_win_rate(trades: Sequence[BacktestTrade]) -> float | None:
    """Calcula la tasa de acierto (``win_rate``) en ``[0.0, 1.0]``.

    Cuenta únicamente operaciones estrictamente ganadoras (``net_pnl > 0.0``);
    las operaciones en punto de equilibrio (``net_pnl == 0.0``) forman parte del
    denominador ``len(trades)`` pero no suman como ganadoras.

    Salidas y bordes:
        ``Ratio`` en ``[0.0, 1.0]``, o ``None`` si ``trades`` está vacío.

    Ejemplo:
        >>> from datetime import datetime, timezone
        >>> from app.schemas.contracts import BacktestTrade
        >>> ts = datetime(2026, 1, 1, tzinfo=timezone.utc)
        >>> t1 = BacktestTrade(
        ...     symbol="DEMO", entry_timestamp=ts, exit_timestamp=ts,
        ...     entry_price=10.0, exit_price=11.0, quantity=1.0, commission=0.0, net_pnl=1.0,
        ... )
        >>> t2 = BacktestTrade(
        ...     symbol="DEMO", entry_timestamp=ts, exit_timestamp=ts,
        ...     entry_price=10.0, exit_price=9.5, quantity=1.0, commission=0.0, net_pnl=-0.5,
        ... )
        >>> compute_win_rate([t1, t2])
        0.5
    """
    net_pnls, _ = _validate_trades(trades)
    return _win_rate_from_pnls(net_pnls)


def compute_profit_factor(trades: Sequence[BacktestTrade]) -> float | None:
    """Calcula el Profit Factor ``gross_profit / abs(gross_loss)``.

    Entradas:
        trades: Secuencia de operaciones cerradas (:class:`BacktestTrade`).

    Fórmula:
        - ``gross_profit = sum(t.net_pnl for t in trades if t.net_pnl > 0)``
        - ``gross_loss = sum(t.net_pnl for t in trades if t.net_pnl < 0)``
        - ``profit_factor = gross_profit / abs(gross_loss)``

    Salidas y bordes:
        - Si ``trades`` está vacío -> ``None``.
        - Si hay **ausencia de pérdidas** (``gross_loss == 0``): devuelve
          ``None`` porque el resultado matemático sería infinito o ``0/0``, y
          ``BacktestReport.profit_factor`` es ``NonNegative | None``
          (``FiniteFloat >= 0``), por lo que ``inf`` no es aceptado por Pydantic.
        - Si ``gross_profit == 0`` y ``gross_loss < 0`` -> ``0.0``.

    Ejemplo:
        >>> from datetime import datetime, timezone
        >>> from app.schemas.contracts import BacktestTrade
        >>> ts = datetime(2026, 1, 1, tzinfo=timezone.utc)
        >>> win = BacktestTrade(
        ...     symbol="DEMO", entry_timestamp=ts, exit_timestamp=ts,
        ...     entry_price=10.0, exit_price=12.0, quantity=1.0, commission=0.0, net_pnl=90.0,
        ... )
        >>> loss = BacktestTrade(
        ...     symbol="DEMO", entry_timestamp=ts, exit_timestamp=ts,
        ...     entry_price=10.0, exit_price=9.0, quantity=1.0, commission=0.0, net_pnl=-60.0,
        ... )
        >>> compute_profit_factor([win, loss])
        1.5
        >>> compute_profit_factor([win]) is None
        True
        >>> compute_profit_factor([loss])
        0.0
    """
    net_pnls, _ = _validate_trades(trades)
    return _profit_factor_from_pnls(net_pnls)


def compute_total_commissions(trades: Sequence[BacktestTrade]) -> float:
    """Calcula la suma total de comisiones abonadas en las operaciones (``>= 0.0``).

    Devuelve ``0.0`` si ``trades`` está vacío. No modifica la secuencia de entrada.
    """
    _, commissions = _validate_trades(trades)
    return _total_commissions_from_list(commissions)


def build_backtest_report(
    equity_curve: Sequence[EquityPoint],
    trades: Sequence[BacktestTrade],
    *,
    initial_capital: float | None = None,
    periods_per_year: float | None = None,
    timeframe: Timeframe | None = None,
    trading_days_per_year: float | None = None,
    bars_per_day: float | None = None,
    risk_free_rate_annual: float = 0.0,
) -> BacktestReport:
    """Construye un :class:`BacktestReport` completo y validado por Pydantic.

    Calcula todas las métricas de resumen del backtest a partir de la curva de
    capital y las operaciones simuladas, validando orden cronológico de la
    curva y frecuencia explícita de anualización para el Sharpe sin mutar las
    secuencias recibidas.

    Entradas:
        equity_curve: Curva de capital cronológica (timestamps
            ``AwareDatetime`` no decrecientes).
        trades: Operaciones simuladas cerradas.
        initial_capital: Capital inicial opcional (``> 0``) para
            ``net_return_pct`` y pico inicial de ``max_drawdown_pct``. Si es
            ``None``, se toma ``equity_curve[0].equity`` cuando existe curva.
        periods_per_year: Frecuencia explícita de anualización del Sharpe.
        timeframe: Marco temporal (``"5m"``, ``"15m"``, ``"1h"``, ``"1d"``).
            Para ``"1d"`` asume 1 barra/día y 252 días/año por defecto; para
            intradiario exige informar ``trading_days_per_year`` y
            ``bars_per_day``.
        trading_days_per_year: Días operativos anuales (ej. ``252`` o ``365``).
        bars_per_day: Barras por día de sesión para marcos intradiarios.
        risk_free_rate_annual: Tasa libre de riesgo anual en fracción decimal
            (default ``0.0``).

    Devuelve:
        Instancia validada de :class:`app.schemas.contracts.BacktestReport` con
        copias superficiales de ``equity_curve`` y ``trades`` en listas nuevas.
    """
    resolved_periods = resolve_periods_per_year(
        periods_per_year=periods_per_year,
        timeframe=timeframe,
        trading_days_per_year=trading_days_per_year,
        bars_per_day=bars_per_day,
    )
    equities = _validate_equity_curve(equity_curve)
    net_pnls, commissions = _validate_trades(trades)

    return BacktestReport(
        equity_curve=list(equity_curve),
        net_return_pct=_net_return_pct_from_equities(equities, initial_capital),
        sharpe=_sharpe_from_equities(
            equities,
            periods_per_year=resolved_periods,
            risk_free_rate_annual=risk_free_rate_annual,
        ),
        max_drawdown_pct=_max_drawdown_pct_from_equities(equities, initial_capital),
        win_rate=_win_rate_from_pnls(net_pnls),
        profit_factor=_profit_factor_from_pnls(net_pnls),
        total_commissions=_total_commissions_from_list(commissions),
        trades=list(trades),
    )
