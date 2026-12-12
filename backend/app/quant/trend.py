"""Indicadores de tendencia y volatilidad sobre series cronológicas de cierres.

Módulo puro en Python estándar (sin dependencias externas, I/O ni estado global)
para calcular indicadores técnicos de forma estrictamente causal (sin look-ahead bias):

- **MACD** (Moving Average Convergence Divergence): ``EMA(12) - EMA(26)``.
- **DEA** (línea de señal): ``EMA(9)`` aplicada sobre la serie del MACD.
- **Histograma MACD**: ``MACD - DEA``.
- **Bandas de Bollinger**: media móvil simple (``SMA(20)``) y bandas superior/inferior
  a ``±2.0`` desvíos estándar.
- **BBW** (*Bollinger Band Width*): ancho porcentual del canal de Bollinger,
  ``((bb_upper - bb_lower) / bb_mid) * 100.0``.

Convenciones generales
----------------------
- **Orden cronológico**: las series de entrada deben ir de la observación más antigua
  a la más reciente. Cada punto de salida en el índice ``t`` depende únicamente de
  observaciones en ``0..t``.
- **Unidades**:
  - ``macd``, ``dea``, ``macd_hist``, ``bb_mid``, ``bb_upper`` y ``bb_lower`` se
    expresan en las mismas unidades que los precios de cierre recibidos (por ejemplo,
    ARS o USD).
  - ``bb_width`` (BBW) se expresa en **puntos porcentuales (%)** respecto de la banda
    media (por ejemplo, ``6.03`` representa ``6.03 %``), compatible con los umbrales de
    viabilidad por comisiones del plan. Si ``bb_mid <= 0``, ``bb_width`` es ``None``.
- **Calentamiento (warmup)**: mientras no existan suficientes observaciones válidas
  consecutivas para completar la ventana, las funciones devuelven ``None`` en los campos
  correspondientes:
  - ``EMA(n)``: ``None`` en las primeras ``n - 1`` barras válidas; primer valor en la
    barra ``n`` (semilla igual a la ``SMA(n)`` inicial).
  - ``MACD(12, 26, 9)``: ``macd`` desde la barra 26 (25 barras ``None``); ``dea`` y
    ``macd_hist`` desde la barra 34 (33 barras ``None``).
  - ``Bollinger(20, 2.0)`` y ``BBW``: ``None`` en las primeras 19 barras; primer valor
    en la barra 20.
- **Valores faltantes o inválidos**: ``None``, ``bool``, valores no numéricos, ``NaN``,
  ``+inf`` y ``-inf`` se consideran inválidos. En ese índice la salida es ``None`` y se
  reinicia el estado/ventana de calentamiento hasta reunir nuevamente la cantidad
  requerida de cierres válidos consecutivos, sin interpolar ni mirar barras futuras.
"""

from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
import math
from numbers import Real

MACD_FAST_PERIOD: int = 12
MACD_SLOW_PERIOD: int = 26
MACD_SIGNAL_PERIOD: int = 9
BOLLINGER_PERIOD: int = 20
BOLLINGER_NUM_STD: float = 2.0

CloseValue = float | int | Decimal | None


@dataclass(frozen=True, slots=True)
class MACDPoint:
    """Lectura puntual de MACD, DEA e histograma para una barra.

    Atributos:
        macd: Diferencia ``EMA(rápida) - EMA(lenta)`` en unidades del cierre, o
            ``None`` durante el calentamiento o ante datos inválidos.
        dea: Línea de señal ``EMA(señal, macd)`` en unidades del cierre, o ``None``
            durante el calentamiento o ante datos inválidos.
        macd_hist: Histograma ``macd - dea`` en unidades del cierre, o ``None`` durante
            el calentamiento o ante datos inválidos.
    """

    macd: float | None
    dea: float | None
    macd_hist: float | None


@dataclass(frozen=True, slots=True)
class BollingerPoint:
    """Lectura puntual de las bandas de Bollinger y su ancho porcentual (BBW).

    Atributos:
        bb_upper: Banda superior (``bb_mid + num_std * desvío``) en unidades del cierre,
            o ``None`` si falta historial válido.
        bb_mid: Banda media (``SMA(period)``) en unidades del cierre, o ``None`` si
            falta historial válido.
        bb_lower: Banda inferior (``bb_mid - num_std * desvío``) en unidades del cierre,
            o ``None`` si falta historial válido.
        bb_width: Ancho porcentual del canal ``((bb_upper - bb_lower) / bb_mid) * 100``
            en puntos porcentuales (``%``), o ``None`` si falta historial o si
            ``bb_mid <= 0``.
    """

    bb_upper: float | None
    bb_mid: float | None
    bb_lower: float | None
    bb_width: float | None


@dataclass(frozen=True, slots=True)
class TrendPoint:
    """Lectura combinada de tendencia (MACD) y volatilidad (Bollinger/BBW) por barra.

    Atributos:
        macd: Valor de MACD en unidades del cierre, o ``None``.
        dea: Línea de señal DEA en unidades del cierre, o ``None``.
        macd_hist: Histograma ``macd - dea`` en unidades del cierre, o ``None``.
        bb_upper: Banda superior de Bollinger en unidades del cierre, o ``None``.
        bb_mid: Banda media de Bollinger en unidades del cierre, o ``None``.
        bb_lower: Banda inferior de Bollinger en unidades del cierre, o ``None``.
        bb_width: Ancho porcentual BBW en puntos porcentuales (``%``), o ``None``.
    """

    macd: float | None
    dea: float | None
    macd_hist: float | None
    bb_upper: float | None
    bb_mid: float | None
    bb_lower: float | None
    bb_width: float | None


def _validate_positive_int(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} debe ser un entero >= 1; se recibió {value!r}.")
    return value


def _validate_macd_params(
    fast_period: int,
    slow_period: int,
    signal_period: int,
) -> tuple[int, int, int]:
    fast = _validate_positive_int(fast_period, "fast_period")
    slow = _validate_positive_int(slow_period, "slow_period")
    signal = _validate_positive_int(signal_period, "signal_period")
    if fast >= slow:
        raise ValueError(
            f"fast_period ({fast}) debe ser estrictamente menor que slow_period ({slow})."
        )
    return fast, slow, signal


def _validate_bollinger_params(
    period: int,
    num_std: float,
    ddof: int,
) -> tuple[int, float, int]:
    validated_period = _validate_positive_int(period, "period")
    if isinstance(num_std, bool) or not isinstance(num_std, (Real, Decimal)):
        raise ValueError(f"num_std debe ser un número finito > 0; se recibió {num_std!r}.")
    validated_std = float(num_std)
    if not math.isfinite(validated_std) or validated_std <= 0.0:
        raise ValueError(f"num_std debe ser un número finito > 0; se recibió {num_std!r}.")
    if isinstance(ddof, bool) or not isinstance(ddof, int) or not (0 <= ddof < validated_period):
        raise ValueError(
            f"ddof debe ser un entero entre 0 y period - 1 ({validated_period - 1}); "
            f"se recibió {ddof!r}."
        )
    return validated_period, validated_std, ddof


def _coerce_finite_float(value: object) -> float | None:
    """Convierte un valor numérico real a ``float`` finito; devuelve ``None`` si es inválido."""
    if value is None or isinstance(value, bool):
        return None
    if not isinstance(value, (Real, Decimal)):
        return None
    try:
        numeric = float(value)
    except (OverflowError, ValueError):
        return None
    return numeric if math.isfinite(numeric) else None


def _safe_mean(values: Sequence[float]) -> float:
    """Calcula la media aritmética evitando cancelación y desbordamiento intermedio."""
    count = len(values)
    if min(values) == max(values):
        return values[0]
    try:
        return math.fsum(values) / count
    except OverflowError:
        return math.fsum(x / count for x in values)


def _safe_std(values: Sequence[float], mean: float, ddof: int) -> float | None:
    """Calcula el desvío estándar con precisión numérica y resguardo ante desbordamientos."""
    if min(values) == max(values):
        return 0.0
    denom = len(values) - ddof
    try:
        variance = math.fsum((x - mean) ** 2 for x in values) / denom
        std = math.sqrt(max(0.0, variance))
        return std if math.isfinite(std) else None
    except OverflowError:
        # Si (x - mean)**2 desborda, reescalamos por la desviación máxima para evitar inf.
        deviations = [abs(x - mean) for x in values]
        scale = max(deviations)
        if not math.isfinite(scale) or scale == 0.0:
            return 0.0 if scale == 0.0 else None
        scaled_var = math.fsum((d / scale) ** 2 for d in deviations) / denom
        std = scale * math.sqrt(max(0.0, scaled_var))
        return std if math.isfinite(std) else None


def compute_ema(
    values: Iterable[CloseValue],
    period: int,
) -> list[float | None]:
    """Calcula la media móvil exponencial (EMA) de forma estrictamente causal.

    Fórmula:
        - Factor de suavizado: ``alpha = 2 / (period + 1)``.
        - Semilla inicial al completar ``period`` valores válidos consecutivos:
          ``EMA[t0] = SMA(period)``.
        - Paso recursivo posterior: ``EMA[t] = alpha * x[t] + (1 - alpha) * EMA[t - 1]``.

    Args:
        values: Serie cronológica (de más antigua a más reciente) de valores numéricos.
            Puede contener ``None``, ``NaN`` o infinitos.
        period: Ventana entera de la EMA (``>= 1``).

    Returns:
        Lista alineada 1 a 1 con ``values``. Devuelve ``None`` en las primeras
        ``period - 1`` barras válidas (calentamiento) y en cualquier índice inválido.
        Un valor faltante/inválido reinicia el calentamiento hasta reunir nuevamente
        ``period`` valores válidos consecutivos.

    Raises:
        ValueError: Si ``period < 1`` o no es un entero válido.

    Ejemplo:
        >>> compute_ema([10.0, 11.0, 12.0, 13.0], period=3)
        [None, None, 11.0, 12.0]
    """
    validated_period = _validate_positive_int(period, "period")
    alpha = 2.0 / (validated_period + 1)
    one_minus_alpha = 1.0 - alpha

    result: list[float | None] = []
    seed_buffer: list[float] = []
    ema: float | None = None

    for raw in values:
        numeric = _coerce_finite_float(raw)
        if numeric is None:
            seed_buffer.clear()
            ema = None
            result.append(None)
            continue

        if ema is None:
            seed_buffer.append(numeric)
            if len(seed_buffer) < validated_period:
                result.append(None)
                continue
            ema = _safe_mean(seed_buffer)
            seed_buffer.clear()
        elif numeric != ema:
            ema = alpha * numeric + one_minus_alpha * ema

        if not math.isfinite(ema):
            seed_buffer.clear()
            ema = None
            result.append(None)
            continue

        result.append(ema)

    return result


def compute_macd(
    closes: Iterable[CloseValue],
    fast_period: int = MACD_FAST_PERIOD,
    slow_period: int = MACD_SLOW_PERIOD,
    signal_period: int = MACD_SIGNAL_PERIOD,
) -> list[MACDPoint]:
    """Calcula MACD, línea de señal DEA e histograma sobre una serie de cierres.

    Fórmulas (según ``PLANIFICACION.md``):
        - ``MACD = EMA(fast_period) - EMA(slow_period)`` (default: ``EMA12 - EMA26``)
        - ``DEA = EMA(signal_period, MACD)`` (default: ``EMA9(MACD)``)
        - ``Histograma = MACD - DEA``

    Args:
        closes: Serie cronológica de precios de cierre (de más antiguo a más reciente).
            Valores ``None``, ``NaN``, no finitos, ``bool`` o no numéricos se tratan
            como faltantes.
        fast_period: Ventana de la EMA rápida (por defecto ``12``).
        slow_period: Ventana de la EMA lenta (por defecto ``26``, debe cumplir
            ``fast_period < slow_period``).
        signal_period: Ventana de la EMA de señal DEA sobre el MACD (por defecto ``9``).

    Returns:
        Lista de ``MACDPoint`` alineada 1 a 1 con ``closes``, en las mismas unidades que
        el precio de cierre:
        - ``macd`` es ``None`` durante las primeras ``slow_period - 1`` barras
          (25 barras con los valores por defecto; primer valor en la barra 26).
        - ``dea`` y ``macd_hist`` son ``None`` durante las primeras
          ``slow_period + signal_period - 2`` barras (33 barras con los valores por
          defecto; primer valor en la barra 34).
        - Ante cualquier cierre faltante o inválido se devuelve ``None`` en los tres
          campos y se reinicia el calentamiento hasta volver a acumular cierres válidos
          consecutivos.

    Raises:
        ValueError: Si alguna ventana es menor a 1 o si ``fast_period >= slow_period``.

    Ejemplo:
        >>> serie = [100.0 + i for i in range(35)]
        >>> pts = compute_macd(serie)
        >>> len(pts)
        35
        >>> pts[24]
        MACDPoint(macd=None, dea=None, macd_hist=None)
        >>> pts[25].macd is not None and pts[25].dea is None
        True
        >>> pts[33].dea is not None and pts[33].macd_hist is not None
        True
    """
    fast, slow, signal = _validate_macd_params(fast_period, slow_period, signal_period)
    closes_list = list(closes)

    ema_fast = compute_ema(closes_list, fast)
    ema_slow = compute_ema(closes_list, slow)

    macd_series: list[float | None] = []
    for f_val, s_val in zip(ema_fast, ema_slow):
        if f_val is None or s_val is None:
            macd_series.append(None)
            continue
        diff = f_val - s_val
        macd_series.append(diff if math.isfinite(diff) else None)

    dea_series = compute_ema(macd_series, signal)

    points: list[MACDPoint] = []
    for macd_val, dea_val in zip(macd_series, dea_series):
        if macd_val is None:
            points.append(MACDPoint(macd=None, dea=None, macd_hist=None))
            continue
        if dea_val is None:
            points.append(MACDPoint(macd=macd_val, dea=None, macd_hist=None))
            continue
        hist_val = macd_val - dea_val
        if not math.isfinite(hist_val):
            points.append(MACDPoint(macd=macd_val, dea=dea_val, macd_hist=None))
            continue
        points.append(MACDPoint(macd=macd_val, dea=dea_val, macd_hist=hist_val))

    return points


def compute_bollinger(
    closes: Iterable[CloseValue],
    period: int = BOLLINGER_PERIOD,
    num_std: float = BOLLINGER_NUM_STD,
    ddof: int = 0,
) -> list[BollingerPoint]:
    """Calcula Bandas de Bollinger (media, superior, inferior) y BBW sobre cierres.

    Fórmulas:
        - ``bb_mid = SMA(period)``
        - ``bb_upper = bb_mid + num_std * std(period, ddof=ddof)``
        - ``bb_lower = bb_mid - num_std * std(period, ddof=ddof)``
        - ``bb_width = ((bb_upper - bb_lower) / bb_mid) * 100.0`` si ``bb_mid > 0``,
          y ``None`` en caso contrario.

    Args:
        closes: Serie cronológica de precios de cierre (de más antiguo a más reciente).
            Valores ``None``, ``NaN``, no finitos, ``bool`` o no numéricos se consideran
            faltantes.
        period: Ventana de la media móvil y el desvío estándar (por defecto ``20``).
        num_std: Multiplicador de desvíos estándar para las bandas (por defecto ``2.0``).
        ddof: Grados de libertad del desvío estándar (por defecto ``0``, desvío
            poblacional estándar en Bandas de Bollinger / TA-Lib; admite ``0 <= ddof < period``).

    Returns:
        Lista de ``BollingerPoint`` alineada 1 a 1 con ``closes``:
        - ``bb_upper``, ``bb_mid`` y ``bb_lower`` están en las unidades del precio de cierre.
        - ``bb_width`` (BBW) está en **puntos porcentuales (%)** (ej. ``6.03`` = ``6.03 %``);
          en series constantes positivas (volatilidad cero) vale ``0.0``, y si
          ``bb_mid <= 0`` vale ``None``.
        - Durante el calentamiento (primeras ``period - 1`` barras, 19 por defecto)
          todos los campos valen ``None``.
        - Cualquier cierre inválido devuelve ``None`` en los cuatro campos y reinicia
          la ventana hasta reunir ``period`` cierres válidos consecutivos.

    Raises:
        ValueError: Si ``period < 1``, ``num_std <= 0`` o no finito, o ``ddof`` fuera
            de ``[0, period - 1]``.

    Ejemplo:
        >>> pts = compute_bollinger([100.0] * 20)
        >>> pts[18]
        BollingerPoint(bb_upper=None, bb_mid=None, bb_lower=None, bb_width=None)
        >>> pts[19]
        BollingerPoint(bb_upper=100.0, bb_mid=100.0, bb_lower=100.0, bb_width=0.0)
    """
    validated_period, validated_num_std, validated_ddof = _validate_bollinger_params(
        period, num_std, ddof
    )
    window: deque[float] = deque(maxlen=validated_period)
    points: list[BollingerPoint] = []
    empty_point = BollingerPoint(bb_upper=None, bb_mid=None, bb_lower=None, bb_width=None)

    for raw in closes:
        numeric = _coerce_finite_float(raw)
        if numeric is None:
            window.clear()
            points.append(empty_point)
            continue

        window.append(numeric)
        if len(window) < validated_period:
            points.append(empty_point)
            continue

        window_tuple = tuple(window)
        bb_mid = _safe_mean(window_tuple)
        std = _safe_std(window_tuple, bb_mid, validated_ddof)
        if std is None or not math.isfinite(bb_mid):
            points.append(empty_point)
            continue

        band_offset = validated_num_std * std
        bb_upper = bb_mid + band_offset
        bb_lower = bb_mid - band_offset
        if not (math.isfinite(bb_upper) and math.isfinite(bb_lower)):
            points.append(empty_point)
            continue

        bb_width: float | None = None
        if bb_mid > 0.0:
            raw_width = ((bb_upper - bb_lower) / bb_mid) * 100.0
            if math.isfinite(raw_width):
                bb_width = raw_width

        points.append(
            BollingerPoint(
                bb_upper=bb_upper,
                bb_mid=bb_mid,
                bb_lower=bb_lower,
                bb_width=bb_width,
            )
        )

    return points


def compute_bbw(
    closes: Iterable[CloseValue],
    period: int = BOLLINGER_PERIOD,
    num_std: float = BOLLINGER_NUM_STD,
    ddof: int = 0,
) -> list[float | None]:
    """Calcula el ancho porcentual de las Bandas de Bollinger (BBW).

    Equivalente a extraer ``bb_width`` de :func:`compute_bollinger`:
    ``((bb_upper - bb_lower) / bb_mid) * 100.0`` en puntos porcentuales (``%``).

    Args:
        closes: Serie cronológica de precios de cierre.
        period: Ventana de las Bandas de Bollinger (por defecto ``20``).
        num_std: Multiplicador de desvíos estándar (por defecto ``2.0``).
        ddof: Grados de libertad del desvío estándar (por defecto ``0``).

    Returns:
        Lista de ``float | None`` alineada con ``closes`` en puntos porcentuales (``%``).
        Devuelve ``None`` durante el calentamiento (``period - 1`` barras), ante cierres
        faltantes/inválidos o cuando ``bb_mid <= 0``.

    Ejemplo:
        >>> bbw = compute_bbw([50.0] * 20)
        >>> bbw[18] is None and bbw[19] == 0.0
        True
    """
    return [
        point.bb_width
        for point in compute_bollinger(closes, period=period, num_std=num_std, ddof=ddof)
    ]


def compute_trend_indicators(
    closes: Iterable[CloseValue],
    *,
    fast_period: int = MACD_FAST_PERIOD,
    slow_period: int = MACD_SLOW_PERIOD,
    signal_period: int = MACD_SIGNAL_PERIOD,
    bb_period: int = BOLLINGER_PERIOD,
    bb_num_std: float = BOLLINGER_NUM_STD,
    bb_ddof: int = 0,
) -> list[TrendPoint]:
    """Calcula en conjunto MACD, DEA, histograma, Bandas de Bollinger y BBW.

    Combina :func:`compute_macd` y :func:`compute_bollinger` en una única lista
    alineada barra a barra con la serie de cierres de entrada, manteniendo cálculo
    estrictamente causal y ventanas independientes por indicador.

    Args:
        closes: Serie cronológica de precios de cierre (de más antiguo a más reciente).
        fast_period: Ventana EMA rápida del MACD (por defecto ``12``).
        slow_period: Ventana EMA lenta del MACD (por defecto ``26``).
        signal_period: Ventana EMA de señal DEA (por defecto ``9``).
        bb_period: Ventana de Bandas de Bollinger y BBW (por defecto ``20``).
        bb_num_std: Multiplicador de desvíos estándar de Bollinger (por defecto ``2.0``).
        bb_ddof: Grados de libertad del desvío estándar de Bollinger (por defecto ``0``).

    Returns:
        Lista de ``TrendPoint`` de igual longitud que ``closes``. Con las ventanas por
        defecto:
        - Barras 0..18: todos los campos son ``None``.
        - Barras 19..24: Bollinger/BBW disponibles; MACD/DEA/histograma en ``None``.
        - Barras 25..32: Bollinger/BBW y ``macd`` disponibles; ``dea`` y ``macd_hist`` en ``None``.
        - Desde barra 33 (34.ª observación válida consecutiva): todos los indicadores disponibles.

    Raises:
        ValueError: Si alguno de los parámetros de ventana, ``num_std`` o ``ddof`` es inválido.

    Ejemplo:
        >>> pts = compute_trend_indicators([100.0 + i * 0.5 for i in range(40)])
        >>> len(pts)
        40
        >>> pts[19].bb_mid is not None and pts[19].macd is None
        True
        >>> pts[33].dea is not None and pts[33].bb_width is not None
        True
    """
    closes_list = list(closes)
    macd_points = compute_macd(
        closes_list,
        fast_period=fast_period,
        slow_period=slow_period,
        signal_period=signal_period,
    )
    bollinger_points = compute_bollinger(
        closes_list,
        period=bb_period,
        num_std=bb_num_std,
        ddof=bb_ddof,
    )
    return [
        TrendPoint(
            macd=m.macd,
            dea=m.dea,
            macd_hist=m.macd_hist,
            bb_upper=b.bb_upper,
            bb_mid=b.bb_mid,
            bb_lower=b.bb_lower,
            bb_width=b.bb_width,
        )
        for m, b in zip(macd_points, bollinger_points)
    ]
