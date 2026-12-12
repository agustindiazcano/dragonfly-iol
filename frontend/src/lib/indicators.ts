import type { CandlePoint } from '@/types/market';

export interface BollingerPoint {
  upper: number | null;
  middle: number | null;
  lower: number | null;
}

export interface MacdPoint {
  macd: number | null;
  dea: number | null;
  histogram: number | null;
}

export interface IndicatorSuite {
  sma12: Array<number | null>;
  ema9: Array<number | null>;
  ema21: Array<number | null>;
  vwap: Array<number | null>;
  bollinger: BollingerPoint[];
  rsi: Array<number | null>;
  macd: MacdPoint[];
  atr: Array<number | null>;
}

export type BotStrategyId = 'confluence' | 'macd_dea' | 'bollinger_reversion';

export interface StrategySignal {
  action: 'COMPRA' | 'VENTA' | 'NEUTRAL';
  score: number; // -100 to +100
  reasons: string[];
  latestRsi: number | null;
  latestMacd: number | null;
  latestDea: number | null;
  latestHist: number | null;
  latestBbUpper: number | null;
  latestBbMiddle: number | null;
  latestBbLower: number | null;
  percentB: number | null;
}

export function computeSMA(values: number[], period: number): Array<number | null> {
  return values.map((_, i) => {
    if (i < period - 1) return null;
    let sum = 0;
    for (let j = i - period + 1; j <= i; j++) {
      sum += values[j];
    }
    return sum / period;
  });
}

export function computeEMA(values: number[], period: number): Array<number | null> {
  const result: Array<number | null> = new Array(values.length).fill(null);
  if (values.length < period) return result;

  let sum = 0;
  for (let i = 0; i < period; i++) {
    sum += values[i];
  }
  let ema = sum / period;
  result[period - 1] = ema;

  const k = 2 / (period + 1);
  for (let i = period; i < values.length; i++) {
    ema = values[i] * k + ema * (1 - k);
    result[i] = ema;
  }
  return result;
}

export function computeBollinger(
  values: number[],
  period = 20,
  mult = 2
): BollingerPoint[] {
  const sma = computeSMA(values, period);
  return values.map((_, i) => {
    const mid = sma[i];
    if (mid === null) return { upper: null, middle: null, lower: null };
    let sqSum = 0;
    for (let j = i - period + 1; j <= i; j++) {
      const diff = values[j] - mid;
      sqSum += diff * diff;
    }
    const std = Math.sqrt(sqSum / period);
    return {
      upper: mid + mult * std,
      middle: mid,
      lower: mid - mult * std,
    };
  });
}

export function computeRSI(values: number[], period = 14): Array<number | null> {
  const result: Array<number | null> = new Array(values.length).fill(null);
  if (values.length <= period) return result;

  let gainSum = 0;
  let lossSum = 0;
  for (let i = 1; i <= period; i++) {
    const change = values[i] - values[i - 1];
    if (change >= 0) gainSum += change;
    else lossSum += Math.abs(change);
  }

  let avgGain = gainSum / period;
  let avgLoss = lossSum / period;
  result[period] = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);

  for (let i = period + 1; i < values.length; i++) {
    const change = values[i] - values[i - 1];
    const gain = change > 0 ? change : 0;
    const loss = change < 0 ? Math.abs(change) : 0;
    avgGain = (avgGain * (period - 1) + gain) / period;
    avgLoss = (avgLoss * (period - 1) + loss) / period;
    result[i] = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);
  }

  return result;
}

export function computeMACD(
  values: number[],
  fast = 12,
  slow = 26,
  signalPeriod = 9
): MacdPoint[] {
  const emaFast = computeEMA(values, fast);
  const emaSlow = computeEMA(values, slow);

  const macdLine: Array<number | null> = values.map((_, i) => {
    const f = emaFast[i];
    const s = emaSlow[i];
    return f !== null && s !== null ? f - s : null;
  });

  // Compute DEA (Signal line = EMA9 of valid MACD values)
  const validMacdIndices: number[] = [];
  const validMacdValues: number[] = [];
  macdLine.forEach((v, idx) => {
    if (v !== null) {
      validMacdIndices.push(idx);
      validMacdValues.push(v);
    }
  });

  const deaValid = computeEMA(validMacdValues, signalPeriod);
  const deaLine: Array<number | null> = new Array(values.length).fill(null);
  validMacdIndices.forEach((origIdx, k) => {
    deaLine[origIdx] = deaValid[k];
  });

  return values.map((_, i) => {
    const m = macdLine[i];
    const d = deaLine[i];
    return {
      macd: m,
      dea: d,
      histogram: m !== null && d !== null ? m - d : null,
    };
  });
}

export function computeVWAP(candles: CandlePoint[]): Array<number | null> {
  let cumPV = 0;
  let cumVol = 0;
  return candles.map((c) => {
    const typical = (c.high + c.low + c.close) / 3;
    const vol = c.volume > 0 ? c.volume : 1;
    cumPV += typical * vol;
    cumVol += vol;
    return cumVol > 0 ? cumPV / cumVol : null;
  });
}

export function computeATR(candles: CandlePoint[], period = 14): Array<number | null> {
  const result: Array<number | null> = new Array(candles.length).fill(null);
  if (candles.length < period + 1) return result;

  const trs: number[] = candles.map((c, i) => {
    if (i === 0) return c.high - c.low;
    const prevClose = candles[i - 1].close;
    return Math.max(c.high - c.low, Math.abs(c.high - prevClose), Math.abs(c.low - prevClose));
  });

  let sum = 0;
  for (let i = 1; i <= period; i++) sum += trs[i];
  let atr = sum / period;
  result[period] = atr;

  for (let i = period + 1; i < candles.length; i++) {
    atr = (atr * (period - 1) + trs[i]) / period;
    result[i] = atr;
  }
  return result;
}

export function computeIndicatorSuite(candles: CandlePoint[]): IndicatorSuite {
  const closes = candles.map((c) => c.close);
  return {
    sma12: computeSMA(closes, 12),
    ema9: computeEMA(closes, 9),
    ema21: computeEMA(closes, 21),
    vwap: computeVWAP(candles),
    bollinger: computeBollinger(closes, 20, 2),
    rsi: computeRSI(closes, 14),
    macd: computeMACD(closes, 12, 26, 9),
    atr: computeATR(candles, 14),
  };
}

export function evaluateStrategy(
  candles: CandlePoint[],
  suite: IndicatorSuite,
  strategy: BotStrategyId
): StrategySignal {
  const lastIdx = candles.length - 1;
  if (lastIdx < 0) {
    return {
      action: 'NEUTRAL',
      score: 0,
      reasons: ['Esperando velas históricas...'],
      latestRsi: null,
      latestMacd: null,
      latestDea: null,
      latestHist: null,
      latestBbUpper: null,
      latestBbMiddle: null,
      latestBbLower: null,
      percentB: null,
    };
  }

  const close = candles[lastIdx].close;
  const latestRsi = suite.rsi[lastIdx] ?? null;
  const latestMacdObj = suite.macd[lastIdx] ?? { macd: null, dea: null, histogram: null };
  const latestBb = suite.bollinger[lastIdx] ?? { upper: null, middle: null, lower: null };

  const percentB =
    latestBb.upper !== null && latestBb.lower !== null && latestBb.upper !== latestBb.lower
      ? ((close - latestBb.lower) / (latestBb.upper - latestBb.lower)) * 100
      : null;

  let score = 0;
  const reasons: string[] = [];

  if (strategy === 'confluence' || strategy === 'macd_dea') {
    if (latestMacdObj.macd !== null && latestMacdObj.dea !== null) {
      if (latestMacdObj.macd > latestMacdObj.dea) {
        score += strategy === 'macd_dea' ? 60 : 35;
        reasons.push('MACD por encima de DEA (momentum alcista)');
      } else {
        score -= strategy === 'macd_dea' ? 60 : 35;
        reasons.push('MACD por debajo de DEA (momentum bajista)');
      }
    }
  }

  if (strategy === 'confluence') {
    if (latestRsi !== null) {
      if (latestRsi <= 32) {
        score += 40;
        reasons.push(`RSI en zona de sobreventa (${latestRsi.toFixed(1)})`);
      } else if (latestRsi >= 68) {
        score -= 40;
        reasons.push(`RSI en zona de sobrecompra (${latestRsi.toFixed(1)})`);
      } else {
        reasons.push(`RSI en rango neutral (${latestRsi.toFixed(1)})`);
      }
    }
  }

  if (strategy === 'confluence' || strategy === 'bollinger_reversion') {
    if (latestBb.lower !== null && latestBb.upper !== null) {
      if (close <= latestBb.lower * 1.003) {
        score += strategy === 'bollinger_reversion' ? 70 : 25;
        reasons.push('Precio tocando Banda Inferior de Bollinger');
      } else if (close >= latestBb.upper * 0.997) {
        score -= strategy === 'bollinger_reversion' ? 70 : 25;
        reasons.push('Precio tocando Banda Superior de Bollinger');
      } else if (latestBb.middle !== null) {
        reasons.push(
          close >= latestBb.middle
            ? 'Precio sobre media móvil central BB(20)'
            : 'Precio debajo de media móvil central BB(20)'
        );
      }
    }
  }

  const action: 'COMPRA' | 'VENTA' | 'NEUTRAL' =
    score >= 30 ? 'COMPRA' : score <= -30 ? 'VENTA' : 'NEUTRAL';

  return {
    action,
    score: Math.max(-100, Math.min(100, score)),
    reasons,
    latestRsi,
    latestMacd: latestMacdObj.macd,
    latestDea: latestMacdObj.dea,
    latestHist: latestMacdObj.histogram,
    latestBbUpper: latestBb.upper,
    latestBbMiddle: latestBb.middle,
    latestBbLower: latestBb.lower,
    percentB,
  };
}
