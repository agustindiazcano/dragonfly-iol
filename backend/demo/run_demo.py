"""CLI de demo local reproducible de Wiel con datos sintéticos y módulos reales.

Ejecución desde la raíz del repositorio:
    PowerShell:
        $env:PYTHONPATH="backend"; python -m demo.run_demo
        $env:PYTHONPATH="backend"; python -m demo.run_demo --format json
        $env:PYTHONPATH="backend"; python -m demo.run_demo --scenario fomc
    Bash:
        PYTHONPATH=backend python -m demo.run_demo

AVISO: Opera 100 % offline con datos sintéticos determinísticos (``is_synthetic=True``).
No se conecta a InvertirOnline (IOL), servicios en la nube ni PostgreSQL, y no
emite órdenes reales (exclusivamente ``mode="PAPER"`` con ``dry_run=True``).
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from app.backtest.metrics import build_backtest_report
from app.execution.audit import (
    ExecutionAuditEntry,
    InMemoryExecutionAuditRepository,
    format_paper_idempotency_key,
)
from app.execution.dsl import DSLBar, evaluate_strategy_series
from app.execution.paper import (
    PaperExecutionResult,
    PaperOrderRequest,
    execute_deterministic_order,
)
from app.execution.risk import (
    OHLCBar,
    RiskConfig,
    TradingCostModel,
    simulate_position,
)
from app.quant.activity import compute_activity_from_candles
from app.quant.analysis import (
    AssetAnalysisReport,
    MacroAnalysisContext,
    analyze_asset_snapshot,
)
from app.quant.betas import rolling_macro_betas, summarize_latest_macro_betas
from app.quant.direction import compute_directional_indicators
from app.quant.regime import TradingCostBreakdown
from app.quant.score import ScoreRuleConfig
from app.quant.trend import compute_trend_indicators
from app.schemas.contracts import (
    BacktestTrade,
    CustomStrategyDSL,
    EquityPoint,
    IndicatorSnapshot,
)
from demo.synthetic_data import (
    SYNTHETIC_DATA_NOTICE,
    SyntheticCandle,
    SyntheticScenarioDataset,
    build_all_synthetic_scenarios,
)

DEMO_INITIAL_CAPITAL: float = 100_000.0
DEMO_BETA_WINDOW: int = 60
DEMO_TREND_STRATEGY_ID: int = 1
DEMO_TREND_COMMISSION_BPS: float = 30.0
DEMO_TREND_SLIPPAGE_BPS: float = 10.0
DEMO_EXPECTED_RETURN_TARGET: float = 0.05

# Costo realista de mercado local (comisión 0.50% + derechos 0.08% + IVA 21% + slippage 0.10% por lado)
# Total ida y vuelta: ~1.6036% -> 3x costo = ~4.81%
DEMO_BYMA_COSTS = TradingCostBreakdown.from_percent(
    commission_pct=0.50,
    market_fees_pct=0.08,
    vat_rate=0.21,
    slippage_pct=0.10,
    is_round_trip=False,
)

# Costo moderado para la simulación de posición y orden paper en Escenario 1 (30 bps comisión + 10 bps slippage ida y vuelta)
DEMO_TREND_COST_MODEL = TradingCostModel.from_bps(
    commission_bps=DEMO_TREND_COMMISSION_BPS,
    slippage_bps=DEMO_TREND_SLIPPAGE_BPS,
    is_round_trip=True,
)


def _round_opt(value: float | None, digits: int = 4) -> float | None:
    return round(value, digits) if value is not None else None


def _serialize_audit_entry(entry: ExecutionAuditEntry) -> dict[str, Any]:
    """Serializa una entrada pública de ``execution_audit`` en formato JSON seguro."""
    public = entry.to_public_dict()
    return {
        "id": public["id"],
        "timestamp": entry.timestamp.isoformat(),
        "symbol": public["symbol"],
        "strategy_id": public["strategy_id"],
        "action": public["action"],
        "price": _round_opt(public["price"], 4),
        "qty": _round_opt(public["qty"], 4),
        "estimated_commission": _round_opt(public["estimated_commission"], 2),
        "net_expected_edge": _round_opt(public["net_expected_edge"], 2),
        "mode": public["mode"],
        "iol_order_id": public["iol_order_id"],
    }


def _serialize_paper_result(res: PaperExecutionResult) -> dict[str, Any]:
    """Serializa ``PaperExecutionResult`` con redondeo determinístico."""
    return {
        "status": res.status,
        "mode": res.mode,
        "dry_run": res.dry_run,
        "symbol": res.symbol,
        "strategy_id": res.strategy_id,
        "action": res.action,
        "idempotency_key": res.idempotency_key,
        "price": round(res.price, 4),
        "effective_price": _round_opt(res.effective_price, 4),
        "quantity": round(res.quantity, 4),
        "notional": round(res.notional, 2),
        "estimated_commission": round(res.estimated_commission, 2),
        "slippage_cost": round(res.slippage_cost, 2),
        "round_trip_cost": round(res.round_trip_cost, 2),
        "net_expected_edge": _round_opt(res.net_expected_edge, 2),
        "reasons": list(res.reasons),
        "audit_id": res.audit_id,
        "duplicate_of_audit_id": res.duplicate_of_audit_id,
    }


def _compute_analysis_bundle(
    dataset: SyntheticScenarioDataset,
    *,
    costs: TradingCostBreakdown,
) -> dict[str, Any]:
    """Calcula indicadores puros y ejecuta ``app.quant.analysis.analyze_asset_snapshot``."""
    candles = dataset.candles
    eval_idx = dataset.evaluation_index
    causal_candles = candles[: eval_idx + 1]

    closes = [c.close for c in causal_candles]
    highs = [c.high for c in causal_candles]
    lows = [c.low for c in causal_candles]

    trend_series = compute_trend_indicators(closes)
    direction_series = compute_directional_indicators(highs, lows, closes)
    activity_series = compute_activity_from_candles(causal_candles, timeframe="1d")

    asset_prices = {c.timestamp: c.close for c in causal_candles}
    causal_benchmarks = {
        sym: {ts: val for ts, val in series.items() if ts <= causal_candles[-1].timestamp}
        for sym, series in dataset.benchmarks.items()
    }
    rolling_betas = rolling_macro_betas(
        asset_prices,
        causal_benchmarks,
        window=DEMO_BETA_WINDOW,
        asset_return_unit="decimal",
        tnx_quote_unit="percent",
    )
    betas_snapshot = summarize_latest_macro_betas(rolling_betas)

    curr_trend = trend_series[-1]
    prev_trend = trend_series[-2]
    curr_dir = direction_series.at(-1)
    prev_dir = direction_series.at(-2)
    curr_act = activity_series[-1]
    prev_act = activity_series[-2]

    tnx_map = causal_benchmarks["^TNX"]
    tnx_dates = sorted(tnx_map)
    tnx_change_bps = (
        (tnx_map[tnx_dates[-1]] - tnx_map[tnx_dates[-2]]) * 100.0
        if len(tnx_dates) >= 2
        else None
    )

    as_of = causal_candles[-1].timestamp

    # IndicatorSnapshot conserva bb_width/adr_pct en puntos porcentuales y
    # beta_us_rates en decimal_per_bp (tal como los produce quant/betas.py).
    curr_snapshot = IndicatorSnapshot(
        symbol=dataset.symbol,
        timestamp=as_of,
        timeframe="1d",
        macd=curr_trend.macd,
        dea=curr_trend.dea,
        macd_hist=curr_trend.macd_hist,
        bb_upper=curr_trend.bb_upper,
        bb_mid=curr_trend.bb_mid,
        bb_lower=curr_trend.bb_lower,
        bb_width=curr_trend.bb_width,
        rvol=curr_act.rvol,
        adr_pct=curr_act.adr_pct,
        adx=curr_dir.adx,
        plus_di=curr_dir.plus_di,
        minus_di=curr_dir.minus_di,
        chop_index=curr_dir.chop_index,
        beta_spx=betas_snapshot.beta_spx,
        beta_us_rates=betas_snapshot.beta_us_rates,
        beta_btc=betas_snapshot.beta_btc,
        r2_spx=betas_snapshot.r2_spx,
        r2_us_rates=betas_snapshot.r2_us_rates,
        r2_btc=betas_snapshot.r2_btc,
        regime=None,
    )

    prev_snapshot = IndicatorSnapshot(
        symbol=dataset.symbol,
        timestamp=causal_candles[-2].timestamp,
        timeframe="1d",
        macd=prev_trend.macd,
        dea=prev_trend.dea,
        macd_hist=prev_trend.macd_hist,
        bb_upper=prev_trend.bb_upper,
        bb_mid=prev_trend.bb_mid,
        bb_lower=prev_trend.bb_lower,
        bb_width=prev_trend.bb_width,
        rvol=prev_act.rvol,
        adr_pct=prev_act.adr_pct,
        adx=prev_dir.adx,
        plus_di=prev_dir.plus_di,
        minus_di=prev_dir.minus_di,
        chop_index=prev_dir.chop_index,
        regime=None,
    )

    bbw_history_pct = [pt.bb_width for pt in trend_series]
    macro_ctx = MacroAnalysisContext(
        fomc_events=dataset.fomc_events,
        tnx_change_bps=tnx_change_bps,
        correlation_us_rates=betas_snapshot.correlation_us_rates,
        correlation_spx=betas_snapshot.correlation_spx,
        correlation_btc=betas_snapshot.correlation_btc,
        rates_beta_unit="decimal_per_bp",
    )

    analysis_report = analyze_asset_snapshot(
        curr_snapshot,
        close=causal_candles[-1].close,
        prev_snapshot=prev_snapshot,
        as_of=as_of,
        score_config=ScoreRuleConfig(daytrading_enabled=False),
        macro_context=macro_ctx,
        rates_beta_unit="decimal_per_bp",
        bbw_history=bbw_history_pct,
        bbw_unit="percent",
        costs=costs,
        in_position=False,
    )

    return {
        "as_of": as_of,
        "candle": causal_candles[-1],
        "prev_candle": causal_candles[-2],
        "curr_snapshot": curr_snapshot,
        "prev_snapshot": prev_snapshot,
        "betas_snapshot": betas_snapshot,
        "tnx_change_bps": tnx_change_bps,
        "analysis": analysis_report,
    }


def _execute_paper_and_audit(
    dataset: SyntheticScenarioDataset,
    analysis: AssetAnalysisReport,
    candle: SyntheticCandle,
    audit_repo: InMemoryExecutionAuditRepository,
) -> tuple[dict[str, Any], int]:
    """Ejecuta orden paper (``dry_run=True``) si está habilitada o registra veto en auditoría."""
    if analysis.entry_allowed and analysis.entry_action == "OPEN_LONG":
        quantity = round((DEMO_INITIAL_CAPITAL * 0.95) / candle.close, 4)
        expected_exit_price = round(candle.close * (1.0 + DEMO_EXPECTED_RETURN_TARGET), 4)
        order_req = PaperOrderRequest(
            symbol=dataset.symbol,
            strategy_id=DEMO_TREND_STRATEGY_ID,
            action="OPEN_LONG",
            price=candle.close,
            quantity=quantity,
            expected_exit_price=expected_exit_price,
            timestamp=analysis.as_of,
            dry_run=True,
            commission_bps=DEMO_TREND_COMMISSION_BPS,
            slippage_bps=DEMO_TREND_SLIPPAGE_BPS,
            max_order_notional=DEMO_INITIAL_CAPITAL,
            daily_notional_used=0.0,
            max_daily_notional=DEMO_INITIAL_CAPITAL * 2.0,
            min_net_expected_edge=0.0,
        )
        primary = execute_deterministic_order(order_req, audit_repo=audit_repo)
        # Reenvío idéntico para verificar idempotencia determinística en memoria
        duplicate = execute_deterministic_order(order_req, audit_repo=audit_repo)
        orders_executed = 1 if primary.status == "SIMULATED" else 0
        return (
            {
                "attempted": True,
                "mode": "PAPER",
                "dry_run": True,
                "orders_executed": orders_executed,
                "expected_exit_price": expected_exit_price,
                "primary": _serialize_paper_result(primary),
                "idempotency_check": _serialize_paper_result(duplicate),
            },
            orders_executed,
        )

    # Escenario vetado: no se emite orden paper; se registra trazabilidad del veto en auditoría
    veto_key = format_paper_idempotency_key(
        f"veto-{dataset.scenario_id}-{analysis.as_of.strftime('%Y%m%dT%H%M%SZ')}"
    )
    veto_record = audit_repo.record_execution(
        ExecutionAuditEntry(
            timestamp=analysis.as_of,
            symbol=dataset.symbol,
            strategy_id=None,
            action="VETO_HOLD",
            price=candle.close,
            qty=0.0,
            estimated_commission=0.0,
            net_expected_edge=None,
            mode="PAPER",
            iol_order_id=veto_key,
        ),
        idempotency_key=veto_key,
    )
    return (
        {
            "attempted": False,
            "mode": "PAPER",
            "dry_run": True,
            "status": "SKIPPED_BY_VETO",
            "action": analysis.entry_action,
            "orders_executed": 0,
            "veto_audit_id": veto_record.entry.id,
            "veto_idempotency_key": veto_record.entry.iol_order_id,
            "reasons": list(analysis.veto_reasons),
        },
        0,
    )


def _simulate_trend_position_and_report(
    dataset: SyntheticScenarioDataset,
    entry_candle: SyntheticCandle,
) -> dict[str, Any]:
    """Simula la posición abierta con ``risk.py`` y arma ``BacktestReport`` con ``metrics.py``."""
    post_candles = dataset.candles[dataset.evaluation_index + 1 :]
    ohlc_bars = [
        OHLCBar(
            open=c.open,
            high=c.high,
            low=c.low,
            close=c.close,
            timestamp=c.timestamp,
        )
        for c in post_candles
    ]

    risk_cfg = RiskConfig(
        stop_loss_pct=2.5,
        trailing_stop_pct=3.0,
        take_profit_pct=None,
    )
    quantity = round((DEMO_INITIAL_CAPITAL * 0.95) / entry_candle.close, 4)

    sim = simulate_position(
        entry_price=entry_candle.close,
        quantity=quantity,
        bars=ohlc_bars,
        config=risk_cfg,
        entry_timestamp=entry_candle.timestamp,
        cost_model=DEMO_TREND_COST_MODEL,
        symbol=dataset.symbol,
        close_at_end=True,
    )
    assert sim.trade is not None and sim.trade.exit_timestamp is not None

    trade = sim.trade
    equity_curve: list[EquityPoint] = [
        EquityPoint(timestamp=entry_candle.timestamp, equity=DEMO_INITIAL_CAPITAL)
    ]
    for bar in post_candles:
        if bar.timestamp < trade.exit_timestamp:
            mtm_equity = (
                DEMO_INITIAL_CAPITAL
                + (bar.close - trade.raw_entry_price) * trade.quantity
                - trade.entry_cost
            )
            equity_curve.append(EquityPoint(timestamp=bar.timestamp, equity=round(mtm_equity, 4)))
        else:
            realized_equity = DEMO_INITIAL_CAPITAL + trade.net_pnl
            equity_curve.append(
                EquityPoint(timestamp=bar.timestamp, equity=round(realized_equity, 4))
            )

    bt_trade = BacktestTrade(
        symbol=dataset.symbol,
        entry_timestamp=trade.entry_timestamp or entry_candle.timestamp,
        exit_timestamp=trade.exit_timestamp,
        entry_price=trade.raw_entry_price,
        exit_price=trade.raw_exit_price,
        quantity=trade.quantity,
        commission=trade.commission,
        net_pnl=trade.net_pnl,
    )
    report = build_backtest_report(
        equity_curve,
        [bt_trade],
        initial_capital=DEMO_INITIAL_CAPITAL,
        timeframe="1d",
    )

    return {
        "initial_capital": DEMO_INITIAL_CAPITAL,
        "risk_config": {
            "stop_loss_pct": risk_cfg.stop_loss_pct,
            "trailing_stop_pct": risk_cfg.trailing_stop_pct,
            "commission_bps_round_trip": DEMO_TREND_COMMISSION_BPS,
            "slippage_bps_round_trip": DEMO_TREND_SLIPPAGE_BPS,
        },
        "simulated_trade": {
            "symbol": trade.symbol,
            "side": trade.side.value,
            "quantity": round(trade.quantity, 4),
            "entry_timestamp": (trade.entry_timestamp or entry_candle.timestamp).isoformat(),
            "exit_timestamp": trade.exit_timestamp.isoformat(),
            "raw_entry_price": round(trade.raw_entry_price, 4),
            "raw_exit_price": round(trade.raw_exit_price, 4),
            "peak_price": round(trade.peak_price, 4),
            "bars_held": trade.bars_held,
            "exit_reason": trade.exit_reason.value,
            "gross_pnl": round(trade.gross_pnl, 2),
            "commission": round(trade.commission, 2),
            "slippage_cost": round(trade.slippage_cost, 2),
            "round_trip_cost": round(trade.round_trip_cost, 2),
            "net_pnl": round(trade.net_pnl, 2),
            "net_return_pct": round(trade.net_return_pct, 4),
        },
        "backtest_report": {
            "equity_points": len(report.equity_curve),
            "initial_equity": round(report.equity_curve[0].equity, 2),
            "final_equity": round(report.equity_curve[-1].equity, 2),
            "net_return_pct": round(report.net_return_pct, 4),
            "sharpe": _round_opt(report.sharpe, 4),
            "max_drawdown_pct": round(report.max_drawdown_pct, 4),
            "win_rate": _round_opt(report.win_rate, 4),
            "profit_factor": _round_opt(report.profit_factor, 4),
            "total_commissions": round(report.total_commissions, 2),
            "trades_count": len(report.trades),
        },
    }


def _evaluate_bonus_dsl(
    dataset: SyntheticScenarioDataset,
    prev_snapshot: IndicatorSnapshot,
    curr_snapshot: IndicatorSnapshot,
    prev_candle: SyntheticCandle,
    curr_candle: SyntheticCandle,
) -> dict[str, Any]:
    """BONUS: evalúa una ``CustomStrategyDSL`` determinística sobre ``SYN_TREND``."""
    strategy = CustomStrategyDSL(
        symbol=dataset.symbol,
        conditions=[
            {"indicator": "rvol", "op": "crosses_above", "target": 1.3},
            {"indicator": "macd", "op": "gt", "target": "dea"},
            {"indicator": "adx", "op": "gte", "target": 25.0},
            {"indicator": "close", "op": "gt", "target": "bb_mid"},
        ],
        trailing_stop_pct=3.0,
    )
    bars = [
        DSLBar(snapshot=prev_snapshot, ohlcv=prev_candle),
        DSLBar(snapshot=curr_snapshot, ohlcv=curr_candle),
    ]
    evaluations = evaluate_strategy_series(strategy, bars)
    latest = evaluations[-1]
    return {
        "symbol": latest.symbol,
        "triggered": latest.triggered,
        "matched_count": latest.matched_count,
        "total_conditions": latest.total_conditions,
        "trailing_stop_pct": latest.trailing_stop_pct,
        "reason": latest.reason,
        "conditions": [
            {
                "indicator": c.indicator,
                "op": c.op,
                "target": c.target,
                "matched": c.matched,
                "reason": c.reason.value,
                "current_left": _round_opt(c.current_left, 4),
                "current_right": _round_opt(c.current_right, 4),
            }
            for c in latest.conditions
        ],
    }


def run_scenario(
    dataset: SyntheticScenarioDataset,
    *,
    audit_repo: InMemoryExecutionAuditRepository | None = None,
) -> dict[str, Any]:
    """Ejecuta un escenario sintético completo usando ``analysis``, ``paper`` y ``audit``."""
    repo = audit_repo if audit_repo is not None else InMemoryExecutionAuditRepository()
    bundle = _compute_analysis_bundle(dataset, costs=DEMO_BYMA_COSTS)
    curr_snap: IndicatorSnapshot = bundle["curr_snapshot"]
    analysis: AssetAnalysisReport = bundle["analysis"]
    betas_snap = bundle["betas_snapshot"]
    sideways = analysis.sideways
    macro = analysis.macro
    score_res = analysis.score_result

    min_required_range_pct = (
        round(sideways.round_trip_cost_pct * 3.0, 4)
        if sideways.round_trip_cost_pct is not None
        else None
    )

    paper_execution, orders_executed = _execute_paper_and_audit(
        dataset,
        analysis,
        bundle["candle"],
        repo,
    )
    audit_page = repo.list_executions(symbol=dataset.symbol, mode="PAPER")
    audit_entries = [_serialize_audit_entry(item) for item in audit_page.items]

    result: dict[str, Any] = {
        "scenario_id": dataset.scenario_id,
        "title": dataset.title,
        "description": dataset.description,
        "symbol": dataset.symbol,
        "is_synthetic": dataset.is_synthetic,
        "as_of": analysis.as_of.isoformat(),
        "bars_evaluated": dataset.evaluation_index + 1,
        "close": bundle["candle"].close,
        "indicators": {
            "macd": _round_opt(curr_snap.macd, 4),
            "dea": _round_opt(curr_snap.dea, 4),
            "macd_hist": _round_opt(curr_snap.macd_hist, 4),
            "bb_upper": _round_opt(curr_snap.bb_upper, 4),
            "bb_mid": _round_opt(curr_snap.bb_mid, 4),
            "bb_lower": _round_opt(curr_snap.bb_lower, 4),
            "bb_width_pct": _round_opt(curr_snap.bb_width, 4),
            "rvol": _round_opt(curr_snap.rvol, 4),
            "adr_pct": _round_opt(curr_snap.adr_pct, 4),
            "adx": _round_opt(curr_snap.adx, 4),
            "plus_di": _round_opt(curr_snap.plus_di, 4),
            "minus_di": _round_opt(curr_snap.minus_di, 4),
            "chop_index": _round_opt(curr_snap.chop_index, 4),
        },
        "analysis": {
            "units": {
                "bbw_unit": "percent",
                "rates_beta_unit": macro.rates_beta_unit,
            },
            "sideways": {
                "regime": sideways.regime,
                "suggested_action": sideways.suggested_action,
                "viability_status": sideways.viability_status,
                "bbw_state": sideways.bbw_state,
                "bbw_percentile": _round_opt(sideways.bbw_percentile, 2),
                "bbw_pct": _round_opt(sideways.bbw_pct, 4),
                "round_trip_cost_pct": _round_opt(sideways.round_trip_cost_pct, 4),
                "minimum_required_range_pct": min_required_range_pct,
                "is_sideways_viable": sideways.is_sideways_viable,
                "reasons": list(sideways.reasons),
            },
            "macro": {
                "rates_beta_unit": macro.rates_beta_unit,
                "beta_us_rates_raw_decimal_per_bp": _round_opt(betas_snap.beta_us_rates, 6),
                "beta_us_rates_per_pct_point": _round_opt(
                    macro.beta_us_rates_per_pct_point, 4
                ),
                "correlation_us_rates": _round_opt(betas_snap.correlation_us_rates, 4),
                "r2_us_rates": _round_opt(betas_snap.r2_us_rates, 4),
                "tnx_change_bps": _round_opt(bundle["tnx_change_bps"], 2),
                "fomc_within_window": macro.fomc_within_window,
                "hours_to_next_fomc": _round_opt(macro.hours_to_next_fomc, 2),
                "event_veto_active": macro.event_veto_active,
                "macro_beta_score": round(macro.macro_beta_score, 4),
                "block_new_longs": macro.block_new_longs,
                "recommendations": [rec.model_dump() for rec in macro.recommendations],
            },
            "score_result": (
                {
                    "weighted_score": round(score_res.score, 4),
                    "effective_regime": score_res.regime,
                    "strategy": score_res.strategy,
                    "components": {
                        k: round(v, 4) for k, v in score_res.components.model_dump().items()
                    },
                }
                if score_res is not None
                else None
            ),
            "event_veto_active": analysis.event_veto_active,
            "entry_action": analysis.entry_action,
            "entry_allowed": analysis.entry_allowed,
            "veto_reasons": list(analysis.veto_reasons),
            "insufficient_data": analysis.insufficient_data,
            "missing_fields": list(analysis.missing_fields),
        },
        "paper_execution": paper_execution,
        "audit_entries": audit_entries,
        "orders_executed": orders_executed,
        "trades_executed": 0,
    }

    if dataset.scenario_id == "trend" and analysis.entry_allowed and analysis.entry_action == "OPEN_LONG":
        simulation = _simulate_trend_position_and_report(dataset, bundle["candle"])
        result["simulation"] = simulation
        result["trades_executed"] = simulation["backtest_report"]["trades_count"]
        result["bonus_dsl"] = _evaluate_bonus_dsl(
            dataset,
            bundle["prev_snapshot"],
            bundle["curr_snapshot"],
            bundle["prev_candle"],
            bundle["candle"],
        )

    return result


def run_demo(scenario_filter: str = "all") -> dict[str, Any]:
    """Ejecuta todos los escenarios o uno puntual y devuelve un dict serializable."""
    all_datasets = build_all_synthetic_scenarios()
    if scenario_filter == "all":
        selected = [all_datasets["trend"], all_datasets["sideways"], all_datasets["fomc"]]
    else:
        selected = [all_datasets[scenario_filter]]

    audit_repo = InMemoryExecutionAuditRepository()
    scenarios = [run_scenario(ds, audit_repo=audit_repo) for ds in selected]
    all_audit = audit_repo.list_executions(mode="PAPER")
    counts_by_action: dict[str, int] = {}
    for entry in all_audit.items:
        counts_by_action[entry.action] = counts_by_action.get(entry.action, 0) + 1

    return {
        "is_synthetic": True,
        "notice": SYNTHETIC_DATA_NOTICE,
        "mode": "LOCAL_OFFLINE_SYNTHETIC_DEMO",
        "execution_mode": "PAPER",
        "dry_run": True,
        "scenarios": scenarios,
        "audit_summary": {
            "total_entries": all_audit.total,
            "counts_by_action": counts_by_action,
            "entries": [_serialize_audit_entry(item) for item in all_audit.items],
        },
    }


def _format_text_report(payload: dict[str, Any]) -> str:
    lines: list[str] = [
        "=" * 84,
        "WIEL · DEMO LOCAL REPRODUCIBLE (analysis + paper + audit en memoria)",
        payload["notice"],
        f"Modo ejecución: {payload['execution_mode']} (dry_run={payload['dry_run']})",
        "=" * 84,
    ]

    for sc in payload["scenarios"]:
        ind = sc["indicators"]
        ana = sc["analysis"]
        sw = ana["sideways"]
        mac = ana["macro"]
        scr = ana["score_result"]
        pe = sc["paper_execution"]

        lines.extend(
            [
                "",
                f"[DATOS SINTÉTICOS] {sc['title']}",
                "-" * 84,
                f"Ticker: {sc['symbol']} (is_synthetic={sc['is_synthetic']}) | "
                f"Fecha evaluada: {sc['as_of']} | Cierre: {sc['close']}",
                (
                    f"Indicadores: ADX={ind['adx']} (+DI={ind['plus_di']}, -DI={ind['minus_di']}) | "
                    f"CHOP={ind['chop_index']} | MACD={ind['macd']} / DEA={ind['dea']} | "
                    f"BBW={ind['bb_width_pct']}% | RVOL={ind['rvol']} | ADR={ind['adr_pct']}%"
                ),
                (
                    f"Análisis (app.quant.analysis) | Unidades: bbw_unit={ana['units']['bbw_unit']}, "
                    f"rates_beta_unit={ana['units']['rates_beta_unit']}"
                ),
                (
                    f"  Régimen técnico: {sw['regime']} | Acción sugerida: {sw['suggested_action']} | "
                    f"BBW state={sw['bbw_state']} (p={sw['bbw_percentile']}, BBW={sw['bbw_pct']}%)"
                ),
                (
                    f"  Viabilidad costos: {sw['viability_status']} (BBW={sw['bbw_pct']}% vs "
                    f"mínimo 3x={sw['minimum_required_range_pct']}%, costo ida/vuelta={sw['round_trip_cost_pct']}%)"
                ),
                (
                    f"  Macro (^TNX): beta_raw={mac['beta_us_rates_raw_decimal_per_bp']} dec/bp -> "
                    f"beta_norm={mac['beta_us_rates_per_pct_point']}/pp | r={mac['correlation_us_rates']} | "
                    f"R²={mac['r2_us_rates']} | FOMC<48h={mac['fomc_within_window']} "
                    f"(próx={mac['hours_to_next_fomc']}h) | macro_beta={mac['macro_beta_score']}"
                ),
            ]
        )

        if mac["recommendations"]:
            for rec in mac["recommendations"]:
                lines.append(
                    f"    -> BetaRecommendation [{rec['factor']}]: beta={rec['beta']:.4f}, "
                    f"r={rec['correlation']:+.4f}, R²={rec['r2']:.4f} | {rec['action']}"
                )

        if scr is not None:
            lines.append(
                f"  Score ponderado: {scr['weighted_score']} | Régimen efectivo: {scr['effective_regime']} | "
                f"Estrategia: {scr['strategy']} | Decisión: {ana['entry_action']} "
                f"(entry_allowed={ana['entry_allowed']}) | Órdenes paper: {sc['orders_executed']} | "
                f"Trades backtest: {sc['trades_executed']}"
            )
            comp_str = ", ".join(f"{k}={v}" for k, v in scr["components"].items())
            lines.append(f"    Componentes: {comp_str}")
        else:
            lines.append(
                f"  Score ponderado: N/A | Decisión: {ana['entry_action']} "
                f"(entry_allowed={ana['entry_allowed']}) | Órdenes paper: {sc['orders_executed']}"
            )

        for reason in ana["veto_reasons"]:
            lines.append(f"  Motivo veto: {reason}")

        if pe["attempted"]:
            prim = pe["primary"]
            dup = pe["idempotency_check"]
            lines.extend(
                [
                    "Ejecución paper (app.execution.paper) + Auditoría (InMemoryExecutionAuditRepository):",
                    (
                        f"  Orden simulada: status={prim['status']} | mode={prim['mode']} "
                        f"(dry_run={prim['dry_run']}) | action={prim['action']} | qty={prim['quantity']} | "
                        f"precio={prim['price']} (efectivo={prim['effective_price']}) | "
                        f"nocional={prim['notional']} | comisión={prim['estimated_commission']} | "
                        f"slippage={prim['slippage_cost']} | edge_neto={prim['net_expected_edge']} | "
                        f"audit_id={prim['audit_id']}"
                    ),
                    (
                        f"  Idempotencia ({prim['idempotency_key']}): reenvío -> "
                        f"status={dup['status']} (duplicate_of_audit_id={dup['duplicate_of_audit_id']})"
                    ),
                ]
            )
        else:
            lines.append(
                f"Ejecución paper (app.execution.paper): {pe['status']} "
                f"(0 órdenes ejecutadas) | Veto registrado en auditoría id={pe['veto_audit_id']} "
                f"({pe['veto_idempotency_key']})"
            )

        lines.append(f"  Auditoría en memoria ({len(sc['audit_entries'])} registro/s para {sc['symbol']}):")
        for entry in sc["audit_entries"]:
            lines.append(
                f"    - id={entry['id']} | mode={entry['mode']} | action={entry['action']} | "
                f"qty={entry['qty']} | price={entry['price']} | iol_order_id={entry['iol_order_id']}"
            )

        if "simulation" in sc:
            sim = sc["simulation"]
            tr = sim["simulated_trade"]
            rep = sim["backtest_report"]
            lines.extend(
                [
                    "Simulación de riesgo (app.execution.risk) + BacktestReport (app.backtest.metrics):",
                    (
                        f"  Trade LONG {tr['symbol']}: qty={tr['quantity']} | "
                        f"entrada={tr['raw_entry_price']} -> salida={tr['raw_exit_price']} "
                        f"(pico={tr['peak_price']}, barras={tr['bars_held']}, motivo={tr['exit_reason']})"
                    ),
                    (
                        f"  PnL bruto={tr['gross_pnl']} | comisión={tr['commission']} | "
                        f"slippage={tr['slippage_cost']} | PnL neto={tr['net_pnl']} ({tr['net_return_pct']}%)"
                    ),
                    (
                        f"  BacktestReport: retorno_neto={rep['net_return_pct']}% | "
                        f"Sharpe={rep['sharpe']} | MaxDD={rep['max_drawdown_pct']}% | "
                        f"WinRate={rep['win_rate']} | Comisiones={rep['total_commissions']} | "
                        f"Equity {rep['initial_equity']} -> {rep['final_equity']}"
                    ),
                ]
            )

        if "bonus_dsl" in sc:
            dsl = sc["bonus_dsl"]
            lines.append(
                f"BONUS CustomStrategyDSL (app.execution.dsl): triggered={dsl['triggered']} "
                f"({dsl['matched_count']}/{dsl['total_conditions']}) | {dsl['reason']}"
            )

    summary = payload["audit_summary"]
    lines.extend(
        [
            "",
            f"Resumen auditoría en memoria: {summary['total_entries']} registro(s) | "
            f"por acción: {summary['counts_by_action']}",
            "=" * 84,
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=(
            "Demo local reproducible de Wiel con datos sintéticos (sin IOL, nube ni DB)."
        )
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Formato de salida: 'text' (legible) o 'json' (estructurado).",
    )
    parser.add_argument(
        "--scenario",
        choices=("all", "trend", "sideways", "fomc"),
        default="all",
        help="Escenario a ejecutar (default: 'all').",
    )
    args = parser.parse_args(argv)

    payload = run_demo(scenario_filter=args.scenario)
    if args.format == "json":
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(_format_text_report(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
