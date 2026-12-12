import { NextResponse } from 'next/server';
import { getLiveMarketSnapshot } from '@/lib/marketFeed';

export const dynamic = 'force-dynamic';

export async function GET() {
  const snapshot = await getLiveMarketSnapshot();
  return NextResponse.json(snapshot, {
    headers: {
      'Cache-Control': 'no-store, max-age=0',
    },
  });
}
