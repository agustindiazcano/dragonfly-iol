"""Motor determinístico para las tools de FastMCP de Wiel.

Conecta los módulos puros existentes (`app/quant/`, `app/execution/`, `app/backtest/`)
con datos reales de PostgreSQL o fallback en vivo (Yahoo Finance / Binance Spot).
Nunca inventa datos ni ejecuta órdenes reales.
"""

from __future__ import annotations

import asyncio
import json
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import httpx

from app.backtest.metrics import build_backtest_report
from app.db import get_connection
from app.execution.dsl import evaluate_strategy, validate_strategy_dsl
from app.execution.risk import (
    OHLCBar,
    PositionSide,
    RiskConfig,
    close_position,
    compute_breakeven_exit_price,
    compute_round_trip_cost,
    compute_stop_loss_level,
    compute_take_profit_level,
    compute_trailing_stop_level,
    evaluate_bar,
    open_position,
)
from app.quant.activity import compute_daily_adr_pct, compute_daily_rvol
from app.quant.betas import rolling_macro_betas, summarize_latest_macro_betas
from app.quant.direction import compute_directional_indicators
from app.quant.macro import evaluate_macro_from_betas_snapshot
from app.quant.regime import MarketRegime, TradingCostBreakdown, classify_regime
from app.quant.score import evaluate_score_from_snapshot
from app.quant.trend import compute_trend_indicators
from app.quant.volume import DailyCandle, compute_volume_ranking
from app.schemas.contracts import (
    BacktestTrade,
    CustomStrategyDSL,
    EquityPoint,
    IndicatorSnapshot,
)

MERVAL_LOCAL_SYMBOLS: frozenset[str] = frozenset(
    {"GGAL", "YPFD", "PAMP", "BMA", "BBAR", "SUPV", "CEPU", "TGSU2", "TXAR", "ALUA", "LOMA", "CRES", "EDN", "MIRG", "COME"}
)
CRYPTO_ALIASES: dict[str, str] = {
    "BTC": "BTCUSDT",
    "BTC-USD": "BTCUSDT",
    "BTCUSDT": "BTCUSDT",
    "ETH": "ETHUSDT",
    "ETH-USD": "ETHUSDT",
    "ETHUSDT": "ETHUSDT",
    "SOL": "SOLUSDT",
    "SOL-USD": "SOLUSDT",
    "SOLUSDT": "SOLUSDT",
}
DEFAULT_VOLUME_UNIVERSE: dict[str, list[str]] = {
    "MERVAL": ["GGAL.BA", "YPFD.BA", "PAMP.BA", "BMA.BA", "CEPU.BA", "SUPV.BA"],
    "USA": ["NVDA", "AAPL", "MSFT", "MELI", "SPY", "QQQ", "DIA"],
    "CRYPTO": ["BTCUSDT", "ETHUSDT"],
}
HTTP_HEADERS = {"User-Agent": "Wiel-Quant-MCP/1.0"}


@dataclass(slots=True)
class SimpleBar:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


def _finite(val: float | None, digits: int = 4) -> float | None:
    if val is None or not isinstance(val, (int, float)) or not math.isfinite(val):
        return None
    return round(float(val), digits)


def _normalize_symbol(symbol: str, market: str = "AUTO") -> tuple[str, str]:
    raw = symbol.strip().upper()
    if raw in CRYPTO_ALIASES:
        return CRYPTO_ALIASES[raw], "CRYPTO"
    if raw.endswith("USDT"):
        return raw, "CRYPTO"
    if market.upper() in ("BCBA", "MERVAL", "BYMA", "AR") and not raw.endswith(".BA") and not raw.startswith("^"):
        return f"{raw}.BA", "MERVAL"
    if raw.endswith(".BA"):
        return raw, "MERVAL"
    if raw in MERVAL_LOCAL_SYMBOLS and market.upper() == "AUTO":
        return f"{raw}.BA", "MERVAL"
    return raw, "USA"


def _query_db_candles(symbol: str, limit: int) -> list[SimpleBar]:
    """Lee velas diarias desde PostgreSQL si la tabla ohlcv_candles existe y tiene datos."""
    candidates = [symbol, symbol.removesuffix(".BA")]
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT c.timestamp, c.open, c.high, c.low, c.close, c.volume
                    FROM ohlcv_candles c
                    JOIN assets a ON a.id = c.asset_id
                    WHERE UPPER(a.symbol) = ANY(%s)
                      AND c.timeframe = '1d'
                    ORDER BY c.timestamp DESC
                    LIMIT %s
                    """,
                    (candidates, limit),
                )
                rows = cur.fetchall()
    except Exception:
        return []

    bars: list[SimpleBar] = []
    for ts, o, h, l, c, v in reversed(rows):
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        bars.append(
            SimpleBar(
                timestamp=ts,
                open=float(o),
                high=float(h),
                low=float(l),
                close=float(c),
                volume=float(v),
            )
        )
    return bars


async def _fetch_binance_candles(symbol: str, days: int) -> list[SimpleBar]:
    limit = max(30, min(days, 365))
    async with httpx.AsyncClient(timeout=12.0, headers=HTTP_HEADERS) as client:
        resp = await client.get(
            "https://api.binance.com/api/v3/klines",
            params={"symbol": symbol, "interval": "1d", "limit": limit},
        )
        resp.raise_for_status()
        rows = resp.json()
    bars: list[SimpleBar] = []
    for row in rows:
        ts = datetime.fromtimestamp(int(row[0]) / 1000.0, tz=timezone.utc)
        bars.append(
            SimpleBar(
                timestamp=ts,
                open=float(row[1]),
                high=float(row[2]),
                low=float(row[3]),
                close=float(row[4]),
                volume=float(row[5]),
            )
        )
    return bars


async def _fetch_yahoo_candles(ticker: str, days: int) -> list[SimpleBar]:
    range_str = "6mo" if days <= 185 else ("1y" if days <= 365 else "2y")
    async with httpx.AsyncClient(timeout=12.0, headers=HTTP_HEADERS) as client:
        resp = await client.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}",
            params={"interval": "1d", "range": range_str},
        )
        resp.raise_for_status()
        payload = resp.json()
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        return []
    series = result[0]
    timestamps = series.get("timestamp") or []
    quotes = ((series.get("indicators") or {}).get("quote") or [{}])[0]
    opens = quotes.get("open") or []
    highs = quotes.get("high") or []
    lows = quotes.get("low") or []
    closes = quotes.get("close") or []
    volumes = quotes.get("volume") or []

    bars: list[SimpleBar] = []
    for i, raw_ts in enumerate(timestamps):
        if i >= len(closes):
            break
        o, h, l, c = opens[i], highs[i], lows[i], closes[i]
        v = volumes[i] if i < len(volumes) else 0.0
        if any(x is None for x in (o, h, l, c)):
            continue
        bars.append(
            SimpleBar(
                timestamp=datetime.fromtimestamp(int(raw_ts), tz=timezone.utc),
                open=float(o),
                high=float(h),
                low=float(l),
                close=float(c),
                volume=float(v or 0.0),
            )
        )
    return bars[-max(30, min(days, 500)) :]


async def load_daily_bars(symbol: str, market: str = "AUTO", days: int = 180) -> tuple[str, str, str, list[SimpleBar]]:
    """Carga velas diarias desde PostgreSQL o fallback en vivo (Yahoo / Binance)."""
    norm_symbol, detected_market = _normalize_symbol(symbol, market)
    db_bars = await asyncio.to_thread(_query_db_candles, norm_symbol, max(days, 60))
    if len(db_bars) >= 35:
        return norm_symbol, detected_market, "postgresql", db_bars

    if detected_market == "CRYPTO":
        bars = await _fetch_binance_candles(norm_symbol, days)
        return norm_symbol, detected_market, "binance_spot", bars

    bars = await _fetch_yahoo_candles(norm_symbol, days)
    if not bars and norm_symbol.endswith(".BA"):
        # Fallback to US ADR if .BA unavailable
        adr = norm_symbol.removesuffix(".BA")
        bars = await _fetch_yahoo_candles(adr, days)
        if bars:
            return adr, "USA", "yahoo_finance", bars
    return norm_symbol, detected_market, "yahoo_finance", bars


def _load_fomc_events() -> list[datetime]:
    cal_path = Path(__file__).resolve().parents[1] / "ingestion" / "fallbacks" / "fomc_calendar.json"
    if not cal_path.is_file():
        return []
    try:
        raw = json.loads(cal_path.read_text(encoding="utf-8"))
        items = raw.get("events", raw) if isinstance(raw, dict) else raw
        out: list[datetime] = []
        for item in items:
            date_str = item.get("date") if isinstance(item, dict) else str(item)
            if not date_str:
                continue
            dt = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(hour=18, tzinfo=timezone.utc)
            out.append(dt)
        return out
    except Exception:
        return []


def _build_snapshots(
    symbol: str,
    bars: list[SimpleBar],
    commission_bps: float = 50.0,
) -> tuple[list[IndicatorSnapshot], list[Any]]:
    closes = [b.close for b in bars]
    highs = [b.high for b in bars]
    lows = [b.low for b in bars]
    volumes = [b.volume for b in bars]

    trend = compute_trend_indicators(closes)
    direction = compute_directional_indicators(highs, lows, closes)
    rvols = compute_daily_rvol(volumes, window=20)
    adrs = compute_daily_adr_pct(highs, lows, window=14)

    bbw_fracs = [
        (pt.bb_width / 100.0) if pt.bb_width is not None else None
        for pt in trend
    ]
    costs = TradingCostBreakdown(commission=commission_bps / 10_000.0, is_round_trip=False)

    snapshots: list[IndicatorSnapshot] = []
    regimes: list[Any] = []
    for i, bar in enumerate(bars):
        t = trend[i]
        adx_val = direction.adx[i] if i < len(direction.adx) else None
        plus_di_val = direction.plus_di[i] if i < len(direction.plus_di) else None
        minus_di_val = direction.minus_di[i] if i < len(direction.minus_di) else None
        chop_val = direction.chop_index[i] if i < len(direction.chop_index) else None
        rv = rvols[i] if i < len(rvols) else None
        adr = adrs[i] if i < len(adrs) else None

        reg = classify_regime(
            adx=adx_val,
            chop_index=chop_val,
            bbw=bbw_fracs[i],
            bbw_history=bbw_fracs[: i + 1],
            costs=costs,
            expected_range=(adr / 100.0) if adr is not None else None,
        )
        regimes.append(reg)

        regime_str: Literal["TRENDING", "SIDEWAYS"] | None = None
        if reg.regime == MarketRegime.TRENDING:
            regime_str = "TRENDING"
        elif reg.regime == MarketRegime.SIDEWAYS:
            regime_str = "SIDEWAYS"

        snapshots.append(
            IndicatorSnapshot(
                symbol=symbol,
                timestamp=bar.timestamp,
                timeframe="1d",
                macd=t.macd,
                dea=t.dea,
                macd_hist=t.macd_hist,
                bb_upper=t.bb_upper,
                bb_mid=t.bb_mid,
                bb_lower=t.bb_lower,
                bb_width=t.bb_width,
                rvol=rv,
                adr_pct=adr,
                adx=adx_val,
                plus_di=plus_di_val,
                minus_di=minus_di_val,
                chop_index=chop_val,
                regime=regime_str,
            )
        )
    return snapshots, regimes


async def analyze_asset_data(
    symbol: str,
    market: str = "AUTO",
    days: int = 180,
    commission_bps: float = 50.0,
) -> dict[str, Any]:
    norm_symbol, detected_market, source, bars = await load_daily_bars(symbol, market, days)
    if len(bars) < 35:
        return {
            "status": "unavailable",
            "symbol": norm_symbol,
            "is_simulated": False,
            "reason": f"No hay suficientes velas diarias para {norm_symbol} (encontradas: {len(bars)}).",
        }

    snapshots, regimes = _build_snapshots(norm_symbol, bars, commission_bps=commission_bps)
    latest_snap = snapshots[-1]
    prev_snap = snapshots[-2] if len(snapshots) >= 2 else None
    latest_reg = regimes[-1]
    latest_bar = bars[-1]
    prev_bar = bars[-2] if len(bars) >= 2 else None
    change_pct = ((latest_bar.close - prev_bar.close) / prev_bar.close * 100.0) if prev_bar and prev_bar.close else None

    sideways_viable = (
        latest_reg.commission_viability.is_viable
        if latest_reg.commission_viability is not None
        else None
    )
    score_eval = evaluate_score_from_snapshot(
        latest_snap,
        close=latest_bar.close,
        macro_beta=0.0,
        prev_snapshot=prev_snap,
        sideways_range_viable=sideways_viable,
        as_of=latest_bar.timestamp,
    )

    return {
        "status": "ok",
        "symbol": norm_symbol,
        "market": detected_market,
        "data_source": source,
        "is_simulated": False,
        "as_of": latest_bar.timestamp.isoformat(),
        "bars_analyzed": len(bars),
        "price": {
            "close": _finite(latest_bar.close),
            "open": _finite(latest_bar.open),
            "high": _finite(latest_bar.high),
            "low": _finite(latest_bar.low),
            "volume": _finite(latest_bar.volume, 2),
            "daily_change_pct": _finite(change_pct, 2),
        },
        "indicators": {
            "macd": _finite(latest_snap.macd),
            "dea": _finite(latest_snap.dea),
            "macd_hist": _finite(latest_snap.macd_hist),
            "bb_upper": _finite(latest_snap.bb_upper),
            "bb_mid": _finite(latest_snap.bb_mid),
            "bb_lower": _finite(latest_snap.bb_lower),
            "bb_width_pct": _finite(latest_snap.bb_width, 3),
            "adx": _finite(latest_snap.adx, 2),
            "plus_di": _finite(latest_snap.plus_di, 2),
            "minus_di": _finite(latest_snap.minus_di, 2),
            "chop_index": _finite(latest_snap.chop_index, 2),
            "rvol": _finite(latest_snap.rvol, 2),
            "adr_pct": _finite(latest_snap.adr_pct, 2),
        },
        "regime": {
            "classification": latest_reg.regime.value,
            "suggested_action": latest_reg.suggested_action.value,
            "commission_viable": sideways_viable,
            "round_trip_cost_pct": _finite(latest_reg.commission_viability.round_trip_cost * 100.0, 3)
            if latest_reg.commission_viability
            else None,
            "reasons": list(latest_reg.reasons),
        },
        "score": {
            "total_score": _finite(score_eval.score, 3),
            "action": score_eval.action,
            "strategy": score_eval.strategy,
            "components": score_eval.score_result.components.model_dump() if score_eval.score_result else {},
            "should_open_long": score_eval.entry_decision.should_open if score_eval.entry_decision else False,
            "entry_reasons": list(score_eval.entry_decision.reasons) if score_eval.entry_decision else list(score_eval.reasons),
        },
    }


async def compute_macro_betas_data(symbol: str, days: int = 180) -> dict[str, Any]:
    asset_res, tnx_res, spx_res, btc_res = await asyncio.gather(
        load_daily_bars(symbol, "AUTO", days),
        load_daily_bars("^TNX", "USA", days),
        load_daily_bars("^GSPC", "USA", days),
        load_daily_bars("BTCUSDT", "CRYPTO", days),
        return_exceptions=True,
    )
    if isinstance(asset_res, Exception):
        return {"status": "unavailable", "symbol": symbol, "is_simulated": False, "reason": "No se pudieron cargar velas del activo."}

    norm_symbol, detected_market, source, asset_bars = asset_res
    if len(asset_bars) < 65:
        return {
            "status": "unavailable",
            "symbol": norm_symbol,
            "is_simulated": False,
            "reason": f"Se requieren al menos 65 velas diarias para betas móviles de 60 días (encontradas: {len(asset_bars)}).",
        }

    asset_series = [(b.timestamp.date(), b.close) for b in asset_bars]
    benchmarks: dict[str, list[tuple[Any, float]]] = {}
    tnx_change_bps: float | None = None
    btc_intraday_ret_pct: float | None = None

    for key, res in (("^TNX", tnx_res), ("^GSPC", spx_res), ("BTCUSDT", btc_res)):
        if isinstance(res, Exception):
            continue
        _, _, _, b_bars = res
        if len(b_bars) >= 65:
            benchmarks[key] = [(b.timestamp.date(), b.close) for b in b_bars]
            if key == "^TNX" and len(b_bars) >= 2:
                tnx_change_bps = (b_bars[-1].close - b_bars[-2].close) * 100.0
            if key == "BTCUSDT" and len(b_bars) >= 2 and b_bars[-2].close:
                btc_intraday_ret_pct = (b_bars[-1].close - b_bars[-2].close) / b_bars[-2].close * 100.0

    if not benchmarks:
        return {"status": "unavailable", "symbol": norm_symbol, "is_simulated": False, "reason": "No se pudieron cargar benchmarks macro (^TNX, ^GSPC, BTCUSDT)."}

    rolling = rolling_macro_betas(asset_series, benchmarks, window=60)
    latest = summarize_latest_macro_betas(rolling)
    fomc_events = _load_fomc_events()

    macro_eval = evaluate_macro_from_betas_snapshot(
        norm_symbol,
        latest,
        as_of=asset_bars[-1].timestamp,
        rates_beta_unit="decimal_per_bp",
        fomc_events=fomc_events,
        tnx_change_bps=tnx_change_bps,
        btc_intraday_return_pct=btc_intraday_ret_pct,
    )

    return {
        "status": "ok",
        "symbol": norm_symbol,
        "market": detected_market,
        "data_source": source,
        "is_simulated": False,
        "as_of": asset_bars[-1].timestamp.isoformat(),
        "window_days": 60,
        "betas": {
            "us_rates_tnx": {
                "beta_decimal_per_bp": _finite(latest.beta_us_rates, 6),
                "r2": _finite(latest.r2_us_rates, 4),
            },
            "sp500": {
                "beta": _finite(latest.beta_spx, 4),
                "r2": _finite(latest.r2_spx, 4),
            },
            "btc": {
                "beta": _finite(latest.beta_btc, 4),
                "r2": _finite(latest.r2_btc, 4),
            },
        },
        "macro_evaluation": {
            "macro_beta_score": _finite(macro_eval.macro_beta, 3),
            "high_risk_event": macro_eval.high_risk_event,
            "recommendations": [r.model_dump(mode="json") for r in macro_eval.recommendations],
        },
    }


async def get_top_volume_data(market: str = "ALL", limit: int = 10) -> dict[str, Any]:
    capped = max(1, min(limit, 20))
    market_key = market.upper()
    if market_key == "ALL":
        symbols = DEFAULT_VOLUME_UNIVERSE["MERVAL"] + DEFAULT_VOLUME_UNIVERSE["USA"] + DEFAULT_VOLUME_UNIVERSE["CRYPTO"]
    elif market_key in DEFAULT_VOLUME_UNIVERSE:
        symbols = DEFAULT_VOLUME_UNIVERSE[market_key]
    else:
        symbols = DEFAULT_VOLUME_UNIVERSE["USA"]

    results = await asyncio.gather(
        *(load_daily_bars(sym, "AUTO", 30) for sym in symbols),
        return_exceptions=True,
    )

    daily_candles: list[DailyCandle] = []
    sources: set[str] = set()
    for res in results:
        if isinstance(res, Exception):
            continue
        sym, mkt, src, bars = res
        if not bars:
            continue
        sources.add(src)
        last = bars[-1]
        daily_candles.append(
            DailyCandle(
                symbol=sym,
                market=mkt,
                timestamp=last.timestamp,
                close=last.close,
                volume=last.volume,
            )
        )

    if not daily_candles:
        return {"status": "unavailable", "is_simulated": False, "reason": "No se pudieron obtener volúmenes diarios."}

    ranking = compute_volume_ranking(
        daily_candles,
        cutoff_date=datetime.now(timezone.utc).date(),
        market=market_key,
        top_n=capped,
        metric="traded_value",
    )
    return {
        "status": "ok",
        "market_filter": market_key,
        "data_sources": sorted(sources),
        "is_simulated": False,
        "items": [
            {
                "rank": entry.rank,
                "symbol": entry.symbol,
                "market": entry.market,
                "avg_daily_volume": _finite(entry.avg_daily_volume, 2),
                "total_volume": _finite(entry.total_volume, 2),
                "sessions_count": entry.sessions_count,
            }
            for entry in ranking.entries
        ],
    }


async def run_backtest_data(
    symbol: str,
    days: int = 180,
    initial_capital: float = 10000.0,
    stop_loss_pct: float = 3.0,
    take_profit_pct: float = 6.0,
    trailing_stop_pct: float | None = 2.5,
    commission_bps: float = 50.0,
    strategy_dsl: dict[str, Any] | None = None,
) -> dict[str, Any]:
    norm_symbol, detected_market, source, bars = await load_daily_bars(symbol, "AUTO", max(days, 90))
    if len(bars) < 40:
        return {
            "status": "unavailable",
            "symbol": norm_symbol,
            "is_simulated": True,
            "reason": f"No hay suficientes velas para backtest de {norm_symbol}.",
        }

    parsed_dsl: CustomStrategyDSL | None = None
    if strategy_dsl is not None:
        parsed_dsl = CustomStrategyDSL.model_validate(strategy_dsl)
        validate_strategy_dsl(parsed_dsl)

    snapshots, regimes = _build_snapshots(norm_symbol, bars, commission_bps=commission_bps)
    risk_cfg = RiskConfig(
        stop_loss_pct=stop_loss_pct if stop_loss_pct > 0 else None,
        take_profit_pct=take_profit_pct if take_profit_pct > 0 else None,
        trailing_stop_pct=trailing_stop_pct if trailing_stop_pct and trailing_stop_pct > 0 else None,
    )

    cash = float(initial_capital)
    position = None
    equity_curve: list[EquityPoint] = []
    trades: list[BacktestTrade] = []

    for i in range(30, len(bars)):
        bar = bars[i]
        snap = snapshots[i]
        prev_snap = snapshots[i - 1]
        reg = regimes[i]

        if position is not None:
            ohlc = OHLCBar(
                timestamp=bar.timestamp,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
            )
            ev = evaluate_bar(
                position,
                ohlc,
                config=risk_cfg,
                commission_bps=commission_bps,
            )
            if ev.should_exit and ev.trade is not None:
                sim = ev.trade
                cash += sim.effective_exit_price * sim.quantity - sim.exit_cost
                trades.append(
                    BacktestTrade(
                        symbol=norm_symbol,
                        side="LONG",
                        entry_time=sim.entry_timestamp or bar.timestamp,
                        exit_time=sim.exit_timestamp or bar.timestamp,
                        entry_price=sim.effective_entry_price,
                        exit_price=sim.effective_exit_price,
                        quantity=sim.quantity,
                        pnl_net=sim.net_pnl,
                        commission=sim.round_trip_cost,
                        exit_reason=sim.exit_reason.value,
                    )
                )
                position = None
            else:
                position = ev.updated_state
                should_exit = False
                if parsed_dsl is not None:
                    dsl_ev = evaluate_strategy(parsed_dsl, snap, prev_snap, check_symbol=False)
                    should_exit = dsl_ev.exit_signal
                else:
                    sc = evaluate_score_from_snapshot(
                        snap,
                        close=bar.close,
                        macro_beta=0.0,
                        prev_snapshot=prev_snap,
                        in_position=True,
                        as_of=bar.timestamp,
                    )
                    should_exit = bool(sc.exit_decision and sc.exit_decision.should_close)
                if should_exit:
                    sim = close_position(
                        position,
                        exit_price=bar.close,
                        exit_timestamp=bar.timestamp,
                        commission_bps=commission_bps,
                    )
                    cash += sim.effective_exit_price * sim.quantity - sim.exit_cost
                    trades.append(
                        BacktestTrade(
                            symbol=norm_symbol,
                            side="LONG",
                            entry_time=sim.entry_timestamp or bar.timestamp,
                            exit_time=sim.exit_timestamp or bar.timestamp,
                            entry_price=sim.effective_entry_price,
                            exit_price=sim.effective_exit_price,
                            quantity=sim.quantity,
                            pnl_net=sim.net_pnl,
                            commission=sim.round_trip_cost,
                            exit_reason=sim.exit_reason.value,
                        )
                    )
                    position = None
        else:
            should_enter = False
            if parsed_dsl is not None:
                dsl_ev = evaluate_strategy(parsed_dsl, snap, prev_snap, check_symbol=False)
                should_enter = dsl_ev.entry_signal
            else:
                sideways_viable = reg.commission_viability.is_viable if reg.commission_viability else None
                sc = evaluate_score_from_snapshot(
                    snap,
                    close=bar.close,
                    macro_beta=0.0,
                    prev_snapshot=prev_snap,
                    in_position=False,
                    sideways_range_viable=sideways_viable,
                    as_of=bar.timestamp,
                )
                should_enter = bool(sc.entry_decision and sc.entry_decision.should_open)

            if should_enter and cash > 0 and bar.close > 0:
                budget = cash * 0.98
                qty = budget / bar.close
                position = open_position(
                    entry_price=bar.close,
                    quantity=qty,
                    config=risk_cfg,
                    side=PositionSide.LONG,
                    entry_timestamp=bar.timestamp,
                    commission_bps=commission_bps,
                    symbol=norm_symbol,
                )
                cash -= bar.close * qty + position.entry_leg_cost.total_cost

        mark_to_market = cash + (position.quantity * bar.close if position is not None else 0.0)
        equity_curve.append(EquityPoint(timestamp=bar.timestamp, equity=max(0.0, mark_to_market)))

    # Close any open position at final bar for clean report
    if position is not None:
        last_bar = bars[-1]
        sim = close_position(
            position,
            exit_price=last_bar.close,
            exit_timestamp=last_bar.timestamp,
            commission_bps=commission_bps,
        )
        cash += sim.effective_exit_price * sim.quantity - sim.exit_cost
        trades.append(
            BacktestTrade(
                symbol=norm_symbol,
                side="LONG",
                entry_time=sim.entry_timestamp or last_bar.timestamp,
                exit_time=sim.exit_timestamp or last_bar.timestamp,
                entry_price=sim.effective_entry_price,
                exit_price=sim.effective_exit_price,
                quantity=sim.quantity,
                pnl_net=sim.net_pnl,
                commission=sim.round_trip_cost,
                exit_reason="END_OF_BACKTEST",
            )
        )
        equity_curve[-1] = EquityPoint(timestamp=last_bar.timestamp, equity=max(0.0, cash))

    report = build_backtest_report(
        equity_curve,
        trades,
        initial_capital=initial_capital,
        timeframe="1d",
    )

    return {
        "status": "ok",
        "symbol": norm_symbol,
        "market": detected_market,
        "data_source": source,
        "is_simulated": True,
        "strategy_mode": "custom_dsl" if parsed_dsl else "weighted_score",
        "initial_capital": initial_capital,
        "final_equity": _finite(equity_curve[-1].equity, 2) if equity_curve else initial_capital,
        "metrics": {
            "net_return_pct": _finite(report.net_return_pct, 2),
            "sharpe": _finite(report.sharpe, 3),
            "max_drawdown_pct": _finite(report.max_drawdown_pct, 2),
            "win_rate": _finite(report.win_rate, 3),
            "profit_factor": _finite(report.profit_factor, 3),
            "total_commissions": _finite(report.total_commissions, 2),
            "total_trades": len(trades),
        },
        "recent_trades": [t.model_dump(mode="json") for t in trades[-15:]],
    }


async def evaluate_dsl_data(symbol: str, dsl: dict[str, Any], days: int = 180) -> dict[str, Any]:
    parsed = CustomStrategyDSL.model_validate(dsl)
    validate_strategy_dsl(parsed)
    norm_symbol, detected_market, source, bars = await load_daily_bars(symbol, "AUTO", days)
    if len(bars) < 35:
        return {"status": "unavailable", "symbol": norm_symbol, "is_simulated": True, "reason": "Insuficientes velas diarias."}
    snapshots, _ = _build_snapshots(norm_symbol, bars)
    ev = evaluate_strategy(parsed, snapshots[-1], snapshots[-2], check_symbol=False)
    return {
        "status": "ok",
        "symbol": norm_symbol,
        "market": detected_market,
        "data_source": source,
        "is_simulated": True,
        "as_of": bars[-1].timestamp.isoformat(),
        "entry_signal": ev.entry_signal,
        "exit_signal": ev.exit_signal,
        "entry_results": [
            {"indicator": r.indicator, "operator": r.operator, "matched": r.matched, "reason": r.reason.value}
            for r in ev.entry_results
        ],
        "exit_results": [
            {"indicator": r.indicator, "operator": r.operator, "matched": r.matched, "reason": r.reason.value}
            for r in ev.exit_results
        ],
    }


async def simulate_order_data(
    symbol: str,
    side: Literal["BUY", "SELL"],
    quantity: float,
    stop_loss_pct: float = 3.0,
    take_profit_pct: float = 6.0,
    trailing_stop_pct: float | None = 2.5,
    commission_bps: float = 50.0,
    dry_run: bool = True,
) -> dict[str, Any]:
    if not dry_run:
        return {
            "status": "blocked",
            "is_simulated": True,
            "reason": "La ejecución de órdenes reales está deshabilitada por seguridad. Usá dry_run=True para simulación.",
        }
    if quantity <= 0 or not math.isfinite(quantity):
        return {"status": "invalid", "is_simulated": True, "reason": "La cantidad debe ser mayor a cero."}

    norm_symbol, detected_market, source, bars = await load_daily_bars(symbol, "AUTO", 45)
    if not bars:
        return {"status": "unavailable", "symbol": norm_symbol, "is_simulated": True, "reason": "No se encontró precio de referencia."}

    price = bars[-1].close
    pos_side = PositionSide.LONG if side == "BUY" else PositionSide.SHORT
    rt_cost = compute_round_trip_cost(price, price, quantity, side=pos_side, commission_bps=commission_bps)
    breakeven = compute_breakeven_exit_price(price, side=pos_side, commission_bps=commission_bps)
    sl_level = compute_stop_loss_level(price, stop_loss_pct, side=pos_side) if stop_loss_pct > 0 else None
    tp_level = compute_take_profit_level(price, take_profit_pct, side=pos_side) if take_profit_pct > 0 else None
    trailing = (
        compute_trailing_stop_level(price, trailing_stop_pct=trailing_stop_pct, side=pos_side)
        if trailing_stop_pct and trailing_stop_pct > 0
        else None
    )

    adrs = compute_daily_adr_pct([b.high for b in bars], [b.low for b in bars], window=14)
    adr_pct = adrs[-1] if adrs else None
    round_trip_pct = (rt_cost.round_trip_cost / (price * quantity) * 100.0) if price * quantity > 0 else None

    return {
        "status": "simulated",
        "dry_run": True,
        "is_simulated": True,
        "symbol": norm_symbol,
        "market": detected_market,
        "data_source": source,
        "side": side,
        "quantity": quantity,
        "reference_price": _finite(price),
        "gross_notional": _finite(price * quantity, 2),
        "estimated_round_trip_cost": _finite(rt_cost.round_trip_cost, 2),
        "round_trip_cost_pct": _finite(round_trip_pct, 3),
        "breakeven_exit_price": _finite(breakeven),
        "risk_levels": {
            "stop_loss": _finite(sl_level),
            "take_profit": _finite(tp_level),
            "initial_trailing_stop": _finite(trailing),
        },
        "adr_pct_14d": _finite(adr_pct, 2),
        "cost_viable_for_daytrading": (
            (adr_pct >= 4.0 * round_trip_pct)
            if (adr_pct is not None and round_trip_pct is not None)
            else None
        ),
    }
