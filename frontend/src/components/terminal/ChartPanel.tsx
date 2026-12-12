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
import { EvaBadge, EvaButton, EvaSwitch } from '@/components/evangelion/EvaUI';
import { AssetAvatar } from '@/components/terminal/AssetAvatar';
import { MagnetToolButton } from '@/components/terminal/MacButtons';
import { MacToggle, PanelMinimizeToggle } from '@/components/terminal/MacToggle';
import { SpotlightCard } from '@/components/terminal/SpotlightCard';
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
    isEvangelionMode,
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
          isEvangelionMode ? 'rgba(240, 135, 36, 0.16)' : '#243044'
        );
        ctx.fillStyle = isEvangelionMode ? '#f08724' : '#9baac1';
        ctx.fillText(fmt(hi - (range * j) / 5), w + 5, ty + 4);
      }

      // Real OHLCV candles & volume histogram
      rawSeries.forEach((c, j) => {
        const upCol = isEvangelionMode ? '#5ee39b' : '#42dfb1';
        const downCol = isEvangelionMode ? '#e31c18' : '#ff768c';
        const col = c.close >= c.open ? upCol : downCol;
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
    [candles, historySource, isEvangelionMode, isLine, selectedAsset, showMa, showVol, timeframe]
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
    { label: 'Comparar', icon: BarChart2, action: () => openModal('compare'), tint: 'bg-sky-400/12 text-sky-400' },
    { label: 'Alerta', icon: Bell, action: () => openModal('alert'), tint: 'bg-amber-400/12 text-amber-400' },
    { label: 'Calcular', icon: Calculator, action: () => openModal('simulate'), tint: 'bg-indigo-400/12 text-indigo-400' },
    { label: 'Agente', icon: Sparkles, action: openAgent, tint: 'bg-violet-400/15 text-violet-300' },
    { label: 'Órdenes', icon: ListOrdered, action: () => goTab(1), tint: 'bg-cyan-400/12 text-cyan-400' },
    { label: 'Historial', icon: History, action: () => goTab(3), tint: 'bg-slate-400/12 text-slate-300' },
    { label: 'Cartera', icon: Briefcase, action: () => goTab(0), tint: 'bg-emerald-400/12 text-emerald-400' },
    { label: 'Fondos', icon: Plus, action: () => openModal('fund'), tint: 'bg-emerald-400/15 text-emerald-300' },
  ];

  const isUp = selectedAsset.change24h >= 0;

  if (isPanelMinimized('chart')) return null;

  if (isEvangelionMode) {
    return (
      <section
        id="center"
        className={`terminal-center eu-card flex flex-col min-w-0 ${
          isWide ? 'fixed inset-[10px] z-20 overflow-auto' : ''
        }`}
      >
        <div className="eu-card-head px-3 py-1.5 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="text-[10px] px-1.5 py-0.5 bg-[#f08724] text-[#060405] font-bold">S-02</span>
            <h3 className="eu-telop text-[15px] font-bold text-[#f08724] m-0">
              {selectedAsset.symbol} / {selectedAsset.currency} · 基準波形
            </h3>
            <EvaBadge tone={isUp ? 'mint' : 'alert'}>{fmtPct(selectedAsset.change24h)}</EvaBadge>
          </div>
          <div className="flex items-center gap-2">
            <b className="eu-telop text-[18px] text-[#f08724]">
              {money(selectedAsset.price, selectedAsset.currency)}
            </b>
            <PanelMinimizeToggle
              minimized={false}
              onToggle={() => minimizePanel('chart', `Scope ${selectedAsset.symbol}`)}
            />
          </div>
        </div>
        <div className="p-3">
          <div className="flex flex-wrap items-center gap-2 mb-2">
            <div className="flex gap-1">
              {TIMEFRAMES.map((tf) => (
                <EvaButton
                  key={tf}
                  variant={timeframe === tf ? 'primary' : 'secondary'}
                  onClick={() => setTimeframe(tf)}
                >
                  {tf}
                </EvaButton>
              ))}
            </div>
            <div className="flex-1" />
            <EvaSwitch checked={isLine} onChange={setIsLine} label="LÍNEA" />
            <EvaSwitch checked={showMa} onChange={setShowMa} label="MA12" />
            <EvaSwitch checked={showVol} onChange={setShowVol} label="VOL" />
            <EvaButton onClick={() => setIsWide((p) => !p)}>{isWide ? 'REDUCIR' : 'AMPLIAR'}</EvaButton>
          </div>
          <small className="block h-[20px] text-[11px] text-[#f08724] tabular-nums whitespace-pre overflow-hidden text-ellipsis">
            {hintText}
          </small>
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
          <div className="grid grid-cols-4 gap-1.5 mt-2">
            {tools.map(({ label, action }) => (
              <EvaButton key={label} onClick={action} className="py-1.5 text-center">
                {label}
              </EvaButton>
            ))}
          </div>
        </div>
      </section>
    );
  }

  return (
    <SpotlightCard
      id="center"
      spotlightColor={isUp ? 'rgba(52, 211, 153, 0.08)' : 'rgba(251, 113, 133, 0.08)'}
      className={`terminal-center p-[15px] min-w-0 !rounded-[20px] !border-white/20 ${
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

      <hr className="macos-divider my-[14px]" />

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

      {/* 8 Quick Tools (Magnet Buttons) */}
      <div className="grid grid-cols-4 gap-1.5 mt-1.5">
        {tools.map(({ label, icon, action, tint }) => (
          <MagnetToolButton
            key={label}
            icon={icon}
            label={label}
            onClick={action}
            tintClass={tint}
          />
        ))}
      </div>
    </SpotlightCard>
  );
}
