'use client';

import React from 'react';
import { TrendingDown, TrendingUp } from 'lucide-react';
import { useTerminal } from '@/context/TerminalContext';
import { AssetAvatar } from '@/components/terminal/AssetAvatar';
import { fmt, fmtPct } from '@/lib/format';

function MiniTrendChart({ isUp, sparkline }: { isUp: boolean; sparkline?: number[] }) {
  const color = isUp ? '#42dfb1' : '#ff768c';
  const pts =
    sparkline && sparkline.length > 2
      ? sparkline.slice(-14)
      : isUp
      ? [10, 11, 10.5, 12, 13, 12.6, 14, 15.5]
      : [15, 14, 14.4, 13, 12.2, 12.8, 11, 9.5];

  const min = Math.min(...pts);
  const max = Math.max(...pts);
  const range = max - min || 1;
  const stepX = 36 / Math.max(1, pts.length - 1);
  const pointsAttr = pts
    .map((v, i) => `${(i * stepX).toFixed(1)},${(15 - (12 * (v - min)) / range).toFixed(1)}`)
    .join(' ');

  return (
    <svg viewBox="0 0 36 18" className="w-9 h-[18px] shrink-0" aria-hidden="true">
      <polyline
        fill="none"
        stroke={color}
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
        points={pointsAttr}
      />
    </svg>
  );
}

export function TickerTape() {
  const { assets, selectAsset, isEvangelionMode } = useTerminal();

  const renderTrack = (prefix: string) =>
    assets.map((asset, idx) => {
      const isUp = asset.change24h >= 0;
      if (isEvangelionMode) {
        return (
          <button
            key={`${prefix}-${asset.symbol}`}
            type="button"
            onClick={() => selectAsset(idx)}
            className="inline-flex items-center gap-2 px-3 py-1 border border-[#f08724]/40 bg-[#0b0607] hover:border-[#f08724] cursor-pointer shrink-0 mr-2 text-[12px]"
          >
            <span className="font-bold text-[#f08724]">{asset.symbol}</span>
            <span className="text-[#f4e8dc]">
              {asset.currency === 'ARS' ? `$ ${fmt(asset.price)}` : `US$ ${fmt(asset.price)}`}
            </span>
            <span className={isUp ? 'text-[#5ee39b]' : 'text-[#e31c18] font-bold'}>
              {fmtPct(asset.change24h)}
            </span>
          </button>
        );
      }
      return (
        <button
          key={`${prefix}-${asset.symbol}`}
          type="button"
          onClick={() => selectAsset(idx)}
          className="inline-flex items-center gap-2.5 px-4 py-1.5 rounded-full bg-white/[0.04] border border-white/[0.08] hover:bg-white/[0.10] hover:border-white/20 transition-colors cursor-pointer shrink-0 mr-3"
        >
          <AssetAvatar asset={asset} size="sm" />
          <span className="font-semibold text-white/95 text-[12.5px]">{asset.symbol}</span>
          <span className="tabular-nums text-white/80 text-[12.5px]">
            {asset.currency === 'ARS' ? `$ ${fmt(asset.price)}` : `US$ ${fmt(asset.price)}`}
          </span>
          <MiniTrendChart isUp={isUp} sparkline={asset.sparkline} />
          <span
            className={`inline-flex items-center gap-0.5 tabular-nums text-[12px] font-medium ${
              isUp ? 'text-[#42dfb1]' : 'text-[#ff768c]'
            }`}
          >
            {isUp ? <TrendingUp className="w-3 h-3" /> : <TrendingDown className="w-3 h-3" />}
            {fmtPct(asset.change24h)}
          </span>
        </button>
      );
    });

  return (
    <nav
      aria-label="Cotizaciones en vivo"
      className="ticker-marquee-wrap overflow-hidden py-2.5 px-2 select-none"
    >
      <div className="ticker-marquee-track">
        <div className="flex items-center">{renderTrack('a')}</div>
        <div className="flex items-center" aria-hidden="true">
          {renderTrack('b')}
        </div>
      </div>
    </nav>
  );
}
