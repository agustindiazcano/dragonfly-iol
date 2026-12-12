'use client';

import React, { useMemo, useState } from 'react';
import { ArrowUpDown } from 'lucide-react';
import { CATEGORIES } from '@/data/assets';
import { useTerminal } from '@/context/TerminalContext';
import { AssetAvatar } from '@/components/terminal/AssetAvatar';
import { MacToggle, PanelMinimizeToggle } from '@/components/terminal/MacToggle';
import { fmt, fmtPct } from '@/lib/format';
import type { AssetCategory, SortMode } from '@/types/market';

const SORT_LABELS: Record<SortMode, string> = {
  0: 'Ordenar',
  1: 'Var. 24h',
  2: 'A–Z',
};

export function Watchlist() {
  const { assets, selectedAssetIndex, selectAsset, positionsBySymbol, minimizePanel, isPanelMinimized } = useTerminal();
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState<'Todos' | AssetCategory>('Todos');
  const [sortMode, setSortMode] = useState<SortMode>(0);
  const [onlyHoldings, setOnlyHoldings] = useState<boolean>(false);

  const cycleSort = () => {
    setSortMode((prev) => ((prev + 1) % 3) as SortMode);
  };

  const filteredIndices = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = assets
      .map((_, idx) => idx)
      .filter((idx) => {
        const asset = assets[idx];
        const matchesCat = category === 'Todos' || asset.category === category;
        const matchesQuery =
          !q || `${asset.symbol} ${asset.name}`.toLowerCase().includes(q);
        const matchesHolding = !onlyHoldings || (positionsBySymbol[asset.symbol] ?? 0) > 0;
        return matchesCat && matchesQuery && matchesHolding;
      });

    if (sortMode === 1) {
      list.sort((a, b) => assets[b].change24h - assets[a].change24h);
    } else if (sortMode === 2) {
      list.sort((a, b) => assets[a].symbol.localeCompare(assets[b].symbol));
    }
    return list;
  }, [assets, category, onlyHoldings, positionsBySymbol, query, sortMode]);

  const handleSelect = (idx: number) => {
    selectAsset(idx);
    if (window.innerWidth <= 1050) {
      document.getElementById('center')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  };

  if (isPanelMinimized('watchlist')) return null;

  return (
    <section id="watch" className="macos-glass p-[15px] min-w-0">
      <div className="flex items-center gap-2 mb-3.5">
        <h3 className="text-[16px] font-semibold tracking-[-0.015em] m-0">Seguimiento</h3>
        <div className="flex-1" />
        <button
          type="button"
          onClick={cycleSort}
          title="Cambiar ordenamiento"
          className="macos-btn inline-flex items-center gap-1.5 px-2.5 py-1.5 text-[12.5px] cursor-pointer"
        >
          <ArrowUpDown className="w-3.5 h-3.5" />
          <span>{SORT_LABELS[sortMode]}</span>
        </button>
        <PanelMinimizeToggle
          minimized={false}
          onToggle={() => minimizePanel('watchlist', 'Seguimiento')}
        />
      </div>

      <input
        type="text"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Buscar símbolo o nombre"
        className="w-full min-w-0 macos-inset px-3 py-2 text-white/90 placeholder:text-white/40"
      />

      <div className="macos-segmented my-[11px] flex-wrap">
        {CATEGORIES.map((cat) => {
          const active = category === cat;
          return (
            <button
              key={cat}
              type="button"
              onClick={() => setCategory(cat)}
              className={`macos-seg-btn text-[11.5px] ${active ? 'active' : ''}`}
            >
              {cat}
            </button>
          );
        })}
      </div>

      <div className="flex items-center justify-between gap-2 mb-2.5 px-0.5">
        <MacToggle
          checked={onlyHoldings}
          onChange={setOnlyHoldings}
          label="Solo en cartera"
          accentColor="#0A84FF"
        />
        <small className="text-[11px] text-white/45 tabular-nums">
          {filteredIndices.length} activos
        </small>
      </div>

      <div className="max-h-[235px] sm:max-h-[510px] overflow-y-auto space-y-1 pr-0.5">
        {filteredIndices.length === 0 ? (
          <div className="text-white/50 text-[13px] py-4 text-center">Sin coincidencias</div>
        ) : (
          filteredIndices.map((idx) => {
            const asset = assets[idx];
            const isSelected = idx === selectedAssetIndex;
            const isUp = asset.change24h >= 0;

            const spark =
              asset.sparkline && asset.sparkline.length > 2
                ? asset.sparkline
                : isUp
                ? [10, 10.6, 10.3, 11.2, 11.9, 11.6, 12.6, 13.4]
                : [13.4, 12.8, 13.1, 12.2, 11.5, 11.8, 10.7, 10];
            const min = Math.min(...spark);
            const max = Math.max(...spark);
            const range = max - min || 1;
            const stepX = 62 / Math.max(1, spark.length - 1);
            const points = spark
              .map(
                (val, i) =>
                  `${(i * stepX).toFixed(1)},${(29 - (26 * (val - min)) / range).toFixed(2)}`
              )
              .join(' ');

            return (
              <button
                key={asset.symbol}
                type="button"
                onClick={() => handleSelect(idx)}
                className={`flex w-full items-center text-left gap-2.5 px-2 py-2.5 rounded-[10px] border transition cursor-pointer ${
                  isSelected
                    ? 'bg-white/[0.14] border-white/25 shadow-[inset_0_1px_0_rgba(255,255,255,0.20)]'
                    : 'bg-transparent border-transparent hover:bg-white/[0.06]'
                }`}
              >
                <AssetAvatar asset={asset} size="md" />
                <span className="min-w-0 flex-1">
                  <b className="block font-semibold text-white/95 leading-tight truncate">
                    {asset.symbol}
                  </b>
                  <small className="block text-[11px] text-white/55 truncate">
                    {asset.name} · {asset.currency}
                  </small>
                </span>
                <svg viewBox="0 0 64 32" className="w-[20%] shrink-0" aria-hidden="true">
                  <polyline
                    fill="none"
                    stroke={isUp ? '#42dfb1' : '#ff768c'}
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    points={points}
                  />
                </svg>
                <span className="text-right ml-auto tabular-nums shrink-0">
                  <span className="block text-white/95 font-medium">
                    {asset.currency === 'ARS' ? `$ ${fmt(asset.price)}` : fmt(asset.price)}
                  </span>
                  <small
                    className={`block text-[11.5px] font-medium ${
                      isUp ? 'text-[#42dfb1]' : 'text-[#ff768c]'
                    }`}
                  >
                    {fmtPct(asset.change24h)}
                  </small>
                </span>
              </button>
            );
          })
        )}
      </div>
    </section>
  );
}
