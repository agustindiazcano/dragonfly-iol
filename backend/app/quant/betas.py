"""Cálculo puro de betas, correlación de Pearson y R² móviles (rolling).

Este módulo implementa métricas de sensibilidad y ajuste lineal móvil contra
los benchmarks macro de Wiel —tasas USA (`^TNX`), S&P 500 (`^GSPC`) y
Bitcoin (`BTCUSDT`)— así como contra cualquier benchmark genérico, utilizando
únicamente la biblioteca estándar de Python.

Alcance y límites:
    - Opera exclusivamente sobre series recibidas por parámetro (sin I/O, base
      de datos, red, dependencias externas ni emisión de órdenes).
    - No genera recomendaciones operativas (esas reglas corresponden a una
      etapa posterior y quedan fuera de este módulo).

Alineación temporal y datos faltantes (sin relleno):
    - Nunca aplica *forward-fill*, *backfill* ni interpolación.
    - En funciones basadas en precios/niveles (`rolling_beta_from_prices`,
      `rolling_macro_betas`), primero se obtiene la **intersección exacta de
      fechas válidas disponibles** entre activo y benchmark, y luego se calculan
      los retornos síncronos sobre esos mismos períodos de tenencia. Esto evita
      descalces entre calendarios distintos (por ejemplo, feriados locales,
      bolsas de EE. UU. y cripto 24/7).
    - En funciones basadas en retornos (`rolling_beta_from_returns`,
      `rolling_macro_betas_from_returns`), se interseca directamente por fechas
      donde ambos retornos son numéricos y finitos.
    - Cualquier entrada no finita (`None`, `NaN`, `inf`, `-inf`) se trata como
      observación no disponible en esa fecha y se excluye sin rellenar.

Unidades y fórmulas:
    Para cada ventana móvil de tamaño ``W`` (predeterminado ``60``)::

        Beta = Cov(r_activo, r_factor) / Var(r_factor)
        r    = Cov(r_activo, r_factor) / (Std(r_activo) * Std(r_factor))
        R²   = r²

    - Para activos y benchmarks de precio (`^GSPC`, `BTCUSDT`, acciones,
      CEDEARs), los retornos por defecto son decimales (``0.01`` = +1 %), aunque
      puede seleccionarse ``"percent"`` o ``"bps"``.
    - Para la tasa ``^TNX`` (o cualquier factor con ``benchmark_kind="rate_bps"``),
      el retorno del factor es la **variación absoluta en puntos básicos (bps)**
      entre fechas alineadas consecutivas. Con ``tnx_quote_unit="percent"``
      (default, convención de ``yfinance`` para ``^TNX`` y de FRED ``DGS10``
      donde ``4.25`` equivale a 4.25 %), un cambio de ``+0.10`` equivale a
      ``+10.0 bps`` (``delta * 100``). Si la serie estuviera en índice CBOE sin
      dividir por 10 (``42.50`` = 4.25 %), usar ``tnx_quote_unit="tnx_index"``.
    - En consecuencia, cuando ``asset_return_unit="decimal"``, ``beta_us_rates``
      se expresa en retorno decimal del activo por cada ``+1 bp`` de ``^TNX``;
      si ``asset_return_unit="percent"``, se expresa en puntos porcentuales por
      cada ``+1 bp``. ``correlation`` y ``r2`` son adimensionales e invariantes
      a la escala.

Casos borde y calentamiento:
    - Ventana mínima: ``window >= 2`` (predeterminada ``60``).
    - Calentamiento: mientras haya menos de ``window`` retornos alineados en
      la ventana, ``beta``, ``correlation`` y ``r2`` valen ``None``.
    - Varianza cero del benchmark: ``beta``, ``correlation`` y ``r2`` valen
      ``None`` (división por cero indefinida).
    - Varianza cero del activo con varianza positiva del benchmark: ``beta``
      vale ``0.0``, mientras que ``correlation`` y ``r2`` valen ``None`` porque
      el desvío estándar del activo es cero.

Ejemplo rápido (retornos ya alineados):
    >>> from datetime import date, timedelta
    >>> from app.quant.betas import rolling_beta_from_returns
    >>> base = date(2026, 1, 1)
    >>> bench = {base + timedelta(days=i): 0.001 * ((i % 5) - 2) for i in range(60)}
    >>> asset = {d: 2.0 * r for d, r in bench.items()}
    >>> serie = rolling_beta_from_returns(asset, bench, window=60, benchmark="^GSPC")
    >>> serie[0].beta is None and serie[-1].observations == 60
    True
    >>> round(serie[-1].beta, 6), round(serie[-1].correlation, 6), round(serie[-1].r2, 6)
    (2.0, 1.0, 1.0)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import math
from typing import Generic, Literal, TypeAlias, TypeVar

DateT = TypeVar("DateT")

DEFAULT_BETA_WINDOW: int = 60
BENCHMARK_US_RATES: str = "^TNX"
BENCHMARK_SPX: str = "^GSPC"
BENCHMARK_BTC: str = "BTCUSDT"
MACRO_BENCHMARKS: tuple[str, ...] = (
    BENCHMARK_US_RATES,
    BENCHMARK_SPX,
    BENCHMARK_BTC,
)

ReturnUnit: TypeAlias = Literal["decimal", "percent", "bps"]
RateQuoteUnit: TypeAlias = Literal["tnx_index", "percent", "decimal", "bps"]
ReturnMethod: TypeAlias = Literal["simple", "log"]
BenchmarkKind: TypeAlias = Literal["auto", "price", "rate_bps"]
SeriesInput: TypeAlias = Mapping[DateT, float | None] | Sequence[tuple[DateT, float | None]]

_RETURN_UNIT_SCALES: dict[str, float] = {
    "decimal": 1.0,
    "percent": 100.0,
    "bps": 10_000.0,
}

_RATE_UNIT_TO_BPS_SCALES: dict[str, float] = {
    "tnx_index": 10.0,
    "percent": 100.0,
    "decimal": 10_000.0,
    "bps": 1.0,
}

# Factor relativo respecto al máximo absoluto para filtrar ruido de redondeo
# IEEE 754 en series constantes (ej. [0.1] * 60 donde sum(dx^2) ~ 1e-31).
_RELATIVE_VARIANCE_EPS: float = 1e-12


@dataclass(frozen=True, slots=True)
class BetaStats:
    """Resultado estadístico de una regresión lineal simple sobre una muestra alineada.

    Atributos:
        beta: Pendiente OLS ``Cov(activo, benchmark) / Var(benchmark)``, o ``None``
            si hay menos de 2 observaciones válidas o varianza cero del benchmark.
        correlation: Correlación lineal de Pearson en ``[-1.0, 1.0]``, o ``None``
            si alguna serie tiene varianza cero o faltan observaciones.
        r2: Coeficiente de determinación ``r²`` en ``[0.0, 1.0]``, o ``None`` en
            los mismos casos que ``correlation``.
        observations: Cantidad de pares finitos efectivamente utilizados.
    """

    beta: float | None
    correlation: float | None
    r2: float | None
    observations: int


@dataclass(frozen=True, slots=True)
class RollingBetaPoint(Generic[DateT]):
    """Lectura de beta, correlación y R² móviles en una fecha/timestamp alineado.

    Atributos:
        timestamp: Fecha o marca temporal de la observación (intersección exacta).
        beta: Beta móvil sobre los últimos ``window`` retornos alineados, o ``None``
            durante el calentamiento o cuando la varianza del benchmark es cero.
        correlation: Correlación de Pearson móvil en ``[-1.0, 1.0]``, o ``None``
            en calentamiento o cuando la varianza de alguna serie es cero.
        r2: R² móvil en ``[0.0, 1.0]``, o ``None`` en calentamiento o varianza cero.
        observations: Cantidad de retornos alineados disponibles hasta esta fecha
            (``1..window`` durante el calentamiento; ``window`` una vez completo).
        window: Tamaño de ventana configurado para el cálculo móvil.
        benchmark: Identificador del benchmark (ej. ``"^TNX"``, ``"^GSPC"``,
            ``"BTCUSDT"``), si fue informado.
    """

    timestamp: DateT
    beta: float | None
    correlation: float | None
    r2: float | None
    observations: int
    window: int
    benchmark: str | None = None


@dataclass(frozen=True, slots=True)
class MacroBetasSnapshot(Generic[DateT]):
    """Resumen con la última lectura móvil disponible frente a factores macro.

    Los nombres de campos de ``beta_*`` y ``r2_*`` siguen la convención de
    ``indicators_snapshot`` para los tres factores principales (``^TNX``,
    ``^GSPC`` y ``BTCUSDT``), e incluyen ``correlation_*`` como insumo para
    filtros posteriores y ``points`` con el detalle por cada benchmark evaluado.
    """

    beta_us_rates: float | None
    correlation_us_rates: float | None
    r2_us_rates: float | None
    beta_spx: float | None
    correlation_spx: float | None
    r2_spx: float | None
    beta_btc: float | None
    correlation_btc: float | None
    r2_btc: float | None
    points: dict[str, RollingBetaPoint[DateT] | None]


def _validate_window(window: int) -> int:
    if isinstance(window, bool) or not isinstance(window, int) or window < 2:
        raise ValueError(
            f"La ventana móvil debe ser un entero >= 2; se recibió {window!r}."
        )
    return window


def _resolve_scale(mapping: Mapping[str, float], key: str, param_name: str) -> float:
    scale = mapping.get(key)
    if scale is None:
        valid = ", ".join(sorted(mapping))
        raise ValueError(f"Valor inválido para {param_name}: {key!r}. Opciones: {valid}.")
    return scale


def _to_finite_float(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (str, bytes)):
        raise ValueError(f"Se esperaba un valor numérico o None, no {type(value).__name__}.")
    try:
        numeric = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Valor numérico inválido: {value!r}") from exc
    if not math.isfinite(numeric):
        return None
    return numeric


def _extract_clean_series(
    series: SeriesInput[DateT],
    *,
    series_name: str,
    require_positive: bool = False,
) -> dict[DateT, float]:
    """Normaliza un Mapping o secuencia ``(fecha, valor)`` filtrando no finitos."""
    cleaned: dict[DateT, float] = {}
    items: Iterable[tuple[DateT, float | None]]

    if isinstance(series, Mapping):
        items = series.items()
    else:
        seen_keys: set[DateT] = set()
        raw_items: list[tuple[DateT, float | None]] = []
        for entry in series:
            if not isinstance(entry, tuple) or len(entry) != 2:
                raise ValueError(
                    f"Cada elemento de {series_name} debe ser una tupla (fecha, valor)."
                )
            key, val = entry
            if key in seen_keys:
                raise ValueError(f"Fecha/timestamp duplicado en {series_name}: {key!r}.")
            seen_keys.add(key)
            raw_items.append((key, val))
        items = raw_items

    for key, raw_val in items:
        numeric = _to_finite_float(raw_val)
        if numeric is None:
            continue
        if require_positive and numeric <= 0.0:
            raise ValueError(
                f"Los precios de {series_name} deben ser > 0; se recibió {numeric} en {key!r}."
            )
        cleaned[key] = numeric

    return cleaned


def _align_clean_dicts(
    asset_map: Mapping[DateT, float],
    benchmark_map: Mapping[DateT, float],
) -> tuple[list[DateT], list[float], list[float]]:
    common_dates = sorted(asset_map.keys() & benchmark_map.keys())  # type: ignore[type-var]
    asset_values = [asset_map[d] for d in common_dates]
    benchmark_values = [benchmark_map[d] for d in common_dates]
    return common_dates, asset_values, benchmark_values


def _is_effectively_constant(values: Sequence[float], sum_sq_dev: float) -> bool:
    if not math.isfinite(sum_sq_dev) or sum_sq_dev <= 0.0:
        return True
    if min(values) == max(values):
        return True
    max_abs = max(abs(v) for v in values)
    if max_abs == 0.0:
        return True
    tolerance = len(values) * ((_RELATIVE_VARIANCE_EPS * max_abs) ** 2)
    return sum_sq_dev <= tolerance


def _stats_from_aligned_slices(
    asset_values: Sequence[float],
    benchmark_values: Sequence[float],
) -> BetaStats:
    """Calcula beta, correlación de Pearson y R² con suma exacta de dos pasadas."""
    n = len(asset_values)
    if n < 2:
        return BetaStats(beta=None, correlation=None, r2=None, observations=n)

    mean_y = math.fsum(asset_values) / n
    mean_x = math.fsum(benchmark_values) / n
    dy = [y - mean_y for y in asset_values]
    dx = [x - mean_x for x in benchmark_values]

    s_xx = math.fsum(x * x for x in dx)
    if _is_effectively_constant(benchmark_values, s_xx):
        return BetaStats(beta=None, correlation=None, r2=None, observations=n)

    s_yy = math.fsum(y * y for y in dy)
    if _is_effectively_constant(asset_values, s_yy):
        return BetaStats(beta=0.0, correlation=None, r2=None, observations=n)

    s_xy = math.fsum(x * y for x, y in zip(dx, dy))
    beta = s_xy / s_xx
    denom = math.sqrt(s_xx * s_yy)
    if not math.isfinite(beta) or not math.isfinite(denom) or denom <= 0.0:
        return BetaStats(beta=None, correlation=None, r2=None, observations=n)

    corr_raw = s_xy / denom
    if not math.isfinite(corr_raw):
        return BetaStats(beta=None, correlation=None, r2=None, observations=n)

    correlation = max(-1.0, min(1.0, corr_raw))
    r2 = max(0.0, min(1.0, correlation * correlation))
    return BetaStats(beta=beta, correlation=correlation, r2=r2, observations=n)


def _compute_price_returns_from_ordered(
    dates: Sequence[DateT],
    prices: Sequence[float],
    *,
    unit: ReturnUnit,
    method: ReturnMethod,
) -> tuple[list[DateT], list[float]]:
    scale = _resolve_scale(_RETURN_UNIT_SCALES, unit, "unit")
    if method not in ("simple", "log"):
        raise ValueError(f"Método de retorno inválido: {method!r}. Use 'simple' o 'log'.")
    if len(dates) < 2:
        return [], []

    out_dates: list[DateT] = []
    out_returns: list[float] = []
    for idx in range(1, len(dates)):
        prev_p = prices[idx - 1]
        curr_p = prices[idx]
        if method == "simple":
            ret = ((curr_p - prev_p) / prev_p) * scale
        else:
            ret = math.log(curr_p / prev_p) * scale
        if not math.isfinite(ret):
            raise ValueError(
                f"Retorno no finito al calcular entre {dates[idx - 1]!r} y {dates[idx]!r}."
            )
        out_dates.append(dates[idx])
        out_returns.append(ret)

    return out_dates, out_returns


def _compute_rate_changes_from_ordered(
    dates: Sequence[DateT],
    levels: Sequence[float],
    *,
    input_unit: RateQuoteUnit,
) -> tuple[list[DateT], list[float]]:
    scale = _resolve_scale(_RATE_UNIT_TO_BPS_SCALES, input_unit, "input_unit")
    if len(dates) < 2:
        return [], []

    out_dates: list[DateT] = []
    out_changes: list[float] = []
    for idx in range(1, len(dates)):
        delta_bps = (levels[idx] - levels[idx - 1]) * scale
        if not math.isfinite(delta_bps):
            raise ValueError(
                f"Variación no finita al calcular entre {dates[idx - 1]!r} y {dates[idx]!r}."
            )
        out_dates.append(dates[idx])
        out_changes.append(delta_bps)

    return out_dates, out_changes


def _compute_rolling_from_aligned_returns(
    dates: Sequence[DateT],
    asset_returns: Sequence[float],
    benchmark_returns: Sequence[float],
    *,
    window: int,
    benchmark: str | None,
) -> list[RollingBetaPoint[DateT]]:
    results: list[RollingBetaPoint[DateT]] = []
    for idx, current_date in enumerate(dates):
        if idx + 1 < window:
            results.append(
                RollingBetaPoint(
                    timestamp=current_date,
                    beta=None,
                    correlation=None,
                    r2=None,
                    observations=idx + 1,
                    window=window,
                    benchmark=benchmark,
                )
            )
            continue

        start = idx + 1 - window
        stats = _stats_from_aligned_slices(
            asset_returns[start : idx + 1],
            benchmark_returns[start : idx + 1],
        )
        results.append(
            RollingBetaPoint(
                timestamp=current_date,
                beta=stats.beta,
                correlation=stats.correlation,
                r2=stats.r2,
                observations=stats.observations,
                window=window,
                benchmark=benchmark,
            )
        )
    return results


def _resolve_benchmark_kind(
    benchmark: str | None,
    benchmark_kind: BenchmarkKind,
) -> Literal["price", "rate_bps"]:
    if benchmark_kind == "auto":
        return "rate_bps" if benchmark == BENCHMARK_US_RATES else "price"
    if benchmark_kind in ("price", "rate_bps"):
        return benchmark_kind
    raise ValueError(
        f"benchmark_kind inválido: {benchmark_kind!r}. Use 'auto', 'price' o 'rate_bps'."
    )


def align_series(
    asset_series: SeriesInput[DateT],
    benchmark_series: SeriesInput[DateT],
) -> tuple[list[DateT], list[float], list[float]]:
    """Alinea dos series temporales por intersección exacta de fechas disponibles.

    Excluye observaciones no finitas (``None``, ``NaN``, ``inf``, ``-inf``) en
    cualquiera de las dos series y devuelve únicamente las fechas presentes en
    ambas, ordenadas cronológicamente, sin forward-fill ni interpolación.

    Args:
        asset_series: Serie del activo como ``Mapping[fecha, valor]`` o secuencia
            de pares ``(fecha, valor)``.
        benchmark_series: Serie del benchmark con el mismo tipo de clave temporal.

    Returns:
        Tupla ``(fechas_comunes, valores_activo, valores_benchmark)`` alineadas.

    Raises:
        ValueError: Si una secuencia contiene fechas duplicadas o valores no
            numéricos inválidos (ej. cadenas de texto).
    """
    asset_clean = _extract_clean_series(asset_series, series_name="asset_series")
    bench_clean = _extract_clean_series(benchmark_series, series_name="benchmark_series")
    return _align_clean_dicts(asset_clean, bench_clean)


def compute_price_returns(
    prices: SeriesInput[DateT],
    *,
    unit: ReturnUnit = "decimal",
    method: ReturnMethod = "simple",
) -> list[tuple[DateT, float]]:
    """Calcula retornos de una serie de precios ordenada sin rellenar huecos.

    Las entradas no finitas se excluyen antes de ordenar; cada retorno mide el
    cambio entre dos precios válidos consecutivos de la serie disponible.

    Args:
        prices: Precios de cierre estrictamente positivos (> 0).
        unit: Unidad de salida: ``"decimal"`` (0.01 = 1 %), ``"percent"``
            (1.0 = 1 %) o ``"bps"`` (100.0 = 1 %).
        method: ``"simple"`` (``(P_t - P_{t-1}) / P_{t-1}``) o ``"log"``
            (``ln(P_t / P_{t-1})``).

    Returns:
        Lista ordenada de pares ``(fecha, retorno)``. Su longitud es ``N - 1``
        respecto a ``N`` precios válidos (o vacía si ``N < 2``).
    """
    cleaned = _extract_clean_series(prices, series_name="prices", require_positive=True)
    ordered_dates = sorted(cleaned)  # type: ignore[type-var]
    ordered_prices = [cleaned[d] for d in ordered_dates]
    ret_dates, ret_values = _compute_price_returns_from_ordered(
        ordered_dates,
        ordered_prices,
        unit=unit,
        method=method,
    )
    return list(zip(ret_dates, ret_values))


def compute_rate_changes_bps(
    levels: SeriesInput[DateT],
    *,
    input_unit: RateQuoteUnit = "percent",
) -> list[tuple[DateT, float]]:
    """Calcula la variación en puntos básicos (bps) para una serie de tasas.

    Diseñada para ``^TNX`` (y tasas como ``DGS10``), donde el retorno del factor
    se mide como diferencia absoluta de rendimiento en bps y no como retorno
    porcentual relativo. Acepta niveles cero o negativos siempre que sean finitos.

    Args:
        levels: Niveles de tasa indexados por fecha.
        input_unit: Escala de los niveles de entrada:
            - ``"percent"`` (default): puntos porcentuales, convención de
              ``yfinance`` para ``^TNX`` y FRED ``DGS10`` donde ``4.25``
              equivale a 4.25 % (``delta * 100 = bps``).
            - ``"tnx_index"``: índice CBOE bruto (tasa_% × 10), donde ``42.50``
              equivale a 4.25 % (``delta * 10 = bps``).
            - ``"decimal"``: tasa decimal, ej. ``0.0425`` (``delta * 10_000 = bps``).
            - ``"bps"``: ya expresada en puntos básicos (``delta * 1``).

    Returns:
        Lista ordenada de pares ``(fecha, variacion_bps)`` de longitud ``N - 1``.
    """
    cleaned = _extract_clean_series(levels, series_name="levels", require_positive=False)
    ordered_dates = sorted(cleaned)  # type: ignore[type-var]
    ordered_levels = [cleaned[d] for d in ordered_dates]
    chg_dates, chg_values = _compute_rate_changes_from_ordered(
        ordered_dates,
        ordered_levels,
        input_unit=input_unit,
    )
    return list(zip(chg_dates, chg_values))


def compute_beta_stats(
    asset_returns: Sequence[float | None],
    benchmark_returns: Sequence[float | None],
) -> BetaStats:
    """Calcula beta, correlación de Pearson y R² sobre dos secuencias ya alineadas.

    No rellena valores no finitos (``None``, ``NaN``, ``inf``): descarta el par
    completo en esos índices antes de computar las estadísticas.

    Args:
        asset_returns: Secuencia de retornos del activo.
        benchmark_returns: Secuencia de retornos del benchmark de igual longitud.

    Returns:
        ``BetaStats`` con ``beta``, ``correlation``, ``r2`` y ``observations``.

    Raises:
        ValueError: Si ambas secuencias tienen distinta longitud o contienen
            valores no numéricos inválidos.
    """
    if len(asset_returns) != len(benchmark_returns):
        raise ValueError(
            "Las secuencias de retornos deben tener la misma longitud "
            f"({len(asset_returns)} != {len(benchmark_returns)})."
        )

    valid_y: list[float] = []
    valid_x: list[float] = []
    for raw_y, raw_x in zip(asset_returns, benchmark_returns):
        y = _to_finite_float(raw_y)
        x = _to_finite_float(raw_x)
        if y is None or x is None:
            continue
        valid_y.append(y)
        valid_x.append(x)

    return _stats_from_aligned_slices(valid_y, valid_x)


def rolling_beta_from_returns(
    asset_returns: SeriesInput[DateT],
    benchmark_returns: SeriesInput[DateT],
    *,
    window: int = DEFAULT_BETA_WINDOW,
    benchmark: str | None = None,
) -> list[RollingBetaPoint[DateT]]:
    """Calcula beta, correlación y R² móviles sobre series de retornos por fecha.

    Alinea ``asset_returns`` y ``benchmark_returns`` por intersección exacta de
    fechas con valores finitos (sin relleno ni interpolación). Los primeros
    ``window - 1`` puntos corresponden al período de calentamiento y devuelven
    ``None`` en las métricas.

    Nota sobre unidades:
        ``correlation`` y ``r2`` son invariantes a escala. ``beta`` queda en
        unidades de ``unidad(asset_returns) / unidad(benchmark_returns)``.

    Args:
        asset_returns: Retornos del activo indexados por fecha/timestamp.
        benchmark_returns: Retornos del benchmark (o cambios en bps para ``^TNX``)
            indexados por el mismo tipo de fecha/timestamp.
        window: Cantidad de observaciones alineadas por ventana (default ``60``).
        benchmark: Nombre opcional del benchmark para etiquetar la salida.

    Returns:
        Lista cronológica de ``RollingBetaPoint`` sobre la intersección exacta.
    """
    valid_window = _validate_window(window)
    dates, aligned_asset, aligned_bench = align_series(asset_returns, benchmark_returns)
    return _compute_rolling_from_aligned_returns(
        dates,
        aligned_asset,
        aligned_bench,
        window=valid_window,
        benchmark=benchmark,
    )


def rolling_beta_from_prices(
    asset_prices: SeriesInput[DateT],
    benchmark_prices: SeriesInput[DateT],
    *,
    window: int = DEFAULT_BETA_WINDOW,
    benchmark: str | None = None,
    benchmark_kind: BenchmarkKind = "auto",
    asset_return_unit: ReturnUnit = "decimal",
    return_method: ReturnMethod = "simple",
    tnx_quote_unit: RateQuoteUnit = "percent",
) -> list[RollingBetaPoint[DateT]]:
    """Calcula beta, correlación y R² móviles alineando precios antes de diferenciar.

    Flujo determinístico (sin forward-fill ni interpolación):
        1. Filtra entradas no finitas de cada serie.
        2. Obtiene la intersección exacta de fechas válidas entre activo y
           benchmark (requiere ``window + 1`` fechas alineadas para emitir la
           primera estimación no nula).
        3. Calcula los retornos síncronos sobre ese calendario común:
           - Activo: retorno simple (o log) en ``asset_return_unit``.
           - Benchmark de precio (``^GSPC``, ``BTCUSDT`` u otro): igual método
             y unidad que el activo (``beta`` adimensional).
           - Benchmark de tasa (``^TNX`` o ``benchmark_kind="rate_bps"``):
             variación absoluta en puntos básicos según ``tnx_quote_unit``.
        4. Evalúa regresión y correlación móviles sobre la ventana ``window``.

    Nota:
        La primera fecha alineada actúa únicamente como precio base del primer
        retorno, por lo que la serie devuelta comienza en la segunda fecha común.

    Args:
        asset_prices: Precios de cierre (> 0) del activo indexados por fecha.
        benchmark_prices: Precios (> 0) o niveles de tasa del benchmark.
        window: Ventana móvil en períodos de retorno (default ``60``).
        benchmark: Símbolo del benchmark (ej. ``"^TNX"``, ``"^GSPC"``, ``"BTCUSDT"``).
        benchmark_kind: ``"auto"`` infiere tasa en bps para ``"^TNX"`` y precio
            para el resto; ``"price"`` o ``"rate_bps"`` fuerzan el modo.
        asset_return_unit: Unidad para retornos de precio: ``"decimal"``
            (default), ``"percent"`` o ``"bps"``.
        return_method: ``"simple"`` (default) o ``"log"`` para precios.
        tnx_quote_unit: Unidad de entrada cuando el benchmark se trata como
            tasa (``"percent"`` default para ``^TNX`` en ``yfinance`` y FRED
            ``DGS10``, ``"tnx_index"`` para índice CBOE 10x, ``"decimal"`` o
            ``"bps"``).

    Returns:
        Lista cronológica de ``RollingBetaPoint`` por fecha de retorno alineada.
    """
    valid_window = _validate_window(window)
    resolved_kind = _resolve_benchmark_kind(benchmark, benchmark_kind)

    asset_clean = _extract_clean_series(
        asset_prices,
        series_name="asset_prices",
        require_positive=True,
    )
    bench_clean = _extract_clean_series(
        benchmark_prices,
        series_name="benchmark_prices",
        require_positive=(resolved_kind == "price"),
    )

    common_dates, aligned_asset_prices, aligned_bench_levels = _align_clean_dicts(
        asset_clean,
        bench_clean,
    )
    if len(common_dates) < 2:
        return []

    ret_dates, asset_returns = _compute_price_returns_from_ordered(
        common_dates,
        aligned_asset_prices,
        unit=asset_return_unit,
        method=return_method,
    )
    if resolved_kind == "rate_bps":
        _, bench_returns = _compute_rate_changes_from_ordered(
            common_dates,
            aligned_bench_levels,
            input_unit=tnx_quote_unit,
        )
    else:
        _, bench_returns = _compute_price_returns_from_ordered(
            common_dates,
            aligned_bench_levels,
            unit=asset_return_unit,
            method=return_method,
        )

    return _compute_rolling_from_aligned_returns(
        ret_dates,
        asset_returns,
        bench_returns,
        window=valid_window,
        benchmark=benchmark,
    )


def rolling_macro_betas_from_returns(
    asset_returns: SeriesInput[DateT],
    benchmarks_returns: Mapping[str, SeriesInput[DateT]],
    *,
    window: int = DEFAULT_BETA_WINDOW,
) -> dict[str, list[RollingBetaPoint[DateT]]]:
    """Calcula métricas móviles contra múltiples benchmarks desde retornos.

    Cada benchmark se alinea por separado por intersección exacta de fechas con
    el activo, evitando perder observaciones en ``^GSPC`` o ``BTCUSDT`` si otro
    factor (como ``^TNX``) tuvo un feriado distinto.

    Args:
        asset_returns: Serie de retornos del activo.
        benchmarks_returns: Mapeo ``{simbolo: serie_retornos}`` (ej. ``^TNX`` en
            bps, ``^GSPC`` y ``BTCUSDT``, más cualquier benchmark adicional).
        window: Tamaño de ventana móvil (default ``60``).

    Returns:
        Diccionario ``{simbolo: list[RollingBetaPoint]}`` conservando las claves
        de ``benchmarks_returns``.
    """
    valid_window = _validate_window(window)
    return {
        symbol: rolling_beta_from_returns(
            asset_returns,
            bench_series,
            window=valid_window,
            benchmark=symbol,
        )
        for symbol, bench_series in benchmarks_returns.items()
    }


def rolling_macro_betas(
    asset_prices: SeriesInput[DateT],
    benchmarks_prices: Mapping[str, SeriesInput[DateT]],
    *,
    window: int = DEFAULT_BETA_WINDOW,
    asset_return_unit: ReturnUnit = "decimal",
    return_method: ReturnMethod = "simple",
    tnx_quote_unit: RateQuoteUnit = "percent",
    rate_benchmarks: Iterable[str] = (BENCHMARK_US_RATES,),
) -> dict[str, list[RollingBetaPoint[DateT]]]:
    """Calcula betas, correlación y R² móviles desde precios/niveles por factor.

    Por defecto trata a ``^TNX`` (y cualquier símbolo incluido en
    ``rate_benchmarks``) como serie de tasas cuya variación se mide en puntos
    básicos, y al resto (``^GSPC``, ``BTCUSDT`` u otros genéricos) como series de
    precio. Cada par ``(activo, benchmark)`` se interseca exactamente antes de
    computar retornos, sin forward-fill ni interpolación.

    Args:
        asset_prices: Precios de cierre (> 0) del activo.
        benchmarks_prices: Mapeo ``{simbolo: serie_precios_o_tasas}``.
        window: Tamaño de ventana móvil (default ``60``).
        asset_return_unit: Unidad de retornos de precio (default ``"decimal"``).
        return_method: Método de retorno de precio (``"simple"`` o ``"log"``).
        tnx_quote_unit: Unidad de entrada para factores en ``rate_benchmarks``
            (default ``"percent"``).
        rate_benchmarks: Símbolos que deben diferenciarse en puntos básicos.

    Returns:
        Diccionario ``{simbolo: list[RollingBetaPoint]}``.
    """
    valid_window = _validate_window(window)
    rate_set = frozenset(rate_benchmarks)
    return {
        symbol: rolling_beta_from_prices(
            asset_prices,
            bench_series,
            window=valid_window,
            benchmark=symbol,
            benchmark_kind="rate_bps" if symbol in rate_set else "price",
            asset_return_unit=asset_return_unit,
            return_method=return_method,
            tnx_quote_unit=tnx_quote_unit,
        )
        for symbol, bench_series in benchmarks_prices.items()
    }


def summarize_latest_macro_betas(
    rolling_by_benchmark: Mapping[str, Sequence[RollingBetaPoint[DateT]]],
) -> MacroBetasSnapshot[DateT]:
    """Extrae la última lectura móvil por benchmark en un ``MacroBetasSnapshot``.

    Si alguno de los benchmarks estándar (``^TNX``, ``^GSPC``, ``BTCUSDT``) no
    está presente o no tiene observaciones, sus campos quedan en ``None``.

    Args:
        rolling_by_benchmark: Salida de ``rolling_macro_betas`` o
            ``rolling_macro_betas_from_returns``.

    Returns:
        ``MacroBetasSnapshot`` listo para mapear a ``indicators_snapshot``.
    """
    latest_points: dict[str, RollingBetaPoint[DateT] | None] = {
        symbol: (series[-1] if series else None)
        for symbol, series in rolling_by_benchmark.items()
    }
    tnx_pt = latest_points.get(BENCHMARK_US_RATES)
    spx_pt = latest_points.get(BENCHMARK_SPX)
    btc_pt = latest_points.get(BENCHMARK_BTC)

    return MacroBetasSnapshot(
        beta_us_rates=tnx_pt.beta if tnx_pt else None,
        correlation_us_rates=tnx_pt.correlation if tnx_pt else None,
        r2_us_rates=tnx_pt.r2 if tnx_pt else None,
        beta_spx=spx_pt.beta if spx_pt else None,
        correlation_spx=spx_pt.correlation if spx_pt else None,
        r2_spx=spx_pt.r2 if spx_pt else None,
        beta_btc=btc_pt.beta if btc_pt else None,
        correlation_btc=btc_pt.correlation if btc_pt else None,
        r2_btc=btc_pt.r2 if btc_pt else None,
        points=latest_points,
    )
