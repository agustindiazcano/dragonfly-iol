"""Reglas determinísticas de riesgo macro, correlación y calendario de eventos.

Módulo puro (únicamente biblioteca estándar de Python y contratos de
``app.schemas.contracts``) correspondiente a la Sección 10.C (y aporte
``S_macro_beta`` de la Sección 10.B) de ``PLANIFICACION.md`` (Tarea 14 en
``PENDING.md``).

Alcance y límites
-----------------
- Opera exclusivamente sobre métricas, timestamps ``AwareDatetime`` y contexto
  macro recibidos por parámetro (sin leer archivos como ``fomc_calendar.json``,
  sin red, sin base de datos, sin reloj del sistema ni emisión de órdenes).
- Genera recomendaciones tipadas :class:`app.schemas.contracts.BetaRecommendation`
  para los tres factores macro: tasas de EE. UU. (``^TNX``), S&P 500
  (``^GSPC``) y Bitcoin (``BTCUSDT``).
- Expone un evaluador causal de ventana de eventos ``(0, 48h]`` para FOMC y
  *earnings* y un helper puro ``compute_macro_beta_score`` en ``[-1.0, 1.0]``
  para facilitar la futura integración con ``quant/score.py`` sin acoplarse.

Incompatibilidad de escala entre ``quant/betas.py`` y la matriz de ``^TNX``
----------------------------------------------------------------------------
En ``app.quant.betas``:

- Para activos y benchmarks de precio (``^GSPC``, ``BTCUSDT``), tanto el activo
  como el benchmark usan por defecto ``asset_return_unit="decimal"``, por lo que
  ``beta_spx`` y ``beta_btc`` resultan **adimensionales** (retorno del activo /
  retorno del índice).
- En cambio, para tasas de EE. UU. (``^TNX``), ``compute_rate_changes_bps``
  siempre calcula la variación absoluta del rendimiento en **puntos básicos
  (bps)** (``+0.10`` puntos porcentuales de tasa = ``+10.0 bps``), mientras que
  ``asset_return_unit="decimal"`` expresa el retorno del activo en **fracción
  decimal** (``0.01`` = 1 %).
- Por esa diferencia de escala, la salida por defecto ``beta_us_rates`` de
  ``quant/betas.py`` queda expresada en **``decimal_per_bp``** (retorno decimal
  del activo por cada ``+1 bp`` de cambio en ``^TNX``), donde ``-0.005``
  equivale exactamente a ``-0.5`` por punto porcentual de tasa (``+100 bps``).
- Los umbrales ``±0.5`` de la matriz de ``PLANIFICACION.md`` (y los mocks de
  ``contracts.py`` como ``beta_us_rates = -0.7``) están expresados **por punto
  porcentual de tasa** (``per_pct_point`` = retorno decimal por cada ``+1.0``
  punto porcentual = ``+100 bps`` de ``^TNX``).

Para **no ocultar la conversión ni asumir silenciosamente unidades
incompatibles**, este módulo exige declarar ``rates_beta_unit`` de forma
explícita cada vez que se provee ``beta_us_rates`` en las funciones generales:

- ``"decimal_per_bp"``: salida por defecto de ``quant/betas.py``
  (``asset_return_unit="decimal"`` vs ``^TNX`` en bps). Se convierte
  explícitamente con ``beta_us_rates * 100.0``.
- ``"per_pct_point"``: ya normalizada por punto porcentual de tasa
  (escala ``±0.5`` del plan; factor ``1.0``).
- ``"percent_per_bp"``: salida de ``quant/betas.py`` cuando se usó
  ``asset_return_unit="percent"`` (retorno en % / bps). Algebraicamente
  equivale a ``per_pct_point`` (factor ``1.0``).
- ``"bps_per_bp"``: salida de ``quant/betas.py`` cuando se usó
  ``asset_return_unit="bps"``. Se convierte con ``beta_us_rates / 100.0``.

La función adaptadora :func:`evaluate_macro_from_betas_snapshot` toma
directamente un ``MacroBetasSnapshot`` de ``quant/betas.py`` y fija
``rates_beta_unit="decimal_per_bp"`` como parámetro explícito visible (sobrescribible
si ``betas.py`` se invocó con otro ``asset_return_unit``).

Matriz de reglas macro (Sección 10.C) y filtro de correlación
-------------------------------------------------------------
**Filtro de correlación:** por defecto solo se disparan recomendaciones si
``|correlation| >= 0.35`` (configurable vía ``min_abs_correlation``), evitando
actuar sobre betas espurios.

1. ``^TNX`` (Tasas USA): ``beta_rates < -0.5`` (por punto porcentual) y
   (``FOMC en (0, 48h]`` o ``^TNX`` al alza) -> reducir tamaño al 50 %,
   ajustar trailing stop o esperar el dato.
2. ``^TNX`` (Tasas USA): ``beta_rates > +0.5`` (por punto porcentual) con
   ``^TNX`` al alza -> priorizar en el ranking; bonus de score ``+0.15``.
3. ``^GSPC`` (S&P 500): ``beta_spx > 1.3`` y S&P en tendencia bajista
   (``spx_adx > 25`` y ``spx_minus_di > spx_plus_di``) -> bloquear compras
   (longs); Volatility Targeting estricto.
4. ``^GSPC`` (S&P 500): ``|beta_spx| < 0.3`` (descorrelacionado / baja beta)
   -> diversificador; priorizar si la cartera ya supera ``portfolio_beta > 1.2``.
   *Interacción con ``|correlation| >= 0.35``:* con
   ``require_correlation_for_diversifier=True`` (default estricto del plan), la
   regla 4 aplica a activos defensivos de baja volatilidad relativa
   (``sigma_activo / sigma_spx < 0.3 / 0.35 ≈ 0.857``) cuya correlación con
   el S&P 500 sigue siendo significativa (``>= 0.35``). Si se desea incluir
   activos genuinamente ortogonales (``|correlation_spx| < 0.35``) como
   diversificadores, configurar ``require_correlation_for_diversifier=False``.
5. ``BTCUSDT`` (BTC): ``beta_btc > 0.6`` y caída intradiaria de BTC
   ``> 3 %`` (``btc_intraday_return_pct < -3.0`` en puntos porcentuales) ->
   alerta de contagio, estrechar trailing stop y prohibir nuevos longs hasta
   estabilización.

Causalidad temporal
-------------------
Las ventanas de FOMC y *earnings* evalúan únicamente eventos estrictamente
futuros dentro de ``(0, window_hours]`` respecto de ``as_of`` (default ``48h``),
comparando ambos en UTC. Eventos pasados o simultáneos (``evento <= as_of``)
nunca se consideran inminentes.

Ejemplos rápidos
----------------
>>> from datetime import UTC, datetime
>>> from app.quant.macro import (
...     compute_macro_beta_score,
...     evaluate_event_window,
...     evaluate_macro_recommendations,
...     normalize_rates_beta,
... )
>>> normalize_rates_beta(-0.005, unit="decimal_per_bp")
-0.5
>>> as_of = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)
>>> fomc = [datetime(2026, 12, 9, 19, 0, tzinfo=UTC)]
>>> ev = evaluate_event_window(as_of, fomc_events=fomc)
>>> ev.fomc_within_window, round(ev.hours_to_next_fomc or 0.0, 1)
(True, 28.0)
>>> recs = evaluate_macro_recommendations(
...     "NVDA",
...     as_of=as_of,
...     beta_us_rates=-0.007,
...     correlation_us_rates=-0.60,
...     r2_us_rates=0.36,
...     rates_beta_unit="decimal_per_bp",
...     fomc_events=fomc,
... )
>>> len(recs) == 1 and recs[0].factor == "^TNX" and recs[0].beta == -0.7
True
>>> compute_macro_beta_score(
...     as_of=as_of,
...     beta_us_rates=-0.007,
...     correlation_us_rates=-0.60,
...     r2_us_rates=0.36,
...     rates_beta_unit="decimal_per_bp",
...     tnx_change_bps=8.0,
... )
-0.35
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import math
from typing import Any, Literal, TypeAlias

from pydantic import AwareDatetime

from app.quant.betas import (
    BENCHMARK_BTC,
    BENCHMARK_SPX,
    BENCHMARK_US_RATES,
    MacroBetasSnapshot,
)
from app.schemas.contracts import BetaRecommendation, MacroFactor

FACTOR_US_RATES: MacroFactor = BENCHMARK_US_RATES  # "^TNX"
FACTOR_SPX: MacroFactor = BENCHMARK_SPX  # "^GSPC"
FACTOR_BTC: MacroFactor = BENCHMARK_BTC  # "BTCUSDT"

RatesBetaUnit: TypeAlias = Literal[
    "decimal_per_bp",
    "per_pct_point",
    "percent_per_bp",
    "bps_per_bp",
]

DEFAULT_MIN_ABS_CORRELATION: float = 0.35
DEFAULT_EVENT_WINDOW_HOURS: float = 48.0
DEFAULT_RATES_BETA_THRESHOLD: float = 0.5
DEFAULT_RATES_POSITIVE_SCORE_BONUS: float = 0.15
DEFAULT_RATES_NEGATIVE_SIZE_FACTOR: float = 0.50
DEFAULT_SPX_HIGH_BETA_THRESHOLD: float = 1.3
DEFAULT_SPX_BEAR_ADX_THRESHOLD: float = 25.0
DEFAULT_SPX_LOW_BETA_THRESHOLD: float = 0.3
DEFAULT_PORTFOLIO_BETA_THRESHOLD: float = 1.2
DEFAULT_BTC_HIGH_BETA_THRESHOLD: float = 0.6
DEFAULT_BTC_INTRADAY_DROP_PCT: float = 3.0

_RATES_BETA_TO_PER_PCT_POINT_SCALES: dict[str, Decimal] = {
    "decimal_per_bp": Decimal("100"),
    "per_pct_point": Decimal("1"),
    "percent_per_bp": Decimal("1"),
    "bps_per_bp": Decimal("0.01"),
}

__all__ = [
    "DEFAULT_BTC_HIGH_BETA_THRESHOLD",
    "DEFAULT_BTC_INTRADAY_DROP_PCT",
    "DEFAULT_EVENT_WINDOW_HOURS",
    "DEFAULT_MIN_ABS_CORRELATION",
    "DEFAULT_PORTFOLIO_BETA_THRESHOLD",
    "DEFAULT_RATES_BETA_THRESHOLD",
    "DEFAULT_RATES_NEGATIVE_SIZE_FACTOR",
    "DEFAULT_RATES_POSITIVE_SCORE_BONUS",
    "DEFAULT_SPX_BEAR_ADX_THRESHOLD",
    "DEFAULT_SPX_HIGH_BETA_THRESHOLD",
    "DEFAULT_SPX_LOW_BETA_THRESHOLD",
    "EventWindowStatus",
    "FACTOR_BTC",
    "FACTOR_SPX",
    "FACTOR_US_RATES",
    "MacroConfig",
    "MacroEvaluation",
    "RatesBetaUnit",
    "compute_macro_beta_score",
    "evaluate_event_window",
    "evaluate_macro_from_betas_snapshot",
    "evaluate_macro_recommendations",
    "evaluate_macro_rules",
    "normalize_rates_beta",
]


@dataclass(frozen=True, slots=True)
class MacroConfig:
    """Umbrales, filtros y pesos configurables para reglas macro y ``macro_beta``.

    Los valores por defecto reproducen la matriz de la Sección 10.C de
    ``PLANIFICACION.md``.

    Atributos:
        min_abs_correlation: Correlación absoluta mínima (``[0, 1]``) para
            disparar recomendaciones (default ``0.35``).
        event_window_hours: Ventana futura causal ``(0, window_hours]`` para
            detectar FOMC o *earnings* inminentes (default ``48.0``).
        rates_beta_threshold: Umbral simétrico ``±0.5`` sobre ``beta_us_rates``
            expresado por punto porcentual de tasa (``per_pct_point``).
        rates_positive_score_bonus: Bonus de score/ranking para la regla de
            bancos/tasas con ``beta_rates > +0.5`` y ``^TNX`` al alza (``0.15``).
        rates_negative_size_factor: Multiplicador sugerido de tamaño para
            ``beta_rates < -0.5`` (default ``0.50``, es decir 50 %).
        min_tnx_rise_bps: Variación mínima en bps para considerar ``^TNX`` al
            alza con desigualdad estricta ``tnx_change_bps > min_tnx_rise_bps``
            (default ``0.0``).
        spx_high_beta_threshold: Umbral ``beta_spx > 1.3`` para riesgo de caída.
        spx_bear_adx_threshold: Umbral ``spx_adx > 25.0`` para tendencia bajista
            del S&P 500 junto a ``spx_minus_di > spx_plus_di``.
        spx_low_beta_threshold: Umbral ``|beta_spx| < 0.3`` para diversificador.
        portfolio_beta_threshold: Beta de cartera a partir de la cual se
            priorizan diversificadores (``portfolio_beta > 1.2``).
        btc_high_beta_threshold: Umbral ``beta_btc > 0.6`` para contagio cripto.
        btc_intraday_drop_threshold_pct: Caída intradiaria mínima (estricta, en
            puntos porcentuales positivos) de BTC para alerta de contagio: se
            activa con ``btc_intraday_return_pct < -3.0``.
        require_correlation_for_diversifier: Si es ``True`` (default), aplica
            ``|correlation_spx| >= min_abs_correlation`` también a la regla 4
            (activos defensivos de baja volatilidad). Si es ``False``, permite
            disparar la recomendación de diversificador incluso con
            ``|correlation_spx| < min_abs_correlation`` cuando las métricas son
            finitas y válidas.
        fomc_event_penalty: Penalización en ``macro_beta`` por FOMC en ``(0, 48h]``.
        earnings_event_penalty: Penalización en ``macro_beta`` por *earnings* en
            ``(0, 48h]``.
        rates_negative_beta_penalty: Penalización en ``macro_beta`` para la
            regla 1 de ``^TNX``.
        spx_bearish_high_beta_penalty: Penalización en ``macro_beta`` para la
            regla 3 de ``^GSPC``.
        diversifier_high_portfolio_beta_bonus: Aporte positivo en ``macro_beta``
            para la regla 4 cuando ``portfolio_beta > portfolio_beta_threshold``.
        btc_contagion_penalty: Penalización en ``macro_beta`` para la regla 5.
    """

    min_abs_correlation: float = DEFAULT_MIN_ABS_CORRELATION
    event_window_hours: float = DEFAULT_EVENT_WINDOW_HOURS
    rates_beta_threshold: float = DEFAULT_RATES_BETA_THRESHOLD
    rates_positive_score_bonus: float = DEFAULT_RATES_POSITIVE_SCORE_BONUS
    rates_negative_size_factor: float = DEFAULT_RATES_NEGATIVE_SIZE_FACTOR
    min_tnx_rise_bps: float = 0.0
    spx_high_beta_threshold: float = DEFAULT_SPX_HIGH_BETA_THRESHOLD
    spx_bear_adx_threshold: float = DEFAULT_SPX_BEAR_ADX_THRESHOLD
    spx_low_beta_threshold: float = DEFAULT_SPX_LOW_BETA_THRESHOLD
    portfolio_beta_threshold: float = DEFAULT_PORTFOLIO_BETA_THRESHOLD
    btc_high_beta_threshold: float = DEFAULT_BTC_HIGH_BETA_THRESHOLD
    btc_intraday_drop_threshold_pct: float = DEFAULT_BTC_INTRADAY_DROP_PCT
    require_correlation_for_diversifier: bool = True
    fomc_event_penalty: float = 0.30
    earnings_event_penalty: float = 0.50
    rates_negative_beta_penalty: float = 0.35
    spx_bearish_high_beta_penalty: float = 0.50
    diversifier_high_portfolio_beta_bonus: float = 0.25
    btc_contagion_penalty: float = 0.50

    def __post_init__(self) -> None:
        corr = _require_finite(self.min_abs_correlation, "min_abs_correlation")
        if corr < 0.0 or corr > 1.0:
            raise ValueError(
                f"min_abs_correlation debe estar en [0, 1]; se recibió {corr}."
            )

        win = _require_finite(self.event_window_hours, "event_window_hours")
        if win <= 0.0:
            raise ValueError(
                f"event_window_hours debe ser > 0; se recibió {win}."
            )

        rates_thr = _require_finite(self.rates_beta_threshold, "rates_beta_threshold")
        if rates_thr <= 0.0:
            raise ValueError("rates_beta_threshold debe ser > 0.")

        size_factor = _require_finite(
            self.rates_negative_size_factor, "rates_negative_size_factor"
        )
        if size_factor <= 0.0 or size_factor > 1.0:
            raise ValueError("rates_negative_size_factor debe estar en (0, 1].")

        tnx_rise = _require_finite(self.min_tnx_rise_bps, "min_tnx_rise_bps")
        if tnx_rise < 0.0:
            raise ValueError("min_tnx_rise_bps no puede ser negativo.")

        spx_hi = _require_finite(
            self.spx_high_beta_threshold, "spx_high_beta_threshold"
        )
        spx_lo = _require_finite(
            self.spx_low_beta_threshold, "spx_low_beta_threshold"
        )
        if spx_hi <= 0.0 or spx_lo <= 0.0 or spx_lo >= spx_hi:
            raise ValueError(
                "Se requiere 0 < spx_low_beta_threshold < spx_high_beta_threshold."
            )

        spx_adx = _require_finite(
            self.spx_bear_adx_threshold, "spx_bear_adx_threshold"
        )
        if spx_adx < 0.0 or spx_adx > 100.0:
            raise ValueError("spx_bear_adx_threshold debe estar en [0, 100].")

        _require_finite(self.portfolio_beta_threshold, "portfolio_beta_threshold")

        btc_thr = _require_finite(
            self.btc_high_beta_threshold, "btc_high_beta_threshold"
        )
        if btc_thr <= 0.0:
            raise ValueError("btc_high_beta_threshold debe ser > 0.")

        btc_drop = _require_finite(
            self.btc_intraday_drop_threshold_pct, "btc_intraday_drop_threshold_pct"
        )
        if btc_drop <= 0.0 or btc_drop >= 100.0:
            raise ValueError(
                "btc_intraday_drop_threshold_pct debe estar en (0, 100)."
            )

        for field_name in (
            "rates_positive_score_bonus",
            "fomc_event_penalty",
            "earnings_event_penalty",
            "rates_negative_beta_penalty",
            "spx_bearish_high_beta_penalty",
            "diversifier_high_portfolio_beta_bonus",
            "btc_contagion_penalty",
        ):
            val = _require_finite(getattr(self, field_name), field_name)
            if val < 0.0 or val > 1.0:
                raise ValueError(
                    f"{field_name} debe estar en [0, 1]; se recibió {val}."
                )


@dataclass(frozen=True, slots=True)
class EventWindowStatus:
    """Resultado causal de proximidad de eventos FOMC y *earnings* en ``(0, 48h]``."""

    as_of: datetime
    window_hours: float
    fomc_within_window: bool
    earnings_within_window: bool
    any_event_within_window: bool
    next_fomc_at: datetime | None
    hours_to_next_fomc: float | None
    next_earnings_at: datetime | None
    hours_to_next_earnings: float | None


@dataclass(frozen=True, slots=True)
class MacroEvaluation:
    """Evaluación completa de recomendaciones macro, flags operativos y score."""

    symbol: str
    recommendations: list[BetaRecommendation]
    macro_beta_score: float
    score_adjustment: float
    event_status: EventWindowStatus
    normalized_beta_us_rates: float | None
    rates_beta_unit: RatesBetaUnit | None
    block_new_longs: bool
    veto_long_imminent_event: bool
    strict_volatility_targeting: bool
    tighten_trailing_stop: bool
    position_size_multiplier: float
    prioritize_in_ranking: bool
    prioritize_diversifier: bool
    contagion_alert: bool


def _require_finite(value: object, field_name: str) -> float:
    """Convierte a ``float`` finito rechazando booleanos, cadenas y no finitos."""
    if value is None or isinstance(value, bool):
        raise ValueError(f"{field_name} debe ser un número finito; se recibió {value!r}.")
    if isinstance(value, (str, bytes)):
        raise ValueError(
            f"{field_name} debe ser numérico, no {type(value).__name__}."
        )
    try:
        numeric = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} inválido: {value!r}.") from exc
    if not math.isfinite(numeric):
        raise ValueError(f"{field_name} debe ser finito; se recibió {value!r}.")
    return numeric


def _parse_optional_finite(value: object, field_name: str) -> float | None:
    """Devuelve ``float`` finito o ``None`` para ``None``/``NaN``/``±inf``.

    Lanza ``ValueError`` ante tipos inválidos como ``bool`` o cadenas de texto.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(
            f"{field_name} no acepta booleanos; se recibió {value!r}."
        )
    if isinstance(value, (str, bytes)):
        raise ValueError(
            f"{field_name} debe ser numérico o None, no {type(value).__name__}."
        )
    if not isinstance(value, (int, float, Decimal)):
        try:
            numeric = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field_name} inválido: {value!r}.") from exc
    else:
        numeric = float(value)
    if not math.isfinite(numeric):
        return None
    return numeric


def _require_aware_datetime(value: object, field_name: str) -> datetime:
    """Exige un ``datetime`` con zona horaria válida y lo normaliza a UTC."""
    if not isinstance(value, datetime):
        raise ValueError(
            f"{field_name} debe ser datetime con zona horaria (AwareDatetime), "
            f"no {type(value).__name__}."
        )
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(
            f"{field_name} no puede ser naive (sin zona horaria): {value!r}."
        )
    return value.astimezone(UTC)


def _validate_symbol(symbol: object) -> str:
    if not isinstance(symbol, str):
        raise ValueError(f"symbol debe ser str; se recibió {type(symbol).__name__}.")
    cleaned = symbol.strip()
    if not cleaned:
        raise ValueError("symbol no puede estar vacío.")
    return cleaned


def _validate_rates_beta_unit(unit: RatesBetaUnit) -> Decimal:
    scale = _RATES_BETA_TO_PER_PCT_POINT_SCALES.get(unit)
    if scale is None:
        valid = ", ".join(sorted(_RATES_BETA_TO_PER_PCT_POINT_SCALES))
        raise ValueError(
            f"rates_beta_unit inválido: {unit!r}. Opciones válidas: {valid}."
        )
    return scale


def _extract_factor_metrics(
    beta: float | None,
    correlation: float | None,
    r2: float | None,
    *,
    factor: MacroFactor,
) -> tuple[float, float, float] | None:
    """Valida rangos finitos de ``(beta, correlation, r2)`` para un factor."""
    b_val = _parse_optional_finite(beta, f"beta({factor})")
    c_val = _parse_optional_finite(correlation, f"correlation({factor})")
    r2_val = _parse_optional_finite(r2, f"r2({factor})")

    if c_val is not None and (c_val < -1.0 or c_val > 1.0):
        raise ValueError(
            f"correlation({factor}) debe estar en [-1, 1]; se recibió {c_val}."
        )
    if r2_val is not None and (r2_val < 0.0 or r2_val > 1.0):
        raise ValueError(f"r2({factor}) debe estar en [0, 1]; se recibió {r2_val}.")

    if b_val is None or c_val is None or r2_val is None:
        return None
    return b_val, c_val, r2_val


def _validate_optional_bounded(
    value: float | None,
    *,
    field_name: str,
    low: float | None = None,
    high: float | None = None,
) -> float | None:
    parsed = _parse_optional_finite(value, field_name)
    if parsed is None:
        return None
    if low is not None and parsed < low:
        raise ValueError(f"{field_name} debe ser >= {low}; se recibió {parsed}.")
    if high is not None and parsed > high:
        raise ValueError(f"{field_name} debe ser <= {high}; se recibió {parsed}.")
    return parsed


def normalize_rates_beta(
    beta_us_rates: float | None,
    *,
    unit: RatesBetaUnit,
) -> float | None:
    """Convierte ``beta_us_rates`` a escala por punto porcentual de tasa (``per_pct_point``).

    ``app.quant.betas`` calcula ``beta_us_rates`` dividiendo el retorno decimal
    del activo por la variación en **puntos básicos (bps)** de ``^TNX`` cuando
    ``asset_return_unit="decimal"`` (escala ``"decimal_per_bp"``). Como
    ``+1.0`` punto porcentual de tasa equivale a ``+100 bps``, una lectura de
    ``-0.005`` en ``quant/betas.py`` corresponde a ``-0.5`` en la escala de los
    umbrales ``±0.5`` de la Sección 10.C de ``PLANIFICACION.md``.

    Args:
        beta_us_rates: Beta contra ``^TNX`` en la unidad declarada por ``unit``,
            o ``None``/no finito si no está disponible.
        unit: Unidad explícita de entrada (``"decimal_per_bp"``,
            ``"per_pct_point"``, ``"percent_per_bp"`` o ``"bps_per_bp"``).

    Returns:
        Beta normalizada a retorno decimal por cada ``+1.0`` punto porcentual
        de tasa (``per_pct_point``), o ``None`` si ``beta_us_rates`` es
        ``None``/``NaN``/no finito.

    Ejemplos:
        >>> normalize_rates_beta(-0.005, unit="decimal_per_bp")
        -0.5
        >>> normalize_rates_beta(-0.7, unit="per_pct_point")
        -0.7
        >>> normalize_rates_beta(-50.0, unit="bps_per_bp")
        -0.5
    """
    scale = _validate_rates_beta_unit(unit)
    parsed = _parse_optional_finite(beta_us_rates, "beta_us_rates")
    if parsed is None:
        return None
    scaled = float(Decimal(str(parsed)) * scale)
    if not math.isfinite(scaled):
        raise ValueError(
            f"Overflow al normalizar beta_us_rates={parsed!r} con unidad {unit!r}."
        )
    return scaled


def _evaluate_event_series(
    as_of_utc: datetime,
    events: Sequence[datetime],
    *,
    field_name: str,
    window: timedelta,
) -> tuple[bool, datetime | None, float | None]:
    """Evalúa causalmente eventos estrictamente posteriores a ``as_of_utc``."""
    closest_future: datetime | None = None
    closest_delta: timedelta | None = None
    in_window = False

    for idx, raw_dt in enumerate(events):
        event_utc = _require_aware_datetime(raw_dt, f"{field_name}[{idx}]")
        delta = event_utc - as_of_utc
        if delta <= timedelta(0):
            # Causalidad estricta: eventos pasados o simultáneos nunca son inminentes.
            continue
        if delta <= window:
            in_window = True
        if closest_delta is None or delta < closest_delta:
            closest_delta = delta
            closest_future = event_utc

    hours = (
        closest_delta.total_seconds() / 3600.0
        if closest_delta is not None
        else None
    )
    return in_window, closest_future, hours


def evaluate_event_window(
    as_of: AwareDatetime,
    *,
    fomc_events: Sequence[datetime] = (),
    earnings_events: Sequence[datetime] = (),
    window_hours: float = DEFAULT_EVENT_WINDOW_HOURS,
) -> EventWindowStatus:
    """Evalúa de forma estrictamente causal si hay FOMC o *earnings* en ``(0, window_hours]``.

    Solo se consideran inminentes eventos futuros cuyo delta respecto a ``as_of``
    pertenezca al intervalo semiabierto ``(0, window_hours]`` horas (en UTC).
    Eventos pasados o exactamente iguales a ``as_of`` se ignoran.

    Args:
        as_of: Timestamp de referencia con zona horaria (``AwareDatetime``).
        fomc_events: Secuencia de timestamps de decisiones FOMC con zona horaria.
        earnings_events: Secuencia de timestamps de *earnings* con zona horaria.
        window_hours: Ventana futura en horas (default ``48.0``).

    Returns:
        :class:`EventWindowStatus` con banderas de ventana y próximo evento futuro.

    Raises:
        ValueError: Si ``as_of`` o algún evento carece de zona horaria o si
            ``window_hours <= 0``.
    """
    as_of_utc = _require_aware_datetime(as_of, "as_of")
    win_hours = _require_finite(window_hours, "window_hours")
    if win_hours <= 0.0:
        raise ValueError(f"window_hours debe ser > 0; se recibió {win_hours}.")
    window = timedelta(hours=win_hours)

    fomc_near, next_fomc, hours_fomc = _evaluate_event_series(
        as_of_utc,
        fomc_events,
        field_name="fomc_events",
        window=window,
    )
    earn_near, next_earn, hours_earn = _evaluate_event_series(
        as_of_utc,
        earnings_events,
        field_name="earnings_events",
        window=window,
    )

    return EventWindowStatus(
        as_of=as_of_utc,
        window_hours=win_hours,
        fomc_within_window=fomc_near,
        earnings_within_window=earn_near,
        any_event_within_window=(fomc_near or earn_near),
        next_fomc_at=next_fomc,
        hours_to_next_fomc=hours_fomc,
        next_earnings_at=next_earn,
        hours_to_next_earnings=hours_earn,
    )


def _format_rates_scale_note(
    raw_beta: float,
    normalized_beta: float,
    unit: RatesBetaUnit,
) -> str:
    if unit == "decimal_per_bp":
        return (
            f"beta_rates={normalized_beta:.4g} por punto porcentual de tasa "
            f"(convertida desde {raw_beta:.6g} decimal/bp de quant/betas.py)"
        )
    return (
        f"beta_rates={normalized_beta:.4g} por punto porcentual de tasa "
        f"(unidad declarada: {unit})"
    )


def _evaluate_rates_factor(
    symbol: str,
    *,
    raw_beta: float | None,
    correlation: float | None,
    r2: float | None,
    rates_beta_unit: RatesBetaUnit | None,
    tnx_change_bps: float | None,
    event_status: EventWindowStatus,
    config: MacroConfig,
) -> tuple[BetaRecommendation | None, float | None, dict[str, Any]]:
    state: dict[str, Any] = {
        "score_delta": 0.0,
        "score_adjustment": 0.0,
        "tighten_trailing_stop": False,
        "size_multiplier": 1.0,
        "prioritize_in_ranking": False,
    }
    if rates_beta_unit is not None:
        _validate_rates_beta_unit(rates_beta_unit)

    raw_finite = _parse_optional_finite(raw_beta, "beta_us_rates")
    if raw_finite is not None and rates_beta_unit is None:
        raise ValueError(
            "Debe especificar explícitamente rates_beta_unit ('decimal_per_bp', "
            "'per_pct_point', 'percent_per_bp' o 'bps_per_bp') cuando provee "
            "beta_us_rates, para no asumir silenciosamente una escala incompatible "
            "con quant/betas.py."
        )

    metrics = _extract_factor_metrics(
        raw_beta, correlation, r2, factor=FACTOR_US_RATES
    )
    if metrics is None:
        return None, None, state

    raw_b, corr_val, r2_val = metrics
    assert rates_beta_unit is not None
    beta_pct_pt = normalize_rates_beta(raw_b, unit=rates_beta_unit)
    assert beta_pct_pt is not None

    if abs(corr_val) < config.min_abs_correlation:
        return None, beta_pct_pt, state

    tnx_rising = tnx_change_bps is not None and tnx_change_bps > config.min_tnx_rise_bps
    scale_note = _format_rates_scale_note(raw_b, beta_pct_pt, rates_beta_unit)

    # Regla 1: beta_rates < -0.5 y (FOMC en < 48 h o ^TNX al alza)
    if beta_pct_pt < -config.rates_beta_threshold and (
        event_status.fomc_within_window or tnx_rising
    ):
        triggers: list[str] = []
        if event_status.fomc_within_window and event_status.hours_to_next_fomc is not None:
            triggers.append(
                f"FOMC inminente en {event_status.hours_to_next_fomc:.1f} h "
                f"(ventana <= {event_status.window_hours:g} h)"
            )
        if tnx_rising and tnx_change_bps is not None:
            triggers.append(f"^TNX al alza ({tnx_change_bps:+.1f} bps)")

        size_pct = int(round(config.rates_negative_size_factor * 100))
        rec = BetaRecommendation(
            symbol=symbol,
            factor=FACTOR_US_RATES,
            beta=beta_pct_pt,
            correlation=corr_val,
            r2=r2_val,
            action=(
                f"Reducir tamaño de posición al {size_pct}%, ajustar trailing stop "
                "o esperar el dato"
            ),
            reason=(
                f"Sensibilidad negativa a tasas ({scale_note}, "
                f"correlación={corr_val:+.2f}, R²={r2_val:.2f}) con "
                + " y ".join(triggers)
                + "."
            ),
        )
        state["score_delta"] = -config.rates_negative_beta_penalty
        state["tighten_trailing_stop"] = True
        state["size_multiplier"] = config.rates_negative_size_factor
        return rec, beta_pct_pt, state

    # Regla 2: beta_rates > +0.5 con ^TNX al alza
    if beta_pct_pt > config.rates_beta_threshold and tnx_rising:
        assert tnx_change_bps is not None
        rec = BetaRecommendation(
            symbol=symbol,
            factor=FACTOR_US_RATES,
            beta=beta_pct_pt,
            correlation=corr_val,
            r2=r2_val,
            action=(
                f"Priorizar en el ranking; bonus/multiplicador de score "
                f"+{config.rates_positive_score_bonus:.2f}"
            ),
            reason=(
                f"Sensibilidad positiva a tasas ({scale_note}, "
                f"correlación={corr_val:+.2f}, R²={r2_val:.2f}) con ^TNX al alza "
                f"({tnx_change_bps:+.1f} bps)."
            ),
        )
        state["score_delta"] = config.rates_positive_score_bonus
        state["score_adjustment"] = config.rates_positive_score_bonus
        state["prioritize_in_ranking"] = True
        return rec, beta_pct_pt, state

    return None, beta_pct_pt, state


def _evaluate_spx_factor(
    symbol: str,
    *,
    beta_spx: float | None,
    correlation_spx: float | None,
    r2_spx: float | None,
    spx_adx: float | None,
    spx_plus_di: float | None,
    spx_minus_di: float | None,
    portfolio_beta: float | None,
    config: MacroConfig,
) -> tuple[BetaRecommendation | None, dict[str, Any]]:
    state: dict[str, Any] = {
        "score_delta": 0.0,
        "block_new_longs": False,
        "strict_volatility_targeting": False,
        "prioritize_in_ranking": False,
        "prioritize_diversifier": False,
    }
    metrics = _extract_factor_metrics(
        beta_spx, correlation_spx, r2_spx, factor=FACTOR_SPX
    )
    if metrics is None:
        return None, state

    beta_val, corr_val, r2_val = metrics
    passes_corr = abs(corr_val) >= config.min_abs_correlation

    # Regla 3: beta_spx > 1.3 y S&P en tendencia bajista (ADX > 25, -DI > +DI)
    spx_bearish = (
        spx_adx is not None
        and spx_plus_di is not None
        and spx_minus_di is not None
        and spx_adx > config.spx_bear_adx_threshold
        and spx_minus_di > spx_plus_di
    )
    if passes_corr and beta_val > config.spx_high_beta_threshold and spx_bearish:
        assert spx_adx is not None
        assert spx_plus_di is not None
        assert spx_minus_di is not None
        rec = BetaRecommendation(
            symbol=symbol,
            factor=FACTOR_SPX,
            beta=beta_val,
            correlation=corr_val,
            r2=r2_val,
            action="Bloquear compras (longs); aplicar Volatility Targeting estricto",
            reason=(
                f"Beta alta frente a ^GSPC (beta_spx={beta_val:.2f} > "
                f"{config.spx_high_beta_threshold:.2f}, correlación={corr_val:+.2f}, "
                f"R²={r2_val:.2f}) mientras el S&P 500 está en tendencia bajista "
                f"(ADX={spx_adx:.1f} > {config.spx_bear_adx_threshold:g}, "
                f"-DI={spx_minus_di:.1f} > +DI={spx_plus_di:.1f})."
            ),
        )
        state["score_delta"] = -config.spx_bearish_high_beta_penalty
        state["block_new_longs"] = True
        state["strict_volatility_targeting"] = True
        return rec, state

    # Regla 4: |beta_spx| < 0.3 -> diversificador; priorizar si portfolio_beta > 1.2
    diversifier_corr_ok = passes_corr or not config.require_correlation_for_diversifier
    if diversifier_corr_ok and abs(beta_val) < config.spx_low_beta_threshold:
        high_portfolio_beta = (
            portfolio_beta is not None
            and portfolio_beta > config.portfolio_beta_threshold
        )
        corr_context = (
            f"correlación={corr_val:+.2f} (|r| >= {config.min_abs_correlation:.2f}, "
            "activo defensivo de baja volatilidad relativa)"
            if passes_corr
            else f"correlación={corr_val:+.2f} (baja asociación lineal con ^GSPC)"
        )
        if high_portfolio_beta:
            assert portfolio_beta is not None
            action = (
                f"Priorizar como diversificador (beta de cartera {portfolio_beta:.2f} > "
                f"{config.portfolio_beta_threshold:.2f})"
            )
            portfolio_note = (
                f" la cartera actual supera beta {config.portfolio_beta_threshold:.2f} "
                f"(portfolio_beta={portfolio_beta:.2f}), por lo que se prioriza."
            )
            state["score_delta"] = config.diversifier_high_portfolio_beta_bonus
            state["prioritize_in_ranking"] = True
            state["prioritize_diversifier"] = True
        else:
            action = (
                f"Diversificador; priorizar si la cartera supera beta "
                f"{config.portfolio_beta_threshold:.2f}"
            )
            portfolio_note = (
                f" sin exceso de beta en cartera (portfolio_beta={portfolio_beta:.2f})."
                if portfolio_beta is not None
                else " beta de cartera no informada."
            )

        rec = BetaRecommendation(
            symbol=symbol,
            factor=FACTOR_SPX,
            beta=beta_val,
            correlation=corr_val,
            r2=r2_val,
            action=action,
            reason=(
                f"Baja exposición direccional al S&P 500 (|beta_spx|={abs(beta_val):.2f} "
                f"< {config.spx_low_beta_threshold:.2f}, {corr_context}, "
                f"R²={r2_val:.2f});" + portfolio_note
            ),
        )
        return rec, state

    return None, state


def _evaluate_btc_factor(
    symbol: str,
    *,
    beta_btc: float | None,
    correlation_btc: float | None,
    r2_btc: float | None,
    btc_intraday_return_pct: float | None,
    config: MacroConfig,
) -> tuple[BetaRecommendation | None, dict[str, Any]]:
    state: dict[str, Any] = {
        "score_delta": 0.0,
        "block_new_longs": False,
        "tighten_trailing_stop": False,
        "contagion_alert": False,
    }
    metrics = _extract_factor_metrics(
        beta_btc, correlation_btc, r2_btc, factor=FACTOR_BTC
    )
    if metrics is None:
        return None, state

    beta_val, corr_val, r2_val = metrics
    if abs(corr_val) < config.min_abs_correlation:
        return None, state

    btc_crash = (
        btc_intraday_return_pct is not None
        and btc_intraday_return_pct < -config.btc_intraday_drop_threshold_pct
    )
    if beta_val > config.btc_high_beta_threshold and btc_crash:
        assert btc_intraday_return_pct is not None
        rec = BetaRecommendation(
            symbol=symbol,
            factor=FACTOR_BTC,
            beta=beta_val,
            correlation=corr_val,
            r2=r2_val,
            action=(
                "Alerta de contagio: estrechar trailing stop y prohibir nuevos "
                "longs hasta estabilización"
            ),
            reason=(
                f"Alta beta frente a BTCUSDT (beta_btc={beta_val:.2f} > "
                f"{config.btc_high_beta_threshold:.2f}, correlación={corr_val:+.2f}, "
                f"R²={r2_val:.2f}) con caída intradiaria de BTC de "
                f"{btc_intraday_return_pct:.2f}% (supera caída de "
                f"{config.btc_intraday_drop_threshold_pct:g}%)."
            ),
        )
        state["score_delta"] = -config.btc_contagion_penalty
        state["block_new_longs"] = True
        state["tighten_trailing_stop"] = True
        state["contagion_alert"] = True
        return rec, state

    return None, state


def evaluate_macro_rules(
    symbol: str,
    *,
    as_of: AwareDatetime,
    beta_us_rates: float | None = None,
    correlation_us_rates: float | None = None,
    r2_us_rates: float | None = None,
    rates_beta_unit: RatesBetaUnit | None = None,
    beta_spx: float | None = None,
    correlation_spx: float | None = None,
    r2_spx: float | None = None,
    beta_btc: float | None = None,
    correlation_btc: float | None = None,
    r2_btc: float | None = None,
    fomc_events: Sequence[datetime] = (),
    earnings_events: Sequence[datetime] = (),
    tnx_change_bps: float | None = None,
    spx_adx: float | None = None,
    spx_plus_di: float | None = None,
    spx_minus_di: float | None = None,
    portfolio_beta: float | None = None,
    btc_intraday_return_pct: float | None = None,
    config: MacroConfig | None = None,
) -> MacroEvaluation:
    """Evalúa todas las reglas macro (Sección 10.C) y devuelve recomendaciones, flags y score.

    Nota crítica sobre unidades de ``beta_us_rates``:
        ``quant/betas.py`` emite ``beta_us_rates`` en ``"decimal_per_bp"`` cuando
        ``asset_return_unit="decimal"`` (retorno decimal por ``+1 bp`` de
        ``^TNX``), escala 100 veces menor que ``"per_pct_point"`` (``±0.5`` en el
        plan). Por ello debe indicarse ``rates_beta_unit`` explícitamente siempre
        que se pase un valor numérico finito en ``beta_us_rates``.

    Args:
        symbol: Ticker del activo evaluado (ej. ``"AAPL"``, ``"GGAL"``).
        as_of: Timestamp de referencia con zona horaria (``AwareDatetime``).
        beta_us_rates: Beta rolling contra ``^TNX`` (en la unidad declarada en
            ``rates_beta_unit``).
        correlation_us_rates: Correlación de Pearson contra ``^TNX`` en ``[-1, 1]``.
        r2_us_rates: R² contra ``^TNX`` en ``[0, 1]``.
        rates_beta_unit: Unidad explícita de ``beta_us_rates`` (``"decimal_per_bp"``,
            ``"per_pct_point"``, ``"percent_per_bp"`` o ``"bps_per_bp"``).
        beta_spx: Beta rolling adimensional contra ``^GSPC``.
        correlation_spx: Correlación de Pearson contra ``^GSPC`` en ``[-1, 1]``.
        r2_spx: R² contra ``^GSPC`` en ``[0, 1]``.
        beta_btc: Beta rolling adimensional contra ``BTCUSDT``.
        correlation_btc: Correlación de Pearson contra ``BTCUSDT`` en ``[-1, 1]``.
        r2_btc: R² contra ``BTCUSDT`` en ``[0, 1]``.
        fomc_events: Timestamps con zona horaria de decisiones FOMC.
        earnings_events: Timestamps con zona horaria de *earnings* del activo.
        tnx_change_bps: Variación de ``^TNX`` en puntos básicos (``> 0`` = alza).
        spx_adx: ADX(14) del S&P 500 en ``[0, 100]``.
        spx_plus_di: +DI(14) del S&P 500 en ``[0, 100]``.
        spx_minus_di: -DI(14) del S&P 500 en ``[0, 100]``.
        portfolio_beta: Beta agregada actual de la cartera contra ``^GSPC``.
        btc_intraday_return_pct: Retorno intradiario de ``BTCUSDT`` en puntos
            porcentuales (ej. ``-3.5`` representa caída de ``3.5 %``).
        config: Configuración opcional de umbrales y penalizaciones.

    Returns:
        :class:`MacroEvaluation` con recomendaciones ``BetaRecommendation``,
        componente ``macro_beta_score`` en ``[-1, 1]``, estado de eventos y
        banderas operativas.
    """
    clean_symbol = _validate_symbol(symbol)
    cfg = config if config is not None else MacroConfig()

    event_status = evaluate_event_window(
        as_of,
        fomc_events=fomc_events,
        earnings_events=earnings_events,
        window_hours=cfg.event_window_hours,
    )

    tnx_chg = _validate_optional_bounded(tnx_change_bps, field_name="tnx_change_bps")
    adx_val = _validate_optional_bounded(
        spx_adx, field_name="spx_adx", low=0.0, high=100.0
    )
    pdi_val = _validate_optional_bounded(
        spx_plus_di, field_name="spx_plus_di", low=0.0, high=100.0
    )
    mdi_val = _validate_optional_bounded(
        spx_minus_di, field_name="spx_minus_di", low=0.0, high=100.0
    )
    port_beta = _validate_optional_bounded(portfolio_beta, field_name="portfolio_beta")
    btc_ret_pct = _validate_optional_bounded(
        btc_intraday_return_pct, field_name="btc_intraday_return_pct", low=-100.0
    )

    rates_rec, norm_rates_beta, rates_state = _evaluate_rates_factor(
        clean_symbol,
        raw_beta=beta_us_rates,
        correlation=correlation_us_rates,
        r2=r2_us_rates,
        rates_beta_unit=rates_beta_unit,
        tnx_change_bps=tnx_chg,
        event_status=event_status,
        config=cfg,
    )
    spx_rec, spx_state = _evaluate_spx_factor(
        clean_symbol,
        beta_spx=beta_spx,
        correlation_spx=correlation_spx,
        r2_spx=r2_spx,
        spx_adx=adx_val,
        spx_plus_di=pdi_val,
        spx_minus_di=mdi_val,
        portfolio_beta=port_beta,
        config=cfg,
    )
    btc_rec, btc_state = _evaluate_btc_factor(
        clean_symbol,
        beta_btc=beta_btc,
        correlation_btc=correlation_btc,
        r2_btc=r2_btc,
        btc_intraday_return_pct=btc_ret_pct,
        config=cfg,
    )

    recommendations = [
        rec for rec in (rates_rec, spx_rec, btc_rec) if rec is not None
    ]

    raw_score = (
        rates_state["score_delta"]
        + spx_state["score_delta"]
        + btc_state["score_delta"]
    )
    if event_status.fomc_within_window:
        raw_score -= cfg.fomc_event_penalty
    if event_status.earnings_within_window:
        raw_score -= cfg.earnings_event_penalty
    macro_beta_score = max(-1.0, min(1.0, raw_score))

    return MacroEvaluation(
        symbol=clean_symbol,
        recommendations=recommendations,
        macro_beta_score=macro_beta_score,
        score_adjustment=rates_state["score_adjustment"],
        event_status=event_status,
        normalized_beta_us_rates=norm_rates_beta,
        rates_beta_unit=rates_beta_unit,
        block_new_longs=(
            spx_state["block_new_longs"] or btc_state["block_new_longs"]
        ),
        veto_long_imminent_event=event_status.any_event_within_window,
        strict_volatility_targeting=spx_state["strict_volatility_targeting"],
        tighten_trailing_stop=(
            rates_state["tighten_trailing_stop"] or btc_state["tighten_trailing_stop"]
        ),
        position_size_multiplier=rates_state["size_multiplier"],
        prioritize_in_ranking=(
            rates_state["prioritize_in_ranking"]
            or spx_state["prioritize_in_ranking"]
        ),
        prioritize_diversifier=spx_state["prioritize_diversifier"],
        contagion_alert=btc_state["contagion_alert"],
    )


def evaluate_macro_recommendations(
    symbol: str,
    *,
    as_of: AwareDatetime,
    beta_us_rates: float | None = None,
    correlation_us_rates: float | None = None,
    r2_us_rates: float | None = None,
    rates_beta_unit: RatesBetaUnit | None = None,
    beta_spx: float | None = None,
    correlation_spx: float | None = None,
    r2_spx: float | None = None,
    beta_btc: float | None = None,
    correlation_btc: float | None = None,
    r2_btc: float | None = None,
    fomc_events: Sequence[datetime] = (),
    earnings_events: Sequence[datetime] = (),
    tnx_change_bps: float | None = None,
    spx_adx: float | None = None,
    spx_plus_di: float | None = None,
    spx_minus_di: float | None = None,
    portfolio_beta: float | None = None,
    btc_intraday_return_pct: float | None = None,
    config: MacroConfig | None = None,
) -> list[BetaRecommendation]:
    """Genera ``list[BetaRecommendation]`` para ``^TNX``, ``^GSPC`` y ``BTCUSDT``.

    Es un wrapper directo sobre :func:`evaluate_macro_rules` que devuelve
    únicamente la lista ordenada de recomendaciones Pydantic validadas por
    ``app.schemas.contracts.BetaRecommendation``.

    Ver la documentación de :func:`evaluate_macro_rules` y del módulo para el
    detalle completo de unidades de ``beta_us_rates`` (``rates_beta_unit``),
    filtro de correlación ``|correlation| >= 0.35`` y causalidad de ventana de
    48 horas.
    """
    return evaluate_macro_rules(
        symbol,
        as_of=as_of,
        beta_us_rates=beta_us_rates,
        correlation_us_rates=correlation_us_rates,
        r2_us_rates=r2_us_rates,
        rates_beta_unit=rates_beta_unit,
        beta_spx=beta_spx,
        correlation_spx=correlation_spx,
        r2_spx=r2_spx,
        beta_btc=beta_btc,
        correlation_btc=correlation_btc,
        r2_btc=r2_btc,
        fomc_events=fomc_events,
        earnings_events=earnings_events,
        tnx_change_bps=tnx_change_bps,
        spx_adx=spx_adx,
        spx_plus_di=spx_plus_di,
        spx_minus_di=spx_minus_di,
        portfolio_beta=portfolio_beta,
        btc_intraday_return_pct=btc_intraday_return_pct,
        config=config,
    ).recommendations


def compute_macro_beta_score(
    *,
    as_of: AwareDatetime,
    beta_us_rates: float | None = None,
    correlation_us_rates: float | None = None,
    r2_us_rates: float | None = None,
    rates_beta_unit: RatesBetaUnit | None = None,
    beta_spx: float | None = None,
    correlation_spx: float | None = None,
    r2_spx: float | None = None,
    beta_btc: float | None = None,
    correlation_btc: float | None = None,
    r2_btc: float | None = None,
    fomc_events: Sequence[datetime] = (),
    earnings_events: Sequence[datetime] = (),
    tnx_change_bps: float | None = None,
    spx_adx: float | None = None,
    spx_plus_di: float | None = None,
    spx_minus_di: float | None = None,
    portfolio_beta: float | None = None,
    btc_intraday_return_pct: float | None = None,
    config: MacroConfig | None = None,
) -> float:
    """Calcula la contribución pura ``macro_beta`` en ``[-1.0, 1.0]`` (Sección 10.B).

    Combina:
    - Penalizaciones por eventos inminentes en ``(0, 48h]`` (FOMC y *earnings*),
      incluso si faltan lecturas de betas.
    - Ajustes de las 5 reglas de la matriz macro (penalización por tasas con
      beta negativa, bonus ``+0.15`` por tasas con beta positiva, penalización
      por S&P bajista con beta alta, bonus diversificador con cartera de beta
      ``> 1.2`` y penalización por contagio BTC).
    - Acotación determinística final al intervalo ``[-1.0, 1.0]``.
    """
    return evaluate_macro_rules(
        "_SCORE_",
        as_of=as_of,
        beta_us_rates=beta_us_rates,
        correlation_us_rates=correlation_us_rates,
        r2_us_rates=r2_us_rates,
        rates_beta_unit=rates_beta_unit,
        beta_spx=beta_spx,
        correlation_spx=correlation_spx,
        r2_spx=r2_spx,
        beta_btc=beta_btc,
        correlation_btc=correlation_btc,
        r2_btc=r2_btc,
        fomc_events=fomc_events,
        earnings_events=earnings_events,
        tnx_change_bps=tnx_change_bps,
        spx_adx=spx_adx,
        spx_plus_di=spx_plus_di,
        spx_minus_di=spx_minus_di,
        portfolio_beta=portfolio_beta,
        btc_intraday_return_pct=btc_intraday_return_pct,
        config=config,
    ).macro_beta_score


def evaluate_macro_from_betas_snapshot(
    symbol: str,
    snapshot: MacroBetasSnapshot[Any],
    *,
    as_of: AwareDatetime,
    rates_beta_unit: RatesBetaUnit = "decimal_per_bp",
    fomc_events: Sequence[datetime] = (),
    earnings_events: Sequence[datetime] = (),
    tnx_change_bps: float | None = None,
    spx_adx: float | None = None,
    spx_plus_di: float | None = None,
    spx_minus_di: float | None = None,
    portfolio_beta: float | None = None,
    btc_intraday_return_pct: float | None = None,
    config: MacroConfig | None = None,
) -> MacroEvaluation:
    """Adaptador directo desde :class:`app.quant.betas.MacroBetasSnapshot`.

    Usa por defecto ``rates_beta_unit="decimal_per_bp"`` porque
    ``rolling_macro_betas(..., asset_return_unit="decimal")`` expresa
    ``beta_us_rates`` en retorno decimal por ``+1 bp`` de ``^TNX``. Si el
    snapshot se generó con ``asset_return_unit="percent"`` o ``"bps"``, debe
    informarse ``"percent_per_bp"`` o ``"bps_per_bp"`` explícitamente.
    """
    return evaluate_macro_rules(
        symbol,
        as_of=as_of,
        beta_us_rates=snapshot.beta_us_rates,
        correlation_us_rates=snapshot.correlation_us_rates,
        r2_us_rates=snapshot.r2_us_rates,
        rates_beta_unit=rates_beta_unit,
        beta_spx=snapshot.beta_spx,
        correlation_spx=snapshot.correlation_spx,
        r2_spx=snapshot.r2_spx,
        beta_btc=snapshot.beta_btc,
        correlation_btc=snapshot.correlation_btc,
        r2_btc=snapshot.r2_btc,
        fomc_events=fomc_events,
        earnings_events=earnings_events,
        tnx_change_bps=tnx_change_bps,
        spx_adx=spx_adx,
        spx_plus_di=spx_plus_di,
        spx_minus_di=spx_minus_di,
        portfolio_beta=portfolio_beta,
        btc_intraday_return_pct=btc_intraday_return_pct,
        config=config,
    )
