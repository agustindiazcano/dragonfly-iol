'use client';

import React, { useMemo, useState } from 'react';
import { ArrowUpDown, Search, X } from 'lucide-react';
import { EvaBadge, EvaCard, EvaSwitch } from '@/components/evangelion/EvaUI';
import { CATEGORIES } from '@/data/assets';
import { useTerminal } from '@/context/TerminalContext';
import { AssetAvatar } from '@/components/terminal/AssetAvatar';
import { MacToggle, PanelMinimizeToggle } from '@/components/terminal/MacToggle';
import { SpotlightCard } from '@/components/terminal/SpotlightCard';
import { fmt, fmtPct } from '@/lib/format';
import type { AssetCategory, SortMode } from '@/types/market';

const SORT_LABELS: Record<SortMode, string> = {
  0: 'Ordenar',
  1: 'Var. 24h',
  2: 'A–Z',
};

export function Watchlist() {
  const {
    assets,
    selectedAssetIndex,
    selectAsset,
    positionsBySymbol,
    minimizePanel,
    isPanelMinimized,
    isEvangelionMode,
  } = useTerminal();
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

  if (isEvangelionMode) {
    return (
      <EvaCard
        id="watch"
        title="Seguimiento"
        kanji="監視対象"
        code="W-01"
        headerRight={
          <button
            type="button"
            onClick={cycleSort}
            className="eu-btn px-2 py-0.5 text-[10px]"
          >
            {SORT_LABELS[sortMode]}
          </button>
        }
      >
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="FILTRAR OBJETIVO..."
          className="w-full bg-[#060405] border border-[#f08724]/45 px-2.5 py-1.5 text-[12px] text-[#f4e8dc] placeholder:text-[#f4e8dc]/35 focus:outline-none focus:border-[#f08724]"
        />
        <div className="flex flex-wrap gap-1 my-2">
          {CATEGORIES.map((cat) => (
            <button
              key={cat}
              type="button"
              onClick={() => setCategory(cat)}
              data-variant={category === cat ? 'primary' : 'secondary'}
              className="eu-btn flex-1 px-1.5 py-1 text-[10.5px]"
            >
              {cat}
            </button>
          ))}
        </div>
        <div className="flex items-center justify-between mb-2">
          <EvaSwitch checked={onlyHoldings} onChange={setOnlyHoldings} label="EN CARTERA" />
          <span className="text-[10.5px] text-[#f08724]">{filteredIndices.length} UNITS</span>
        </div>
        <div className="max-h-[480px] overflow-y-auto space-y-1">
          {filteredIndices.map((idx) => {
            const asset = assets[idx];
            const isSelected = idx === selectedAssetIndex;
            const isUp = asset.change24h >= 0;
            return (
              <button
                key={asset.symbol}
                type="button"
                onClick={() => handleSelect(idx)}
                className={`flex w-full items-center justify-between px-2 py-2 border text-left cursor-pointer ${
                  isSelected
                    ? 'border-[#f08724] bg-[#f08724]/15'
                    : 'border-[#f08724]/20 bg-[#060405] hover:border-[#f08724]/60'
                }`}
              >
                <div>
                  <b className="text-[#f08724] text-[13px]">{asset.symbol}</b>
                  <small className="block text-[10px] text-[#f4e8dc]/55">
                    {asset.name} · {asset.currency}
                  </small>
                </div>
                <div className="text-right">
                  <div className="text-[12.5px] text-[#f4e8dc]">
                    {asset.currency === 'ARS' ? `$ ${fmt(asset.price)}` : fmt(asset.price)}
                  </div>
                  <EvaBadge tone={isUp ? 'mint' : 'alert'}>{fmtPct(asset.change24h)}</EvaBadge>
                </div>
              </button>
            );
          })}
        </div>
      </EvaCard>
    );
  }

  return (
    <SpotlightCard id="watch" className="p-[15px] min-w-0">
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

      <div className="macos-inset flex items-center px-2.5 gap-2">
        <Search className="w-3.5 h-3.5 text-white/40 shrink-0" />
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Buscar símbolo o nombre"
          className="w-full min-w-0 bg-transparent py-2 text-white/90 placeholder:text-white/40 focus:outline-none"
        />
        {query && (
          <button
            type="button"
            onClick={() => setQuery('')}
            aria-label="Limpiar búsqueda"
            className="p-0.5 rounded-full hover:bg-white/10 text-white/50 hover:text-white cursor-pointer"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        )}
      </div>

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

            const strokeCol = isUp ? '#34d399' : '#fb7185';
            const areaPoints = `0,32 ${points} 62,32`;

            return (
              <button
                key={asset.symbol}
                type="button"
                onClick={() => handleSelect(idx)}
                className={`relative flex w-full items-center text-left gap-2.5 px-2.5 py-2.5 rounded-[10px] border transition cursor-pointer ${
                  isSelected
                    ? 'bg-white/[0.11] border-white/20 shadow-[inset_0_1px_0_rgba(255,255,255,0.18)]'
                    : 'bg-transparent border-transparent hover:bg-white/[0.05]'
                }`}
              >
                {isSelected && (
                  <span className="absolute left-0 top-2 bottom-2 w-[3px] rounded-r-full bg-[#38bdf8] shadow-[0_0_8px_#38bdf8]" />
                )}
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
                  <defs>
                    <linearGradient id={`sg-${asset.symbol}`} x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor={strokeCol} stopOpacity="0.32" />
                      <stop offset="100%" stopColor={strokeCol} stopOpacity="0" />
                    </linearGradient>
                  </defs>
                  <polygon fill={`url(#sg-${asset.symbol})`} points={areaPoints} />
                  <polyline
                    fill="none"
                    stroke={strokeCol}
                    strokeWidth="1.8"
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
                    className={`inline-block mt-0.5 px-1.5 py-0.2 rounded text-[11px] font-semibold ${
                      isUp ? 'tremor-badge-up' : 'tremor-badge-down'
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
    </SpotlightCard>
  );
}
