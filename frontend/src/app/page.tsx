import { BentoSummary } from '@/components/terminal/BentoSummary';
import { ChartPanel } from '@/components/terminal/ChartPanel';
import { OrderBook } from '@/components/terminal/OrderBook';
import { OrderTicket } from '@/components/terminal/OrderTicket';
import { PortfolioLedger } from '@/components/terminal/PortfolioLedger';
import { Watchlist } from '@/components/terminal/Watchlist';

export default function HomePage() {
  return (
    <>
      <BentoSummary />
      <main className="terminal-grid">
        <Watchlist />
        <ChartPanel />
        <OrderTicket />
        <PortfolioLedger />
        <OrderBook />
      </main>
    </>
  );
}
