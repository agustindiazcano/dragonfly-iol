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


def analyze(bars: list[dict], price: float) -> dict:
    if len(bars) < 36:
        raise ValueError("Historial insuficiente")
    closes = [b["close"] for b in bars]
    closes[-1] = price
    highs = [b["high"] for b in bars]
    lows = [b["low"] for b in bars]
    highs[-1], lows[-1] = max(price, highs[-1]), min(price, lows[-1])
    trend = compute_trend_indicators(closes)
    t = trend[-1]
    d = compute_directional_indicators(highs, lows, closes).at(-1)
    rvol = compute_daily_rvol([b["volume"] for b in bars])[-1]
    macd = compute_macd_component(macd=t.macd, dea=t.dea, prev_macd_hist=trend[-2].macd_hist,
                                  reference_price=price)
    direction = compute_adx_component(d.adx, d.plus_di, d.minus_di)
    bands = compute_bollinger_component(price, t.bb_lower, t.bb_upper)
    if None in (macd, direction, bands, rvol):
        raise ValueError("Indicadores incompletos")
    momentum = tanh(20 * (price / closes[-6] - 1))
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
    return dict(macd=t.macd, dea=t.dea, adx=d.adx, rvol=rvol, lower=t.bb_lower,
                upper=t.bb_upper, scores=scores, eligible=eligible)
