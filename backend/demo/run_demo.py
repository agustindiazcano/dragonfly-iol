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
emite órdenes reales.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import sys
from typing import Any

from app.backtest.metrics import build_backtest_report
from app.execution.dsl import DSLBar, evaluate_strategy_series
from app.execution.risk import (
    OHLCBar,
    RiskConfig,
    TradingCostModel,
    simulate_position,
)
from app.quant.activity import compute_activity_from_candles
from app.quant.betas import rolling_macro_betas, summarize_latest_macro_betas
from app.quant.direction import compute_directional_indicators
from app.quant.macro import evaluate_macro_from_betas_snapshot
from app.quant.regime import (
    MarketRegime,
    TradingCostBreakdown,
    classify_regime,
    percent_to_fraction,
)
from app.quant.score import ScoreRuleConfig, evaluate_score_from_snapshot
from app.quant.trend import compute_trend_indicators
from app.schemas.contracts import (
    BacktestTrade,
    CustomStrategyDSL,
    EquityPoint,
    IndicatorSnapshot,
    Regime,
)
from demo.synthetic_data import (
    SYNTHETIC_DATA_NOTICE,
    SyntheticCandle,
    SyntheticScenarioDataset,
    build_all_synthetic_scenarios,
)

DEMO_INITIAL_CAPITAL: float = 100_000.0
DEMO_BETA_WINDOW: int = 60

# Costo realista de mercado local (comisión 0.50% + derechos 0.08% + IVA 21% + slippage 0.10% por lado)
# Total ida y vuelta: ~1.6036% -> 3x costo = ~4.81%
DEMO_BYMA_COSTS = TradingCostBreakdown.from_percent(
    commission_pct=0.50,
    market_fees_pct=0.08,
    vat_rate=0.21,
    slippage_pct=0.10,
    is_round_trip=False,
)

# Costo moderado para la simulación de posición en Escenario 1 (30 bps comisión + 10 bps slippage ida y vuelta)
DEMO_TREND_COST_MODEL = TradingCostModel.from_bps(
    commission_bps=30.0,
    slippage_bps=10.0,
    is_round_trip=True,
)


def _round_opt(value: float | None, digits: int = 4) -> float | None:
    return round(value, digits) if value is not None else None


def _market_regime_to_contract(regime: MarketRegime) -> Regime | None:
    if regime == MarketRegime.TRENDING:
        return "TRENDING"
    if regime == MarketRegime.SIDEWAYS:
        return "SIDEWAYS"
    return None


def _compute_snapshot_bundle(
    dataset: SyntheticScenarioDataset,
    *,
    costs: TradingCostBreakdown,
) -> dict[str, Any]:
    """Ejecuta trend, direction, activity, betas, regime y macro con módulos reales."""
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

    # Conversión explícita de BBW (% -> fracción decimal) exigida por quant/regime.py
    bbw_history_dec = [
        percent_to_fraction(pt.bb_width) if pt.bb_width is not None else None
        for pt in trend_series
    ]
    curr_trend = trend_series[-1]
    prev_trend = trend_series[-2]
    curr_dir = direction_series.at(-1)
    prev_dir = direction_series.at(-2)
    curr_act = activity_series[-1]
    prev_act = activity_series[-2]

    regime_eval = classify_regime(
        adx=curr_dir.adx,
        chop_index=curr_dir.chop_index,
        bbw=bbw_history_dec[-1],
        bbw_history=bbw_history_dec,
        costs=costs,
    )

    prev_regime_eval = classify_regime(
        adx=prev_dir.adx,
        chop_index=prev_dir.chop_index,
        bbw=bbw_history_dec[-2],
        bbw_history=bbw_history_dec[:-1],
        costs=costs,
    )

    tnx_map = causal_benchmarks["^TNX"]
    tnx_dates = sorted(tnx_map)
    tnx_change_bps = (
        (tnx_map[tnx_dates[-1]] - tnx_map[tnx_dates[-2]]) * 100.0
        if len(tnx_dates) >= 2
        else None
    )

    as_of = causal_candles[-1].timestamp
    macro_eval = evaluate_macro_from_betas_snapshot(
        dataset.symbol,
        betas_snapshot,
        as_of=as_of,
        rates_beta_unit="decimal_per_bp",
        fomc_events=dataset.fomc_events,
        tnx_change_bps=tnx_change_bps,
    )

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
        beta_us_rates=macro_eval.normalized_beta_us_rates,
        beta_btc=betas_snapshot.beta_btc,
        r2_spx=betas_snapshot.r2_spx,
        r2_us_rates=betas_snapshot.r2_us_rates,
        r2_btc=betas_snapshot.r2_btc,
        regime=_market_regime_to_contract(regime_eval.regime),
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
        regime=_market_regime_to_contract(prev_regime_eval.regime),
    )

    sideways_viable = (
        regime_eval.commission_viability.is_viable
        if regime_eval.commission_viability is not None
        else None
    )

    score_eval = evaluate_score_from_snapshot(
        curr_snapshot,
        close=causal_candles[-1].close,
        macro_beta=macro_eval.macro_beta_score,
        prev_snapshot=prev_snapshot,
        config=ScoreRuleConfig(daytrading_enabled=False),
        in_position=False,
        high_risk_event=macro_eval.veto_long_imminent_event,
        hours_to_fomc=macro_eval.event_status.hours_to_next_fomc,
        sideways_range_viable=sideways_viable,
        as_of=as_of,
    )

    return {
        "as_of": as_of,
        "candle": causal_candles[-1],
        "prev_candle": causal_candles[-2],
        "curr_snapshot": curr_snapshot,
        "prev_snapshot": prev_snapshot,
        "betas_snapshot": betas_snapshot,
        "tnx_change_bps": tnx_change_bps,
        "regime_eval": regime_eval,
        "macro_eval": macro_eval,
        "score_eval": score_eval,
    }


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
            "commission_bps_round_trip": 30.0,
            "slippage_bps_round_trip": 10.0,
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


def run_scenario(dataset: SyntheticScenarioDataset) -> dict[str, Any]:
    """Ejecuta un escenario sintético completo usando los módulos reales del backend."""
    bundle = _compute_snapshot_bundle(dataset, costs=DEMO_BYMA_COSTS)
    curr_snap: IndicatorSnapshot = bundle["curr_snapshot"]
    regime_eval = bundle["regime_eval"]
    macro_eval = bundle["macro_eval"]
    score_eval = bundle["score_eval"]
    betas_snap = bundle["betas_snapshot"]
    viability = regime_eval.commission_viability

    result: dict[str, Any] = {
        "scenario_id": dataset.scenario_id,
        "title": dataset.title,
        "description": dataset.description,
        "symbol": dataset.symbol,
        "is_synthetic": dataset.is_synthetic,
        "as_of": bundle["as_of"].isoformat(),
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
        "regime": {
            "classification": regime_eval.regime.value,
            "suggested_action": regime_eval.suggested_action.value,
            "bbw_state": regime_eval.bbw_state.value,
            "bbw_percentile": _round_opt(regime_eval.bbw_percentile, 2),
            "bbw_p20_threshold_pct": (
                round(regime_eval.bbw_p20_threshold * 100.0, 4)
                if regime_eval.bbw_p20_threshold is not None
                else None
            ),
            "trend_strategies_blocked": regime_eval.trend_strategies_blocked,
            "can_run_mean_reversion": regime_eval.can_run_mean_reversion,
            "commission_viability": (
                {
                    "status": viability.status.value,
                    "is_viable": viability.is_viable,
                    "expected_range_pct": (
                        round(viability.expected_range * 100.0, 4)
                        if viability.expected_range is not None
                        else None
                    ),
                    "round_trip_cost_pct": (
                        round(viability.round_trip_cost * 100.0, 4)
                        if viability.round_trip_cost is not None
                        else None
                    ),
                    "minimum_required_range_pct": (
                        round(viability.minimum_required_range * 100.0, 4)
                        if viability.minimum_required_range is not None
                        else None
                    ),
                    "reason": viability.reason,
                }
                if viability is not None
                else None
            ),
            "reasons": list(regime_eval.reasons),
        },
        "macro": {
            "beta_us_rates_raw_decimal_per_bp": _round_opt(betas_snap.beta_us_rates, 6),
            "beta_us_rates_per_pct_point": _round_opt(macro_eval.normalized_beta_us_rates, 4),
            "correlation_us_rates": _round_opt(betas_snap.correlation_us_rates, 4),
            "r2_us_rates": _round_opt(betas_snap.r2_us_rates, 4),
            "tnx_change_bps": _round_opt(bundle["tnx_change_bps"], 2),
            "fomc_within_48h": macro_eval.event_status.fomc_within_window,
            "hours_to_next_fomc": _round_opt(macro_eval.event_status.hours_to_next_fomc, 2),
            "macro_beta_score": round(macro_eval.macro_beta_score, 4),
            "veto_long_imminent_event": macro_eval.veto_long_imminent_event,
            "position_size_multiplier": macro_eval.position_size_multiplier,
            "recommendations": [
                rec.model_dump() for rec in macro_eval.recommendations
            ],
        },
        "score": {
            "action": score_eval.action,
            "effective_regime": score_eval.regime,
            "strategy": score_eval.strategy,
            "weighted_score": _round_opt(score_eval.score, 4),
            "components": (
                {k: round(v, 4) for k, v in score_eval.components.model_dump().items()}
                if score_eval.components is not None
                else None
            ),
            "blocked_by_sideways": (
                score_eval.entry_decision.blocked_by_sideways
                if score_eval.entry_decision is not None
                else False
            ),
            "blocked_by_event": (
                score_eval.entry_decision.blocked_by_event
                if score_eval.entry_decision is not None
                else False
            ),
            "reasons": list(score_eval.reasons),
        },
        "trades_executed": 0,
    }

    if dataset.scenario_id == "trend" and score_eval.action == "OPEN_LONG":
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

    return {
        "is_synthetic": True,
        "notice": SYNTHETIC_DATA_NOTICE,
        "mode": "LOCAL_OFFLINE_SYNTHETIC_DEMO",
        "scenarios": [run_scenario(ds) for ds in selected],
    }


def _format_text_report(payload: dict[str, Any]) -> str:
    lines: list[str] = [
        "=" * 84,
        "WIEL · DEMO LOCAL REPRODUCIBLE (MÓDULOS REALES DEL BACKEND)",
        payload["notice"],
        "=" * 84,
    ]

    for sc in payload["scenarios"]:
        ind = sc["indicators"]
        reg = sc["regime"]
        viab = reg["commission_viability"]
        mac = sc["macro"]
        scr = sc["score"]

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
                    f"Régimen: {reg['classification']} | Acción sugerida: {reg['suggested_action']} | "
                    f"BBW state={reg['bbw_state']} (p={reg['bbw_percentile']}, p20={reg['bbw_p20_threshold_pct']}%)"
                ),
            ]
        )

        if viab is not None:
            lines.append(
                f"Viabilidad costos: {viab['status']} (rango={viab['expected_range_pct']}% vs "
                f"mínimo 3x={viab['minimum_required_range_pct']}%, costo ida/vuelta={viab['round_trip_cost_pct']}%)"
            )

        lines.append(
            f"Macro (^TNX): beta_raw={mac['beta_us_rates_raw_decimal_per_bp']} dec/bp -> "
            f"beta_norm={mac['beta_us_rates_per_pct_point']}/pp | r={mac['correlation_us_rates']} | "
            f"R²={mac['r2_us_rates']} | FOMC<48h={mac['fomc_within_48h']} "
            f"(próx={mac['hours_to_next_fomc']}h) | macro_beta={mac['macro_beta_score']}"
        )

        if mac["recommendations"]:
            for rec in mac["recommendations"]:
                lines.append(
                    f"  -> BetaRecommendation [{rec['factor']}]: beta={rec['beta']:.4f}, "
                    f"r={rec['correlation']:+.4f}, R²={rec['r2']:.4f} | {rec['action']}"
                )

        lines.append(
            f"Score ponderado: {scr['weighted_score']} | Régimen efectivo: {scr['effective_regime']} | "
            f"Estrategia: {scr['strategy']} | Decisión: {scr['action']} | Trades: {sc['trades_executed']}"
        )
        if scr["components"]:
            comp_str = ", ".join(f"{k}={v}" for k, v in scr["components"].items())
            lines.append(f"  Componentes: {comp_str}")
        for reason in scr["reasons"]:
            lines.append(f"  Motivo: {reason}")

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

    lines.append("")
    lines.append("=" * 84)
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
