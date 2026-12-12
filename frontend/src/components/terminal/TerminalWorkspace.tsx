'use client';

import React from 'react';
import { useTerminal } from '@/context/TerminalContext';
import { ChartPanel } from '@/components/terminal/ChartPanel';
import { OrderBook } from '@/components/terminal/OrderBook';
import { OrderTicket } from '@/components/terminal/OrderTicket';
import { PortfolioLedger } from '@/components/terminal/PortfolioLedger';
import { TradingSystemView } from '@/components/terminal/TradingSystemView';
import { Watchlist } from '@/components/terminal/Watchlist';

export function TerminalWorkspace() {
  const { activeView } = useTerminal();

  if (activeView === 'trading-system') {
    return <TradingSystemView />;
  }

  return (
    <main className="terminal-grid">
      <Watchlist />
      <ChartPanel />
      <OrderTicket />
      <PortfolioLedger />
      <OrderBook />
    </main>
  );
}
