'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import {
  Activity,
  ArrowLeft,
  Bot,
  Check,
  MessageSquareCode,
  Pause,
  Play,
  RotateCcw,
  SlidersHorizontal,
  TrendingDown,
  TrendingUp,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { EvaBadge, EvaButton, EvaCard, EvaMagiTriad, EvaProgress, EvaSeeleMonoliths, EvaStatusPlate, EvaSwitch } from '@/components/evangelion/EvaUI';
import { AssetAvatar } from '@/components/terminal/AssetAvatar';
import { ShimmerButton } from '@/components/terminal/MacButtons';
import { MacToggle, PanelMinimizeToggle } from '@/components/terminal/MacToggle';
import { SpotlightCard } from '@/components/terminal/SpotlightCard';
import { buildFallbackCandles, TIMEFRAMES } from '@/data/assets';
import { useTerminal } from '@/context/TerminalContext';
import { fmt, fmtPct, money } from '@/lib/format';
import {
  computeIndicatorSuite,
  computeSMA,
  evaluateStrategy,
  type BotStrategyId,
} from '@/lib/indicators';

interface BotLogEntry {
  id: string;
  time: string;
  symbol: string;
  action: 'COMPRA' | 'VENTA' | 'INFO';
  detail: string;
}

const STRATEGIES: Array<{ id: BotStrategyId; label: string; desc: string }> = [
  {
    id: 'confluence',
    label: 'Confluencia (RSI + MACD + BB)',
    desc: 'Combina sobreventa/sobrecompra RSI, cruce MACD/DEA y extremos de Bollinger.',
  },
  {
    id: 'macd_dea',
    label: 'Cruce MACD / DEA',
    desc: 'Sigue tendencia cuando la línea MACD cruza por encima o debajo de DEA (Signal 9).',
  },
  {
    id: 'bollinger_reversion',
    label: 'Reversión a la Media (Bollinger)',
    desc: 'Opera rebotes cuando el precio toca banda inferior o superior (20, 2).',
  },
];

export function TradingSystemView() {
  const {
    assets,
    selectedAsset,
    selectedAssetIndex,
    selectAsset,
    candles,
    historySource,
    timeframe,
    setTimeframe,
    openAgent,
    setTicketSide,
    setTicketType,
    setTicketQty,
    executeTrade,
    minimizePanel,
    isPanelMinimized,
    isEvangelionMode,
  } = useTerminal();

  // Overlays on main chart (Binance / thinkorswim style)
  const [showBollinger, setShowBollinger] = useState<boolean>(true);
  const [showEmaCross, setShowEmaCross] = useState<boolean>(true);
  const [showVwap, setShowVwap] = useState<boolean>(false);
  const [showMa12, setShowMa12] = useState<boolean>(false);

  // Lower sub-charts (activables / desactivables)
  const [showVolumeChart, setShowVolumeChart] = useState<boolean>(true);
  const [showRsiChart, setShowRsiChart] = useState<boolean>(true);
  const [showMacdChart, setShowMacdChart] = useState<boolean>(true);
  const [showAtrChart, setShowAtrChart] = useState<boolean>(false);

  // Zoom & synchronized crosshair
  const [visibleCount, setVisibleCount] = useState<number>(84);
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const [hoverYRatio, setHoverYRatio] = useState<number | null>(null);

  // Trading Bot state
  const [strategy, setStrategy] = useState<BotStrategyId>('confluence');
  const [botRunning, setBotRunning] = useState<boolean>(false);
  const [autoExecute, setAutoExecute] = useState<boolean>(false);
  const [useRiskLimits, setUseRiskLimits] = useState<boolean>(true);
  const [orderUsd, setOrderUsd] = useState<string>('500');
  const [stopLossPct, setStopLossPct] = useState<string>('2.5');
  const [takeProfitPct, setTakeProfitPct] = useState<string>('5.0');
  const [botLogs, setBotLogs] = useState<BotLogEntry[]>([
    {
      id: 'init',
      time: new Date().toLocaleTimeString('es-AR', { hour: '2-digit', minute: '2-digit' }),
      symbol: selectedAsset.symbol,
      action: 'INFO',
      detail: 'Motor cuantitativo listo. Seleccioná una estrategia y activá el bot.',
    },
  ]);

  const mainCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const volCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const rsiCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const macdCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const atrCanvasRef = useRef<HTMLCanvasElement | null>(null);

  // Compute indicators on full available history, then slice visible window for zoom
  const fullSeries = useMemo(() => {
    return candles.length > 0
      ? candles
      : buildFallbackCandles(selectedAsset, timeframe, 84);
  }, [candles, selectedAsset, timeframe]);

  const fullSuite = useMemo(() => computeIndicatorSuite(fullSeries), [fullSeries]);

  const sliceStart = Math.max(0, fullSeries.length - visibleCount);
  const series = useMemo(() => fullSeries.slice(sliceStart), [fullSeries, sliceStart]);
  const suite = useMemo(
    () => ({
      sma12: fullSuite.sma12.slice(sliceStart),
      ema9: fullSuite.ema9.slice(sliceStart),
      ema21: fullSuite.ema21.slice(sliceStart),
      vwap: fullSuite.vwap.slice(sliceStart),
      bollinger: fullSuite.bollinger.slice(sliceStart),
      rsi: fullSuite.rsi.slice(sliceStart),
      macd: fullSuite.macd.slice(sliceStart),
      atr: fullSuite.atr.slice(sliceStart),
    }),
    [fullSuite, sliceStart]
  );

  const signal = useMemo(
    () => evaluateStrategy(series, suite, strategy),
    [series, suite, strategy]
  );

  // Bot interval evaluation when active
  useEffect(() => {
    if (!botRunning) return;
    const id = setInterval(() => {
      const nowStr = new Date().toLocaleTimeString('es-AR', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      });
      setBotLogs((prev) => [
        {
          id: `log-${Date.now()}`,
          time: nowStr,
          symbol: selectedAsset.symbol,
          action: signal.action === 'NEUTRAL' ? 'INFO' : signal.action,
          detail:
            signal.action === 'NEUTRAL'
              ? `Escaneo ${selectedAsset.symbol}: sin cruce confirmado (score ${signal.score}).`
              : `Señal ${signal.action} detectada en ${selectedAsset.symbol} @ ${money(
                  selectedAsset.price,
                  selectedAsset.currency
                )} · SL ${stopLossPct}% / TP ${takeProfitPct}%`,
        },
        ...prev.slice(0, 14),
      ]);
    }, 6000);
    return () => clearInterval(id);
  }, [
    botRunning,
    selectedAsset.currency,
    selectedAsset.price,
    selectedAsset.symbol,
    signal.action,
    signal.score,
    stopLossPct,
    takeProfitPct,
  ]);

  const executeBotOrder = () => {
    if (signal.action === 'NEUTRAL') return;
    const usdAmount = Math.max(10, Number(orderUsd) || 500);
    const qty = Math.max(0.0001, Number((usdAmount / (selectedAsset.price || 1)).toFixed(4)));
    setTicketSide(signal.action === 'COMPRA' ? 'Compra' : 'Venta');
    setTicketType('Mercado');
    setTicketQty(String(qty));
    setTimeout(() => {
      const ok = executeTrade();
      const nowStr = new Date().toLocaleTimeString('es-AR', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      });
      setBotLogs((prev) => [
        {
          id: `exec-${Date.now()}`,
          time: nowStr,
          symbol: selectedAsset.symbol,
          action: signal.action === 'COMPRA' ? 'COMPRA' : 'VENTA',
          detail: ok
            ? `Orden ejecutada (${qty} ${selectedAsset.symbol}) por señal ${strategy}.`
            : `Orden rechazada: revisá saldo/tenencia disponible.`,
        },
        ...prev.slice(0, 14),
      ]);
    }, 20);
  };

  // ================= BINANCE / THINKORSWIM STYLE DRAWING =================
  const drawLineSeries = (
    ctx: CanvasRenderingContext2D,
    values: Array<number | null>,
    xFn: (j: number) => number,
    yFn: (v: number) => number,
    color: string,
    lineWidth = 1.5,
    dash: number[] = []
  ) => {
    ctx.beginPath();
    ctx.setLineDash(dash);
    let started = false;
    values.forEach((v, j) => {
      if (v === null) return;
      const px = xFn(j);
      const py = yFn(v);
      if (!started) {
        ctx.moveTo(px, py);
        started = true;
      } else {
        ctx.lineTo(px, py);
      }
    });
    ctx.strokeStyle = color;
    ctx.lineWidth = lineWidth;
    ctx.stroke();
    ctx.setLineDash([]);
  };

  const drawMainChart = useCallback(() => {
    const canvas = mainCanvasRef.current;
    if (!canvas) return;
    const W = canvas.clientWidth;
    const H = canvas.clientHeight;
    if (W <= 0 || H <= 0) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const dpr = 2;
    canvas.width = W * dpr;
    canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.font = '11px system-ui, -apple-system, sans-serif';

    const w = W - 78;
    const h = H - 38;
    const n = series.length;
    if (n === 0) return;
    const s = w / n;

    const allLows = series.map((c, i) => {
      const candidates = [c.low, c.open, c.close];
      if (showBollinger && suite.bollinger[i]?.lower != null) candidates.push(suite.bollinger[i].lower!);
      if (showVwap && suite.vwap[i] != null) candidates.push(suite.vwap[i]!);
      return Math.min(...candidates);
    });
    const allHighs = series.map((c, i) => {
      const candidates = [c.high, c.open, c.close];
      if (showBollinger && suite.bollinger[i]?.upper != null) candidates.push(suite.bollinger[i].upper!);
      if (showVwap && suite.vwap[i] != null) candidates.push(suite.vwap[i]!);
      return Math.max(...candidates);
    });

    const lo = Math.min(...allLows);
    const hi = Math.max(...allHighs);
    const range = hi - lo || Math.max(1, hi * 0.01);
    const y = (v: number) => 16 + (h * (hi - v)) / range;
    const x = (j: number) => (j + 0.5) * s;

    // Subtle Binance-style grid
    for (let j = 0; j <= 5; j++) {
      const ty = 16 + (h * j) / 5;
      ctx.beginPath();
      ctx.moveTo(0, ty);
      ctx.lineTo(w, ty);
      ctx.strokeStyle = '#1b2638';
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.fillStyle = '#9baac1';
      ctx.fillText(fmt(hi - (range * j) / 5), w + 6, ty + 4);
    }

    // X-axis time grid + labels
    const r = TIMEFRAMES.indexOf(timeframe);
    const step = Math.max(1, Math.ceil(n / (w < 460 ? 4 : 7)));
    for (let j = 0; j < n; j += step) {
      const px = x(j);
      ctx.beginPath();
      ctx.moveTo(px, 16);
      ctx.lineTo(px, H - 22);
      ctx.strokeStyle = '#1b2638';
      ctx.stroke();
      const t = new Date(series[j].time);
      const label = r < 2 ? t.toISOString().slice(11, 16) : t.toISOString().slice(5, 10);
      ctx.fillStyle = '#7f91ad';
      ctx.fillText(label, px - 14, H - 6);
    }

    // Bollinger Bands shaded area + lines
    if (showBollinger) {
      const validPts = series
        .map((_, j) => ({ j, bb: suite.bollinger[j] }))
        .filter((p) => p.bb.upper !== null && p.bb.lower !== null);

      if (validPts.length > 1) {
        ctx.beginPath();
        validPts.forEach((p, idx) => {
          const px = x(p.j);
          const py = y(p.bb.upper!);
          if (idx === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        });
        for (let k = validPts.length - 1; k >= 0; k--) {
          ctx.lineTo(x(validPts[k].j), y(validPts[k].bb.lower!));
        }
        ctx.closePath();
        ctx.fillStyle = 'rgba(145, 172, 255, 0.08)';
        ctx.fill();

        drawLineSeries(ctx, suite.bollinger.map((b) => b.upper), x, y, '#91acff', 1.2);
        drawLineSeries(ctx, suite.bollinger.map((b) => b.middle), x, y, '#b8a0ff', 1.1, [4, 4]);
        drawLineSeries(ctx, suite.bollinger.map((b) => b.lower), x, y, '#91acff', 1.2);
      }
    }

    // Candlesticks (Binance crisp wicks & bodies)
    series.forEach((c, j) => {
      const col = c.close >= c.open ? '#42dfb1' : '#ff768c';
      const u = x(j);
      ctx.beginPath();
      ctx.moveTo(u, y(c.high));
      ctx.lineTo(u, y(c.low));
      ctx.strokeStyle = col;
      ctx.lineWidth = 1.1;
      ctx.stroke();

      ctx.fillStyle = col;
      ctx.fillRect(
        u - s * 0.34,
        Math.min(y(c.close), y(c.open)),
        Math.max(1.5, s * 0.68),
        Math.max(1.5, Math.abs(y(c.close) - y(c.open)))
      );
    });

    // EMA 9 / EMA 21
    if (showEmaCross) {
      drawLineSeries(ctx, suite.ema9, x, y, '#38bdf8', 1.45);
      drawLineSeries(ctx, suite.ema21, x, y, '#f472b6', 1.45);
    }

    // VWAP
    if (showVwap) {
      drawLineSeries(ctx, suite.vwap, x, y, '#fde047', 1.5, [2, 2]);
    }

    // MA 12
    if (showMa12) {
      drawLineSeries(ctx, suite.sma12, x, y, '#ffc46a', 1.5);
    }

    // Last price dashed line + right-axis badge
    const lastCandle = series[n - 1];
    const lastY = y(lastCandle.close);
    const lastCol = lastCandle.close >= lastCandle.open ? '#42dfb1' : '#ff768c';
    ctx.beginPath();
    ctx.setLineDash([3, 3]);
    ctx.moveTo(0, lastY);
    ctx.lineTo(w, lastY);
    ctx.strokeStyle = lastCol + '99';
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.fillStyle = lastCol;
    ctx.fillRect(w, lastY - 9, 78, 18);
    ctx.fillStyle = '#081822';
    ctx.fillText(fmt(lastCandle.close), w + 4, lastY + 4);

    // Interactive Crosshair (Vertical + Horizontal + X/Y pills)
    if (hoverIdx !== null) {
      const k = Math.max(0, Math.min(n - 1, hoverIdx));
      const cx = x(k);
      ctx.beginPath();
      ctx.setLineDash([4, 4]);
      ctx.moveTo(cx, 16);
      ctx.lineTo(cx, H - 22);
      ctx.strokeStyle = '#94a3b8';
      ctx.lineWidth = 1;
      ctx.stroke();

      if (hoverYRatio !== null) {
        const cy = Math.max(16, Math.min(16 + h, hoverYRatio * H));
        const hoverPrice = hi - ((cy - 16) / h) * range;
        ctx.beginPath();
        ctx.moveTo(0, cy);
        ctx.lineTo(w, cy);
        ctx.strokeStyle = '#94a3b8';
        ctx.stroke();
        ctx.setLineDash([]);

        ctx.fillStyle = '#92afff';
        ctx.fillRect(w, cy - 9, 78, 18);
        ctx.fillStyle = '#081822';
        ctx.fillText(fmt(hoverPrice), w + 4, cy + 4);
      } else {
        ctx.setLineDash([]);
      }

      // X-axis timestamp pill
      const t = new Date(series[k].time);
      const tLabel = r < 2 ? t.toISOString().slice(11, 16) : t.toISOString().slice(5, 10);
      ctx.fillStyle = '#334155';
      ctx.fillRect(Math.max(0, cx - 22), H - 20, 44, 16);
      ctx.fillStyle = '#eef3fc';
      ctx.fillText(tLabel, Math.max(4, cx - 16), H - 8);
    }
  }, [
    hoverIdx,
    hoverYRatio,
    series,
    showBollinger,
    showEmaCross,
    showMa12,
    showVwap,
    suite.bollinger,
    suite.ema21,
    suite.ema9,
    suite.sma12,
    suite.vwap,
    timeframe,
  ]);

  const drawVolumeChart = useCallback(() => {
    if (!showVolumeChart) return;
    const canvas = volCanvasRef.current;
    if (!canvas) return;
    const W = canvas.clientWidth;
    const H = canvas.clientHeight;
    if (W <= 0 || H <= 0) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const dpr = 2;
    canvas.width = W * dpr;
    canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.font = '11px system-ui, -apple-system, sans-serif';

    const w = W - 78;
    const h = H - 18;
    const n = series.length;
    if (n === 0) return;
    const s = w / n;

    const vols = series.map((c) => c.volume || 0);
    const maxVol = Math.max(...vols, 1);
    const volSma = computeSMA(vols, 20);
    const x = (j: number) => (j + 0.5) * s;

    series.forEach((c, j) => {
      const col = c.close >= c.open ? '#42dfb1' : '#ff768c';
      const barH = Math.max(2, ((c.volume || 0) / maxVol) * (h - 6));
      ctx.fillStyle = `${col}88`;
      ctx.fillRect(x(j) - s * 0.34, H - 8 - barH, Math.max(1.5, s * 0.68), barH);
    });

    drawLineSeries(
      ctx,
      volSma,
      x,
      (v) => H - 8 - (v / maxVol) * (h - 6),
      '#ffc46a',
      1.3
    );

    if (hoverIdx !== null) {
      const k = Math.max(0, Math.min(n - 1, hoverIdx));
      ctx.beginPath();
      ctx.setLineDash([4, 4]);
      ctx.moveTo(x(k), 0);
      ctx.lineTo(x(k), H);
      ctx.strokeStyle = '#94a3b8';
      ctx.stroke();
      ctx.setLineDash([]);
    }

    ctx.fillStyle = '#9baac1';
    ctx.fillText(
      maxVol >= 1_000_000 ? `${(maxVol / 1_000_000).toFixed(1)}M` : `${Math.round(maxVol / 1000)}K`,
      w + 6,
      16
    );
  }, [hoverIdx, series, showVolumeChart]);

  const drawRsiChart = useCallback(() => {
    if (!showRsiChart) return;
    const canvas = rsiCanvasRef.current;
    if (!canvas) return;
    const W = canvas.clientWidth;
    const H = canvas.clientHeight;
    if (W <= 0 || H <= 0) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const dpr = 2;
    canvas.width = W * dpr;
    canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.font = '11px system-ui, -apple-system, sans-serif';

    const w = W - 78;
    const h = H - 16;
    const n = series.length;
    if (n === 0) return;
    const s = w / n;
    const x = (j: number) => (j + 0.5) * s;
    const y = (val: number) => 8 + (h * (100 - val)) / 100;

    // 30-70 shaded band
    ctx.fillStyle = 'rgba(184, 160, 255, 0.05)';
    ctx.fillRect(0, y(70), w, y(30) - y(70));

    [70, 50, 30].forEach((lvl) => {
      const py = y(lvl);
      ctx.beginPath();
      ctx.setLineDash(lvl === 50 ? [2, 4] : [4, 4]);
      ctx.moveTo(0, py);
      ctx.lineTo(w, py);
      ctx.strokeStyle = lvl === 70 ? '#ff768c66' : lvl === 30 ? '#42dfb166' : '#273145';
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = '#9baac1';
      ctx.fillText(String(lvl), w + 6, py + 4);
    });

    drawLineSeries(ctx, suite.rsi, x, y, '#b8a0ff', 1.8);

    if (hoverIdx !== null) {
      const k = Math.max(0, Math.min(n - 1, hoverIdx));
      ctx.beginPath();
      ctx.setLineDash([4, 4]);
      ctx.moveTo(x(k), 0);
      ctx.lineTo(x(k), H);
      ctx.strokeStyle = '#94a3b8';
      ctx.stroke();
      ctx.setLineDash([]);
    }
  }, [hoverIdx, series.length, showRsiChart, suite.rsi]);

  const drawMacdChart = useCallback(() => {
    if (!showMacdChart) return;
    const canvas = macdCanvasRef.current;
    if (!canvas) return;
    const W = canvas.clientWidth;
    const H = canvas.clientHeight;
    if (W <= 0 || H <= 0) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const dpr = 2;
    canvas.width = W * dpr;
    canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.font = '11px system-ui, -apple-system, sans-serif';

    const w = W - 78;
    const h = H - 16;
    const n = series.length;
    if (n === 0) return;
    const s = w / n;
    const x = (j: number) => (j + 0.5) * s;

    const vals: number[] = [];
    suite.macd.forEach((m) => {
      if (m.macd !== null) vals.push(m.macd);
      if (m.dea !== null) vals.push(m.dea);
      if (m.histogram !== null) vals.push(m.histogram);
    });
    const maxAbs = Math.max(...vals.map((v) => Math.abs(v)), 0.01);
    const y = (val: number) => 8 + (h * (maxAbs - val)) / (2 * maxAbs);

    const zy = y(0);
    ctx.beginPath();
    ctx.moveTo(0, zy);
    ctx.lineTo(w, zy);
    ctx.strokeStyle = '#273145';
    ctx.stroke();
    ctx.fillStyle = '#9baac1';
    ctx.fillText('0,00', w + 6, zy + 4);

    suite.macd.forEach((m, j) => {
      if (m.histogram === null) return;
      const col = m.histogram >= 0 ? '#42dfb188' : '#ff768c88';
      const py = y(m.histogram);
      ctx.fillStyle = col;
      ctx.fillRect(x(j) - s * 0.3, Math.min(py, zy), Math.max(1.5, s * 0.6), Math.max(1, Math.abs(py - zy)));
    });

    drawLineSeries(ctx, suite.macd.map((m) => m.macd), x, y, '#91acff', 1.6);
    drawLineSeries(ctx, suite.macd.map((m) => m.dea), x, y, '#ffc46a', 1.6);

    if (hoverIdx !== null) {
      const k = Math.max(0, Math.min(n - 1, hoverIdx));
      ctx.beginPath();
      ctx.setLineDash([4, 4]);
      ctx.moveTo(x(k), 0);
      ctx.lineTo(x(k), H);
      ctx.strokeStyle = '#94a3b8';
      ctx.stroke();
      ctx.setLineDash([]);
    }
  }, [hoverIdx, series.length, showMacdChart, suite.macd]);

  const drawAtrChart = useCallback(() => {
    if (!showAtrChart) return;
    const canvas = atrCanvasRef.current;
    if (!canvas) return;
    const W = canvas.clientWidth;
    const H = canvas.clientHeight;
    if (W <= 0 || H <= 0) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const dpr = 2;
    canvas.width = W * dpr;
    canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.font = '11px system-ui, -apple-system, sans-serif';

    const w = W - 78;
    const h = H - 16;
    const n = series.length;
    if (n === 0) return;
    const s = w / n;
    const x = (j: number) => (j + 0.5) * s;

    const valid = suite.atr.filter((v): v is number => v !== null);
    const lo = valid.length ? Math.min(...valid) : 0;
    const hi = valid.length ? Math.max(...valid) : 1;
    const range = hi - lo || 1;
    const y = (v: number) => 8 + (h * (hi - v)) / range;

    drawLineSeries(ctx, suite.atr, x, y, '#38bdf8', 1.6);
    ctx.fillStyle = '#9baac1';
    ctx.fillText(fmt(hi), w + 6, 16);
    ctx.fillText(fmt(lo), w + 6, H - 6);

    if (hoverIdx !== null) {
      const k = Math.max(0, Math.min(n - 1, hoverIdx));
      ctx.beginPath();
      ctx.setLineDash([4, 4]);
      ctx.moveTo(x(k), 0);
      ctx.lineTo(x(k), H);
      ctx.strokeStyle = '#94a3b8';
      ctx.stroke();
      ctx.setLineDash([]);
    }
  }, [hoverIdx, series.length, showAtrChart, suite.atr]);

  useEffect(() => {
    drawMainChart();
    drawVolumeChart();
    drawRsiChart();
    drawMacdChart();
    drawAtrChart();
  }, [drawMainChart, drawVolumeChart, drawRsiChart, drawMacdChart, drawAtrChart]);

  useEffect(() => {
    const onResize = () => {
      drawMainChart();
      drawVolumeChart();
      drawRsiChart();
      drawMacdChart();
      drawAtrChart();
    };
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [drawMainChart, drawVolumeChart, drawRsiChart, drawMacdChart, drawAtrChart]);

  const handleCanvasPointer = (
    e: React.PointerEvent<HTMLCanvasElement>,
    trackY = false
  ) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const w = rect.width - 78;
    if (w <= 0 || series.length === 0) return;
    const relX = e.clientX - rect.left;
    const idx = Math.max(0, Math.min(series.length - 1, Math.floor((relX / w) * series.length)));
    setHoverIdx(idx);
    if (trackY) {
      setHoverYRatio((e.clientY - rect.top) / rect.height);
    } else {
      setHoverYRatio(null);
    }
  };

  const handleWheelZoom = (e: React.WheelEvent<HTMLCanvasElement>) => {
    e.preventDefault();
    setVisibleCount((prev) => {
      const next = e.deltaY > 0 ? prev + 8 : prev - 8;
      return Math.max(20, Math.min(Math.max(84, fullSeries.length), next));
    });
  };

  const activeIdx = hoverIdx !== null ? Math.min(series.length - 1, hoverIdx) : series.length - 1;
  const activeCandle = series[activeIdx];
  const activeRsi = suite.rsi[activeIdx] ?? signal.latestRsi;
  const activeMacd = suite.macd[activeIdx] ?? {
    macd: signal.latestMacd,
    dea: signal.latestDea,
    histogram: signal.latestHist,
  };
  const activeBb = suite.bollinger[activeIdx] ?? {
    upper: signal.latestBbUpper,
    middle: signal.latestBbMiddle,
    lower: signal.latestBbLower,
  };
  const activeEma9 = suite.ema9[activeIdx] ?? null;
  const activeEma21 = suite.ema21[activeIdx] ?? null;
  const activeVwap = suite.vwap[activeIdx] ?? null;
  const activeAtr = suite.atr[activeIdx] ?? null;

  const isUp = selectedAsset.change24h >= 0;

  return (
    <div className="px-3 pb-16 space-y-3">
      {/* Top Instrument, Zoom & Navigation Bar */}
      <section
        className={`p-3.5 flex flex-wrap items-center gap-3 ${
          isEvangelionMode ? 'eu-card' : 'macos-glass'
        }`}
      >
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 bg-[#192335] border border-[#2c3950] px-3 py-1.5 rounded-[7px] text-[13px] hover:bg-[#263960] hover:text-[#b9cdff]"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Volver a Terminal</span>
        </Link>

        <div className="flex items-center gap-2">
          <AssetAvatar asset={selectedAsset} size="md" />
          <select
            value={selectedAssetIndex}
            onChange={(e) => selectAsset(Number(e.target.value))}
            className="macos-inset px-2.5 py-1.5 text-white/95 font-semibold cursor-pointer"
          >
            {assets.map((a, idx) => (
              <option key={a.symbol} value={idx} className="bg-[#1c1f2b]">
                {a.symbol} · {a.name} ({a.category})
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-baseline gap-2.5 tabular-nums">
          <b className="text-xl font-bold">{money(selectedAsset.price, selectedAsset.currency)}</b>
          <span className={isUp ? 'text-[#42dfb1] font-medium' : 'text-[#ff768c] font-medium'}>
            {fmtPct(selectedAsset.change24h)}
          </span>
        </div>

        <div className="flex-1" />

        {/* Zoom Controls */}
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setVisibleCount((v) => Math.max(20, v - 12))}
            title="Acercar velas"
            className="bg-[#192335] border border-[#2c3950] p-1.5 rounded-[7px] hover:bg-[#263960] cursor-pointer"
          >
            <ZoomIn className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => setVisibleCount((v) => Math.min(140, v + 12))}
            title="Alejar velas"
            className="bg-[#192335] border border-[#2c3950] p-1.5 rounded-[7px] hover:bg-[#263960] cursor-pointer"
          >
            <ZoomOut className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => setVisibleCount(84)}
            title="Restablecer zoom"
            className="bg-[#192335] border border-[#2c3950] p-1.5 rounded-[7px] hover:bg-[#263960] cursor-pointer"
          >
            <RotateCcw className="w-4 h-4" />
          </button>
        </div>

        {/* Timeframe pills */}
        <div className="flex gap-1">
          {TIMEFRAMES.map((tf) => (
            <button
              key={tf}
              type="button"
              onClick={() => setTimeframe(tf)}
              className={`text-[13px] px-2.5 py-1.5 rounded-[7px] border transition cursor-pointer ${
                timeframe === tf
                  ? 'bg-[#263960] text-[#b9cdff] border-[#536da8]'
                  : 'bg-transparent border-transparent text-[#afbdd1] hover:text-white hover:bg-[#24314b]'
              }`}
            >
              {tf}
            </button>
          ))}
        </div>

        <button
          type="button"
          onClick={openAgent}
          className="inline-flex items-center gap-1.5 bg-[#b8a0ff] text-[#140d31] font-bold px-3 py-1.5 rounded-[7px] hover:brightness-105 cursor-pointer"
        >
          <MessageSquareCode className="w-4 h-4" />
          <span>Consultar IA</span>
        </button>
      </section>

      {/* Indicator Toggle Bar (Activar / Desactivar) */}
      <section
        className={`px-3.5 py-2.5 flex flex-wrap items-center gap-x-4 gap-y-2 ${
          isEvangelionMode ? 'eu-card' : 'macos-glass'
        }`}
      >
        <span className="inline-flex items-center gap-1.5 text-[12px] text-white/60 mr-1">
          <SlidersHorizontal className="w-3.5 h-3.5" />
          <span>{isEvangelionMode ? 'CIRCUITOS:' : 'Indicadores:'}</span>
        </span>

        {[
          { label: 'EMA 9 / 21', active: showEmaCross, toggle: setShowEmaCross, color: '#38bdf8' },
          { label: 'Bollinger (20, 2)', active: showBollinger, toggle: setShowBollinger, color: '#91acff' },
          { label: 'VWAP', active: showVwap, toggle: setShowVwap, color: '#fde047' },
          { label: 'MA 12', active: showMa12, toggle: setShowMa12, color: '#ffc46a' },
          { label: 'Volumen', active: showVolumeChart, toggle: setShowVolumeChart, color: '#42dfb1' },
          { label: 'RSI (14)', active: showRsiChart, toggle: setShowRsiChart, color: '#b8a0ff' },
          { label: 'MACD / DEA', active: showMacdChart, toggle: setShowMacdChart, color: '#91acff' },
          { label: 'ATR (14)', active: showAtrChart, toggle: setShowAtrChart, color: '#38bdf8' },
        ].map((item) =>
          isEvangelionMode ? (
            <EvaSwitch key={item.label} checked={item.active} onChange={item.toggle} label={item.label} />
          ) : (
            <MacToggle
              key={item.label}
              checked={item.active}
              onChange={item.toggle}
              label={item.label}
              accentColor={item.color}
            />
          )
        )}
      </section>

      {/* 4 Cuadros de Indicadores */}
      {isEvangelionMode ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-2.5">
          <EvaCard title="RSI (14)" kanji="相対力" code="I-01">
            <EvaProgress
              label="NIVEL RSI"
              value={signal.latestRsi ?? 50}
              max={100}
              tone={
                signal.latestRsi !== null && signal.latestRsi <= 32
                  ? 'mint'
                  : signal.latestRsi !== null && signal.latestRsi >= 68
                  ? 'red'
                  : 'amber'
              }
              displayValue={signal.latestRsi !== null ? fmt(signal.latestRsi) : '—'}
            />
          </EvaCard>
          <EvaCard title="MACD / DEA" kanji="収束拡散" code="I-02">
            <div className="flex items-center justify-between text-[12px]">
              <span className="text-[#f08724]">MACD: {signal.latestMacd !== null ? fmt(signal.latestMacd) : '—'}</span>
              <span className="text-[#5ee39b]">DEA: {signal.latestDea !== null ? fmt(signal.latestDea) : '—'}</span>
            </div>
            <div className="mt-1.5">
              <EvaBadge
                tone={
                  signal.latestMacd !== null &&
                  signal.latestDea !== null &&
                  signal.latestMacd >= signal.latestDea
                    ? 'mint'
                    : 'alert'
                }
              >
                {signal.latestMacd !== null && signal.latestDea !== null
                  ? signal.latestMacd >= signal.latestDea
                    ? 'CRUCE ALCISTA'
                    : 'CRUCE BAJISTA'
                  : 'SIN DATOS'}
              </EvaBadge>
            </div>
          </EvaCard>
          <EvaCard title="Bollinger (20,2)" kanji="帯域" code="I-03">
            <EvaProgress
              label="%B POSICIÓN"
              value={signal.percentB ?? 50}
              max={100}
              tone="amber"
              displayValue={signal.percentB !== null ? `${fmt(signal.percentB)}%` : '—'}
            />
          </EvaCard>
          <EvaCard title="Veredicto MAGI" kanji="判定" code="MAGI">
            <div className="flex items-center justify-between mb-1.5">
              <EvaStatusPlate
                status={
                  signal.action === 'COMPRA'
                    ? 'NOMINAL'
                    : signal.action === 'VENTA'
                    ? 'EMERGENCY'
                    : 'STANDBY'
                }
                label={signal.action}
              />
              <span className="text-[#f08724] font-bold">SCORE {signal.score}</span>
            </div>
            <EvaMagiTriad
              melchior={
                signal.latestRsi !== null && signal.latestRsi <= 32
                  ? 'APPROVE'
                  : signal.latestRsi !== null && signal.latestRsi >= 68
                  ? 'REJECT'
                  : 'STANDBY'
              }
              balthasar={
                signal.latestMacd !== null && signal.latestDea !== null
                  ? signal.latestMacd >= signal.latestDea
                    ? 'APPROVE'
                    : 'REJECT'
                  : 'STANDBY'
              }
              casper={
                signal.percentB !== null && signal.percentB <= 25
                  ? 'APPROVE'
                  : signal.percentB !== null && signal.percentB >= 75
                  ? 'REJECT'
                  : 'STANDBY'
              }
            />
          </EvaCard>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-2.5">
        <SpotlightCard as="div" spotlightColor="rgba(184, 160, 255, 0.12)" className="p-3.5 tabular-nums">
          <div className="flex items-center justify-between text-[12px] text-[#9baac1]">
            <span>RSI (14)</span>
            <span
              className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
                signal.latestRsi !== null && signal.latestRsi <= 32
                  ? 'bg-[#42dfb1]/15 text-[#42dfb1]'
                  : signal.latestRsi !== null && signal.latestRsi >= 68
                  ? 'bg-[#ff768c]/15 text-[#ff768c]'
                  : 'bg-[#263960] text-[#b9cdff]'
              }`}
            >
              {signal.latestRsi === null
                ? 'Sin datos'
                : signal.latestRsi <= 32
                ? 'Sobreventa'
                : signal.latestRsi >= 68
                ? 'Sobrecompra'
                : 'Neutral'}
            </span>
          </div>
          <div className="text-2xl font-bold mt-1 text-[#b8a0ff]">
            {signal.latestRsi !== null ? fmt(signal.latestRsi) : '—'}
          </div>
          <div className="relative h-1.5 rounded-full bg-white/[0.08] overflow-hidden mt-2 mb-1">
            <div className="absolute inset-y-0 left-0 w-[30%] bg-emerald-400/25" />
            <div className="absolute inset-y-0 right-0 w-[30%] bg-rose-400/25" />
            {signal.latestRsi !== null && (
              <div
                style={{ left: `${Math.max(2, Math.min(98, signal.latestRsi))}%` }}
                className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-2.5 h-2.5 rounded-full bg-[#b8a0ff] shadow-[0_0_8px_#b8a0ff]"
              />
            )}
          </div>
          <small className="text-[11px] text-white/50">Umbrales: 30 / 70</small>
        </SpotlightCard>

        <SpotlightCard as="div" spotlightColor="rgba(145, 172, 255, 0.12)" className="p-3.5 tabular-nums">
          <div className="flex items-center justify-between text-[12px] text-[#9baac1]">
            <span>MACD / DEA (12, 26, 9)</span>
            <span
              className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
                signal.latestMacd !== null &&
                signal.latestDea !== null &&
                signal.latestMacd >= signal.latestDea
                  ? 'bg-[#42dfb1]/15 text-[#42dfb1]'
                  : 'bg-[#ff768c]/15 text-[#ff768c]'
              }`}
            >
              {signal.latestMacd !== null && signal.latestDea !== null
                ? signal.latestMacd >= signal.latestDea
                  ? 'Cruce Alcista'
                  : 'Cruce Bajista'
                : 'Sin datos'}
            </span>
          </div>
          <div className="flex items-baseline gap-3 mt-1">
            <span className="text-lg font-bold text-[#91acff]">
              {signal.latestMacd !== null ? fmt(signal.latestMacd) : '—'}
            </span>
            <span className="text-sm font-semibold text-[#ffc46a]">
              DEA {signal.latestDea !== null ? fmt(signal.latestDea) : '—'}
            </span>
          </div>
          <small className="text-[11px] text-[#9baac1]">
            Hist: {signal.latestHist !== null ? fmt(signal.latestHist) : '—'}
          </small>
        </SpotlightCard>

        <SpotlightCard as="div" spotlightColor="rgba(56, 189, 248, 0.12)" className="p-3.5 tabular-nums">
          <div className="flex items-center justify-between text-[12px] text-[#9baac1]">
            <span>Bollinger (20, 2)</span>
            <span className="text-[#91acff] font-medium">
              %B {signal.percentB !== null ? `${fmt(signal.percentB)}%` : '—'}
            </span>
          </div>
          <div className="grid grid-cols-3 gap-1 mt-1.5 text-[12px]">
            <div>
              <small className="block text-[#9baac1]">Sup</small>
              <b>{signal.latestBbUpper !== null ? fmt(signal.latestBbUpper) : '—'}</b>
            </div>
            <div>
              <small className="block text-[#9baac1]">Med</small>
              <b>{signal.latestBbMiddle !== null ? fmt(signal.latestBbMiddle) : '—'}</b>
            </div>
            <div>
              <small className="block text-[#9baac1]">Inf</small>
              <b>{signal.latestBbLower !== null ? fmt(signal.latestBbLower) : '—'}</b>
            </div>
          </div>
          <div className="relative h-1.5 rounded-full bg-white/[0.08] overflow-hidden mt-2">
            {signal.percentB !== null && (
              <div
                style={{ width: `${Math.max(4, Math.min(100, signal.percentB))}%` }}
                className="h-full rounded-full bg-gradient-to-r from-[#38bdf8] to-[#91acff]"
              />
            )}
          </div>
        </SpotlightCard>

        <SpotlightCard
          as="div"
          spotlightColor={
            signal.action === 'COMPRA'
              ? 'rgba(52, 211, 153, 0.16)'
              : signal.action === 'VENTA'
              ? 'rgba(251, 113, 133, 0.16)'
              : 'rgba(145, 172, 255, 0.12)'
          }
          className="p-3.5 tabular-nums"
        >
          <div className="flex items-center justify-between text-[12px] text-[#9baac1]">
            <span>Señal del Sistema</span>
            <span className="inline-flex items-center gap-1">
              <Activity className="w-3.5 h-3.5 text-[#91acff]" />
              Score {signal.score > 0 ? `+${signal.score}` : signal.score}
            </span>
          </div>
          <div className="flex items-center gap-2 mt-1">
            {signal.action === 'COMPRA' ? (
              <TrendingUp className="w-6 h-6 text-[#42dfb1]" />
            ) : signal.action === 'VENTA' ? (
              <TrendingDown className="w-6 h-6 text-[#ff768c]" />
            ) : (
              <Activity className="w-6 h-6 text-[#91acff]" />
            )}
            <b
              className={`text-2xl font-bold ${
                signal.action === 'COMPRA'
                  ? 'text-[#42dfb1]'
                  : signal.action === 'VENTA'
                  ? 'text-[#ff768c]'
                  : 'text-[#eef3fc]'
              }`}
            >
              {signal.action}
            </b>
          </div>
          <div className="relative h-1.5 rounded-full bg-white/[0.08] overflow-hidden mt-2 mb-1">
            <div
              style={{ width: `${Math.max(4, Math.min(100, (signal.score + 100) / 2))}%` }}
              className={`h-full rounded-full transition-all duration-300 ${
                signal.action === 'COMPRA'
                  ? 'bg-[#34d399]'
                  : signal.action === 'VENTA'
                  ? 'bg-[#fb7185]'
                  : 'bg-[#91acff]'
              }`}
            />
          </div>
          <small className="text-[11px] text-[#9baac1] block truncate">
            {signal.reasons[0] ?? 'Analizando mercado...'}
          </small>
        </SpotlightCard>
        </div>
      )}

      {/* Main Layout: Multi-Pane Charts (left) + Trading Bot Panel (right) */}
      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_320px] gap-2.5">
        <div className="space-y-2 min-w-0">
          {/* Main Price & Overlays Pane */}
          {!isPanelMinimized('ts-main') && (
            <section className="macos-glass p-3">
              {/* Pinned Binance/thinkorswim top-left OHLC + Overlay Legend */}
              <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5 text-[11px] sm:text-[12px] tabular-nums">
                <div className="flex flex-wrap items-center gap-2.5">
                  <b className="text-[#eef3fc] text-[13px]">
                    {selectedAsset.symbol} · {timeframe}
                  </b>
                  {activeCandle && (
                    <span className="text-[#9baac1]">
                      O <b className="text-[#eef3fc]">{fmt(activeCandle.open)}</b> H{' '}
                      <b className="text-[#42dfb1]">{fmt(activeCandle.high)}</b> L{' '}
                      <b className="text-[#ff768c]">{fmt(activeCandle.low)}</b> C{' '}
                      <b className="text-[#eef3fc]">{fmt(activeCandle.close)}</b>
                    </span>
                  )}
                  {showEmaCross && (
                    <span className="text-[#38bdf8]">
                      EMA9: {activeEma9 !== null ? fmt(activeEma9) : '—'}{' '}
                      <span className="text-[#f472b6]">
                        EMA21: {activeEma21 !== null ? fmt(activeEma21) : '—'}
                      </span>
                    </span>
                  )}
                  {showVwap && (
                    <span className="text-[#fde047]">
                      VWAP: {activeVwap !== null ? fmt(activeVwap) : '—'}
                    </span>
                  )}
                  {showBollinger && activeBb.upper !== null && (
                    <span className="text-[#91acff]">
                      BB(20,2): {fmt(activeBb.upper)} / {fmt(activeBb.lower ?? 0)}
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-[#9baac1]">{historySource}</span>
                  <PanelMinimizeToggle
                    minimized={false}
                    onToggle={() => minimizePanel('ts-main', `Velas ${selectedAsset.symbol}`)}
                  />
                </div>
              </div>

              <canvas
                ref={mainCanvasRef}
                onPointerMove={(e) => handleCanvasPointer(e, true)}
                onPointerLeave={() => {
                  setHoverIdx(null);
                  setHoverYRatio(null);
                }}
                onWheel={handleWheelZoom}
                className="w-full h-[340px] block cursor-crosshair"
              />
            </section>
          )}

          {/* Lower Sub-Chart: Volumen */}
          {showVolumeChart && (
            <section className="macos-glass p-3">
              <div className="flex items-center justify-between text-[12px] text-[#9baac1] mb-1 tabular-nums">
                <div className="flex items-center gap-2">
                  <b className="text-[#42dfb1]">Volumen</b>
                  {activeCandle && <span>Vol: {fmt(activeCandle.volume)}</span>}
                  <span className="text-[#ffc46a]">MA(20)</span>
                </div>
                <button
                  type="button"
                  onClick={() => setShowVolumeChart(false)}
                  aria-label="Cerrar gráfico de volumen"
                  className="p-1 rounded hover:bg-[#24314b] cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
              <canvas
                ref={volCanvasRef}
                onPointerMove={(e) => handleCanvasPointer(e, false)}
                onPointerLeave={() => setHoverIdx(null)}
                className="w-full h-[105px] block cursor-crosshair"
              />
            </section>
          )}

          {/* Lower Sub-Chart: RSI (14) */}
          {showRsiChart && (
            <section className="macos-glass p-3">
              <div className="flex items-center justify-between text-[12px] text-[#9baac1] mb-1 tabular-nums">
                <div className="flex items-center gap-2">
                  <b className="text-[#b8a0ff]">RSI (14)</b>
                  <span>{activeRsi !== null ? fmt(activeRsi) : '—'}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setShowRsiChart(false)}
                  aria-label="Cerrar gráfico de RSI"
                  className="p-1 rounded hover:bg-[#24314b] cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
              <canvas
                ref={rsiCanvasRef}
                onPointerMove={(e) => handleCanvasPointer(e, false)}
                onPointerLeave={() => setHoverIdx(null)}
                className="w-full h-[115px] block cursor-crosshair"
              />
            </section>
          )}

          {/* Lower Sub-Chart: MACD & DEA */}
          {showMacdChart && (
            <section className="macos-glass p-3">
              <div className="flex items-center justify-between text-[12px] text-[#9baac1] mb-1 tabular-nums">
                <div className="flex items-center gap-3">
                  <b className="text-[#91acff]">MACD (12, 26, 9)</b>
                  <span className="text-[#91acff]">
                    MACD: {activeMacd.macd !== null ? fmt(activeMacd.macd) : '—'}
                  </span>
                  <span className="text-[#ffc46a]">
                    DEA: {activeMacd.dea !== null ? fmt(activeMacd.dea) : '—'}
                  </span>
                  <span>
                    Hist: {activeMacd.histogram !== null ? fmt(activeMacd.histogram) : '—'}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => setShowMacdChart(false)}
                  aria-label="Cerrar gráfico de MACD"
                  className="p-1 rounded hover:bg-[#24314b] cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
              <canvas
                ref={macdCanvasRef}
                onPointerMove={(e) => handleCanvasPointer(e, false)}
                onPointerLeave={() => setHoverIdx(null)}
                className="w-full h-[125px] block cursor-crosshair"
              />
            </section>
          )}

          {/* Lower Sub-Chart: ATR (14) */}
          {showAtrChart && (
            <section className="macos-glass p-3">
              <div className="flex items-center justify-between text-[12px] text-[#9baac1] mb-1 tabular-nums">
                <div className="flex items-center gap-2">
                  <b className="text-[#38bdf8]">ATR (14) · Volatilidad</b>
                  <span>{activeAtr !== null ? fmt(activeAtr) : '—'}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setShowAtrChart(false)}
                  aria-label="Cerrar gráfico de ATR"
                  className="p-1 rounded hover:bg-[#24314b] cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
              <canvas
                ref={atrCanvasRef}
                onPointerMove={(e) => handleCanvasPointer(e, false)}
                onPointerLeave={() => setHoverIdx(null)}
                className="w-full h-[105px] block cursor-crosshair"
              />
            </section>
          )}
        </div>

        {/* Right: Trading Bot & Strategy Logic Panel */}
        {!isPanelMinimized('ts-bot') && (
          <aside
            className={`p-4 flex flex-col gap-3.5 h-fit ${
              isEvangelionMode ? 'eu-card' : 'macos-glass'
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Bot className="w-5 h-5 text-[#42dfb1]" />
                <h3 className="text-[16px] font-semibold m-0">
                  {isEvangelionMode ? 'MAGI BOT // 戦術' : 'Trading Bot'}
                </h3>
              </div>
              <div className="flex items-center gap-2">
                {isEvangelionMode ? (
                  <EvaSwitch
                    checked={botRunning}
                    onChange={setBotRunning}
                    label={botRunning ? 'SYNC' : 'HALT'}
                  />
                ) : (
                  <MacToggle
                    checked={botRunning}
                    onChange={setBotRunning}
                    label={botRunning ? 'Activo' : 'Pausado'}
                    accentColor="#42dfb1"
                    size="md"
                  />
                )}
                <PanelMinimizeToggle
                  minimized={false}
                  onToggle={() => minimizePanel('ts-bot', 'Trading Bot')}
                />
              </div>
            </div>

          <div>
            <label className="block text-[12px] text-[#9baac1] mb-1.5">Estrategia</label>
            <select
              value={strategy}
              onChange={(e) => setStrategy(e.target.value as BotStrategyId)}
              className="w-full bg-[#0c1320] border border-[#2c3950] rounded-[7px] p-2.5 text-[13px] text-[#eef3fc] cursor-pointer"
            >
              {STRATEGIES.map((st) => (
                <option key={st.id} value={st.id}>
                  {st.label}
                </option>
              ))}
            </select>
            <small className="block mt-1.5 text-[12px] text-[#9baac1] leading-snug">
              {STRATEGIES.find((s) => s.id === strategy)?.desc}
            </small>
          </div>

          <div className="space-y-2 bg-white/[0.04] border border-white/10 rounded-[10px] p-2.5">
            <div className="flex items-center justify-between">
              <span className="text-[12px] text-white/80">Auto-ejecutar señales</span>
              <MacToggle checked={autoExecute} onChange={setAutoExecute} accentColor="#0A84FF" />
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[12px] text-white/80">Gestión Stop Loss / TP</span>
              <MacToggle checked={useRiskLimits} onChange={setUseRiskLimits} accentColor="#42dfb1" />
            </div>
          </div>

          <div className="grid grid-cols-3 gap-2 tabular-nums">
            <div>
              <label className="block text-[11px] text-white/60 mb-1">
                Orden ({selectedAsset.currency})
              </label>
              <input
                type="number"
                value={orderUsd}
                onChange={(e) => setOrderUsd(e.target.value)}
                className="w-full macos-inset p-2 text-[13px]"
              />
            </div>
            <div>
              <label className="block text-[11px] text-white/60 mb-1">Stop Loss %</label>
              <input
                type="number"
                step="0.5"
                disabled={!useRiskLimits}
                value={stopLossPct}
                onChange={(e) => setStopLossPct(e.target.value)}
                className="w-full macos-inset p-2 text-[13px] disabled:opacity-45"
              />
            </div>
            <div>
              <label className="block text-[11px] text-white/60 mb-1">Take Profit %</label>
              <input
                type="number"
                step="0.5"
                disabled={!useRiskLimits}
                value={takeProfitPct}
                onChange={(e) => setTakeProfitPct(e.target.value)}
                className="w-full macos-inset p-2 text-[13px] disabled:opacity-45"
              />
            </div>
          </div>

          <div className="flex gap-2">
            <ShimmerButton
              type="button"
              variant={botRunning ? 'sell' : 'buy'}
              onClick={() => setBotRunning((v) => !v)}
              className="flex-1 inline-flex items-center justify-center gap-1.5 py-2.5 px-3"
            >
              {botRunning ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
              <span>{botRunning ? 'Pausar Bot' : 'Activar Bot'}</span>
            </ShimmerButton>

            <button
              type="button"
              disabled={signal.action === 'NEUTRAL'}
              onClick={executeBotOrder}
              className="macos-btn px-3 py-2.5 text-[13px] font-medium disabled:opacity-40 cursor-pointer"
            >
              Ejecutar
            </button>
          </div>

          <hr className="border-0 border-t border-[#273145]" />

          <div>
            <b className="block text-[12px] text-[#9baac1] mb-1.5">Reglas evaluadas en vivo</b>
            <ul className="space-y-1 text-[12px] text-[#eef3fc]">
              {signal.reasons.map((r, i) => (
                <li key={i} className="bg-white/[0.04] border border-white/10 rounded-[10px] px-2.5 py-1.5">
                  • {r}
                </li>
              ))}
            </ul>
          </div>

          <div>
            <b className="block text-[12px] text-[#9baac1] mb-1.5">Registro del Bot</b>
            <div className="max-h-[190px] overflow-y-auto space-y-1.5 pr-1 text-[12px] tabular-nums">
              {botLogs.map((log) => (
                <div
                  key={log.id}
                  className="bg-white/[0.04] border border-white/10 rounded-[10px] px-2.5 py-2"
                >
                  <div className="flex items-center justify-between text-[11px] text-[#9baac1] mb-0.5">
                    <span>{log.time} · {log.symbol}</span>
                    <span
                      className={
                        log.action === 'COMPRA'
                          ? 'text-[#42dfb1] font-semibold'
                          : log.action === 'VENTA'
                          ? 'text-[#ff768c] font-semibold'
                          : 'text-[#91acff]'
                      }
                    >
                      {log.action}
                    </span>
                  </div>
                  <div className="text-[#eef3fc] leading-snug">{log.detail}</div>
                </div>
              ))}
            </div>
          </div>
          {isEvangelionMode && (
            <div className="pt-1">
              <EvaSeeleMonoliths active={botRunning} />
            </div>
          )}
          </aside>
        )}
      </div>
    </div>
  );
}
