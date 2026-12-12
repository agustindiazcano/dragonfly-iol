"""Sesión corta de Wiel. No envía órdenes al broker."""
from math import tanh
from random import Random

from .scanner import analyze, feedback, outcome

# MACD/DEA, dirección, Bollinger, RVOL, impulso y RSI.
WEIGHTS = {
    "Tendencia": [28, 30, 10, 8, 12, 12],
    "Ruptura": [12, 14, 32, 22, 10, 10],
    "Reversión": [24, 15, 10, 6, 12, 33],
    "Impulso": [18, 15, 8, 7, 36, 16],
    "Volumen": [12, 12, 10, 40, 14, 12],
}


def evolve(events):
    """Cruza los dos líderes y muta dos genes del último cada diez cierres."""
    weights = {k:v.copy() for k,v in WEIGHTS.items()}
    for end in range(10, len(events)+1, 10):
        window = events[:end][-30:]
        perf = {k:[e["returnPct"] for e in window if e["strategy"] == k] for k in weights}
        ranked = sorted((k for k in weights if perf[k]),
                        key=lambda k:sum(perf[k])/(len(perf[k])+2), reverse=True)
        if len(ranked) < 3:
            continue
        child = [(a+b)//2 for a,b in zip(weights[ranked[0]], weights[ranked[1]])]
        i,j = Random(end).sample(range(6),2)
        child[i] = max(1, child[i] - 2)
        child[j] += 100 - sum(child)
        weights[ranked[-1]] = child
    return weights


def signal(bars, weights):
    p = bars[-1]["close"]
    data = analyze(bars, p, True)
    c = [b["close"] for b in bars]
    diffs = [b-a for a,b in zip(c[-15:-1],c[-14:])]
    rsi = 100*sum(max(d,0) for d in diffs)/(sum(abs(d) for d in diffs) or 1)
    lower,upper = data["lower"],data["upper"]
    band = (upper-p)/max(upper-lower,1e-10)
    slope = (p/c[-6]-1)*100
    down = data["minus"] > data["plus"] and slope < 0
    falling = data["adx"] >= 22 and down and upper > lower
    hist = data["macd"]-data["dea"]
    rv = data["rvol"]
    factors = [50-50*tanh(1500*hist/p), min(100,data["adx"]*2) if down else 0,
               max(0,min(100,100*band)), min(100,rv*65),
               50-50*tanh(slope*3), max(0,min(100,115-1.1*rsi))]
    scores = {k:round(sum(w*f for w,f in zip(ws,factors))/100,2) for k,ws in weights.items()}
    data.update(rsi=round(rsi,2), slope=slope, falling=falling, scores=scores, eligible={
        "Tendencia": hist < 0 and rsi < 55,
        "Ruptura": band >= .9 and rv >= 1,
        "Reversión": max(c[-5:-1]) > (upper+lower)/2 and p < c[-2] and rsi < 55,
        "Impulso": rsi < 50 and p < c[-2],
        "Volumen": rv >= 1.3 and p < c[-2],
    })
    return data


def rank(rows, rules, history, seed):
    events = history[::-1]
    rewards = feedback(events)
    regimes = {}
    rng = Random(f"{seed}-{len(events)}")
    for market in ("AR","US"):
        pool = [x for x in rows if x["market"] == market and x.get("scores")]
        # Amplitud y dirección sobre el universo con barras recientes.
        n = len(pool)
        bears = sum(x["slope"] < 0 for x in pool)
        mean = sum(x["slope"] for x in pool)/max(n,1)
        bearish = n >= 10 and bears > n/2 and mean < 0
        regimes[market] = dict(count=n, bears=bears, change=round(mean,4),
                               trend="Sin datos" if n<10 else "Bajista" if bearish else
                               "Alcista" if bears < n/2 and mean>0 else "Lateral")
        for i,x in enumerate(sorted(pool,key=lambda x:x["volume"],reverse=True),1):
            x["rank"] = i
            s = x["symbol"]
            prev = [e for e in events if e["symbol"] == s]
            asset = outcome(prev,10,2,8)
            pair = {k:outcome([e for e in prev if e["strategy"] == k],5,2,6) for k in WEIGHTS}
            branch = ("Volumen","Ruptura") if x["rvol"]>=1.3 else (
                ("Impulso","Tendencia") if x["adx"]>=30 else ("Reversión",))
            forced = rules.overrides.get(s,rules.strategy)
            allowed = [k for k in WEIGHTS if forced in ("Todas",k)]
            valid = [k for k in allowed if x["eligible"][k] and x["scores"][k]>=rules.entry]
            def priority(k):
                return (x["scores"][k]+asset["bonus"]+pair[k]["bonus"]+
                        rewards[k]["bonus"]+(8 if k in branch else 0))
            choices = valid or allowed
            counts = {k:sum(e["strategy"]==k for e in events[:20]) for k in choices}
            if len(events)<10 or rng.random()<.15:
                k = rng.choice([k for k in choices if counts[k]==min(counts.values())])
            else:
                k = max(choices,key=priority)
            reason = ("Mercado sin baja" if not bearish else "Sin tendencia bajista" if not x["falling"]
                      else "Fuera del top 10" if i>10 else "Sin señal" if not valid else "Apta")
            x.update(strategy=k, score=x["scores"][k], priority=round(priority(k),2),
                     accepted=reason=="Apta", reason=reason, exploratory=False,
                     learning=dict(asset=asset,pair=pair[k],strategy=rewards[k]["bonus"],
                                   branch=8 if k in branch else 0))
    return regimes


def exit_reason(pos, quote, rules, expired, score):
    crossed = False
    for _,price in quote.get("path") or [(0,quote["price"])]:
        pos["peak"] = min(pos["peak"],price)
        if rules.trailing:
            pos["floor"] = min(pos["floor"],pos["peak"]*(1+rules.trail/100))
        if rules.protect and pos["peak"] <= pos["target"]:
            pos["floor"] = min(pos["floor"], pos["peak"]*(1+rules.giveback/100))
        crossed |= price >= pos["floor"]
    pos.update(price=quote["price"],time=quote["time"])
    if expired:
        return "Fin de sesión"
    if crossed:
        return "Trailing de ganancia" if pos["floor"] < pos["entry"] else "Stop de corto"
    if not rules.protect and pos["price"] <= pos["target"]:
        return "Objetivo"
    if score is not None and score<=rules.exit:
        return "Salida por puntaje"
    return ""
