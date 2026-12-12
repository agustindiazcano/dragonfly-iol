"""Motor puro de scoring ponderado y decisiones simuladas de apertura y cierre.

Módulo determinístico en Python estándar + contratos de ``app.schemas.contracts``
(sin I/O, base de datos, red, dependencias externas ni emisión de órdenes reales)
correspondiente a la Tarea 11 (``PLANIFICACION.md``, secciones 10.B y 11).

Componentes normalizados a ``[-1.0, +1.0]``
--------------------------------------------
1. ``macd`` (``S_trend``):
   Combina posición y pendiente del histograma ``hist = macd - dea``.
   Si se dispone de ``reference_price > 0`` (por ejemplo ``close`` o ``bb_mid``)
   y/o de ``macd`` y ``dea``, normaliza de manera invariante a la escala del
   activo mediante ``tanh``. Si falta el punto previo, evalúa solo posición.
2. ``adx`` (``S_adx``):
   Dirección neta ``(+DI - -DI) / (+DI + -DI)`` modulada por fuerza de ``adx``
   (en ``[0, 100]``) y su pendiente opcional ``adx - prev_adx``.
3. ``bollinger`` (``S_bollinger``):
   Posición relativa ``%B = (close - bb_lower) / (bb_upper - bb_lower)`` mapeada
   linealmente a ``[-1.0, +1.0]`` mediante ``clamp(2 * %B - 1, -1, 1)``.
   Si ``bb_upper == bb_lower`` (canal colapsado), devuelve ``0.0`` de forma segura.
4. ``rvol`` (``S_rvol``):
   Confirmación por volumen relativa a ``rvol = 1.0``.
   Convención explícita de signo/dirección:
   - Magnitud base: ``base = clamp(rvol - 1.0, -1.0, 1.0)`` (``rvol < 1.0`` es
     negativo y atenúa; ``rvol == 1.0`` es neutro ``0.0``; ``rvol >= 2.0`` satura
     en ``+1.0``).
   - Dirección: cuando se provee ``direction`` en ``[-1.0, 1.0]`` (o se infiere
     continuamente a partir de ``S_trend`` y ``S_adx`` al componer los cinco
     componentes), ``S_rvol = direction * base``. Así:
     * ``rvol > 1`` **amplifica** en el sentido de la tendencia (alcista ``> 0``,
       bajista ``< 0``);
     * ``rvol < 1`` **atenúa** el score hacia ``0`` (resta en sesgo alcista y
       suma en sesgo bajista);
     * si ``direction`` es ``None`` en la función aislada, asume sesgo alcista
       (``+1.0``).
5. ``macro_beta`` (``S_macro_beta``):
   Recibido como parámetro ya calculado en ``[-1.0, 1.0]`` (por ejemplo desde
   ``quant/macro.py`` sin importarlo) y con penalización determinística opcional
   cuando faltan menos de ``48`` horas para FOMC o earnings.

Reglas simuladas por defecto (Sección 11 del plan)
--------------------------------------------------
- **Apertura (LONG)**:
  ``score >= 0.60`` **y** ``adx >= 22.0`` **y** sin veto por evento de alto
  riesgo (``HIGH_RISK_EVENT`` o FOMC/earnings en ``< 48 h``) **y** sin mercado
  ``SIDEWAYS`` sin rango viable (``sideways_range_viable is not True``) **y**
  sin cierre EOD activo.
- **Cierre**:
  Cualquiera de: ``score <= 0.10``, ``trailing_stop_triggered``,
  ``stop_loss_triggered``, ``take_profit_triggered`` o ``eod_close_triggered``
  (cuando ``daytrading_enabled`` es ``True``).

Tratamiento de datos insuficientes y causalidad
-----------------------------------------------
- ``None``, ``NaN``, ``+inf`` y ``-inf`` en entradas requeridas se reportan
  explícitamente sin inventar valores ni rellenar datos faltantes:
  * Los componentes faltantes devuelven ``None``.
  * En evaluación de entrada, la acción es ``"HOLD"`` con ``insufficient_data=True``.
  * En evaluación de salida con posición abierta, los disparadores de riesgo
    (stop loss, trailing stop, take profit, EOD) siguen cerrando la posición
    aunque falte el score; si no hay disparadores activos y falta el score,
    devuelve ``"HOLD"``.
- Nunca se usan observaciones futuras: si ``prev_snapshot`` o ``as_of`` violan
  el orden cronológico estricto, se lanza ``ValueError``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
import math
from typing import Literal

from app.schemas.contracts import (
    BacktestConfig,
    IndicatorSnapshot,
    Regime,
    ScoreComponents,
    ScoreResult,
    ScoreWeights,
)

DEFAULT_ENTRY_THRESHOLD: float = 0.60
DEFAULT_EXIT_THRESHOLD: float = 0.10
DEFAULT_MIN_ADX: float = 22.0
DEFAULT_EVENT_VETO_HOURS: float = 48.0
DEFAULT_EVENT_MACRO_PENALTY: float = 0.50
DEFAULT_MACD_SLOPE_WEIGHT: float = 0.35

_BB_SPAN_EPS: float = 1e-12
_DIRECTION_SATURATION_LEVEL: float = 0.25

NumericInput = int | float | Decimal
StrategyType = Literal["TREND", "MEAN_REVERSION", "CUSTOM_DSL"]
TradeAction = Literal["OPEN_LONG", "CLOSE", "HOLD"]
ExitReason = Literal[
    "SCORE_EXIT",
    "TRAILING_STOP",
    "STOP_LOSS",
    "TAKE_PROFIT",
    "EOD_FLAT",
]

__all__ = [
    "DEFAULT_ENTRY_THRESHOLD",
    "DEFAULT_EVENT_MACRO_PENALTY",
    "DEFAULT_EVENT_VETO_HOURS",
    "DEFAULT_EXIT_THRESHOLD",
    "DEFAULT_MACD_SLOPE_WEIGHT",
    "DEFAULT_MIN_ADX",
    "EntryDecision",
    "ExitDecision",
    "ExitReason",
    "NumericInput",
    "ScoreComponentsResult",
    "ScoreEvaluation",
    "ScoreRuleConfig",
    "StrategyType",
    "TradeAction",
    "build_score_result",
    "compute_adx_component",
    "compute_bollinger_component",
    "compute_macro_beta_component",
    "compute_macd_component",
    "compute_rvol_component",
    "compute_score_components",
    "compute_weighted_score",
    "evaluate_entry_signal",
    "evaluate_exit_signal",
    "evaluate_score_from_snapshot",
    "select_strategy",
]


def _coerce_finite_float(value: object, *, field_name: str = "valor") -> float | None:
    """Convierte un escalar numérico a ``float`` finito; devuelve ``None`` si falta o es no finito."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise TypeError(f"{field_name} no puede ser booleano; se recibió {value!r}.")
    if not isinstance(value, (int, float, Decimal)):
        raise TypeError(
            f"{field_name} debe ser numérico (int, float, Decimal) o None; "
            f"se recibió {type(value).__name__}."
        )
    try:
        numeric = float(value)
    except (OverflowError, ValueError):
        return None
    return numeric if math.isfinite(numeric) else None


def _require_finite_config_float(value: object, field_name: str) -> float:
    """Exige un parámetro de configuración numérico finito y no booleano."""
    numeric = _coerce_finite_float(value, field_name=field_name)
    if numeric is None:
        raise ValueError(f"{field_name} debe ser un número finito; se recibió {value!r}.")
    return numeric


def _clamp_score(value: float) -> float:
    """Acota estrictamente a ``[-1.0, 1.0]`` evitando ``-0.0`` y desbordes de redondeo."""
    clamped = max(-1.0, min(1.0, value))
    return 0.0 if clamped == 0.0 else clamped


def _validate_range(
    value: float,
    *,
    low: float,
    high: float,
    field_name: str,
) -> float:
    if value < low or value > high:
        raise ValueError(
            f"{field_name} debe estar en [{low:g}, {high:g}]; se recibió {value!r}."
        )
    return value


def _validate_aware_datetime(dt: datetime, field_name: str) -> datetime:
    if not isinstance(dt, datetime):
        raise TypeError(f"{field_name} debe ser datetime; se recibió {type(dt).__name__}.")
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"{field_name} debe ser un datetime timezone-aware (AwareDatetime).")
    return dt


def _is_imminent_event(
    *,
    regime: Regime | None = None,
    high_risk_event: bool = False,
    hours_to_fomc: NumericInput | None = None,
    hours_to_earnings: NumericInput | None = None,
    event_veto_hours: float = DEFAULT_EVENT_VETO_HOURS,
) -> tuple[bool, tuple[str, ...]]:
    """Determina si existe veto activo por evento de alto riesgo o calendario < 48 h."""
    veto_hours = _require_finite_config_float(event_veto_hours, "event_veto_hours")
    if veto_hours < 0.0:
        raise ValueError(f"event_veto_hours debe ser >= 0; se recibió {veto_hours!r}.")

    triggers: list[str] = []
    if regime == "HIGH_RISK_EVENT":
        triggers.append("régimen HIGH_RISK_EVENT")
    if high_risk_event:
        triggers.append("bandera high_risk_event activa")

    fomc_h = _coerce_finite_float(hours_to_fomc, field_name="hours_to_fomc")
    if fomc_h is not None and 0.0 <= fomc_h < veto_hours:
        triggers.append(f"reunión FOMC en {fomc_h:.1f} h (< {veto_hours:g} h)")

    earnings_h = _coerce_finite_float(hours_to_earnings, field_name="hours_to_earnings")
    if earnings_h is not None and 0.0 <= earnings_h < veto_hours:
        triggers.append(f"earnings en {earnings_h:.1f} h (< {veto_hours:g} h)")

    return bool(triggers), tuple(triggers)


@dataclass(frozen=True, slots=True)
class ScoreRuleConfig:
    """Umbrales configurables del scoring ponderado y reglas de apertura/cierre.

    Compatible directamente con ``BacktestConfig.entry_threshold``,
    ``BacktestConfig.exit_threshold``, ``BacktestConfig.weights`` y
    ``BacktestConfig.daytrading_enabled`` mediante :meth:`from_backtest_config`.

    Atributos:
        weights: Pesos de los cinco componentes (suman ``1.0``).
        entry_threshold: Score mínimo en ``[-1, 1]`` para abrir ``LONG`` (default ``0.60``).
        exit_threshold: Score máximo en ``[-1, 1]`` para cerrar por señal (default ``0.10``).
        min_adx: ADX mínimo en ``[0, 100]`` requerido para abrir ``LONG`` (default ``22.0``).
        event_veto_hours: Ventana previa en horas para veto/penalización por FOMC o
            earnings (default ``48.0``).
        event_macro_penalty: Penalización restada a ``macro_beta`` dentro de
            ``event_veto_hours`` antes de acotar a ``[-1, 1]`` (default ``0.50``).
        daytrading_enabled: Si está activo, ``eod_close_triggered`` dispara cierre EOD
            y bloquea nuevas aperturas al cierre.
    """

    weights: ScoreWeights = field(default_factory=ScoreWeights)
    entry_threshold: float = DEFAULT_ENTRY_THRESHOLD
    exit_threshold: float = DEFAULT_EXIT_THRESHOLD
    min_adx: float = DEFAULT_MIN_ADX
    event_veto_hours: float = DEFAULT_EVENT_VETO_HOURS
    event_macro_penalty: float = DEFAULT_EVENT_MACRO_PENALTY
    daytrading_enabled: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.weights, ScoreWeights):
            raise TypeError("weights debe ser una instancia de ScoreWeights.")
        entry = _validate_range(
            _require_finite_config_float(self.entry_threshold, "entry_threshold"),
            low=-1.0,
            high=1.0,
            field_name="entry_threshold",
        )
        exit_thr = _validate_range(
            _require_finite_config_float(self.exit_threshold, "exit_threshold"),
            low=-1.0,
            high=1.0,
            field_name="exit_threshold",
        )
        if exit_thr >= entry:
            raise ValueError(
                f"exit_threshold ({exit_thr}) debe ser estrictamente menor que "
                f"entry_threshold ({entry})."
            )
        min_adx_val = _validate_range(
            _require_finite_config_float(self.min_adx, "min_adx"),
            low=0.0,
            high=100.0,
            field_name="min_adx",
        )
        veto_h = _require_finite_config_float(self.event_veto_hours, "event_veto_hours")
        if veto_h < 0.0:
            raise ValueError(f"event_veto_hours debe ser >= 0; se recibió {veto_h!r}.")
        penalty = _validate_range(
            _require_finite_config_float(self.event_macro_penalty, "event_macro_penalty"),
            low=0.0,
            high=2.0,
            field_name="event_macro_penalty",
        )
        if not isinstance(self.daytrading_enabled, bool):
            raise TypeError("daytrading_enabled debe ser booleano.")

        object.__setattr__(self, "entry_threshold", entry)
        object.__setattr__(self, "exit_threshold", exit_thr)
        object.__setattr__(self, "min_adx", min_adx_val)
        object.__setattr__(self, "event_veto_hours", veto_h)
        object.__setattr__(self, "event_macro_penalty", penalty)

    @classmethod
    def from_backtest_config(
        cls,
        config: BacktestConfig,
        *,
        min_adx: float = DEFAULT_MIN_ADX,
        event_veto_hours: float = DEFAULT_EVENT_VETO_HOURS,
        event_macro_penalty: float = DEFAULT_EVENT_MACRO_PENALTY,
    ) -> ScoreRuleConfig:
        """Construye ``ScoreRuleConfig`` reutilizando umbrales, pesos y daytrading de ``BacktestConfig``."""
        return cls(
            weights=config.weights,
            entry_threshold=float(config.entry_threshold),
            exit_threshold=float(config.exit_threshold),
            min_adx=min_adx,
            event_veto_hours=event_veto_hours,
            event_macro_penalty=event_macro_penalty,
            daytrading_enabled=config.daytrading_enabled,
        )


@dataclass(frozen=True, slots=True)
class ScoreComponentsResult:
    """Resultado de construir los cinco componentes normalizados del score.

    Atributos:
        components: Instancia validada de ``ScoreComponents`` si todos los
            indicadores requeridos estuvieron presentes y finitos; ``None`` en
            caso contrario.
        missing_fields: Tupla ordenada de nombres de componentes o entradas
            faltantes / no finitas.
    """

    components: ScoreComponents | None
    missing_fields: tuple[str, ...]

    @property
    def is_complete(self) -> bool:
        """Indica si los cinco componentes normalizados están disponibles."""
        return self.components is not None


@dataclass(frozen=True, slots=True)
class EntryDecision:
    """Resultado explícito de la regla simulada de apertura ``LONG``."""

    should_open: bool
    action: Literal["OPEN_LONG", "HOLD"]
    insufficient_data: bool
    blocked_by_adx: bool
    blocked_by_event: bool
    blocked_by_sideways: bool
    blocked_by_eod: bool
    blocked_by_threshold: bool
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ExitDecision:
    """Resultado explícito de la regla simulada de cierre de posición."""

    should_close: bool
    action: Literal["CLOSE", "HOLD"]
    insufficient_data: bool
    primary_reason: ExitReason | None
    exit_reasons: tuple[ExitReason, ...]
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ScoreEvaluation:
    """Evaluación integral de score, estrategia y decisión simulada sobre un snapshot.

    Atributos:
        symbol: Símbolo del activo evaluado.
        timestamp: Timestamp ``AwareDatetime`` del snapshot evaluado.
        action: Acción simulada resultante (``"OPEN_LONG"``, ``"CLOSE"`` o ``"HOLD"``).
        score: Score ponderado en ``[-1.0, +1.0]``, o ``None`` ante datos insuficientes.
        components: ``ScoreComponents`` si los cinco componentes son finitos, o ``None``.
        regime: Régimen efectivo (``"TRENDING"``, ``"SIDEWAYS"``, ``"HIGH_RISK_EVENT"``)
            o ``None`` si el snapshot estaba en estado indeterminado/calentamiento.
        strategy: Estrategia sugerida (``"TREND"``, ``"MEAN_REVERSION"`` o ``None``).
        score_result: Modelo ``ScoreResult`` completo cuando existen los cinco
            componentes y un régimen definido; ``None`` durante calentamiento o
            régimen indeterminado.
        entry_decision: Detalle de evaluación de apertura (cuando ``in_position=False``).
        exit_decision: Detalle de evaluación de cierre (cuando ``in_position=True``).
        insufficient_data: ``True`` si faltaron entradas requeridas para el score o ADX.
        missing_fields: Lista de campos faltantes o no finitos detectados.
        reasons: Explicación auditable de la decisión tomada.
    """

    symbol: str
    timestamp: datetime | None
    action: TradeAction
    score: float | None
    components: ScoreComponents | None
    regime: Regime | None
    strategy: StrategyType | None
    score_result: ScoreResult | None
    entry_decision: EntryDecision | None
    exit_decision: ExitDecision | None
    insufficient_data: bool
    missing_fields: tuple[str, ...]
    reasons: tuple[str, ...]


def compute_macd_component(
    *,
    macd: NumericInput | None = None,
    dea: NumericInput | None = None,
    macd_hist: NumericInput | None = None,
    prev_macd_hist: NumericInput | None = None,
    prev_macd: NumericInput | None = None,
    prev_dea: NumericInput | None = None,
    reference_price: NumericInput | None = None,
    scale: NumericInput | None = None,
    slope_weight: float = DEFAULT_MACD_SLOPE_WEIGHT,
) -> float | None:
    """Normaliza ``S_trend`` a ``[-1.0, +1.0]`` a partir de posición y pendiente de ``macd - dea``.

    Entradas y unidades:
        macd, dea, macd_hist: Lecturas actuales de MACD, línea de señal DEA e
            histograma ``macd - dea`` en unidades de precio. Se puede pasar
            ``macd_hist`` directamente o ``macd`` y ``dea`` para derivarlo.
        prev_macd_hist, prev_macd, prev_dea: Lecturas opcionales de la barra
            inmediatamente anterior para incorporar la pendiente ``hist - prev_hist``.
        reference_price: Precio de referencia positivo opcional (``close`` o
            ``bb_mid``) para volver el escalado invariante a la moneda/nivel
            del activo aun cerca de cruces por cero.
        scale: Escala positiva explícita opcional para ``tanh``. Si se omite, se
            deriva de ``reference_price`` y de ``|macd| + |dea|`` (con respaldo
            unitario ``1.0`` si solo se informa ``macd_hist``).
        slope_weight: Peso de la pendiente frente a la posición cuando existe
            histograma previo, en ``[0.0, 1.0]`` (default ``0.35``).

    Fórmulas:
        - ``hist = macd_hist`` (si se provee) o ``macd - dea``.
        - ``pos_score = tanh(hist / pos_scale)``.
        - Si existe ``prev_hist``: ``slope_score = tanh((hist - prev_hist) / (0.5 * pos_scale))``
          y ``S_trend = (1 - slope_weight) * pos_score + slope_weight * slope_score``.
        - Sin ``prev_hist``: ``S_trend = pos_score``.

    Valores faltantes:
        Devuelve ``None`` si no puede determinarse un ``hist`` finito (por falta
        o ``NaN``/``inf`` en los campos actuales requeridos). Un histograma previo
        faltante o no finito degrada limpiamente al cálculo por posición.

    Ejemplo:
        >>> s = compute_macd_component(macd=0.8, dea=0.5, prev_macd_hist=0.1, reference_price=100.0)
        >>> 0.0 < s <= 1.0
        True
        >>> compute_macd_component(macd=0.8, dea=None) is None
        True
    """
    slope_w = _validate_range(
        _require_finite_config_float(slope_weight, "slope_weight"),
        low=0.0,
        high=1.0,
        field_name="slope_weight",
    )

    macd_val = _coerce_finite_float(macd, field_name="macd")
    dea_val = _coerce_finite_float(dea, field_name="dea")
    hist_val = _coerce_finite_float(macd_hist, field_name="macd_hist")
    if hist_val is None and macd_val is not None and dea_val is not None:
        diff = macd_val - dea_val
        hist_val = diff if math.isfinite(diff) else None

    if hist_val is None:
        return None

    prev_hist_val = _coerce_finite_float(prev_macd_hist, field_name="prev_macd_hist")
    if prev_hist_val is None:
        p_macd = _coerce_finite_float(prev_macd, field_name="prev_macd")
        p_dea = _coerce_finite_float(prev_dea, field_name="prev_dea")
        if p_macd is not None and p_dea is not None:
            p_diff = p_macd - p_dea
            prev_hist_val = p_diff if math.isfinite(p_diff) else None

    explicit_scale = _coerce_finite_float(scale, field_name="scale")
    if scale is not None and explicit_scale is None:
        return None
    if explicit_scale is not None and explicit_scale <= 0.0:
        raise ValueError(f"scale debe ser > 0; se recibió {explicit_scale!r}.")

    ref_price = _coerce_finite_float(reference_price, field_name="reference_price")

    if explicit_scale is not None:
        pos_scale = explicit_scale
    elif ref_price is not None and ref_price > 0.0:
        vol_ref = 0.004 * ref_price
        osc_ref = (
            0.35 * (abs(macd_val) + abs(dea_val))
            if (macd_val is not None and dea_val is not None)
            else 0.0
        )
        pos_scale = max(vol_ref, osc_ref)
    elif macd_val is not None and dea_val is not None:
        osc_ref = 0.5 * (abs(macd_val) + abs(dea_val))
        prev_ref = abs(prev_hist_val) if prev_hist_val is not None else 0.0
        pos_scale = max(osc_ref, prev_ref)
        if pos_scale <= 0.0:
            return 0.0
    else:
        pos_scale = 1.0

    pos_score = math.tanh(hist_val / pos_scale)
    if prev_hist_val is None:
        return _clamp_score(pos_score)

    delta_hist = hist_val - prev_hist_val
    slope_score = math.tanh(delta_hist / (0.5 * pos_scale))
    combined = (1.0 - slope_w) * pos_score + slope_w * slope_score
    return _clamp_score(combined)


def compute_adx_component(
    adx: NumericInput | None,
    plus_di: NumericInput | None,
    minus_di: NumericInput | None,
    *,
    prev_adx: NumericInput | None = None,
) -> float | None:
    """Normaliza ``S_adx`` a ``[-1.0, +1.0]`` combinando dirección ``+DI/-DI`` y fuerza de ``ADX``.

    Entradas y unidades:
        adx, plus_di, minus_di: Indicadores direccionales en escala ``[0.0, 100.0]``.
        prev_adx: Lectura previa opcional de ADX en ``[0.0, 100.0]`` para modular
            al alza si ADX crece y atenuar si ADX pierde fuerza.

    Fórmulas:
        - ``di_sum = plus_di + minus_di``; si ``di_sum <= 0``, devuelve ``0.0``.
        - ``di_ratio = (plus_di - minus_di) / di_sum`` en ``[-1.0, 1.0]``.
        - ``dir_score = tanh(2.5 * di_ratio)``.
        - ``adx_strength = tanh(adx / 25.0)``.
        - Con ``prev_adx`` válido: ``slope_mod = 1.0 + 0.25 * tanh((adx - prev_adx) / 3.0)``
          y ``effective_strength = min(1.0, max(0.0, adx_strength * slope_mod))``.
        - ``S_adx = clamp(dir_score * effective_strength, -1.0, 1.0)``.

    Valores faltantes:
        Devuelve ``None`` si ``adx``, ``plus_di`` o ``minus_di`` es ``None`` o no finito.
        Lanza ``ValueError`` si algún valor finito está fuera de ``[0.0, 100.0]``.

    Ejemplo:
        >>> round(compute_adx_component(29.0, 32.0, 16.0), 4)
        0.5602
        >>> compute_adx_component(30.0, 20.0, 20.0)
        0.0
    """
    adx_val = _coerce_finite_float(adx, field_name="adx")
    pdi_val = _coerce_finite_float(plus_di, field_name="plus_di")
    mdi_val = _coerce_finite_float(minus_di, field_name="minus_di")
    if adx_val is None or pdi_val is None or mdi_val is None:
        return None

    _validate_range(adx_val, low=0.0, high=100.0, field_name="adx")
    _validate_range(pdi_val, low=0.0, high=100.0, field_name="plus_di")
    _validate_range(mdi_val, low=0.0, high=100.0, field_name="minus_di")

    prev_adx_val = _coerce_finite_float(prev_adx, field_name="prev_adx")
    if prev_adx_val is not None:
        _validate_range(prev_adx_val, low=0.0, high=100.0, field_name="prev_adx")

    di_sum = pdi_val + mdi_val
    if di_sum <= 0.0 or adx_val <= 0.0:
        return 0.0

    di_ratio = (pdi_val - mdi_val) / di_sum
    dir_score = math.tanh(2.5 * di_ratio)
    adx_strength = math.tanh(adx_val / 25.0)

    if prev_adx_val is not None:
        delta_adx = adx_val - prev_adx_val
        slope_mod = 1.0 + 0.25 * math.tanh(delta_adx / 3.0)
        effective_strength = min(1.0, max(0.0, adx_strength * slope_mod))
    else:
        effective_strength = adx_strength

    return _clamp_score(dir_score * effective_strength)


def compute_bollinger_component(
    close: NumericInput | None,
    bb_lower: NumericInput | None,
    bb_upper: NumericInput | None,
    *,
    bb_mid: NumericInput | None = None,
) -> float | None:
    """Normaliza ``S_bollinger`` a ``[-1.0, +1.0]`` a partir de la posición relativa ``%B``.

    Entradas y unidades:
        close: Precio de cierre actual en unidades del activo.
        bb_lower, bb_upper: Bandas inferior y superior de Bollinger (``bb_upper >= bb_lower``).
        bb_mid: Banda media opcional; si se provee, debe ser finita y coherente
            con ``bb_lower <= bb_mid <= bb_upper``.

    Fórmulas:
        - ``%B = (close - bb_lower) / (bb_upper - bb_lower)``.
        - ``S_bollinger = clamp(2.0 * %B - 1.0, -1.0, 1.0)``:
          * ``close == bb_mid`` (``%B = 0.5``) -> ``0.0``.
          * ``close >= bb_upper`` (``%B >= 1.0``) -> ``+1.0``.
          * ``close <= bb_lower`` (``%B <= 0.0``) -> ``-1.0``.
        - Si ``bb_upper == bb_lower`` (canal de ancho cero), devuelve ``0.0`` sin
          división por cero.

    Valores faltantes:
        Devuelve ``None`` si ``close``, ``bb_lower`` o ``bb_upper`` es ``None`` o
        no finito, o si se pasó explícitamente un ``bb_mid`` no finito.

    Ejemplo:
        >>> compute_bollinger_component(102.5, 96.5, 102.5, bb_mid=99.5)
        1.0
        >>> compute_bollinger_component(99.5, 96.5, 102.5, bb_mid=99.5)
        0.0
        >>> compute_bollinger_component(100.0, 100.0, 100.0, bb_mid=100.0)
        0.0
    """
    close_val = _coerce_finite_float(close, field_name="close")
    lower_val = _coerce_finite_float(bb_lower, field_name="bb_lower")
    upper_val = _coerce_finite_float(bb_upper, field_name="bb_upper")
    if close_val is None or lower_val is None or upper_val is None:
        return None

    if upper_val < lower_val:
        raise ValueError(
            f"bb_upper ({upper_val}) no puede ser menor que bb_lower ({lower_val})."
        )

    if bb_mid is not None:
        mid_val = _coerce_finite_float(bb_mid, field_name="bb_mid")
        if mid_val is None:
            return None
        tol = 1e-9 * max(1.0, abs(upper_val), abs(lower_val))
        if mid_val < lower_val - tol or mid_val > upper_val + tol:
            raise ValueError(
                f"bb_mid ({mid_val}) debe estar entre bb_lower ({lower_val}) y "
                f"bb_upper ({upper_val})."
            )

    span = upper_val - lower_val
    zero_tol = _BB_SPAN_EPS * max(1.0, abs(upper_val), abs(lower_val))
    if span <= zero_tol:
        return 0.0

    pct_b = (close_val - lower_val) / span
    return _clamp_score(2.0 * pct_b - 1.0)


def compute_rvol_component(
    rvol: NumericInput | None,
    *,
    direction: NumericInput | None = None,
) -> float | None:
    """Normaliza ``S_rvol`` a ``[-1.0, +1.0]`` para confirmación o atenuación por volumen.

    Convención de signo/dirección y magnitud:
        - ``rvol >= 0.0`` es un ratio adimensional respecto al volumen promedio
          histórico (``1.0`` = promedio).
        - La magnitud base de confirmación es ``base = clamp(rvol - 1.0, -1.0, 1.0)``:
          * ``rvol = 1.0`` -> ``0.0`` (volumen neutro).
          * ``rvol > 1.0`` -> ``(0, +1]`` (volumen expansivo que confirma, saturado en ``rvol >= 2.0``).
          * ``rvol < 1.0`` -> ``[-1, 0)`` (volumen débil que atenúa la señal).
        - Con ``direction`` en ``[-1.0, +1.0]``: ``S_rvol = clamp(direction * base, -1.0, 1.0)``:
          * En sesgo alcista (``direction > 0``, o ``direction=None`` por defecto):
            ``rvol > 1`` aporta positivo y ``rvol < 1`` aporta negativo (atenúa).
          * En sesgo bajista (``direction < 0``): ``rvol > 1`` aporta negativo
            (confirma la caída) y ``rvol < 1`` aporta positivo (atenúa el sesgo bajista).
          * Con ``direction == 0.0``: devuelve ``0.0`` (sin sesgo direccional que confirmar).

    Valores faltantes:
        Devuelve ``None`` si ``rvol`` es ``None``/no finito o si ``direction``
        fue informado como no finito. Lanza ``ValueError`` si ``rvol < 0`` o si
        ``direction`` está fuera de ``[-1.0, 1.0]``.

    Ejemplo:
        >>> round(compute_rvol_component(1.65), 4)
        0.65
        >>> compute_rvol_component(0.50)
        -0.5
        >>> round(compute_rvol_component(1.65, direction=-1.0), 4)
        -0.65
    """
    rvol_val = _coerce_finite_float(rvol, field_name="rvol")
    if rvol_val is None:
        return None
    if rvol_val < 0.0:
        raise ValueError(f"rvol debe ser >= 0; se recibió {rvol_val!r}.")

    if direction is None:
        dir_val = 1.0
    else:
        coerced_dir = _coerce_finite_float(direction, field_name="direction")
        if coerced_dir is None:
            return None
        dir_val = _validate_range(coerced_dir, low=-1.0, high=1.0, field_name="direction")

    base = _clamp_score(rvol_val - 1.0)
    return _clamp_score(dir_val * base)


def compute_macro_beta_component(
    macro_beta: NumericInput | None,
    *,
    hours_to_fomc: NumericInput | None = None,
    hours_to_earnings: NumericInput | None = None,
    event_veto_hours: float = DEFAULT_EVENT_VETO_HOURS,
    event_macro_penalty: float = DEFAULT_EVENT_MACRO_PENALTY,
) -> float | None:
    """Valida y ajusta ``S_macro_beta`` en ``[-1.0, +1.0]`` ante eventos inminentes.

    Entradas y unidades:
        macro_beta: Contribución ya calculada por ``quant/macro.py`` en ``[-1.0, +1.0]``.
        hours_to_fomc, hours_to_earnings: Horas restantes hasta el próximo evento
            (opcional). Valores negativos se consideran eventos ya ocurridos y no
            aplican penalización; valores en ``[0, event_veto_hours)`` aplican
            una única penalización ``-event_macro_penalty`` antes de acotar.
        event_veto_hours: Ventana previa en horas (default ``48.0``).
        event_macro_penalty: Penalización en puntos de score (default ``0.50``).

    Valores faltantes:
        Devuelve ``None`` si ``macro_beta`` es ``None`` o no finito. Lanza
        ``ValueError`` si ``macro_beta`` está fuera de ``[-1.0, +1.0]``.

    Ejemplo:
        >>> compute_macro_beta_component(0.20)
        0.2
        >>> compute_macro_beta_component(0.20, hours_to_fomc=24.0)
        -0.3
    """
    beta_val = _coerce_finite_float(macro_beta, field_name="macro_beta")
    if beta_val is None:
        return None
    _validate_range(beta_val, low=-1.0, high=1.0, field_name="macro_beta")

    penalty = _validate_range(
        _require_finite_config_float(event_macro_penalty, "event_macro_penalty"),
        low=0.0,
        high=2.0,
        field_name="event_macro_penalty",
    )

    imminent, _ = _is_imminent_event(
        hours_to_fomc=hours_to_fomc,
        hours_to_earnings=hours_to_earnings,
        event_veto_hours=event_veto_hours,
    )
    adjusted = beta_val - penalty if imminent else beta_val
    return _clamp_score(adjusted)


def compute_score_components(
    *,
    close: NumericInput | None,
    bb_lower: NumericInput | None,
    bb_upper: NumericInput | None,
    bb_mid: NumericInput | None = None,
    macd: NumericInput | None = None,
    dea: NumericInput | None = None,
    macd_hist: NumericInput | None = None,
    prev_macd_hist: NumericInput | None = None,
    prev_macd: NumericInput | None = None,
    prev_dea: NumericInput | None = None,
    adx: NumericInput | None = None,
    plus_di: NumericInput | None = None,
    minus_di: NumericInput | None = None,
    prev_adx: NumericInput | None = None,
    rvol: NumericInput | None = None,
    rvol_direction: NumericInput | None = None,
    macro_beta: NumericInput | None = None,
    hours_to_fomc: NumericInput | None = None,
    hours_to_earnings: NumericInput | None = None,
    event_veto_hours: float = DEFAULT_EVENT_VETO_HOURS,
    event_macro_penalty: float = DEFAULT_EVENT_MACRO_PENALTY,
) -> ScoreComponentsResult:
    """Calcula y valida los cinco ``ScoreComponents`` reportando cualquier dato faltante.

    Cuando ``rvol_direction`` es ``None`` y están disponibles ``S_trend`` y ``S_adx``,
    infiere una dirección continua en ``[-1.0, 1.0]`` mediante
    ``clamp((S_trend + S_adx) / (2 * 0.25), -1.0, 1.0)`` para que ``rvol < 1``
    siempre atenúe la tendencia vigente hacia cero y ``rvol > 1`` la confirme.

    Returns:
        ``ScoreComponentsResult`` con ``components`` (si los cinco componentes son
        válidos) y ``missing_fields`` con los componentes que no pudieron calcularse.
    """
    s_macd = compute_macd_component(
        macd=macd,
        dea=dea,
        macd_hist=macd_hist,
        prev_macd_hist=prev_macd_hist,
        prev_macd=prev_macd,
        prev_dea=prev_dea,
        reference_price=close if _coerce_finite_float(close, field_name="close") is not None else bb_mid,
    )
    s_adx = compute_adx_component(
        adx=adx,
        plus_di=plus_di,
        minus_di=minus_di,
        prev_adx=prev_adx,
    )
    s_bollinger = compute_bollinger_component(
        close=close,
        bb_lower=bb_lower,
        bb_upper=bb_upper,
        bb_mid=bb_mid,
    )

    inferred_dir: NumericInput | None = rvol_direction
    if inferred_dir is None and s_macd is not None and s_adx is not None:
        raw_bias = 0.5 * (s_macd + s_adx)
        inferred_dir = _clamp_score(raw_bias / _DIRECTION_SATURATION_LEVEL)

    s_rvol = compute_rvol_component(rvol, direction=inferred_dir)
    s_macro = compute_macro_beta_component(
        macro_beta,
        hours_to_fomc=hours_to_fomc,
        hours_to_earnings=hours_to_earnings,
        event_veto_hours=event_veto_hours,
        event_macro_penalty=event_macro_penalty,
    )

    missing: list[str] = []
    if s_macd is None:
        missing.append("macd")
    if s_adx is None:
        missing.append("adx")
    if s_bollinger is None:
        missing.append("bollinger")
    if s_rvol is None:
        missing.append("rvol")
    if s_macro is None:
        missing.append("macro_beta")

    if missing:
        return ScoreComponentsResult(components=None, missing_fields=tuple(missing))

    assert (
        s_macd is not None
        and s_adx is not None
        and s_bollinger is not None
        and s_rvol is not None
        and s_macro is not None
    )
    components = ScoreComponents(
        macd=s_macd,
        adx=s_adx,
        bollinger=s_bollinger,
        rvol=s_rvol,
        macro_beta=s_macro,
    )
    return ScoreComponentsResult(components=components, missing_fields=())


def compute_weighted_score(
    components: ScoreComponents,
    weights: ScoreWeights | None = None,
) -> float:
    """Calcula el score ponderado acotado a ``[-1.0, +1.0]``.

    Fórmula:
        ``Score = w.macd * c.macd + w.adx * c.adx + w.bollinger * c.bollinger
        + w.rvol * c.rvol + w.macro_beta * c.macro_beta``

    Ejemplo:
        >>> comp = ScoreComponents(macd=0.9, adx=0.8, bollinger=0.75, rvol=0.65, macro_beta=-0.35)
        >>> round(compute_weighted_score(comp), 4)
        0.62
    """
    if not isinstance(components, ScoreComponents):
        raise TypeError("components debe ser una instancia de ScoreComponents.")
    w = weights if weights is not None else ScoreWeights()
    if not isinstance(w, ScoreWeights):
        raise TypeError("weights debe ser una instancia de ScoreWeights.")

    total = math.fsum(
        (
            w.macd * components.macd,
            w.adx * components.adx,
            w.bollinger * components.bollinger,
            w.rvol * components.rvol,
            w.macro_beta * components.macro_beta,
        )
    )
    return _clamp_score(total)


def select_strategy(
    regime: Regime | None,
    score: NumericInput | None,
    adx: NumericInput | None,
    *,
    config: ScoreRuleConfig | None = None,
    sideways_range_viable: bool | None = None,
    high_risk_veto: bool = False,
) -> StrategyType | None:
    """Determina la estrategia resultante (``TREND``, ``MEAN_REVERSION`` o ``None``).

    Reglas (Secciones 10.B y 11 de ``PLANIFICACION.md``):
        - ``HIGH_RISK_EVENT`` o ``high_risk_veto=True`` -> ``None`` (esperar/veto).
        - ``SIDEWAYS`` con ``sideways_range_viable=True`` -> ``"MEAN_REVERSION"``.
        - ``SIDEWAYS`` sin rango viable (``False`` o ``None``) -> ``None``.
        - ``TRENDING`` con ``score >= entry_threshold`` y ``adx >= min_adx`` -> ``"TREND"``.
        - Régimen ``None`` (indeterminado) o señal por debajo de umbral -> ``None``.

    Ejemplo:
        >>> select_strategy("TRENDING", 0.70, 25.0)
        'TREND'
        >>> select_strategy("SIDEWAYS", -0.40, 16.0, sideways_range_viable=True)
        'MEAN_REVERSION'
        >>> select_strategy("HIGH_RISK_EVENT", 0.85, 30.0) is None
        True
    """
    cfg = config if config is not None else ScoreRuleConfig()
    if high_risk_veto or regime == "HIGH_RISK_EVENT" or regime is None:
        return None
    if regime == "SIDEWAYS":
        return "MEAN_REVERSION" if sideways_range_viable is True else None

    score_val = _coerce_finite_float(score, field_name="score")
    adx_val = _coerce_finite_float(adx, field_name="adx")
    if score_val is None or adx_val is None:
        return None
    if score_val >= cfg.entry_threshold and adx_val >= cfg.min_adx:
        return "TREND"
    return None


def build_score_result(
    symbol: str,
    components: ScoreComponents,
    regime: Regime,
    *,
    weights: ScoreWeights | None = None,
    adx: NumericInput | None = None,
    config: ScoreRuleConfig | None = None,
    sideways_range_viable: bool | None = None,
    high_risk_veto: bool = False,
) -> ScoreResult:
    """Construye el contrato ``ScoreResult`` con score ponderado y estrategia seleccionada."""
    cfg = config if config is not None else ScoreRuleConfig()
    active_weights = weights if weights is not None else cfg.weights
    score_val = compute_weighted_score(components, active_weights)
    strategy = select_strategy(
        regime,
        score_val,
        adx,
        config=cfg,
        sideways_range_viable=sideways_range_viable,
        high_risk_veto=high_risk_veto,
    )
    return ScoreResult(
        symbol=symbol,
        score=score_val,
        components=components,
        regime=regime,
        strategy=strategy,
    )


def evaluate_entry_signal(
    score: NumericInput | None,
    adx: NumericInput | None,
    *,
    regime: Regime | None = None,
    config: ScoreRuleConfig | None = None,
    high_risk_event: bool = False,
    hours_to_fomc: NumericInput | None = None,
    hours_to_earnings: NumericInput | None = None,
    sideways_range_viable: bool | None = None,
    eod_close_triggered: bool = False,
) -> EntryDecision:
    """Evalúa la regla determinística de apertura simulada ``LONG`` (Sección 11).

    Condiciones simultáneas exigidas:
        1. ``score`` y ``adx`` presentes y finitos (sin datos faltantes/``NaN``).
        2. ``score >= config.entry_threshold`` (default ``0.60``).
        3. ``adx >= config.min_adx`` (default ``22.0``).
        4. Sin veto por evento de alto riesgo (``regime == "HIGH_RISK_EVENT"``,
           ``high_risk_event=True``, o FOMC/earnings a menos de ``48 h``).
        5. Sin mercado ``SIDEWAYS`` sin rango viable (si ``regime == "SIDEWAYS"``,
           requiere ``sideways_range_viable=True``).
        6. Sin cierre EOD activo cuando ``daytrading_enabled=True``.

    Ejemplo:
        >>> evaluate_entry_signal(0.65, 25.0, regime="TRENDING").action
        'OPEN_LONG'
        >>> evaluate_entry_signal(0.65, 20.0, regime="TRENDING").action
        'HOLD'
    """
    cfg = config if config is not None else ScoreRuleConfig()
    score_val = _coerce_finite_float(score, field_name="score")
    adx_val = _coerce_finite_float(adx, field_name="adx")

    if score_val is not None:
        _validate_range(score_val, low=-1.0, high=1.0, field_name="score")
    if adx_val is not None:
        _validate_range(adx_val, low=0.0, high=100.0, field_name="adx")

    insufficient_data = score_val is None or adx_val is None
    blocked_by_event, event_reasons = _is_imminent_event(
        regime=regime,
        high_risk_event=high_risk_event,
        hours_to_fomc=hours_to_fomc,
        hours_to_earnings=hours_to_earnings,
        event_veto_hours=cfg.event_veto_hours,
    )
    blocked_by_sideways = regime == "SIDEWAYS" and sideways_range_viable is not True
    blocked_by_eod = cfg.daytrading_enabled and eod_close_triggered
    blocked_by_adx = adx_val is not None and adx_val < cfg.min_adx
    blocked_by_threshold = score_val is not None and score_val < cfg.entry_threshold

    reasons: list[str] = []
    if insufficient_data:
        missing_parts: list[str] = []
        if score_val is None:
            missing_parts.append("score")
        if adx_val is None:
            missing_parts.append("adx")
        reasons.append(
            "Datos insuficientes o no finitos para apertura LONG ("
            + ", ".join(missing_parts)
            + "); mantener HOLD."
        )
    if blocked_by_event:
        reasons.append("Bloqueo por evento de alto riesgo: " + "; ".join(event_reasons) + ".")
    if blocked_by_sideways:
        if sideways_range_viable is False:
            reasons.append("Bloqueo por mercado SIDEWAYS sin rango viable tras comisiones.")
        else:
            reasons.append(
                "Bloqueo en mercado SIDEWAYS: viabilidad de rango frente a comisiones no confirmada."
            )
    if blocked_by_eod:
        reasons.append("Bloqueo de nueva apertura por ventana EOD Flat con daytrading activo.")
    if blocked_by_adx:
        assert adx_val is not None
        reasons.append(
            f"Bloqueo por ADX débil: {adx_val:.2f} < mínimo {cfg.min_adx:.2f}."
        )
    if blocked_by_threshold:
        assert score_val is not None
        reasons.append(
            f"Score insuficiente para apertura: {score_val:.4f} < umbral {cfg.entry_threshold:.2f}."
        )

    should_open = not (
        insufficient_data
        or blocked_by_event
        or blocked_by_sideways
        or blocked_by_eod
        or blocked_by_adx
        or blocked_by_threshold
    )
    if should_open:
        assert score_val is not None and adx_val is not None
        reasons.append(
            f"Apertura LONG habilitada: score {score_val:.4f} >= {cfg.entry_threshold:.2f}, "
            f"ADX {adx_val:.2f} >= {cfg.min_adx:.2f}, sin vetos activos."
        )

    return EntryDecision(
        should_open=should_open,
        action="OPEN_LONG" if should_open else "HOLD",
        insufficient_data=insufficient_data,
        blocked_by_adx=blocked_by_adx,
        blocked_by_event=blocked_by_event,
        blocked_by_sideways=blocked_by_sideways,
        blocked_by_eod=blocked_by_eod,
        blocked_by_threshold=blocked_by_threshold,
        reasons=tuple(reasons),
    )


def evaluate_exit_signal(
    score: NumericInput | None,
    *,
    config: ScoreRuleConfig | None = None,
    trailing_stop_triggered: bool = False,
    stop_loss_triggered: bool = False,
    take_profit_triggered: bool = False,
    eod_close_triggered: bool = False,
    daytrading_enabled: bool | None = None,
) -> ExitDecision:
    """Evalúa la regla determinística de cierre de posición simulada (Sección 11).

    Dispara ``CLOSE`` si se cumple cualquiera de las condiciones:
        - ``stop_loss_triggered``
        - ``trailing_stop_triggered``
        - ``take_profit_triggered``
        - ``eod_close_triggered`` con ``daytrading_enabled`` activo
        - ``score <= config.exit_threshold`` (default ``0.10``)

    Los disparadores de riesgo/EOD siguen cerrando la posición aun cuando
    ``score`` sea ``None`` o no finito; si no hay disparadores activos y falta el
    ``score``, devuelve ``HOLD`` con ``insufficient_data=True``.

    Ejemplo:
        >>> evaluate_exit_signal(0.10).action
        'CLOSE'
        >>> evaluate_exit_signal(None, trailing_stop_triggered=True).primary_reason
        'TRAILING_STOP'
    """
    cfg = config if config is not None else ScoreRuleConfig()
    effective_daytrading = (
        cfg.daytrading_enabled if daytrading_enabled is None else daytrading_enabled
    )
    if not isinstance(effective_daytrading, bool):
        raise TypeError("daytrading_enabled debe ser booleano.")

    score_val = _coerce_finite_float(score, field_name="score")
    if score_val is not None:
        _validate_range(score_val, low=-1.0, high=1.0, field_name="score")

    exit_reasons: list[ExitReason] = []
    reasons: list[str] = []

    if stop_loss_triggered:
        exit_reasons.append("STOP_LOSS")
        reasons.append("Cierre disparado por stop loss.")
    if trailing_stop_triggered:
        exit_reasons.append("TRAILING_STOP")
        reasons.append("Cierre disparado por trailing stop.")
    if take_profit_triggered:
        exit_reasons.append("TAKE_PROFIT")
        reasons.append("Cierre disparado por take profit.")
    if eod_close_triggered and effective_daytrading:
        exit_reasons.append("EOD_FLAT")
        reasons.append("Cierre EOD Flat con daytrading activo.")
    if score_val is not None and score_val <= cfg.exit_threshold:
        exit_reasons.append("SCORE_EXIT")
        reasons.append(
            f"Cierre por score bajo: {score_val:.4f} <= umbral {cfg.exit_threshold:.2f}."
        )

    insufficient_data = score_val is None
    should_close = bool(exit_reasons)

    if not should_close:
        if insufficient_data:
            reasons.append(
                "Score faltante o no finito sin disparadores de riesgo activos; mantener HOLD."
            )
        else:
            assert score_val is not None
            reasons.append(
                f"Posición mantenida (HOLD): score {score_val:.4f} > umbral de cierre "
                f"{cfg.exit_threshold:.2f}."
            )

    return ExitDecision(
        should_close=should_close,
        action="CLOSE" if should_close else "HOLD",
        insufficient_data=insufficient_data,
        primary_reason=exit_reasons[0] if exit_reasons else None,
        exit_reasons=tuple(exit_reasons),
        reasons=tuple(reasons),
    )


def evaluate_score_from_snapshot(
    snapshot: IndicatorSnapshot,
    *,
    close: NumericInput | None,
    macro_beta: NumericInput | None,
    prev_snapshot: IndicatorSnapshot | None = None,
    config: ScoreRuleConfig | None = None,
    in_position: bool = False,
    high_risk_event: bool = False,
    hours_to_fomc: NumericInput | None = None,
    hours_to_earnings: NumericInput | None = None,
    sideways_range_viable: bool | None = None,
    trailing_stop_triggered: bool = False,
    stop_loss_triggered: bool = False,
    take_profit_triggered: bool = False,
    eod_close_triggered: bool = False,
    as_of: datetime | None = None,
) -> ScoreEvaluation:
    """Evalúa score ponderado, ``ScoreResult`` y decisión simulada desde ``IndicatorSnapshot``.

    Valida causalidad temporal (``as_of`` y ``prev_snapshot`` respecto de
    ``snapshot.timestamp``, siempre ``AwareDatetime``), calcula los cinco
    componentes normalizados y ejecuta las reglas de apertura/cierre de la
    Sección 11 sin inventar datos faltantes.
    """
    if not isinstance(snapshot, IndicatorSnapshot):
        raise TypeError("snapshot debe ser una instancia de IndicatorSnapshot.")

    cfg = config if config is not None else ScoreRuleConfig()
    snap_ts = _validate_aware_datetime(snapshot.timestamp, "snapshot.timestamp")

    if as_of is not None:
        as_of_ts = _validate_aware_datetime(as_of, "as_of")
        if snap_ts > as_of_ts:
            raise ValueError(
                f"Observación futura no permitida: snapshot.timestamp ({snap_ts.isoformat()}) "
                f"> as_of ({as_of_ts.isoformat()})."
            )

    if prev_snapshot is not None:
        if not isinstance(prev_snapshot, IndicatorSnapshot):
            raise TypeError("prev_snapshot debe ser IndicatorSnapshot o None.")
        if prev_snapshot.symbol != snapshot.symbol:
            raise ValueError(
                f"prev_snapshot.symbol ({prev_snapshot.symbol!r}) no coincide con "
                f"snapshot.symbol ({snapshot.symbol!r})."
            )
        if prev_snapshot.timeframe != snapshot.timeframe:
            raise ValueError(
                f"prev_snapshot.timeframe ({prev_snapshot.timeframe!r}) no coincide con "
                f"snapshot.timeframe ({snapshot.timeframe!r})."
            )
        prev_ts = _validate_aware_datetime(prev_snapshot.timestamp, "prev_snapshot.timestamp")
        if prev_ts >= snap_ts:
            raise ValueError(
                f"prev_snapshot.timestamp ({prev_ts.isoformat()}) debe ser estrictamente "
                f"anterior a snapshot.timestamp ({snap_ts.isoformat()})."
            )

    comp_res = compute_score_components(
        close=close,
        bb_lower=snapshot.bb_lower,
        bb_upper=snapshot.bb_upper,
        bb_mid=snapshot.bb_mid,
        macd=snapshot.macd,
        dea=snapshot.dea,
        macd_hist=snapshot.macd_hist,
        prev_macd_hist=prev_snapshot.macd_hist if prev_snapshot is not None else None,
        prev_macd=prev_snapshot.macd if prev_snapshot is not None else None,
        prev_dea=prev_snapshot.dea if prev_snapshot is not None else None,
        adx=snapshot.adx,
        plus_di=snapshot.plus_di,
        minus_di=snapshot.minus_di,
        prev_adx=prev_snapshot.adx if prev_snapshot is not None else None,
        rvol=snapshot.rvol,
        macro_beta=macro_beta,
        hours_to_fomc=hours_to_fomc,
        hours_to_earnings=hours_to_earnings,
        event_veto_hours=cfg.event_veto_hours,
        event_macro_penalty=cfg.event_macro_penalty,
    )

    score_val: float | None = (
        compute_weighted_score(comp_res.components, cfg.weights)
        if comp_res.components is not None
        else None
    )

    imminent_event, _ = _is_imminent_event(
        regime=snapshot.regime,
        high_risk_event=high_risk_event,
        hours_to_fomc=hours_to_fomc,
        hours_to_earnings=hours_to_earnings,
        event_veto_hours=cfg.event_veto_hours,
    )
    effective_regime: Regime | None = "HIGH_RISK_EVENT" if imminent_event else snapshot.regime

    strategy = select_strategy(
        effective_regime,
        score_val,
        snapshot.adx,
        config=cfg,
        sideways_range_viable=sideways_range_viable,
        high_risk_veto=imminent_event,
    )

    score_result: ScoreResult | None = None
    if comp_res.components is not None and effective_regime is not None:
        assert score_val is not None
        score_result = ScoreResult(
            symbol=snapshot.symbol,
            score=score_val,
            components=comp_res.components,
            regime=effective_regime,
            strategy=strategy,
        )

    entry_decision: EntryDecision | None = None
    exit_decision: ExitDecision | None = None
    if in_position:
        exit_decision = evaluate_exit_signal(
            score_val,
            config=cfg,
            trailing_stop_triggered=trailing_stop_triggered,
            stop_loss_triggered=stop_loss_triggered,
            take_profit_triggered=take_profit_triggered,
            eod_close_triggered=eod_close_triggered,
        )
        action: TradeAction = exit_decision.action
        decision_reasons = exit_decision.reasons
    else:
        entry_decision = evaluate_entry_signal(
            score_val,
            snapshot.adx,
            regime=effective_regime,
            config=cfg,
            high_risk_event=high_risk_event,
            hours_to_fomc=hours_to_fomc,
            hours_to_earnings=hours_to_earnings,
            sideways_range_viable=sideways_range_viable,
            eod_close_triggered=eod_close_triggered,
        )
        action = entry_decision.action
        decision_reasons = entry_decision.reasons

    missing_fields = list(comp_res.missing_fields)
    if _coerce_finite_float(snapshot.adx, field_name="adx") is None and "adx" not in missing_fields:
        missing_fields.append("adx")

    insufficient_data = bool(missing_fields)
    reasons: list[str] = []
    if insufficient_data:
        reasons.append(
            "Componentes/entradas faltantes o no finitas: " + ", ".join(missing_fields) + "."
        )
    reasons.extend(decision_reasons)

    return ScoreEvaluation(
        symbol=snapshot.symbol,
        timestamp=snap_ts,
        action=action,
        score=score_val,
        components=comp_res.components,
        regime=effective_regime,
        strategy=strategy,
        score_result=score_result,
        entry_decision=entry_decision,
        exit_decision=exit_decision,
        insufficient_data=insufficient_data,
        missing_fields=tuple(missing_fields),
        reasons=tuple(reasons),
    )
