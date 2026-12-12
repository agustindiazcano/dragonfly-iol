'use client';

import React, { useState } from 'react';
import type { Asset } from '@/types/market';

const LOGO_FILES = new Set([
  'NVDA',
  'AAPL',
  'MSFT',
  'MELI',
  'SPY',
  'QQQ',
  'DIA',
  'GGAL',
  'YPFD',
  'PAMP',
  'BMA',
]);

interface AssetAvatarProps {
  asset: Asset;
  size?: 'sm' | 'md';
}

export function AssetAvatar({ asset, size = 'md' }: AssetAvatarProps) {
  const [failed, setFailed] = useState(false);
  const hasLogo = LOGO_FILES.has(asset.symbol) && !failed;
  const dim = size === 'sm' ? 'w-5 h-5 text-[10px]' : 'w-[30px] h-[30px] text-[13px]';

  if (hasLogo) {
    return (
      <span
        className={`${dim} rounded-full overflow-hidden shrink-0 bg-white/95 border border-white/25 shadow-[0_2px_8px_rgba(0,0,0,0.35)] grid place-items-center`}
      >
        <img
          src={`/logos/${asset.symbol}.png`}
          alt={asset.name}
          onError={() => setFailed(true)}
          className="w-full h-full object-contain p-[2px]"
        />
      </span>
    );
  }

  return (
    <span
      className={`${dim} grid place-items-center rounded-full font-bold text-white shrink-0 border border-white/25 shadow-[0_2px_8px_rgba(0,0,0,0.35)]`}
      style={{ backgroundColor: asset.color }}
    >
      {asset.badge}
    </span>
  );
}
