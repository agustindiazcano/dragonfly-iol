"""Integración determinística de régimen, contexto macro y score ponderado.

Compone sin duplicar fórmulas los módulos puros:

- :mod:`app.quant.regime`: detección de lateralidad, compresión de BBW y
  viabilidad económica frente a costos ida y vuelta.
- :mod:`app.quant.macro`: matriz 10.C de betas macro (``^TNX``, ``^GSPC``,
  ``BTCUSDT``), filtro de correlación ``|r| >= 0.35``, ventana causal
  ``(0, 48h]`` de FOMC/*earnings* y aporte ``macro_beta``.
- :mod:`app.quant.score`: componentes normalizados a ``[-1, +1]``, score
  ponderado :class:`app.schemas.contracts.ScoreResult` y reglas simuladas de
  apertura/cierre.

Convenciones explícitas de unidades
-----------------------------------
1. **BBW y ADR% en ``IndicatorSnapshot``**:
   ``IndicatorSnapshot.bb_width`` y ``IndicatorSnapshot.adr_pct`` se almacenan
   en **puntos porcentuales** (ej. ``4.2`` = ``4.2 %``), tal como los persiste
   ``app.ingestion.snapshots``. Al delegar en ``app.quant.regime`` (que opera
   en **fracción decimal**, ej. ``0.042``), este módulo convierte de forma
   explícita mediante :func:`app.quant.regime.percent_to_fraction`. Para
   ``bbw_history``, ``bbw_p20_threshold`` y ``expected_range`` se declara
   explícitamente ``bbw_unit: Literal["percent", "fraction"] = "percent"``.
2. **Beta de tasas USA (``beta_us_rates``)**:
   ``app.quant.betas`` y ``app.ingestion.snapshots`` producen ``beta_us_rates``
   en ``"decimal_per_bp"`` (retorno decimal del activo por cada ``+1 bp`` de
   ``^TNX``). Este módulo declara explícitamente
   ``rates_beta_unit: RatesBetaUnit = "decimal_per_bp"`` y delega la conversión
   a puntos porcentuales de tasa en :mod:`app.quant.macro`.
3. **Correlaciones firmadas desde ``IndicatorSnapshot``**:
   ``IndicatorSnapshot`` persiste ``r2_spx``, ``r2_us_rates`` y ``r2_btc``, no
   la correlación de Pearson con signo. Si el llamador provee correlaciones
   explícitas en :class:`MacroAnalysisContext`, se utilizan directamente; en
   caso contrario, se derivan de manera explícita como
   ``math.copysign(math.sqrt(r2), beta)`` (o ``None`` si falta ``r2`` o
   ``beta``).

Causalidad estricta y vetos por eventos
---------------------------------------
- Todo análisis exige ``snapshot.timestamp`` timezone-aware y valida que
  ``snapshot.timestamp <= as_of`` (con ``as_of = snapshot.timestamp`` por
  defecto) y ``prev_snapshot.timestamp < snapshot.timestamp`` (lanzando
  ``ValueError`` ante cualquier violación).
- Los eventos FOMC y *earnings* se evalúan exclusivamente en la ventana futura
  ``(0, window_hours]`` vía :func:`app.quant.macro.evaluate_macro_rules` /
  :func:`app.quant.macro.evaluate_event_window`.
- Cuando hay un evento inminente, el veto se propaga al régimen efectivo
  (``"HIGH_RISK_EVENT"``), a ``event_veto_active=True``, a la penalización en
  ``macro_beta`` (calculada una única vez en ``app.quant.macro``, sin doble
  penalización en ``app.quant.score``) y al bloqueo de apertura ``LONG``.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
import math
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, FiniteFloat

from app.quant.macro import (
    MacroConfig,
    MacroEvaluation,
    RatesBetaUnit,
    evaluate_macro_rules,
)
from app.quant.regime import (
    MarketRegime,
    RegimeConfig,
    TradingCostBreakdown,
    ViabilityStatus,
    classify_regime,
    fraction_to_percent,
    percent_to_fraction,
)
from app.quant.score import (
    ExitReason,
    NumericInput,
    ScoreRuleConfig,
    evaluate_score_from_snapshot,
)
from app.schemas.contracts import (
    BetaRecommendation,
    IndicatorSnapshot,
    NonNegative,
    Regime,
    Score,
    ScoreResult,
    ScoreWeights,
    Symbol,
    Timeframe,
)

BBWUnit = Literal["percent", "fraction"]

__all__ = [
    "AssetAnalysisReport",
    "BBWUnit",
    "MacroAnalysisContext",
    "MacroContextReport",
    "SidewaysAssessment",
    "analyze_asset_snapshot",
    "build_macro_context_report",
    "compute_weighted_score_from_snapshot",
    "derive_signed_correlation",
    "detect_sideways_from_snapshot",
]


class MacroAnalysisContext(BaseModel):
    """Contexto opcional de mercado y calendario para el análisis macro causal.

    Todas las fechas de eventos deben ser timezone-aware (``AwareDatetime``).
    Si no se informan correlaciones explícitas, se derivan desde ``(beta, r2)``
    del ``IndicatorSnapshot`` mediante :func:`derive_signed_correlation`.
    """

    model_config = ConfigDict(extra="forbid")

    fomc_events: tuple[AwareDatetime, ...] = ()
    earnings_events: tuple[AwareDatetime, ...] = ()
    tnx_change_bps: FiniteFloat | None = None
    spx_adx: Annotated[FiniteFloat, Field(ge=0, le=100)] | None = None
    spx_plus_di: Annotated[FiniteFloat, Field(ge=0, le=100)] | None = None
    spx_minus_di: Annotated[FiniteFloat, Field(ge=0, le=100)] | None = None
    portfolio_beta: FiniteFloat | None = None
    btc_intraday_return_pct: Annotated[FiniteFloat, Field(ge=-100)] | None = None
    correlation_us_rates: Score | None = None
    correlation_spx: Score | None = None
    correlation_btc: Score | None = None
    rates_beta_unit: RatesBetaUnit = "decimal_per_bp"


class SidewaysAssessment(BaseModel):
    """Resultado tipado de clasificación de lateralidad y viabilidad por costos.

    ``bbw_pct`` y ``round_trip_cost_pct`` se exponen en **puntos porcentuales**
    (ej. ``4.2`` = ``4.2 %``) para consistencia con ``IndicatorSnapshot`` y los
    contratos de API/MCP.
    """

    symbol: Symbol
    as_of: AwareDatetime
    timeframe: Timeframe
    regime: Literal["TRENDING", "SIDEWAYS", "INDETERMINATE"]
    suggested_action: Literal["TREND_FOLLOWING", "MEAN_REVERSION", "NO_OPERAR", "WAIT"]
    viability_status: Literal["VIABLE", "NOT_VIABLE", "INDETERMINATE"]
    bbw_state: Literal["COMPRESSED", "NORMAL", "UNKNOWN"]
    bbw_percentile: FiniteFloat | None = None
    bbw_pct: NonNegative | None = None
    round_trip_cost_pct: NonNegative | None = None
    is_sideways_viable: bool | None = None
    reasons: list[str] = Field(default_factory=list)


class MacroContextReport(BaseModel):
    """Reporte consolidado de sensibilidad macro, ventana de eventos y alertas."""

    symbol: Symbol
    as_of: AwareDatetime
    rates_beta_unit: RatesBetaUnit
    beta_us_rates_per_pct_point: FiniteFloat | None = None
    beta_spx: FiniteFloat | None = None
    beta_btc: FiniteFloat | None = None
    fomc_within_window: bool
    earnings_within_window: bool
    event_veto_active: bool
    hours_to_next_fomc: NonNegative | None = None
    hours_to_next_earnings: NonNegative | None = None
    macro_beta_score: Score
    block_new_longs: bool = False
    recommendations: list[BetaRecommendation] = Field(default_factory=list)


class AssetAnalysisReport(BaseModel):
    """Reporte integral de régimen, macro, score ponderado y decisión simulada."""

    symbol: Symbol
    as_of: AwareDatetime
    timeframe: Timeframe
    snapshot: IndicatorSnapshot
    sideways: SidewaysAssessment
    macro: MacroContextReport
    score_result: ScoreResult | None = None
    event_veto_active: bool
    entry_action: Literal["OPEN_LONG", "HOLD"]
    entry_allowed: bool
    veto_reasons: list[str] = Field(default_factory=list)
    insufficient_data: bool
    missing_fields: list[str] = Field(default_factory=list)
    exit_action: Literal["CLOSE", "HOLD"] | None = None
    exit_reasons: list[ExitReason] = Field(default_factory=list)


def _require_aware_datetime(value: datetime, field_name: str) -> datetime:
    """Valida que un ``datetime`` sea timezone-aware y lo normaliza a UTC."""
    if not isinstance(value, datetime):
        raise ValueError(
            f"{field_name} debe ser datetime con zona horaria (AwareDatetime), "
            f"no {type(value).__name__}."
        )
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(
            f"{field_name} debe ser timezone-aware (AwareDatetime); se recibió {value!r}."
        )
    return value.astimezone(UTC)


def _validate_causality(
    snapshot: IndicatorSnapshot,
    *,
    as_of: AwareDatetime | None = None,
    prev_snapshot: IndicatorSnapshot | None = None,
) -> datetime:
    """Valida causalidad estricta de ``snapshot``, ``as_of`` y ``prev_snapshot``."""
    if not isinstance(snapshot, IndicatorSnapshot):
        raise TypeError("snapshot debe ser una instancia de IndicatorSnapshot.")

    snap_ts = _require_aware_datetime(snapshot.timestamp, "snapshot.timestamp")
    as_of_ts = (
        snap_ts
        if as_of is None
        else _require_aware_datetime(as_of, "as_of")
    )
    if snap_ts > as_of_ts:
        raise ValueError(
            f"Violación de causalidad: snapshot.timestamp ({snap_ts.isoformat()}) "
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
        prev_ts = _require_aware_datetime(
            prev_snapshot.timestamp, "prev_snapshot.timestamp"
        )
        if prev_ts >= snap_ts:
            raise ValueError(
                f"Violación de causalidad: prev_snapshot.timestamp ({prev_ts.isoformat()}) "
                f"debe ser estrictamente anterior a snapshot.timestamp ({snap_ts.isoformat()})."
            )

    return as_of_ts


def _validate_bbw_unit(bbw_unit: BBWUnit) -> BBWUnit:
    if bbw_unit not in ("percent", "fraction"):
        raise ValueError(
            f"bbw_unit inválido: {bbw_unit!r}. Opciones válidas: 'percent', 'fraction'."
        )
    return bbw_unit


def _convert_bbw_scalar(value: float | None, *, unit: BBWUnit) -> float | None:
    """Convierte un escalar BBW/rango a fracción decimal según ``unit``."""
    if value is None:
        return None
    numeric = float(value)
    if not math.isfinite(numeric):
        return numeric
    return percent_to_fraction(numeric) if unit == "percent" else numeric


def _convert_bbw_history(
    history: Sequence[float | None] | None,
    *,
    unit: BBWUnit,
) -> list[float | None] | None:
    """Convierte una serie histórica de BBW a fracción decimal según ``unit``."""
    if history is None:
        return None
    if unit == "fraction":
        return list(history)
    return [_convert_bbw_scalar(item, unit="percent") for item in history]


def _resolve_costs_arguments(
    *,
    round_trip_cost: float | None,
    costs: TradingCostBreakdown | None,
    commission_bps: float | None,
    slippage_bps: float | None,
) -> tuple[float | None, TradingCostBreakdown | None]:
    """Resuelve costos en fracción decimal reutilizando ``TradingCostBreakdown``."""
    has_bps = commission_bps is not None or slippage_bps is not None
    if has_bps and (costs is not None or round_trip_cost is not None):
        raise ValueError(
            "Especifique costos vía (commission_bps/slippage_bps), 'costs' o "
            "'round_trip_cost', sin combinarlos simultáneamente."
        )
    if has_bps:
        resolved = TradingCostBreakdown.from_bps(
            commission_bps=0.0 if commission_bps is None else commission_bps,
            slippage_bps=0.0 if slippage_bps is None else slippage_bps,
            is_round_trip=True,
        )
        return None, resolved
    return round_trip_cost, costs


def derive_signed_correlation(
    beta: float | None,
    r2: float | None,
) -> float | None:
    """Deriva la correlación firmada ``copysign(sqrt(r2), beta)`` en ``[-1, 1]``.

    ``IndicatorSnapshot`` persiste ``beta_*`` y ``r2_*`` pero no la correlación
    de Pearson con signo. En regresión lineal simple ``r = sign(beta) * sqrt(r2)``.
    Devuelve ``None`` si ``beta`` o ``r2`` es ``None`` o no finito.

    Raises:
        ValueError: Si ``r2`` está fuera de ``[0, 1]``.
    """
    if beta is None or r2 is None:
        return None
    beta_val = float(beta)
    r2_val = float(r2)
    if not (math.isfinite(beta_val) and math.isfinite(r2_val)):
        return None
    if r2_val < 0.0 or r2_val > 1.0:
        raise ValueError(f"r2 debe estar en [0, 1]; se recibió {r2_val}.")
    if r2_val == 0.0:
        return 0.0
    magnitude = min(1.0, math.sqrt(r2_val))
    signed = math.copysign(magnitude, beta_val)
    return 0.0 if signed == 0.0 else signed


def _resolve_correlation(
    explicit_correlation: float | None,
    beta: float | None,
    r2: float | None,
) -> float | None:
    if explicit_correlation is not None:
        return float(explicit_correlation)
    return derive_signed_correlation(beta, r2)


def detect_sideways_from_snapshot(
    snapshot: IndicatorSnapshot,
    *,
    as_of: AwareDatetime | None = None,
    bbw_history: Sequence[float | None] | None = None,
    bbw_unit: BBWUnit = "percent",
    bbw_percentile: float | None = None,
    bbw_p20_threshold: float | None = None,
    round_trip_cost: float | None = None,
    costs: TradingCostBreakdown | None = None,
    commission_bps: float | None = None,
    slippage_bps: float | None = None,
    expected_range: float | None = None,
    regime_config: RegimeConfig | None = None,
) -> SidewaysAssessment:
    """Evalúa lateralidad y viabilidad por comisiones sobre un ``IndicatorSnapshot``.

    Convierte explícitamente ``snapshot.bb_width`` (almacenado en puntos
    porcentuales) a fracción decimal mediante ``percent_to_fraction`` antes de
    delegar en :func:`app.quant.regime.classify_regime`. ``bbw_history``,
    ``bbw_p20_threshold`` y ``expected_range`` se convierten según ``bbw_unit``
    (``"percent"`` por defecto).
    """
    resolved_as_of = _validate_causality(snapshot, as_of=as_of)
    unit = _validate_bbw_unit(bbw_unit)

    bbw_fraction = (
        percent_to_fraction(snapshot.bb_width)
        if snapshot.bb_width is not None
        else None
    )
    history_fraction = _convert_bbw_history(bbw_history, unit=unit)
    threshold_fraction = _convert_bbw_scalar(bbw_p20_threshold, unit=unit)
    expected_range_fraction = _convert_bbw_scalar(expected_range, unit=unit)
    resolved_rt_cost, resolved_costs = _resolve_costs_arguments(
        round_trip_cost=round_trip_cost,
        costs=costs,
        commission_bps=commission_bps,
        slippage_bps=slippage_bps,
    )

    classification = classify_regime(
        adx=snapshot.adx,
        chop_index=snapshot.chop_index,
        bbw=bbw_fraction,
        bbw_history=history_fraction,
        bbw_percentile=bbw_percentile,
        bbw_p20_threshold=threshold_fraction,
        round_trip_cost=resolved_rt_cost,
        costs=resolved_costs,
        expected_range=expected_range_fraction,
        config=regime_config,
    )

    viability = classification.commission_viability
    viability_status = (
        viability.status.value
        if viability is not None
        else ViabilityStatus.INDETERMINATE.value
    )
    round_trip_cost_pct = (
        fraction_to_percent(viability.round_trip_cost)
        if viability is not None and viability.round_trip_cost is not None
        else None
    )
    is_sideways_viable = (
        viability.is_viable
        if classification.regime is MarketRegime.SIDEWAYS and viability is not None
        else None
    )

    return SidewaysAssessment(
        symbol=snapshot.symbol,
        as_of=resolved_as_of,
        timeframe=snapshot.timeframe,
        regime=classification.regime.value,
        suggested_action=classification.suggested_action.value,
        viability_status=viability_status,
        bbw_state=classification.bbw_state.value,
        bbw_percentile=classification.bbw_percentile,
        bbw_pct=snapshot.bb_width,
        round_trip_cost_pct=round_trip_cost_pct,
        is_sideways_viable=is_sideways_viable,
        reasons=list(classification.reasons),
    )


def _evaluate_macro_for_snapshot(
    snapshot: IndicatorSnapshot,
    *,
    as_of: datetime,
    macro_context: MacroAnalysisContext | None,
    rates_beta_unit: RatesBetaUnit | None,
    macro_config: MacroConfig | None,
) -> tuple[MacroEvaluation, MacroContextReport]:
    ctx = macro_context if macro_context is not None else MacroAnalysisContext()
    effective_unit: RatesBetaUnit = (
        rates_beta_unit if rates_beta_unit is not None else ctx.rates_beta_unit
    )

    corr_rates = _resolve_correlation(
        ctx.correlation_us_rates, snapshot.beta_us_rates, snapshot.r2_us_rates
    )
    corr_spx = _resolve_correlation(
        ctx.correlation_spx, snapshot.beta_spx, snapshot.r2_spx
    )
    corr_btc = _resolve_correlation(
        ctx.correlation_btc, snapshot.beta_btc, snapshot.r2_btc
    )

    evaluation = evaluate_macro_rules(
        snapshot.symbol,
        as_of=as_of,
        beta_us_rates=snapshot.beta_us_rates,
        correlation_us_rates=corr_rates,
        r2_us_rates=snapshot.r2_us_rates,
        rates_beta_unit=effective_unit,
        beta_spx=snapshot.beta_spx,
        correlation_spx=corr_spx,
        r2_spx=snapshot.r2_spx,
        beta_btc=snapshot.beta_btc,
        correlation_btc=corr_btc,
        r2_btc=snapshot.r2_btc,
        fomc_events=ctx.fomc_events,
        earnings_events=ctx.earnings_events,
        tnx_change_bps=ctx.tnx_change_bps,
        spx_adx=ctx.spx_adx,
        spx_plus_di=ctx.spx_plus_di,
        spx_minus_di=ctx.spx_minus_di,
        portfolio_beta=ctx.portfolio_beta,
        btc_intraday_return_pct=ctx.btc_intraday_return_pct,
        config=macro_config,
    )

    ev = evaluation.event_status
    event_veto_active = (
        ev.any_event_within_window or snapshot.regime == "HIGH_RISK_EVENT"
    )
    report = MacroContextReport(
        symbol=snapshot.symbol,
        as_of=ev.as_of,
        rates_beta_unit=effective_unit,
        beta_us_rates_per_pct_point=evaluation.normalized_beta_us_rates,
        beta_spx=snapshot.beta_spx,
        beta_btc=snapshot.beta_btc,
        fomc_within_window=ev.fomc_within_window,
        earnings_within_window=ev.earnings_within_window,
        event_veto_active=event_veto_active,
        hours_to_next_fomc=ev.hours_to_next_fomc,
        hours_to_next_earnings=ev.hours_to_next_earnings,
        macro_beta_score=evaluation.macro_beta_score,
        block_new_longs=evaluation.block_new_longs,
        recommendations=evaluation.recommendations,
    )
    return evaluation, report


def build_macro_context_report(
    snapshot: IndicatorSnapshot,
    *,
    as_of: AwareDatetime | None = None,
    macro_context: MacroAnalysisContext | None = None,
    rates_beta_unit: RatesBetaUnit | None = None,
    macro_config: MacroConfig | None = None,
) -> MacroContextReport:
    """Construye el reporte macro y de eventos causales a partir de un snapshot.

    Delega la normalización de ``beta_us_rates`` (por defecto desde
    ``"decimal_per_bp"``), la evaluación de ventana ``(0, 48h]`` y la matriz
    10.C en :func:`app.quant.macro.evaluate_macro_rules`.
    """
    resolved_as_of = _validate_causality(snapshot, as_of=as_of)
    _, report = _evaluate_macro_for_snapshot(
        snapshot,
        as_of=resolved_as_of,
        macro_context=macro_context,
        rates_beta_unit=rates_beta_unit,
        macro_config=macro_config,
    )
    return report


def _resolve_score_config(
    *,
    weights: ScoreWeights | None,
    score_config: ScoreRuleConfig | None,
) -> ScoreRuleConfig:
    base = score_config if score_config is not None else ScoreRuleConfig()
    active_weights = weights if weights is not None else base.weights
    # La penalización por eventos FOMC/earnings ya fue aplicada una única vez en
    # app.quant.macro.evaluate_macro_rules sobre macro_beta_score.
    return ScoreRuleConfig(
        weights=active_weights,
        entry_threshold=base.entry_threshold,
        exit_threshold=base.exit_threshold,
        min_adx=base.min_adx,
        event_veto_hours=base.event_veto_hours,
        event_macro_penalty=0.0,
        daytrading_enabled=base.daytrading_enabled,
    )


def analyze_asset_snapshot(
    snapshot: IndicatorSnapshot,
    *,
    close: NumericInput | None,
    prev_snapshot: IndicatorSnapshot | None = None,
    as_of: AwareDatetime | None = None,
    weights: ScoreWeights | None = None,
    score_config: ScoreRuleConfig | None = None,
    macro_context: MacroAnalysisContext | None = None,
    rates_beta_unit: RatesBetaUnit | None = None,
    macro_config: MacroConfig | None = None,
    bbw_history: Sequence[float | None] | None = None,
    bbw_unit: BBWUnit = "percent",
    bbw_percentile: float | None = None,
    bbw_p20_threshold: float | None = None,
    round_trip_cost: float | None = None,
    costs: TradingCostBreakdown | None = None,
    commission_bps: float | None = None,
    slippage_bps: float | None = None,
    expected_range: float | None = None,
    regime_config: RegimeConfig | None = None,
    in_position: bool = False,
    trailing_stop_triggered: bool = False,
    stop_loss_triggered: bool = False,
    take_profit_triggered: bool = False,
    eod_close_triggered: bool = False,
) -> AssetAnalysisReport:
    """Ejecuta el análisis integrado completo sobre un ``IndicatorSnapshot``.

    Orquesta sin duplicar fórmulas:
    1. Validación causal estricta de ``as_of``, ``snapshot`` y ``prev_snapshot``.
    2. Detección de lateralidad y viabilidad de costos (:func:`detect_sideways_from_snapshot`).
    3. Evaluación macro, ventana ``(0, 48h]`` y recomendaciones (:func:`build_macro_context_report`).
    4. Score ponderado y decisión simulada de apertura/cierre
       (:func:`app.quant.score.evaluate_score_from_snapshot`), propagando vetos
       por eventos inminentes, lateralidad no viable y bloqueos macro de largos.
    """
    resolved_as_of = _validate_causality(
        snapshot, as_of=as_of, prev_snapshot=prev_snapshot
    )

    sideways = detect_sideways_from_snapshot(
        snapshot,
        as_of=resolved_as_of,
        bbw_history=bbw_history,
        bbw_unit=bbw_unit,
        bbw_percentile=bbw_percentile,
        bbw_p20_threshold=bbw_p20_threshold,
        round_trip_cost=round_trip_cost,
        costs=costs,
        commission_bps=commission_bps,
        slippage_bps=slippage_bps,
        expected_range=expected_range,
        regime_config=regime_config,
    )

    effective_macro_config = macro_config
    if (
        effective_macro_config is None
        and score_config is not None
        and score_config.event_veto_hours > 0.0
    ):
        effective_macro_config = MacroConfig(
            event_window_hours=score_config.event_veto_hours
        )

    macro_eval, macro_report = _evaluate_macro_for_snapshot(
        snapshot,
        as_of=resolved_as_of,
        macro_context=macro_context,
        rates_beta_unit=rates_beta_unit,
        macro_config=effective_macro_config,
    )

    event_veto_active = macro_report.event_veto_active
    technical_regime: Regime | None
    if sideways.regime in ("TRENDING", "SIDEWAYS"):
        technical_regime = sideways.regime
    else:
        technical_regime = snapshot.regime

    snapshot_for_score = snapshot.model_copy(update={"regime": technical_regime})
    effective_score_config = _resolve_score_config(
        weights=weights, score_config=score_config
    )

    score_eval = evaluate_score_from_snapshot(
        snapshot_for_score,
        close=close,
        macro_beta=macro_report.macro_beta_score,
        prev_snapshot=prev_snapshot,
        config=effective_score_config,
        in_position=in_position,
        high_risk_event=event_veto_active,
        hours_to_fomc=(
            macro_report.hours_to_next_fomc
            if macro_report.fomc_within_window
            else None
        ),
        hours_to_earnings=(
            macro_report.hours_to_next_earnings
            if macro_report.earnings_within_window
            else None
        ),
        sideways_range_viable=sideways.is_sideways_viable,
        trailing_stop_triggered=trailing_stop_triggered,
        stop_loss_triggered=stop_loss_triggered,
        take_profit_triggered=take_profit_triggered,
        eod_close_triggered=eod_close_triggered,
        as_of=resolved_as_of,
    )

    veto_reasons: list[str] = []
    entry_action: Literal["OPEN_LONG", "HOLD"] = "HOLD"
    entry_allowed = False
    exit_action: Literal["CLOSE", "HOLD"] | None = None
    exit_reasons: list[ExitReason] = []

    if in_position:
        assert score_eval.exit_decision is not None
        exit_action = score_eval.exit_decision.action
        exit_reasons = list(score_eval.exit_decision.exit_reasons)
    else:
        assert score_eval.entry_decision is not None
        entry_dec = score_eval.entry_decision
        if not entry_dec.should_open:
            veto_reasons.extend(entry_dec.reasons)
        if macro_eval.block_new_longs:
            blocking_recs = [
                rec
                for rec in macro_eval.recommendations
                if rec.factor in ("^GSPC", "BTCUSDT")
            ]
            if blocking_recs:
                for rec in blocking_recs:
                    veto_reasons.append(f"Bloqueo macro ({rec.factor}): {rec.reason}")
            else:
                veto_reasons.append("Bloqueo macro activo para nuevas compras (longs).")
        entry_allowed = entry_dec.should_open and not macro_eval.block_new_longs
        entry_action = "OPEN_LONG" if entry_allowed else "HOLD"

    return AssetAnalysisReport(
        symbol=snapshot.symbol,
        as_of=resolved_as_of,
        timeframe=snapshot.timeframe,
        snapshot=snapshot,
        sideways=sideways,
        macro=macro_report,
        score_result=score_eval.score_result,
        event_veto_active=event_veto_active,
        entry_action=entry_action,
        entry_allowed=entry_allowed,
        veto_reasons=veto_reasons,
        insufficient_data=score_eval.insufficient_data,
        missing_fields=list(score_eval.missing_fields),
        exit_action=exit_action,
        exit_reasons=exit_reasons,
    )


def compute_weighted_score_from_snapshot(
    snapshot: IndicatorSnapshot,
    *,
    close: NumericInput | None,
    prev_snapshot: IndicatorSnapshot | None = None,
    as_of: AwareDatetime | None = None,
    weights: ScoreWeights | None = None,
    score_config: ScoreRuleConfig | None = None,
    macro_context: MacroAnalysisContext | None = None,
    rates_beta_unit: RatesBetaUnit | None = None,
    macro_config: MacroConfig | None = None,
    bbw_history: Sequence[float | None] | None = None,
    bbw_unit: BBWUnit = "percent",
    bbw_percentile: float | None = None,
    bbw_p20_threshold: float | None = None,
    round_trip_cost: float | None = None,
    costs: TradingCostBreakdown | None = None,
    commission_bps: float | None = None,
    slippage_bps: float | None = None,
    expected_range: float | None = None,
    regime_config: RegimeConfig | None = None,
) -> ScoreResult | None:
    """Calcula el contrato ``ScoreResult`` integrando régimen, macro y score.

    Devuelve ``None`` si faltan indicadores requeridos o si no pudo resolverse
    un régimen definido (período de calentamiento / zona indeterminada).
    """
    report = analyze_asset_snapshot(
        snapshot,
        close=close,
        prev_snapshot=prev_snapshot,
        as_of=as_of,
        weights=weights,
        score_config=score_config,
        macro_context=macro_context,
        rates_beta_unit=rates_beta_unit,
        macro_config=macro_config,
        bbw_history=bbw_history,
        bbw_unit=bbw_unit,
        bbw_percentile=bbw_percentile,
        bbw_p20_threshold=bbw_p20_threshold,
        round_trip_cost=round_trip_cost,
        costs=costs,
        commission_bps=commission_bps,
        slippage_bps=slippage_bps,
        expected_range=expected_range,
        regime_config=regime_config,
    )
    return report.score_result
