"""Ranking e indicadores de mercado del simulador. Sin acceso a órdenes."""
from datetime import date
from math import tanh
from .quant.volume import DailyCandle, compute_volume_ranking
from .quant.trend import compute_trend_indicators
from .quant.direction import compute_directional_indicators
from .quant.activity import compute_daily_rvol
from .quant.score import compute_adx_component, compute_bollinger_component, compute_macd_component

UNIVERSE = {
    **dict.fromkeys("ALUA BBAR BMA BYMA CEPU COME CRES EDN GGAL IRSA LOMA METR PAMP SUPV TECO2 TGNO4 TGSU2 TRAN TXAR VALO YPFD".split(), "BCBA"),
    **dict.fromkeys("AAPL AMD AMZN AVGO COIN CSCO GOOGL INTC META MELI MSFT MU NFLX NVDA PLTR QCOM SBUX TSLA ADBE PEP SMCI MARA ARM HOOD".split(), "NASDAQ"),
    **dict.fromkeys("SOFI BAC CCL DIS F GE GM JPM KO NIO ORCL PFE T UBER V XOM".split(), "NYSE"),
}

# MACD, dirección ADX, posición en bandas, volumen con signo, impulso de cinco ruedas.
WEIGHTS = {
    "Tendencia": [35, 30, 15, 5, 15],
    "Ruptura": [15, 10, 40, 25, 10],
    "Reversión": [-10, -5, -55, 10, -20],
    "Impulso": [20, 10, 10, 5, 55],
    "Volumen": [10, 10, 10, 50, 20],
}


def region(symbol: str) -> str:
    return "AR" if UNIVERSE[symbol] == "BCBA" else "US"


def ranking(histories: dict, today: date) -> list[dict]:
    rows = []
    for market in ("AR", "US"):
        candles = [DailyCandle(s, date.fromisoformat(b["date"]), b["volume"], market=market)
                   for s, bars in histories.items() if region(s) == market for b in bars]
        result = compute_volume_ranking(candles, cutoff_date=today, market=market,
                                        top_n=10, min_sessions=5, exclude_zero_volume=True)
        for e in result.entries:
            rows.append(dict(symbol=e.symbol, rank=e.rank, market=market, volume=e.total_volume,
                             sessions=e.sessions_count, last=str(e.last_candle_date)))
    return rows


def analyze(bars: list[dict], price: float, fast=False) -> dict:
    short = fast and len(bars) < 18
    if len(bars) < (14 if fast else 36):
        raise ValueError("Historial insuficiente")
    closes = [b["close"] for b in bars]
    closes[-1] = price
    highs = [b["high"] for b in bars]
    lows = [b["low"] for b in bars]
    highs[-1], lows[-1] = max(price, highs[-1]), min(price, lows[-1])
    trend = compute_trend_indicators(closes, fast_period=4 if short else 5, slow_period=9 if short else 13, signal_period=3 if short else 4,
                                     bb_period=12) if fast else compute_trend_indicators(closes)
    t = trend[-1]
    d = compute_directional_indicators(highs, lows, closes, adx_period=(5 if short else 7) if fast else 14).at(-1)
    rvol = compute_daily_rvol([b["volume"] for b in bars], window=10 if fast else 20)[-1]
    macd = compute_macd_component(macd=t.macd, dea=t.dea, prev_macd_hist=trend[-2].macd_hist,
                                  reference_price=price)
    direction = compute_adx_component(d.adx, d.plus_di, d.minus_di)
    bands = compute_bollinger_component(price, t.bb_lower, t.bb_upper)
    if None in (macd, direction, bands, rvol):
        raise ValueError("Indicadores incompletos")
    momentum = tanh((150 if fast else 20) * (price / closes[-6] - 1))
    volume = min(1, max(0, rvol - 0.5)) * tanh(80 * (price / closes[-2] - 1))
    components = [macd, direction, bands, volume, momentum]
    scores = {name: round(sum(w*x for w, x in zip(weights, components)), 2)
              for name, weights in WEIGHTS.items()}
    eligible = {
        "Tendencia": d.adx >= 22,
        "Ruptura": d.adx >= 22 and rvol >= 1.3 and price >= t.bb_upper,
        "Reversión": d.adx < 22 and price <= t.bb_lower * 1.01,
        "Impulso": d.adx >= 22 and momentum > 0,
        "Volumen": rvol >= 1.3 and price > closes[-2],
    }
    return dict(macd=t.macd, dea=t.dea, plus=d.plus_di, minus=d.minus_di, adx=d.adx, rvol=rvol, lower=t.bb_lower,
                upper=t.bb_upper, scores=scores, eligible=eligible)


def minute_bars(sessions):
    bars = {}
    ticks = sorted((t for day in sessions for t in day["trades"]),key=lambda t:t["time"])
    for t in ticks:
        price = t["price"]
        bar = bars.setdefault(t["time"] // 60, dict(high=price, low=price, volume=0))
        bar.update(close=price, high=max(price,bar["high"]), low=min(price,bar["low"]),
                   volume=bar["volume"]+t["volume"], time=t["time"])
    return list(bars.values())[-90:]


def outcome(events, window, step, cap):
    """Cierres más recientes primero. Un empate no suma ni resta."""
    pnl = [round(e["pnl"], 2) for e in events
           if e["side"] == "VENTA" and e["pnl"] is not None][:window]
    wins, losses = sum(v > 0 for v in pnl), sum(v < 0 for v in pnl)
    return dict(wins=wins, losses=losses, count=len(pnl),
                bonus=max(-cap, min(cap, step*(wins-losses))))


def feedback(events):
    return {s: outcome((e for e in events if e["strategy"] == s), 20, 3, 15)
            for s in WEIGHTS}


def choose(row, rules, rewards, events=()):
    history = [e for e in events if e["symbol"] == row["symbol"]]
    asset = outcome(history, 10, 2, 8)
    scores = row["scores"]
    strategy = rules.overrides.get(row["symbol"],rules.strategy)
    allowed = [s for s in WEIGHTS if strategy in ("Todas",s)]
    valid = [s for s in allowed if row["eligible"][s]]
    if row["rvol"] >= 1.3:
        preferred = ["Volumen","Ruptura"]
    elif row["adx"] >= 22:
        preferred = ["Tendencia","Impulso"]
    else:
        preferred = ["Reversión"]
    candidates = allowed if rules.rotate else valid or allowed
    pairs = {s: outcome((e for e in history if e["strategy"] == s), 5, 2, 6)
             for s in candidates}

    def priority(s):
        return (scores[s] + rewards[s]["bonus"] + asset["bonus"]
                + pairs[s]["bonus"] + (8 if s in preferred else 0))
    best = max(candidates, key=priority)
    passed = best in valid and scores[best] >= rules.entry
    row["learning"] = dict(asset=asset, pair=pairs[best],
                           strategy=rewards[best]["bonus"], branch=8 if best in preferred else 0)
    row.update(strategy=best, score=scores[best], priority=round(priority(best),2),
               accepted=passed or rules.rotate, exploratory=not passed and rules.rotate)
