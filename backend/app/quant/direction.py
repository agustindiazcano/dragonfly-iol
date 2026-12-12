"""Indicadores direccionales puros: ADX, +DI, -DI y Choppiness Index.

Este módulo opera exclusivamente con Python estándar sobre secuencias
cronológicas (de más antigua a más reciente) recibidas por parámetro, sin
dependencias de red, base de datos ni librerías externas.

Indicadores incluidos y unidades:
    - ``true_range``: rango verdadero en unidades de precio de la serie.
    - ``plus_di`` (+DI) y ``minus_di`` (-DI): en ``[0.0, 100.0]``.
    - ``adx`` (Average Directional Index): fuerza de tendencia en ``[0.0, 100.0]``.
    - ``chop_index`` (Choppiness Index): lateralidad en ``[0.0, 100.0]``
      (valores ``> 61.8`` sugieren mercado lateral; ``< 38.2`` tendencia).

Calentamiento (warm-up) y estricta causalidad:
    Cada valor en el índice ``t`` se calcula únicamente a partir de las velas
    en ``0..t`` (sin look-ahead bias). Mientras no exista historial suficiente
    se devuelve ``None``:
    - ``true_range``: primer valor válido en índice ``1`` (``2`` velas).
    - ``plus_di`` y ``minus_di``: primer valor válido en índice ``period``
      (``period + 1`` velas).
    - ``adx``: primer valor válido en índice ``2 * period - 1``
      (``2 * period`` velas).
    - ``chop_index``: primer valor válido en índice ``period``
      (``period + 1`` velas).

Manejo de valores faltantes, inválidos y rangos nulos:
    - Valores faltantes (``None`` o ``NaN`` en ``high``, ``low`` o ``close``)
      producen ``None`` en la barra afectada y reinician el estado causal de
      calentamiento hasta reunir nuevamente suficientes velas válidas seguidas.
    - Entradas inválidas (longitudes distintas, ``period`` fuera de rango,
      tipos no numéricos o booleanos, valores infinitos o ``high < low``)
      lanzan ``ValueError`` o ``TypeError``.
    - Rangos nulos (``high == low``, series planas o suma direccional nula):
      ``+DI``, ``-DI`` y ``ADX`` devuelven ``0.0`` sin división por cero;
      ``chop_index`` devuelve ``100.0`` (máxima ausencia de tendencia, evitando
      división por cero y ``log10(0)``).
"""

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
import math

DEFAULT_DIRECTION_PERIOD = 14

type NumericValue = float | Decimal
type PriceSeries = Sequence[NumericValue | None]
type _Bar = tuple[float, float, float]

__all__ = [
    "ADXSeries",
    "DEFAULT_DIRECTION_PERIOD",
    "DirectionPoint",
    "DirectionSeries",
    "compute_adx",
    "compute_choppiness_index",
    "compute_directional_indicators",
    "true_range",
    "wilder_smooth",
]


@dataclass(frozen=True, slots=True)
class ADXSeries:
    """Series temporales de ``adx``, ``plus_di`` y ``minus_di``.

    Cada lista tiene la misma longitud que las series de entrada y contiene
    ``None`` durante los períodos de calentamiento o tras velas faltantes.
    """

    adx: list[float | None]
    plus_di: list[float | None]
    minus_di: list[float | None]


@dataclass(frozen=True, slots=True)
class DirectionPoint:
    """Lectura puntual de los indicadores direccionales para una vela."""

    adx: float | None
    plus_di: float | None
    minus_di: float | None
    chop_index: float | None


@dataclass(frozen=True, slots=True)
class DirectionSeries:
    """Conjunto alineado de series de ADX, +DI, -DI y Choppiness Index."""

    adx: list[float | None]
    plus_di: list[float | None]
    minus_di: list[float | None]
    chop_index: list[float | None]

    def at(self, index: int) -> DirectionPoint:
        """Devuelve la lectura puntual correspondiente al índice indicado."""
        return DirectionPoint(
            adx=self.adx[index],
            plus_di=self.plus_di[index],
            minus_di=self.minus_di[index],
            chop_index=self.chop_index[index],
        )

    def latest(self) -> DirectionPoint | None:
        """Devuelve el último punto de la serie, o ``None`` si está vacía."""
        if not self.adx:
            return None
        return self.at(-1)


def _validate_period(period: int, *, min_period: int, name: str = "period") -> int:
    if isinstance(period, bool) or not isinstance(period, int) or period < min_period:
        raise ValueError(
            f"{name} debe ser un entero mayor o igual a {min_period}; se recibió {period!r}."
        )
    return period


def _parse_optional_number(
    value: NumericValue | None,
    *,
    field: str,
    index: int,
) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise TypeError(
            f"{field}[{index}] debe ser numérico o None; se recibió {type(value).__name__}."
        )
    numeric = float(value)
    if math.isnan(numeric):
        return None
    if not math.isfinite(numeric):
        raise ValueError(f"{field}[{index}] contiene un valor no finito ({value!r}).")
    return numeric


def _normalize_bars(
    highs: PriceSeries,
    lows: PriceSeries,
    closes: PriceSeries,
) -> list[_Bar | None]:
    length = len(highs)
    if len(lows) != length or len(closes) != length:
        raise ValueError(
            "Las series highs, lows y closes deben tener exactamente la misma longitud."
        )

    bars: list[_Bar | None] = []
    for idx, (h_raw, l_raw, c_raw) in enumerate(zip(highs, lows, closes)):
        high = _parse_optional_number(h_raw, field="highs", index=idx)
        low = _parse_optional_number(l_raw, field="lows", index=idx)
        close = _parse_optional_number(c_raw, field="closes", index=idx)

        if high is not None and low is not None and high < low:
            raise ValueError(
                f"Vela inválida en índice {idx}: high ({high}) es menor que low ({low})."
            )
        if high is None or low is None or close is None:
            bars.append(None)
        else:
            bars.append((high, low, close))

    return bars


def _clamp(value: float, lower: float, upper: float) -> float:
    return min(upper, max(lower, value))


def _true_range_from_bars(bars: list[_Bar | None]) -> list[float | None]:
    tr_values: list[float | None] = []
    prev_close: float | None = None

    for bar in bars:
        if bar is None:
            prev_close = None
            tr_values.append(None)
            continue

        high, low, close = bar
        if prev_close is None:
            prev_close = close
            tr_values.append(None)
            continue

        tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
        prev_close = close
        tr_values.append(tr)

    return tr_values


def _wilder_smooth_normalized(
    values: Sequence[float | None],
    period: int,
) -> list[float | None]:
    smoothed: list[float | None] = []
    warmup: list[float] = []
    prev_rma: float | None = None

    for val in values:
        if val is None:
            warmup.clear()
            prev_rma = None
            smoothed.append(None)
            continue

        if prev_rma is None:
            warmup.append(val)
            if len(warmup) < period:
                smoothed.append(None)
            else:
                prev_rma = math.fsum(warmup) / period
                warmup.clear()
                smoothed.append(prev_rma)
        else:
            prev_rma = ((period - 1) * prev_rma + val) / period
            smoothed.append(prev_rma)

    return smoothed


def true_range(
    highs: PriceSeries,
    lows: PriceSeries,
    closes: PriceSeries,
) -> list[float | None]:
    """Calcula el True Range (TR) cronológico para cada vela.

    Fórmula para ``t >= 1`` cuando las velas ``t - 1`` y ``t`` son válidas:
        ``TR[t] = max(high[t] - low[t], |high[t] - close[t-1]|, |low[t] - close[t-1]|)``

    Args:
        highs: Máximos cronológicos (unidades de precio).
        lows: Mínimos cronológicos (unidades de precio).
        closes: Cierres cronológicos (unidades de precio).

    Returns:
        Lista de igual longitud con ``None`` en el índice ``0`` (sin cierre
        previo), en velas con ``None``/``NaN`` y en la vela inmediatamente
        posterior a un dato faltante.

    Raises:
        ValueError: Si las longitudes difieren, hay infinitos o ``high < low``.
        TypeError: Si algún elemento no nulo no es numérico.

    Example:
        >>> true_range([10.0, 12.0, 11.5], [9.0, 10.0, 9.5], [9.5, 11.0, 10.0])
        [None, 2.5, 2.0]
    """
    bars = _normalize_bars(highs, lows, closes)
    return _true_range_from_bars(bars)


def wilder_smooth(
    values: PriceSeries,
    period: int = DEFAULT_DIRECTION_PERIOD,
) -> list[float | None]:
    """Aplica el suavizado exponencial modificado de Wilder (RMA).

    La primera salida válida tras ``period`` valores consecutivos no nulos es
    su promedio aritmético simple; las siguientes actualizan recursivamente con
    ``RMA[t] = ((period - 1) * RMA[t - 1] + values[t]) / period``.

    Args:
        values: Serie numérica cronológica (admite ``None`` o ``NaN``).
        period: Ventana de suavizado (entero ``>= 1``, por defecto ``14``).

    Returns:
        Lista alineada con ``values``. Emite ``None`` durante el calentamiento
        y reinicia la acumulación ante cualquier valor faltante (``None``/``NaN``).

    Raises:
        ValueError: Si ``period < 1`` o si existen valores infinitos.
        TypeError: Si algún elemento no nulo no es numérico.

    Example:
        >>> wilder_smooth([None, 2.0, 4.0, 6.0], period=2)
        [None, None, 3.0, 4.5]
    """
    _validate_period(period, min_period=1)
    normalized = [
        _parse_optional_number(val, field="values", index=idx)
        for idx, val in enumerate(values)
    ]
    return _wilder_smooth_normalized(normalized, period)


def _compute_adx_from_bars(
    bars: list[_Bar | None],
    tr_values: list[float | None],
    period: int,
) -> ADXSeries:
    plus_dm_values: list[float | None] = []
    minus_dm_values: list[float | None] = []
    prev_bar: _Bar | None = None

    for bar in bars:
        if bar is None:
            prev_bar = None
            plus_dm_values.append(None)
            minus_dm_values.append(None)
            continue

        if prev_bar is None:
            prev_bar = bar
            plus_dm_values.append(None)
            minus_dm_values.append(None)
            continue

        high, low, _ = bar
        prev_high, prev_low, _ = prev_bar
        up_move = high - prev_high
        down_move = prev_low - low

        plus_dm_values.append(
            up_move if (up_move > down_move and up_move > 0.0) else 0.0
        )
        minus_dm_values.append(
            down_move if (down_move > up_move and down_move > 0.0) else 0.0
        )
        prev_bar = bar

    smoothed_tr = _wilder_smooth_normalized(tr_values, period)
    smoothed_plus_dm = _wilder_smooth_normalized(plus_dm_values, period)
    smoothed_minus_dm = _wilder_smooth_normalized(minus_dm_values, period)

    plus_di: list[float | None] = []
    minus_di: list[float | None] = []
    dx_values: list[float | None] = []

    for s_tr, s_pdm, s_mdm in zip(smoothed_tr, smoothed_plus_dm, smoothed_minus_dm):
        if s_tr is None or s_pdm is None or s_mdm is None:
            plus_di.append(None)
            minus_di.append(None)
            dx_values.append(None)
            continue

        if s_tr <= 0.0:
            # Serie plana en toda la ventana suavizada: sin rango ni movimiento direccional.
            p_di = 0.0
            m_di = 0.0
        else:
            p_di = _clamp(100.0 * s_pdm / s_tr, 0.0, 100.0)
            m_di = _clamp(100.0 * s_mdm / s_tr, 0.0, 100.0)

        di_sum = p_di + m_di
        dx = (
            0.0
            if di_sum <= 0.0
            else _clamp(100.0 * abs(p_di - m_di) / di_sum, 0.0, 100.0)
        )

        plus_di.append(p_di)
        minus_di.append(m_di)
        dx_values.append(dx)

    adx = _wilder_smooth_normalized(dx_values, period)
    return ADXSeries(adx=adx, plus_di=plus_di, minus_di=minus_di)


def _compute_choppiness_from_bars(
    bars: list[_Bar | None],
    tr_values: list[float | None],
    period: int,
) -> list[float | None]:
    tr_window: deque[float] = deque(maxlen=period)
    high_window: deque[float] = deque(maxlen=period)
    low_window: deque[float] = deque(maxlen=period)
    log_period = math.log10(period)
    chop_values: list[float | None] = []

    for bar, tr in zip(bars, tr_values):
        if bar is None or tr is None:
            tr_window.clear()
            high_window.clear()
            low_window.clear()
            chop_values.append(None)
            continue

        high, low, _ = bar
        tr_window.append(tr)
        high_window.append(high)
        low_window.append(low)

        if len(tr_window) < period:
            chop_values.append(None)
            continue

        hl_range = max(high_window) - min(low_window)
        if hl_range <= 0.0:
            # Rango alto-bajo nulo (high == low en toda la ventana): lateralidad máxima.
            chop_values.append(100.0)
            continue

        sum_tr = math.fsum(tr_window)
        if sum_tr <= 0.0:
            chop_values.append(100.0)
            continue

        ratio = sum_tr / hl_range
        if ratio <= 1.0:
            chop_values.append(0.0)
            continue

        chop = 100.0 * math.log10(ratio) / log_period
        chop_values.append(_clamp(chop, 0.0, 100.0))

    return chop_values


def compute_adx(
    highs: PriceSeries,
    lows: PriceSeries,
    closes: PriceSeries,
    period: int = DEFAULT_DIRECTION_PERIOD,
) -> ADXSeries:
    """Calcula ADX, +DI y -DI mediante suavizado de Wilder (1978).

    Procedimiento causal:
        1. Calcula ``TR``, ``+DM`` y ``-DM`` desde la segunda vela válida.
        2. Aplica ``wilder_smooth(..., period)`` sobre ``TR``, ``+DM`` y ``-DM``.
        3. ``+DI = 100 * (+DM_suav / TR_suav)`` y ``-DI = 100 * (-DM_suav / TR_suav)``
           (``0.0`` si ``TR_suav <= 0``).
        4. ``DX = 100 * |+DI - -DI| / (+DI + -DI)`` (``0.0`` si ``+DI + -DI <= 0``).
        5. ``ADX = wilder_smooth(DX, period)``.

    Args:
        highs: Máximos cronológicos (unidades de precio).
        lows: Mínimos cronológicos (unidades de precio).
        closes: Cierres cronológicos (unidades de precio).
        period: Ventana de suavizado de Wilder (entero ``>= 1``, por defecto ``14``).

    Returns:
        ``ADXSeries`` con listas alineadas en ``[0.0, 100.0]``:
        ``plus_di`` y ``minus_di`` emiten su primer valor en el índice
        ``period`` (``period + 1`` velas), y ``adx`` en ``2 * period - 1``
        (``2 * period`` velas). Ante datos faltantes (``None``/``NaN``) emite
        ``None`` y reinicia el calentamiento.

    Raises:
        ValueError: Si ``period < 1``, longitudes difieren, hay infinitos o ``high < low``.
        TypeError: Si algún elemento no nulo no es numérico.

    Example:
        >>> highs = [10.0 + i for i in range(6)]
        >>> lows = [9.0 + i for i in range(6)]
        >>> closes = [10.0 + i for i in range(6)]
        >>> res = compute_adx(highs, lows, closes, period=2)
        >>> res.plus_di[:3], round(res.adx[3], 2)
        ([None, None, 100.0], 100.0)
    """
    _validate_period(period, min_period=1)
    bars = _normalize_bars(highs, lows, closes)
    tr_values = _true_range_from_bars(bars)
    return _compute_adx_from_bars(bars, tr_values, period)


def compute_choppiness_index(
    highs: PriceSeries,
    lows: PriceSeries,
    closes: PriceSeries,
    period: int = DEFAULT_DIRECTION_PERIOD,
) -> list[float | None]:
    """Calcula el Choppiness Index (CHOP) de E. W. Dreiss acotado a ``[0.0, 100.0]``.

    Fórmula sobre la ventana causal ``[t - period + 1, t]``:
        ``CHOP[t] = 100 * log10(sum(TR) / (max(high) - min(low))) / log10(period)``

    Interpretación estándar con ``period=14``:
        - ``CHOP > 61.8``: consolidación o mercado lateral (choppy).
        - ``CHOP < 38.2``: movimiento direccional sostenido (tendencia).

    Args:
        highs: Máximos cronológicos (unidades de precio).
        lows: Mínimos cronológicos (unidades de precio).
        closes: Cierres cronológicos (unidades de precio).
        period: Ventana de cálculo (entero ``>= 2``, por defecto ``14``).

    Returns:
        Lista alineada con valores en ``[0.0, 100.0]``. Emite ``None`` en los
        primeros ``period`` índices (requiere ``period + 1`` velas válidas
        consecutivas porque ``TR[0]`` carece de cierre previo) y ante cualquier
        vela faltante (``None``/``NaN``) hasta completar nuevamente ``period + 1``
        velas válidas. Si el rango ``max(high) - min(low)`` o ``sum(TR)`` es
        nulo, devuelve ``100.0`` de forma segura (sin división por cero ni
        ``log10(0)``).

    Raises:
        ValueError: Si ``period < 2``, longitudes difieren, hay infinitos o ``high < low``.
        TypeError: Si algún elemento no nulo no es numérico.

    Example:
        >>> highs = [10.0, 11.0, 12.0, 13.0]
        >>> lows = [9.0, 10.0, 11.0, 12.0]
        >>> closes = [10.0, 11.0, 12.0, 13.0]
        >>> compute_choppiness_index(highs, lows, closes, period=3)
        [None, None, None, 0.0]
    """
    _validate_period(period, min_period=2)
    bars = _normalize_bars(highs, lows, closes)
    tr_values = _true_range_from_bars(bars)
    return _compute_choppiness_from_bars(bars, tr_values, period)


def compute_directional_indicators(
    highs: PriceSeries,
    lows: PriceSeries,
    closes: PriceSeries,
    *,
    adx_period: int = DEFAULT_DIRECTION_PERIOD,
    chop_period: int = DEFAULT_DIRECTION_PERIOD,
) -> DirectionSeries:
    """Calcula ADX, +DI, -DI y Choppiness Index compartiendo validación y True Range.

    Args:
        highs: Máximos cronológicos (unidades de precio).
        lows: Mínimos cronológicos (unidades de precio).
        closes: Cierres cronológicos (unidades de precio).
        adx_period: Período de Wilder para ADX/+DI/-DI (entero ``>= 1``, defecto ``14``).
        chop_period: Ventana para Choppiness Index (entero ``>= 2``, defecto ``14``).

    Returns:
        ``DirectionSeries`` con las cuatro series alineadas de igual longitud.

    Raises:
        ValueError: Si algún período es inválido, longitudes difieren, hay
            valores infinitos o ``high < low``.
        TypeError: Si algún elemento no nulo no es numérico.

    Example:
        >>> highs = [10.0, 10.0, 10.0, 10.0]
        >>> lows = [10.0, 10.0, 10.0, 10.0]
        >>> closes = [10.0, 10.0, 10.0, 10.0]
        >>> punto = compute_directional_indicators(
        ...     highs, lows, closes, adx_period=2, chop_period=2
        ... ).latest()
        >>> (punto.adx, punto.plus_di, punto.minus_di, punto.chop_index)
        (0.0, 0.0, 0.0, 100.0)
    """
    _validate_period(adx_period, min_period=1, name="adx_period")
    _validate_period(chop_period, min_period=2, name="chop_period")
    bars = _normalize_bars(highs, lows, closes)
    tr_values = _true_range_from_bars(bars)
    adx_series = _compute_adx_from_bars(bars, tr_values, adx_period)
    chop_values = _compute_choppiness_from_bars(bars, tr_values, chop_period)
    return DirectionSeries(
        adx=adx_series.adx,
        plus_di=adx_series.plus_di,
        minus_di=adx_series.minus_di,
        chop_index=chop_values,
    )
