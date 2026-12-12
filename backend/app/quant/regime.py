"""Detector determinístico de régimen de mercado y viabilidad por comisiones.

Módulo puro (únicamente biblioteca estándar de Python) correspondiente a la
lógica de clasificación de lateralidad / tendencia y filtro de costos de la
Sección 10.A de ``PLANIFICACION.md`` (Tarea 10 en ``PENDING.md``).

Responsabilidades
-----------------
1. Clasificar el régimen técnico del activo en ``TRENDING``, ``SIDEWAYS`` o
   ``INDETERMINATE`` a partir de indicadores **ya calculados** recibidos por
   parámetro (``ADX``, ``Choppiness Index`` y ``Bollinger Bandwidth`` junto a su
   percentil o serie histórica).
2. Detectar estados de compresión / *squeeze* de Bollinger Bandwidth (BBW por
   debajo del percentil 20 de los últimos 90 días).
3. Evaluar la viabilidad económica de operar frente a los costos totales ida y
   vuelta (comisión + derechos de mercado + IVA + slippage): cuando el régimen
   es ``SIDEWAYS`` y el ancho del canal de Bollinger es menor que ``3 × costo
   total ida y vuelta``, se bloquean tanto tendencia como reversión a la media y
   se sugiere ``NO_OPERAR``.

Umbrales del plan y zonas de transición
---------------------------------------
- **Lateralidad (``SIDEWAYS``, Sección 10.A del plan):** se exige la
  combinación simultánea de las tres condiciones:
  - ``ADX(14) < 20.0`` (ausencia de fuerza direccional).
  - ``Choppiness Index(14) > 61.8`` (acción errática / consolidación).
  - ``BBW < percentil 20`` de los últimos ``90`` días (compresión de banda).
- **Tendencia (``TRENDING``):**
  - ``ADX(14) >= 25.0`` (fuerza direccional consolidada; el plan usa ``ADX > 25``
    en reglas de tendencia SPX y ``ADX >= 22`` como piso de apertura LONG).
  - ``Choppiness Index(14) < 38.2`` (contraparte clásica Fibonacci de ``61.8``).
- **Casos indeterminados (``INDETERMINATE``):**
  - Falta algún indicador obligatorio (``None``) o contiene valores no finitos
    (``NaN``, ``inf``).
  - Historial de ``BBW`` insuficiente (menor a ``min_bbw_history``, por defecto
    ``20``) cuando se necesita confirmar compresión para ``SIDEWAYS`` (y en
    ``TRENDING`` si ``require_bbw_percentile_for_trending=True``).
  - Algún indicador cae en **zona de transición / ambigua**:
    ``20.0 <= ADX < 25.0`` o ``38.2 <= Choppiness <= 61.8``.
  - Señales parciales o contradictorias (p. ej., ``ADX < 20`` y ``CHOP > 61.8``
    pero ``BBW`` no comprimido, o ``ADX >= 25`` combinado con ``CHOP > 61.8``).
- **Viabilidad por comisiones (Sección 10.A del plan):**
  - ``rango_esperado >= 3.0 × costo_total_ida_y_vuelta`` -> ``VIABLE``
    (en ``SIDEWAYS``, habilita ``MEAN_REVERSION``).
  - ``rango_esperado < 3.0 × costo_total_ida_y_vuelta`` -> ``NOT_VIABLE``
    (en ``SIDEWAYS``, bloquea con ``NO_OPERAR``).

Convención de unidades
----------------------
- ``adx`` y ``chop_index``: escala adimensional ``[0.0, 100.0]``.
- ``bbw_percentile``: escala ``[0.0, 100.0]`` (p. ej. ``15.0`` = percentil 15).
- ``bbw``, ``bbw_history``, ``bbw_p20_threshold``, ``expected_range`` y todos los
  costos (``commission``, ``market_fees``, ``vat``, ``slippage``,
  ``round_trip_cost``): **fracción decimal** (``0.01`` equivale a ``1 %`` y
  ``0.0001`` equivale a ``1 bps``).
  Si el llamador trabaja en porcentaje (``1.5`` = ``1.5 %``) o en puntos básicos
  (``50`` = ``50 bps``), debe convertir usando :func:`percent_to_fraction`,
  :func:`bps_to_fraction`, :meth:`TradingCostBreakdown.from_percent` o
  :meth:`TradingCostBreakdown.from_bps`.

Ejemplo de uso
--------------
>>> from app.quant.regime import (
...     TradingCostBreakdown,
...     classify_regime,
... )
>>> costos = TradingCostBreakdown.from_percent(
...     commission_pct=0.50,
...     market_fees_pct=0.08,
...     vat_rate=0.21,
...     slippage_pct=0.10,
...     is_round_trip=False,
... )
>>> resultado = classify_regime(
...     adx=15.0,
...     chop_index=66.5,
...     bbw=0.030,
...     bbw_percentile=10.0,
...     costs=costos,
... )
>>> resultado.regime.value
'SIDEWAYS'
>>> resultado.suggested_action.value
'NO_OPERAR'
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
from typing import Sequence

__all__ = [
    "BBWCompressionResult",
    "BBWState",
    "CommissionViabilityResult",
    "MarketRegime",
    "RegimeClassification",
    "RegimeConfig",
    "SuggestedAction",
    "TradingCostBreakdown",
    "ViabilityStatus",
    "bps_to_fraction",
    "classify_regime",
    "compute_bbw_percentile",
    "compute_bollinger_bandwidth",
    "compute_percentile_threshold",
    "evaluate_commission_viability",
    "fraction_to_percent",
    "percent_to_fraction",
]


class MarketRegime(str, Enum):
    """Régimen técnico de mercado clasificado a partir de ADX, CHOP y BBW."""

    TRENDING = "TRENDING"
    SIDEWAYS = "SIDEWAYS"
    INDETERMINATE = "INDETERMINATE"


class SuggestedAction(str, Enum):
    """Acción estratégica sugerida por el detector de régimen (sin score ni órdenes)."""

    TREND_FOLLOWING = "TREND_FOLLOWING"
    MEAN_REVERSION = "MEAN_REVERSION"
    NO_OPERAR = "NO_OPERAR"
    WAIT = "WAIT"


class ViabilityStatus(str, Enum):
    """Resultado de la evaluación de viabilidad económica frente a costos."""

    VIABLE = "VIABLE"
    NOT_VIABLE = "NOT_VIABLE"
    INDETERMINATE = "INDETERMINATE"


class BBWState(str, Enum):
    """Estado de compresión (*squeeze*) de Bollinger Bandwidth."""

    COMPRESSED = "COMPRESSED"
    NORMAL = "NORMAL"
    UNKNOWN = "UNKNOWN"


def _require_finite(value: float, name: str) -> float:
    """Valida que ``value`` sea finito y lo devuelve como ``float``."""
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError(f"{name} debe ser un número finito; se recibió {value!r}.")
    return numeric


def _is_valid_finite(value: float | None) -> bool:
    """Indica si un valor numérico opcional existe y es finito."""
    return value is not None and math.isfinite(float(value))


def percent_to_fraction(percent_value: float) -> float:
    """Convierte un porcentaje a fracción decimal (ej. ``1.5`` -> ``0.015``)."""
    return _require_finite(percent_value, "percent_value") / 100.0


def fraction_to_percent(fraction_value: float) -> float:
    """Convierte una fracción decimal a porcentaje (ej. ``0.015`` -> ``1.5``)."""
    return _require_finite(fraction_value, "fraction_value") * 100.0


def bps_to_fraction(bps_value: float) -> float:
    """Convierte puntos básicos a fracción decimal (ej. ``50.0`` -> ``0.005``)."""
    return _require_finite(bps_value, "bps_value") / 10_000.0


def compute_bollinger_bandwidth(
    bb_upper: float,
    bb_mid: float,
    bb_lower: float,
) -> float:
    """Calcula el Bollinger Bandwidth como fracción decimal ``(upper - lower) / mid``.

    Parametros
    ----------
    bb_upper:
        Banda superior de Bollinger (en unidades de precio).
    bb_mid:
        Banda media (media móvil, debe ser estrictamente positiva).
    bb_lower:
        Banda inferior de Bollinger (``<= bb_upper``).

    Devuelve
    --------
    float
        Ancho del canal expresado en fracción decimal (p. ej. ``0.06`` = 6 %).

    Ejemplo
    -------
    >>> compute_bollinger_bandwidth(103.0, 100.0, 97.0)
    0.06
    """
    upper = _require_finite(bb_upper, "bb_upper")
    mid = _require_finite(bb_mid, "bb_mid")
    lower = _require_finite(bb_lower, "bb_lower")
    if mid <= 0.0:
        raise ValueError(f"bb_mid debe ser > 0; se recibió {mid}.")
    if upper < lower:
        raise ValueError(
            f"bb_upper ({upper}) no puede ser menor que bb_lower ({lower})."
        )
    return (upper - lower) / mid


def compute_percentile_threshold(values: Sequence[float], percentile: float) -> float:
    """Calcula el valor del percentil indicado usando interpolación lineal (R-7).

    Equivalente a ``numpy.percentile(..., method="linear")`` usando solo
    biblioteca estándar.

    Parametros
    ----------
    values:
        Secuencia no vacía de valores numéricos finitos.
    percentile:
        Percentil buscado en escala ``[0.0, 100.0]``.
    """
    pct = _require_finite(percentile, "percentile")
    if pct < 0.0 or pct > 100.0:
        raise ValueError(f"percentile debe estar en [0, 100]; se recibió {pct}.")

    cleaned = [_require_finite(v, "values[]") for v in values]
    if not cleaned:
        raise ValueError("values no puede estar vacío.")

    ordered = sorted(cleaned)
    n = len(ordered)
    if n == 1:
        return ordered[0]

    position = (pct / 100.0) * (n - 1)
    low_idx = math.floor(position)
    high_idx = math.ceil(position)
    if low_idx == high_idx:
        return ordered[low_idx]
    weight = position - low_idx
    return ordered[low_idx] + weight * (ordered[high_idx] - ordered[low_idx])


@dataclass(frozen=True)
class RegimeConfig:
    """Umbrales configurables del detector de régimen y viabilidad de costos.

    Los valores por defecto reflejan exactamente ``PLANIFICACION.md`` (Sección 10.A):
    - ``adx_sideways_max = 20.0`` (``ADX < 20`` para lateralidad).
    - ``adx_trending_min = 25.0`` (``ADX >= 25`` para tendencia consolidada).
    - ``chop_sideways_min = 61.8`` (``CHOP > 61.8`` para lateralidad).
    - ``chop_trending_max = 38.2`` (``CHOP < 38.2`` para tendencia direccional).
    - ``bbw_percentile_max = 20.0`` (``BBW < percentil 20`` de los últimos 90 días).
    - ``bbw_lookback = 90`` (ventana de 90 días / períodos).
    - ``min_bbw_history = 20`` (mínimo de muestras válidas en ``bbw_history``).
    - ``min_cost_multiplier = 3.0`` (cobertura mínima de ``3 × costo ida y vuelta``).
    """

    adx_sideways_max: float = 20.0
    adx_trending_min: float = 25.0
    chop_sideways_min: float = 61.8
    chop_trending_max: float = 38.2
    bbw_percentile_max: float = 20.0
    bbw_lookback: int = 90
    min_bbw_history: int = 20
    min_cost_multiplier: float = 3.0
    require_bbw_percentile_for_trending: bool = False

    def __post_init__(self) -> None:
        adx_sw = _require_finite(self.adx_sideways_max, "adx_sideways_max")
        adx_tr = _require_finite(self.adx_trending_min, "adx_trending_min")
        if adx_sw <= 0.0 or adx_sw >= adx_tr or adx_tr > 100.0:
            raise ValueError(
                "Se requiere 0 < adx_sideways_max < adx_trending_min <= 100."
            )

        chop_tr = _require_finite(self.chop_trending_max, "chop_trending_max")
        chop_sw = _require_finite(self.chop_sideways_min, "chop_sideways_min")
        if chop_tr < 0.0 or chop_tr >= chop_sw or chop_sw >= 100.0:
            raise ValueError(
                "Se requiere 0 <= chop_trending_max < chop_sideways_min < 100."
            )

        bbw_p = _require_finite(self.bbw_percentile_max, "bbw_percentile_max")
        if bbw_p <= 0.0 or bbw_p >= 100.0:
            raise ValueError("bbw_percentile_max debe estar en (0, 100).")

        if self.bbw_lookback < 1:
            raise ValueError("bbw_lookback debe ser >= 1.")
        if self.min_bbw_history < 1 or self.min_bbw_history > self.bbw_lookback:
            raise ValueError("Se requiere 1 <= min_bbw_history <= bbw_lookback.")

        mult = _require_finite(self.min_cost_multiplier, "min_cost_multiplier")
        if mult <= 0.0:
            raise ValueError("min_cost_multiplier debe ser > 0.")


@dataclass(frozen=True)
class TradingCostBreakdown:
    """Desglose de costos operativos en **fracción decimal** (``0.01`` = ``1 %``).

    Incluye los cuatro rubros definidos en ``PLANIFICACION.md`` (Sección 10.A):
    comisión, derechos de mercado, IVA y slippage.

    Notas sobre IVA y sentido de operación
    ---------------------------------------
    - Use ``vat`` para indicar una fracción de IVA **ya calculada** (p. ej.
      ``0.001218``), o ``vat_rate`` para aplicar una alícuota sobre
      ``commission + market_fees`` (p. ej. ``0.21`` en Argentina). No deben
      informarse ambos positivos a la vez para evitar doble conteo.
    - Si ``is_round_trip=True`` (por defecto), los campos ya representan el
      costo completo ida y vuelta (entrada + salida). Si ``is_round_trip=False``,
      representan un solo lado y se multiplican por ``2`` para obtener el costo
      total ida y vuelta.

    Ejemplo
    -------
    >>> costos = TradingCostBreakdown.from_percent(
    ...     commission_pct=0.50,
    ...     market_fees_pct=0.08,
    ...     vat_rate=0.21,
    ...     slippage_pct=0.10,
    ...     is_round_trip=False,
    ... )
    >>> round(costos.total_round_trip_cost, 6)
    0.016036
    """

    commission: float = 0.0
    market_fees: float = 0.0
    vat: float = 0.0
    vat_rate: float = 0.0
    slippage: float = 0.0
    is_round_trip: bool = True

    def __post_init__(self) -> None:
        for field_name in ("commission", "market_fees", "vat", "vat_rate", "slippage"):
            val = _require_finite(getattr(self, field_name), field_name)
            if val < 0.0:
                raise ValueError(f"{field_name} no puede ser negativo; se recibió {val}.")
        if self.vat > 0.0 and self.vat_rate > 0.0:
            raise ValueError(
                "Especifique 'vat' o 'vat_rate', no ambos > 0 a la vez (evita doble conteo)."
            )

    @classmethod
    def from_percent(
        cls,
        *,
        commission_pct: float = 0.0,
        market_fees_pct: float = 0.0,
        vat_pct: float = 0.0,
        vat_rate: float = 0.0,
        slippage_pct: float = 0.0,
        is_round_trip: bool = True,
    ) -> TradingCostBreakdown:
        """Construye ``TradingCostBreakdown`` a partir de valores en porcentaje (``1.0`` = ``1 %``)."""
        return cls(
            commission=percent_to_fraction(commission_pct),
            market_fees=percent_to_fraction(market_fees_pct),
            vat=percent_to_fraction(vat_pct),
            vat_rate=_require_finite(vat_rate, "vat_rate"),
            slippage=percent_to_fraction(slippage_pct),
            is_round_trip=is_round_trip,
        )

    @classmethod
    def from_bps(
        cls,
        *,
        commission_bps: float = 0.0,
        market_fees_bps: float = 0.0,
        vat_bps: float = 0.0,
        vat_rate: float = 0.0,
        slippage_bps: float = 0.0,
        is_round_trip: bool = True,
    ) -> TradingCostBreakdown:
        """Construye ``TradingCostBreakdown`` a partir de puntos básicos (``100 bps`` = ``1 %``)."""
        return cls(
            commission=bps_to_fraction(commission_bps),
            market_fees=bps_to_fraction(market_fees_bps),
            vat=bps_to_fraction(vat_bps),
            vat_rate=_require_finite(vat_rate, "vat_rate"),
            slippage=bps_to_fraction(slippage_bps),
            is_round_trip=is_round_trip,
        )

    @property
    def vat_component(self) -> float:
        """Componente de IVA en la escala de ``is_round_trip`` (fracción decimal)."""
        if self.vat > 0.0:
            return self.vat
        return (self.commission + self.market_fees) * self.vat_rate

    @property
    def total_round_trip_cost(self) -> float:
        """Costo total ida y vuelta expresado en fracción decimal."""
        subtotal = (
            self.commission
            + self.market_fees
            + self.vat_component
            + self.slippage
        )
        return subtotal if self.is_round_trip else subtotal * 2.0

    @property
    def one_way_cost(self) -> float:
        """Costo por lado (entrada o salida) expresado en fracción decimal."""
        return self.total_round_trip_cost / 2.0


@dataclass(frozen=True)
class BBWCompressionResult:
    """Resultado de la evaluación de compresión (*squeeze*) de Bollinger Bandwidth."""

    state: BBWState
    is_compressed: bool | None
    bbw: float | None
    percentile_rank: float | None
    threshold_value: float | None
    sample_count: int
    reason: str


@dataclass(frozen=True)
class CommissionViabilityResult:
    """Resultado de viabilidad económica del rango esperado frente a comisiones.

    Todas las magnitudes de rango y costo están expresadas en **fracción decimal**
    (``0.01`` = ``1 %``).
    """

    status: ViabilityStatus
    is_viable: bool | None
    expected_range: float | None
    round_trip_cost: float | None
    min_cost_multiplier: float
    minimum_required_range: float | None
    net_margin: float | None
    range_to_cost_ratio: float | None
    reason: str


@dataclass(frozen=True)
class RegimeClassification:
    """Resultado completo de clasificación de régimen y filtro de comisiones."""

    regime: MarketRegime
    suggested_action: SuggestedAction
    is_sideways: bool
    is_bbw_squeeze: bool | None
    bbw_state: BBWState
    bbw_percentile: float | None
    bbw_p20_threshold: float | None
    trend_strategies_blocked: bool
    can_run_trend_strategies: bool
    can_run_mean_reversion: bool
    commission_viability: CommissionViabilityResult | None
    missing_indicators: tuple[str, ...]
    reasons: tuple[str, ...]


def compute_bbw_percentile(
    bbw: float | None,
    bbw_history: Sequence[float | None] | None,
    *,
    lookback: int = 90,
    min_history: int = 20,
    percentile_cutoff: float = 20.0,
) -> BBWCompressionResult:
    """Evalúa si ``bbw`` está comprimido por debajo de su percentil histórico.

    Toma los últimos ``lookback`` valores válidos (finitos) de ``bbw_history``,
    calcula el umbral del percentil ``percentile_cutoff`` (20 por defecto en los
    últimos 90 días, según ``PLANIFICACION.md``) y determina si ``bbw < umbral``.

    Parametros
    ----------
    bbw:
        Bollinger Bandwidth actual en fracción decimal (p. ej. ``0.045`` = 4.5 %).
    bbw_history:
        Serie histórica de BBW en fracción decimal (ordenada cronológicamente de
        más antiguo a más reciente). Se ignoran entradas ``None`` o no finitas.
    lookback:
        Cantidad máxima de observaciones recientes a considerar (default ``90``).
    min_history:
        Mínimo de observaciones válidas requeridas (default ``20``).
    percentile_cutoff:
        Percentil de compresión en escala ``(0, 100)`` (default ``20.0``).

    Ejemplo
    -------
    >>> historial = [0.04 + i * 0.001 for i in range(90)]
    >>> res = compute_bbw_percentile(0.035, historial)
    >>> res.state.value
    'COMPRESSED'
    >>> res.is_compressed
    True
    """
    if lookback < 1:
        raise ValueError("lookback debe ser >= 1.")
    if min_history < 1 or min_history > lookback:
        raise ValueError("Se requiere 1 <= min_history <= lookback.")
    cutoff = _require_finite(percentile_cutoff, "percentile_cutoff")
    if cutoff <= 0.0 or cutoff >= 100.0:
        raise ValueError("percentile_cutoff debe estar en (0, 100).")

    if not _is_valid_finite(bbw):
        return BBWCompressionResult(
            state=BBWState.UNKNOWN,
            is_compressed=None,
            bbw=None,
            percentile_rank=None,
            threshold_value=None,
            sample_count=0,
            reason="Falta BBW actual o no es un número finito.",
        )

    bbw_val = float(bbw)  # type: ignore[arg-type]
    if bbw_val < 0.0:
        raise ValueError(f"bbw no puede ser negativo; se recibió {bbw_val}.")

    if bbw_history is None:
        return BBWCompressionResult(
            state=BBWState.UNKNOWN,
            is_compressed=None,
            bbw=bbw_val,
            percentile_rank=None,
            threshold_value=None,
            sample_count=0,
            reason="No se proveyó historial de BBW.",
        )

    valid_history: list[float] = []
    for item in bbw_history:
        if _is_valid_finite(item):
            val = float(item)  # type: ignore[arg-type]
            if val < 0.0:
                raise ValueError(
                    f"bbw_history contiene un valor negativo ({val})."
                )
            valid_history.append(val)

    tail = valid_history[-lookback:]
    n = len(tail)
    if n < min_history:
        return BBWCompressionResult(
            state=BBWState.UNKNOWN,
            is_compressed=None,
            bbw=bbw_val,
            percentile_rank=None,
            threshold_value=None,
            sample_count=n,
            reason=(
                f"Historial de BBW insuficiente: {n} observaciones válidas "
                f"(mínimo requerido: {min_history} de {lookback})."
            ),
        )

    threshold = compute_percentile_threshold(tail, cutoff)
    below = sum(1 for item in tail if item < bbw_val)
    equal = sum(1 for item in tail if item == bbw_val)
    pct_rank = ((below + 0.5 * equal) / n) * 100.0
    is_compressed = bbw_val < threshold

    state = BBWState.COMPRESSED if is_compressed else BBWState.NORMAL
    comp_desc = (
        f"BBW comprimido ({bbw_val:.4f} < umbral p{cutoff:g} {threshold:.4f}, "
        f"rango percentil {pct_rank:.1f} en {n} períodos)."
        if is_compressed
        else f"BBW sin compresión ({bbw_val:.4f} >= umbral p{cutoff:g} {threshold:.4f}, "
        f"rango percentil {pct_rank:.1f} en {n} períodos)."
    )
    return BBWCompressionResult(
        state=state,
        is_compressed=is_compressed,
        bbw=bbw_val,
        percentile_rank=pct_rank,
        threshold_value=threshold,
        sample_count=n,
        reason=comp_desc,
    )


def evaluate_commission_viability(
    expected_range: float | None,
    *,
    round_trip_cost: float | None = None,
    costs: TradingCostBreakdown | None = None,
    min_cost_multiplier: float = 3.0,
) -> CommissionViabilityResult:
    """Evalúa si el rango esperado cubre al menos ``3 × costo total ida y vuelta``.

    Todas las entradas de rango y costo deben expresarse en **fracción decimal**
    (``0.01`` = ``1 %``). Debe indicarse **exactamente uno** de ``round_trip_cost``
    o ``costs`` para evaluar viabilidad; si ninguno está disponible, devuelve
    estado ``INDETERMINATE``.

    Parametros
    ----------
    expected_range:
        Rango esperado de oscilación en fracción decimal (p. ej. ancho del canal
        de Bollinger ``0.045`` = 4.5 %).
    round_trip_cost:
        Costo total ida y vuelta ya calculado en fracción decimal (p. ej. ``0.015`` = 1.5 %).
    costs:
        Alternativa estructurada vía :class:`TradingCostBreakdown`.
    min_cost_multiplier:
        Multiplicador mínimo requerido (default ``3.0`` según ``PLANIFICACION.md``).

    Ejemplo
    -------
    >>> res = evaluate_commission_viability(0.030, round_trip_cost=0.015)
    >>> res.is_viable
    False
    >>> res.status.value
    'NOT_VIABLE'
    """
    mult = _require_finite(min_cost_multiplier, "min_cost_multiplier")
    if mult <= 0.0:
        raise ValueError("min_cost_multiplier debe ser > 0.")

    if round_trip_cost is not None and costs is not None:
        raise ValueError(
            "Pase 'round_trip_cost' o 'costs', no ambos simultáneamente."
        )

    resolved_cost: float | None
    if costs is not None:
        resolved_cost = costs.total_round_trip_cost
    elif _is_valid_finite(round_trip_cost):
        resolved_cost = float(round_trip_cost)  # type: ignore[arg-type]
        if resolved_cost < 0.0:
            raise ValueError(
                f"round_trip_cost no puede ser negativo; se recibió {resolved_cost}."
            )
    else:
        resolved_cost = None

    resolved_range: float | None
    if _is_valid_finite(expected_range):
        resolved_range = float(expected_range)  # type: ignore[arg-type]
        if resolved_range < 0.0:
            raise ValueError(
                f"expected_range no puede ser negativo; se recibió {resolved_range}."
            )
    else:
        resolved_range = None

    if resolved_range is None or resolved_cost is None:
        missing_parts: list[str] = []
        if resolved_range is None:
            missing_parts.append("rango esperado")
        if resolved_cost is None:
            missing_parts.append("costo total ida y vuelta")
        return CommissionViabilityResult(
            status=ViabilityStatus.INDETERMINATE,
            is_viable=None,
            expected_range=resolved_range,
            round_trip_cost=resolved_cost,
            min_cost_multiplier=mult,
            minimum_required_range=None,
            net_margin=None,
            range_to_cost_ratio=None,
            reason=(
                "No se puede evaluar viabilidad por comisiones: falta "
                + " y ".join(missing_parts)
                + "."
            ),
        )

    min_required = mult * resolved_cost
    net_margin = resolved_range - min_required
    ratio = (resolved_range / resolved_cost) if resolved_cost > 0.0 else None

    # Un canal de ancho 0 nunca es operable aunque los costos sean 0.
    is_viable = resolved_range > 0.0 and resolved_range >= min_required
    status = ViabilityStatus.VIABLE if is_viable else ViabilityStatus.NOT_VIABLE

    if resolved_range <= 0.0:
        reason = "Rango esperado nulo (0.00%); no hay recorrido operable (NO OPERAR)."
    elif is_viable:
        reason = (
            f"Rango viable: {resolved_range * 100:.2f}% ({resolved_range:.4f}) >= "
            f"{mult:g}x costo ida y vuelta {min_required * 100:.2f}% "
            f"({min_required:.4f})."
        )
    else:
        reason = (
            f"Bloqueado por comisiones: rango {resolved_range * 100:.2f}% "
            f"({resolved_range:.4f}) < {mult:g}x costo ida y vuelta "
            f"{min_required * 100:.2f}% ({min_required:.4f}); NO OPERAR."
        )

    return CommissionViabilityResult(
        status=status,
        is_viable=is_viable,
        expected_range=resolved_range,
        round_trip_cost=resolved_cost,
        min_cost_multiplier=mult,
        minimum_required_range=min_required,
        net_margin=net_margin,
        range_to_cost_ratio=ratio,
        reason=reason,
    )


def _resolve_bbw_compression(
    bbw: float | None,
    *,
    bbw_history: Sequence[float | None] | None,
    bbw_percentile: float | None,
    bbw_p20_threshold: float | None,
    config: RegimeConfig,
) -> tuple[BBWCompressionResult, bool]:
    """Resuelve el estado de compresión de BBW siguiendo precedencia explícita.

    Precedencia:
    1. ``bbw_percentile`` si fue provisto explícitamente (``0..100``).
    2. ``bbw_p20_threshold`` si fue provisto explícitamente.
    3. ``bbw_history`` si fue provista.
    """
    if bbw_percentile is not None:
        if not _is_valid_finite(bbw_percentile):
            return (
                BBWCompressionResult(
                    state=BBWState.UNKNOWN,
                    is_compressed=None,
                    bbw=float(bbw) if _is_valid_finite(bbw) else None,
                    percentile_rank=None,
                    threshold_value=None,
                    sample_count=0,
                    reason="bbw_percentile provisto no es finito.",
                ),
                True,
            )
        pct_val = float(bbw_percentile)
        if pct_val < 0.0 or pct_val > 100.0:
            raise ValueError(
                f"bbw_percentile debe estar en [0, 100]; se recibió {pct_val}."
            )
        is_comp = pct_val < config.bbw_percentile_max
        state = BBWState.COMPRESSED if is_comp else BBWState.NORMAL
        desc = (
            f"BBW comprimido según percentil provisto ({pct_val:.1f} < "
            f"{config.bbw_percentile_max:g})."
            if is_comp
            else f"BBW normal según percentil provisto ({pct_val:.1f} >= "
            f"{config.bbw_percentile_max:g})."
        )
        return (
            BBWCompressionResult(
                state=state,
                is_compressed=is_comp,
                bbw=float(bbw) if _is_valid_finite(bbw) else None,
                percentile_rank=pct_val,
                threshold_value=None,
                sample_count=0,
                reason=desc,
            ),
            False,
        )

    if bbw_p20_threshold is not None:
        if not _is_valid_finite(bbw_p20_threshold):
            return (
                BBWCompressionResult(
                    state=BBWState.UNKNOWN,
                    is_compressed=None,
                    bbw=float(bbw) if _is_valid_finite(bbw) else None,
                    percentile_rank=None,
                    threshold_value=None,
                    sample_count=0,
                    reason="bbw_p20_threshold provisto no es finito.",
                ),
                True,
            )
        thr_val = float(bbw_p20_threshold)
        if thr_val < 0.0:
            raise ValueError(
                f"bbw_p20_threshold no puede ser negativo; se recibió {thr_val}."
            )
        if not _is_valid_finite(bbw):
            return (
                BBWCompressionResult(
                    state=BBWState.UNKNOWN,
                    is_compressed=None,
                    bbw=None,
                    percentile_rank=None,
                    threshold_value=thr_val,
                    sample_count=0,
                    reason="Falta BBW actual para comparar contra bbw_p20_threshold.",
                ),
                False,
            )
        bbw_val = float(bbw)  # type: ignore[arg-type]
        is_comp = bbw_val < thr_val
        state = BBWState.COMPRESSED if is_comp else BBWState.NORMAL
        desc = (
            f"BBW comprimido ({bbw_val:.4f} < umbral p{config.bbw_percentile_max:g} "
            f"provisto {thr_val:.4f})."
            if is_comp
            else f"BBW normal ({bbw_val:.4f} >= umbral p{config.bbw_percentile_max:g} "
            f"provisto {thr_val:.4f})."
        )
        return (
            BBWCompressionResult(
                state=state,
                is_compressed=is_comp,
                bbw=bbw_val,
                percentile_rank=None,
                threshold_value=thr_val,
                sample_count=0,
                reason=desc,
            ),
            False,
        )

    res = compute_bbw_percentile(
        bbw,
        bbw_history,
        lookback=config.bbw_lookback,
        min_history=config.min_bbw_history,
        percentile_cutoff=config.bbw_percentile_max,
    )
    return res, False


def _build_indeterminate_classification(
    bbw_res: BBWCompressionResult,
    viability: CommissionViabilityResult | None,
    missing_indicators: tuple[str, ...],
    reasons: Sequence[str],
) -> RegimeClassification:
    """Construye una clasificación ``INDETERMINATE`` con sugerencia ``WAIT``."""
    return RegimeClassification(
        regime=MarketRegime.INDETERMINATE,
        suggested_action=SuggestedAction.WAIT,
        is_sideways=False,
        is_bbw_squeeze=bbw_res.is_compressed,
        bbw_state=bbw_res.state,
        bbw_percentile=bbw_res.percentile_rank,
        bbw_p20_threshold=bbw_res.threshold_value,
        trend_strategies_blocked=False,
        can_run_trend_strategies=False,
        can_run_mean_reversion=False,
        commission_viability=viability,
        missing_indicators=missing_indicators,
        reasons=tuple(reasons),
    )


def classify_regime(
    adx: float | None,
    chop_index: float | None,
    bbw: float | None,
    *,
    bbw_history: Sequence[float | None] | None = None,
    bbw_percentile: float | None = None,
    bbw_p20_threshold: float | None = None,
    round_trip_cost: float | None = None,
    costs: TradingCostBreakdown | None = None,
    expected_range: float | None = None,
    config: RegimeConfig | None = None,
) -> RegimeClassification:
    """Clasifica el régimen de mercado y evalúa viabilidad por comisiones.

    Implementa la Sección 10.A de ``PLANIFICACION.md`` sobre valores ya
    calculados, sin dependencias de ``trend.py``, ``direction.py``, score
    ponderado ni ejecución de órdenes.

    Parametros
    ----------
    adx:
        ADX(14) actual en escala ``[0, 100]``.
    chop_index:
        Choppiness Index(14) actual en escala ``[0, 100]``.
    bbw:
        Bollinger Bandwidth actual como fracción decimal (``(upper - lower) / mid``).
    bbw_history:
        Serie histórica reciente de BBW en fracción decimal (se toman hasta los
        últimos ``config.bbw_lookback`` = 90 valores finitos).
    bbw_percentile:
        Percentil ya calculado de BBW en escala ``[0, 100]``. Tiene prioridad sobre
        ``bbw_p20_threshold`` y ``bbw_history``.
    bbw_p20_threshold:
        Valor del percentil 20 ya precalculado en fracción decimal. Tiene
        prioridad sobre ``bbw_history`` si no se pasa ``bbw_percentile``.
    round_trip_cost:
        Costo total ida y vuelta en fracción decimal (``0.015`` = 1.5 %).
        Mutuamente excluyente con ``costs``.
    costs:
        Desglose de costos en :class:`TradingCostBreakdown`.
    expected_range:
        Rango esperado opcional en fracción decimal para validar viabilidad por
        comisiones. Si es ``None``, se utiliza ``bbw`` (ancho del canal de
        Bollinger según ``PLANIFICACION.md``).
    config:
        Configuración de umbrales (:class:`RegimeConfig`).

    Ejemplos
    --------
    1) Régimen en tendencia:
    >>> r = classify_regime(adx=30.0, chop_index=34.0, bbw=0.08, bbw_percentile=65.0)
    >>> (r.regime.value, r.suggested_action.value, r.trend_strategies_blocked)
    ('TRENDING', 'TREND_FOLLOWING', False)

    2) Lateral con rango viable -> Mean Reversion:
    >>> r = classify_regime(
    ...     adx=15.0,
    ...     chop_index=66.0,
    ...     bbw=0.06,
    ...     bbw_percentile=12.0,
    ...     round_trip_cost=0.012,
    ... )
    >>> (r.regime.value, r.suggested_action.value, r.can_run_mean_reversion)
    ('SIDEWAYS', 'MEAN_REVERSION', True)

    3) Lateral bloqueado por comisiones -> NO_OPERAR:
    >>> r = classify_regime(
    ...     adx=15.0,
    ...     chop_index=66.0,
    ...     bbw=0.03,
    ...     bbw_percentile=12.0,
    ...     round_trip_cost=0.015,
    ... )
    >>> (r.regime.value, r.suggested_action.value, r.trend_strategies_blocked)
    ('SIDEWAYS', 'NO_OPERAR', True)

    4) Caso indeterminado (zona de transición o faltante):
    >>> r = classify_regime(adx=22.0, chop_index=50.0, bbw=0.05, bbw_percentile=40.0)
    >>> (r.regime.value, r.suggested_action.value)
    ('INDETERMINATE', 'WAIT')
    """
    cfg = config or RegimeConfig()

    # Validación temprana de dominios en entradas finitas
    if _is_valid_finite(adx):
        adx_num = float(adx)  # type: ignore[arg-type]
        if adx_num < 0.0 or adx_num > 100.0:
            raise ValueError(f"adx debe estar en [0, 100]; se recibió {adx_num}.")
    if _is_valid_finite(chop_index):
        chop_num = float(chop_index)  # type: ignore[arg-type]
        if chop_num < 0.0 or chop_num > 100.0:
            raise ValueError(
                f"chop_index debe estar en [0, 100]; se recibió {chop_num}."
            )
    if _is_valid_finite(bbw):
        bbw_num = float(bbw)  # type: ignore[arg-type]
        if bbw_num < 0.0:
            raise ValueError(f"bbw no puede ser negativo; se recibió {bbw_num}.")
    if _is_valid_finite(expected_range):
        exp_num = float(expected_range)  # type: ignore[arg-type]
        if exp_num < 0.0:
            raise ValueError(
                f"expected_range no puede ser negativo; se recibió {exp_num}."
            )

    missing: list[str] = []
    if not _is_valid_finite(adx):
        missing.append("adx")
    if not _is_valid_finite(chop_index):
        missing.append("chop_index")
    if not _is_valid_finite(bbw):
        missing.append("bbw")

    bbw_res, invalid_bbw_pct = _resolve_bbw_compression(
        bbw,
        bbw_history=bbw_history,
        bbw_percentile=bbw_percentile,
        bbw_p20_threshold=bbw_p20_threshold,
        config=cfg,
    )
    if invalid_bbw_pct:
        missing.append("bbw_percentile")

    range_for_viability = expected_range if expected_range is not None else bbw
    viability: CommissionViabilityResult | None = None
    if round_trip_cost is not None or costs is not None:
        viability = evaluate_commission_viability(
            range_for_viability,
            round_trip_cost=round_trip_cost,
            costs=costs,
            min_cost_multiplier=cfg.min_cost_multiplier,
        )

    reasons: list[str] = []

    if missing:
        reasons.append(
            "Indicadores faltantes o no finitos: " + ", ".join(missing) + "."
        )
        if bbw_res.state != BBWState.UNKNOWN or bbw_history is not None:
            reasons.append(bbw_res.reason)
        if viability is not None:
            reasons.append(viability.reason)
        return _build_indeterminate_classification(
            bbw_res,
            viability,
            tuple(missing),
            reasons,
        )

    adx_val = float(adx)  # type: ignore[arg-type]
    chop_val = float(chop_index)  # type: ignore[arg-type]

    adx_is_sideways = adx_val < cfg.adx_sideways_max
    chop_is_sideways = chop_val > cfg.chop_sideways_min
    adx_is_trending = adx_val >= cfg.adx_trending_min
    chop_is_trending = chop_val < cfg.chop_trending_max

    # 1. Confirmación completa de mercado lateral (las 3 condiciones del plan)
    if adx_is_sideways and chop_is_sideways and bbw_res.is_compressed is True:
        reasons.append(
            f"Lateralidad confirmada: ADX {adx_val:.2f} < {cfg.adx_sideways_max:g}, "
            f"Choppiness {chop_val:.2f} > {cfg.chop_sideways_min:g}."
        )
        reasons.append(bbw_res.reason)
        reasons.append(
            "Bloqueo de tendencia activo: se desactivan cruces MACD y breakouts."
        )

        if viability is None or viability.is_viable is None:
            reasons.append(
                "Faltan costos/comisiones para verificar cobertura >= "
                f"{cfg.min_cost_multiplier:g}x costo ida y vuelta; esperar."
            )
            action = SuggestedAction.WAIT
            can_mean_rev = False
        elif viability.is_viable:
            reasons.append(viability.reason)
            reasons.append("Rango cubre costos: habilitada estrategia Mean Reversion.")
            action = SuggestedAction.MEAN_REVERSION
            can_mean_rev = True
        else:
            reasons.append(viability.reason)
            action = SuggestedAction.NO_OPERAR
            can_mean_rev = False

        return RegimeClassification(
            regime=MarketRegime.SIDEWAYS,
            suggested_action=action,
            is_sideways=True,
            is_bbw_squeeze=True,
            bbw_state=bbw_res.state,
            bbw_percentile=bbw_res.percentile_rank,
            bbw_p20_threshold=bbw_res.threshold_value,
            trend_strategies_blocked=True,
            can_run_trend_strategies=False,
            can_run_mean_reversion=can_mean_rev,
            commission_viability=viability,
            missing_indicators=(),
            reasons=tuple(reasons),
        )

    # 2. ADX y CHOP apuntan a lateralidad, pero falta percentil/historial de BBW
    if adx_is_sideways and chop_is_sideways and bbw_res.is_compressed is None:
        reasons.append(
            f"ADX ({adx_val:.2f} < {cfg.adx_sideways_max:g}) y Choppiness "
            f"({chop_val:.2f} > {cfg.chop_sideways_min:g}) sugieren lateralidad, "
            "pero falta confirmar compresión de BBW (< percentil 20)."
        )
        reasons.append(bbw_res.reason)
        if viability is not None:
            reasons.append(viability.reason)
        return _build_indeterminate_classification(
            bbw_res,
            viability,
            ("bbw_percentile_or_history",),
            reasons,
        )

    # 3. Tendencia direccional confirmada (ADX >= 25 y CHOP < 38.2)
    if adx_is_trending and chop_is_trending:
        if cfg.require_bbw_percentile_for_trending and bbw_res.is_compressed is None:
            reasons.append(
                f"ADX ({adx_val:.2f}) y Choppiness ({chop_val:.2f}) sugieren tendencia, "
                "pero falta contexto de percentil/historial de BBW exigido por configuración."
            )
            reasons.append(bbw_res.reason)
            if viability is not None:
                reasons.append(viability.reason)
            return _build_indeterminate_classification(
                bbw_res,
                viability,
                ("bbw_percentile_or_history",),
                reasons,
            )

        reasons.append(
            f"Tendencia confirmada: ADX {adx_val:.2f} >= {cfg.adx_trending_min:g}, "
            f"Choppiness {chop_val:.2f} < {cfg.chop_trending_max:g}."
        )
        reasons.append(bbw_res.reason)
        if bbw_res.is_compressed is True:
            reasons.append(
                "Nota: BBW aún comprimido por debajo de p20 (posible ruptura temprana desde squeeze)."
            )
        if viability is not None:
            reasons.append(viability.reason)

        return RegimeClassification(
            regime=MarketRegime.TRENDING,
            suggested_action=SuggestedAction.TREND_FOLLOWING,
            is_sideways=False,
            is_bbw_squeeze=bbw_res.is_compressed,
            bbw_state=bbw_res.state,
            bbw_percentile=bbw_res.percentile_rank,
            bbw_p20_threshold=bbw_res.threshold_value,
            trend_strategies_blocked=False,
            can_run_trend_strategies=True,
            can_run_mean_reversion=False,
            commission_viability=viability,
            missing_indicators=(),
            reasons=tuple(reasons),
        )

    # 4. Casos indeterminados: zona de transición o señales mixtas/contradictorias
    if cfg.adx_sideways_max <= adx_val < cfg.adx_trending_min:
        reasons.append(
            f"ADX en zona de transición [{cfg.adx_sideways_max:g}, "
            f"{cfg.adx_trending_min:g}): {adx_val:.2f}."
        )
    if cfg.chop_trending_max <= chop_val <= cfg.chop_sideways_min:
        reasons.append(
            f"Choppiness en zona de transición [{cfg.chop_trending_max:g}, "
            f"{cfg.chop_sideways_min:g}]: {chop_val:.2f}."
        )
    if adx_is_sideways and chop_is_sideways and bbw_res.is_compressed is False:
        reasons.append(
            "ADX y Choppiness apuntan a lateralidad, pero BBW no está comprimido "
            "por debajo del percentil 20."
        )
    if (adx_is_trending and chop_is_sideways) or (adx_is_sideways and chop_is_trending):
        reasons.append(
            f"Señales contradictorias entre ADX ({adx_val:.2f}) y Choppiness ({chop_val:.2f})."
        )
    if bbw_res.is_compressed is True:
        reasons.append(
            "Compresión/squeeze de BBW activa (< p20) sin confirmación completa de régimen."
        )
    reasons.append(bbw_res.reason)
    if viability is not None:
        reasons.append(viability.reason)

    return _build_indeterminate_classification(
        bbw_res,
        viability,
        (),
        reasons,
    )
