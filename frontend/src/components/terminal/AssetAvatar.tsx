'use client';

import React, { useState } from 'react';
import { assetPath } from '@/lib/format';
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
  size?: 'sm' | 'md' | 'lg';
}

export function AssetAvatar({ asset, size = 'md' }: AssetAvatarProps) {
  const [failed, setFailed] = useState(false);
  const hasLogo = LOGO_FILES.has(asset.symbol) && !failed;
  const dim =
    size === 'sm'
      ? 'w-5 h-5 rounded-[6px] text-[10px]'
      : size === 'lg'
      ? 'w-10 h-10 rounded-[12px] text-[16px]'
      : 'w-8 h-8 rounded-[9px] text-[13px]';

  if (hasLogo) {
    return (
      <span
        className={`${dim} overflow-hidden shrink-0 bg-white/95 border border-white/30 shadow-[0_4px_12px_rgba(0,0,0,0.38),inset_0_1px_0_rgba(255,255,255,0.65)] grid place-items-center`}
      >
        <img
          src={assetPath(`/logos/${asset.symbol}.png`)}
          alt={asset.name}
          onError={() => setFailed(true)}
          className="w-full h-full object-contain p-[3px]"
        />
      </span>
    );
  }

  return (
    <span
      className={`${dim} grid place-items-center font-bold text-white shrink-0 border border-white/25 shadow-[0_4px_12px_rgba(0,0,0,0.38),inset_0_1px_0_rgba(255,255,255,0.3)]`}
      style={{ backgroundColor: asset.color }}
    >
      {asset.badge}
    </span>
  );
}
