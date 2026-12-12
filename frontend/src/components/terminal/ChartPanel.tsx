'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  BarChart2,
  Bell,
  Briefcase,
  Calculator,
  History,
  ListOrdered,
  Maximize2,
  Minimize2,
  Plus,
  Sparkles,
} from 'lucide-react';
import { AssetAvatar } from '@/components/terminal/AssetAvatar';
import { MacToggle, PanelMinimizeToggle } from '@/components/terminal/MacToggle';
import { buildFallbackCandles, TIMEFRAMES } from '@/data/assets';
import { useTerminal } from '@/context/TerminalContext';
import { fmt, fmtPct, money } from '@/lib/format';

export function ChartPanel() {
  const {
    selectedAsset,
    candles,
    historySource,
    timeframe,
    setTimeframe,
    openModal,
    openAgent,
    setActivePortfolioTab,
    minimizePanel,
    isPanelMinimized,
  } = useTerminal();

  const [isLine, setIsLine] = useState<boolean>(false);
  const [showMa, setShowMa] = useState<boolean>(true);
  const [showVol, setShowVol] = useState<boolean>(true);
  const [isWide, setIsWide] = useState<boolean>(false);
  const [hintText, setHintText] = useState<string>('');

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const cursorXRef = useRef<number | null>(null);

  const drawChart = useCallback(
    (cursorX: number | null) => {
      const canvas = canvasRef.current;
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
      ctx.font = '12px system-ui, -apple-system, sans-serif';

      const w = W - 78;
      const h = H - 83;
      const maxPoints = w < 400 ? 40 : 84;

      const rawSeries =
        candles.length > 0
          ? candles.slice(-maxPoints)
          : buildFallbackCandles(selectedAsset, timeframe, maxPoints);

      const n = rawSeries.length;
      const s = w / n;

      const lows = rawSeries.map((c) => Math.min(c.low, c.open, c.close));
      const highs = rawSeries.map((c) => Math.max(c.high, c.open, c.close));
      const lo = Math.min(...lows);
      const hi = Math.max(...highs);
      const range = hi - lo || Math.max(1, hi * 0.01);

      const y = (v: number) => 15 + (h * (hi - v)) / range;
      const x = (j: number) => (j + 0.5) * s;

      const maxVol = Math.max(...rawSeries.map((c) => c.volume || 0), 1);

      const drawPath = (points: Array<[number, number]>, color: string, size = 1) => {
        ctx.beginPath();
        points.forEach(([px, py], idx) => {
          if (idx === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        });
        ctx.strokeStyle = color;
        ctx.lineWidth = size;
        ctx.stroke();
      };

      // Grid lines and price axis
      for (let j = 0; j <= 5; j++) {
        const ty = 15 + (h * j) / 5;
        drawPath(
          [
            [0, ty],
            [w, ty],
          ],
          '#243044'
        );
        ctx.fillStyle = '#9baac1';
        ctx.fillText(fmt(hi - (range * j) / 5), w + 5, ty + 4);
      }

      // Real OHLCV candles & volume histogram
      rawSeries.forEach((c, j) => {
        const col = c.close >= c.open ? '#42dfb1' : '#ff768c';
        const u = x(j);

        if (!isLine) {
          drawPath(
            [
              [u, y(c.high)],
              [u, y(c.low)],
            ],
            col
          );
          ctx.fillStyle = col;
          ctx.fillRect(
            u - s * 0.32,
            Math.min(y(c.close), y(c.open)),
            s * 0.64,
            Math.max(1.5, Math.abs(y(c.close) - y(c.open)))
          );
        }

        if (showVol) {
          const volHeight = c.volume > 0 ? Math.max(2, (c.volume / maxVol) * 28) : 2;
          ctx.fillStyle = `${col}66`;
          ctx.fillRect(u - s * 0.32, H - 25, s * 0.64, -volHeight);
        }
      });

      // Line mode
      if (isLine) {
        drawPath(
          rawSeries.map((c, j) => [x(j), y(c.close)]),
          '#82a4ff',
          2
        );
      }

      // Moving average 12
      if (showMa) {
        drawPath(
          rawSeries.map((_, j) => {
            const slice = rawSeries.slice(Math.max(0, j - 11), j + 1);
            const avg = slice.reduce((acc, val) => acc + val.close, 0) / slice.length;
            return [x(j), y(avg)];
          }),
          '#ffc46a',
          1.6
        );
      }

      // X axis time labels
      const r = TIMEFRAMES.indexOf(timeframe);
      const step = Math.ceil(n / (w < 400 ? 3 : 5));
      for (let j = 0; j < n; j += step) {
        const t = new Date(rawSeries[j].time);
        ctx.fillStyle = '#a0aec5';
        const label = r < 2 ? t.toISOString().slice(11, 16) : t.toISOString().slice(5, 10);
        ctx.fillText(label, x(j), H - 5);
      }

      // Crosshair & active price tag
      const k =
        cursorX === null
          ? n - 1
          : Math.max(0, Math.min(n - 1, Math.floor(cursorX / s)));

      if (cursorX !== null) {
        drawPath(
          [
            [x(k), 0],
            [x(k), H - 22],
          ],
          '#889bc0'
        );
      }

      const activeCandle = rawSeries[k];
      const activeY = y(activeCandle.close);
      ctx.fillStyle = '#92afff';
      ctx.fillRect(w, activeY - 10, 78, 21);
      ctx.fillStyle = '#101729';
      ctx.fillText(fmt(activeCandle.close), w + 4, activeY + 4);

      setHintText(
        `A ${fmt(activeCandle.open)}  ·  Máx ${fmt(activeCandle.high)}  ·  Mín ${fmt(
          activeCandle.low
        )}  ·  C ${fmt(activeCandle.close)}  ·  ${historySource}`
      );
    },
    [candles, historySource, isLine, selectedAsset, showMa, showVol, timeframe]
  );

  useEffect(() => {
    drawChart(cursorXRef.current);
  }, [drawChart, isWide]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const observer = new ResizeObserver(() => {
      drawChart(cursorXRef.current);
    });
    observer.observe(canvas);
    return () => observer.disconnect();
  }, [drawChart]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setIsWide(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const goTab = (tab: 0 | 1 | 3) => {
    setActivePortfolioTab(tab);
    document.getElementById('portfolio')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  };

  const tools = [
    { label: 'Comparar', icon: BarChart2, action: () => openModal('compare') },
    { label: 'Alerta', icon: Bell, action: () => openModal('alert') },
    { label: 'Calcular', icon: Calculator, action: () => openModal('simulate') },
    { label: 'Agente', icon: Sparkles, action: openAgent },
    { label: 'Órdenes', icon: ListOrdered, action: () => goTab(1) },
    { label: 'Historial', icon: History, action: () => goTab(3) },
    { label: 'Cartera', icon: Briefcase, action: () => goTab(0) },
    { label: 'Fondos', icon: Plus, action: () => openModal('fund') },
  ];

  const isUp = selectedAsset.change24h >= 0;

  if (isPanelMinimized('chart')) return null;

  return (
    <section
      id="center"
      className={`terminal-center macos-glass p-[15px] min-w-0 ${
        isWide ? 'fixed inset-[10px] z-20 overflow-auto' : ''
      }`}
    >
      {/* Asset header */}
      <div className="flex flex-wrap items-center gap-[10px]">
        <AssetAvatar asset={selectedAsset} size="md" />
        <div>
          <h3 className="text-[16px] font-semibold tracking-[-0.015em] m-0">
            {selectedAsset.symbol} / {selectedAsset.currency}
          </h3>
          <small className="text-[12.5px] text-white/55">
            {selectedAsset.name} · {selectedAsset.category}
            {selectedAsset.source ? ` · ${selectedAsset.source}` : ''}
          </small>
        </div>
        <div className="flex-1" />
        <b className="text-[24px] sm:text-[28px] tracking-[-0.03em] font-bold tabular-nums">
          {money(selectedAsset.price, selectedAsset.currency)}
        </b>
        <b className={`tabular-nums ${isUp ? 'text-[#42dfb1]' : 'text-[#ff768c]'}`}>
          {fmtPct(selectedAsset.change24h)}{' '}
          <small className="text-[12px] font-normal text-white/55">24 h</small>
        </b>
        <PanelMinimizeToggle
          minimized={false}
          onToggle={() => minimizePanel('chart', `Gráfico ${selectedAsset.symbol}`)}
        />
      </div>

      <hr className="border-0 border-t border-white/10 my-[14px]" />

      {/* Chart controls */}
      <div className="flex flex-wrap items-center gap-[9px]">
        <div className="macos-segmented">
          {TIMEFRAMES.map((tf) => {
            const active = timeframe === tf;
            return (
              <button
                key={tf}
                type="button"
                onClick={() => setTimeframe(tf)}
                className={`macos-seg-btn px-2.5 ${active ? 'active' : ''}`}
              >
                {tf}
              </button>
            );
          })}
        </div>

        <div className="flex-1" />

        <div className="flex items-center gap-3">
          <MacToggle
            checked={isLine}
            onChange={setIsLine}
            label="Línea"
            accentColor="#0A84FF"
          />
          <MacToggle
            checked={showMa}
            onChange={setShowMa}
            label="MA 12"
            accentColor="#ffc46a"
          />
          <MacToggle
            checked={showVol}
            onChange={setShowVol}
            label="Volumen"
            accentColor="#42dfb1"
          />
        </div>

        <button
          type="button"
          onClick={() => setIsWide((prev) => !prev)}
          title={isWide ? 'Reducir gráfico' : 'Ampliar gráfico'}
          aria-label={isWide ? 'Reducir gráfico' : 'Ampliar gráfico'}
          className="macos-btn p-2 cursor-pointer"
        >
          {isWide ? <Minimize2 className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
        </button>
      </div>

      {/* OHLCV hint */}
      <small className="block h-[22px] mt-[9px] text-[12px] sm:text-[13px] text-[#9baac1] tabular-nums whitespace-pre overflow-hidden text-ellipsis">
        {hintText}
      </small>

      {/* Interactive DPR x2 Canvas */}
      <canvas
        ref={canvasRef}
        onPointerMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          const x = e.clientX - rect.left;
          cursorXRef.current = x;
          drawChart(x);
        }}
        onPointerLeave={() => {
          cursorXRef.current = null;
          drawChart(null);
        }}
        className={`w-full block cursor-crosshair ${
          isWide ? 'h-[65vh]' : 'h-[clamp(285px,38vh,540px)]'
        }`}
      />

      {/* 8 Quick Tools */}
      <div className="grid grid-cols-4 gap-1.5 mt-1">
        {tools.map(({ label, icon: Icon, action }) => (
          <button
            key={label}
            type="button"
            onClick={action}
            className="macos-btn flex flex-col items-center justify-center gap-1 py-2 px-1 text-[12px] sm:text-[12.5px] cursor-pointer"
          >
            <Icon className="w-[17px] h-[17px] text-[#5AC8FA]" />
            <span>{label}</span>
          </button>
        ))}
      </div>
    </section>
  );
}
