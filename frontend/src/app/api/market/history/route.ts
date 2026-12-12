import { NextRequest, NextResponse } from 'next/server';
import { getAssetHistory } from '@/lib/marketFeed';
import type { AssetCategory, Timeframe } from '@/types/market';

export const dynamic = 'force-dynamic';

const VALID_CATEGORIES = new Set<AssetCategory>(['Merval', 'Bolsa USA', 'ETF', 'Opciones']);
const VALID_TIMEFRAMES = new Set<Timeframe>(['5m', '15m', '1h', '4h', '1D']);

export async function GET(req: NextRequest) {
  const { searchParams } = req.nextUrl;
  const symbol = (searchParams.get('symbol') ?? 'GGAL').trim().toUpperCase();
  const rawCategory = (searchParams.get('category') ?? 'Merval') as AssetCategory;
  const rawTimeframe = (searchParams.get('timeframe') ?? '1h') as Timeframe;

  const category: AssetCategory = VALID_CATEGORIES.has(rawCategory) ? rawCategory : 'Merval';
  const timeframe: Timeframe = VALID_TIMEFRAMES.has(rawTimeframe) ? rawTimeframe : '1h';

  const result = await getAssetHistory(symbol, category, timeframe);
  return NextResponse.json(result, {
    headers: {
      'Cache-Control': 'no-store, max-age=0',
    },
  });
}
