import { useCallback, useEffect, useMemo, useState } from 'react';
import { computeIndicatorSuite, evaluateStrategy, type BotStrategyId } from './indicators';
import type { Asset, CandlePoint, Timeframe } from '@/types/market';

type Mode = 'manual' | 'agent' | 'auto';
type Side = 'COMPRA' | 'VENTA';
type Config = { qty: number; sl: number; tp: number; fee: number; capital: number };
type Fill = { time: number; side: Side; qty: number; price: number; reason: string; fee: number; pnl?: number };
type Ledger = { cash: number; entry?: Fill; fills: Fill[] };

function fill(book: Ledger, side: Side, price: number, time: number, reason: string, cfg: Config): Ledger {
  if (!(price > 0) || (side === 'COMPRA') === !!book.entry) return book;
  const qty = book.entry?.qty ?? cfg.qty;
  const gross = price * qty;
  const fee = gross * cfg.fee / 100;
  const trade: Fill = {time, side, qty, price, reason, fee};
  if (book.entry) {
    trade.pnl = gross - fee - book.entry.price * qty - book.entry.fee;
    return {cash: book.cash + gross - fee, fills: [trade, ...book.fills]};
  }
  if (gross + fee > book.cash) return book;
  return {cash: book.cash - gross - fee, entry: trade, fills: [trade, ...book.fills]};
}

function decision(book: Ledger, price: number, cfg: Config, signal: ReturnType<typeof evaluateStrategy>) {
  if (book.entry) {
    if (cfg.sl > 0 && price <= book.entry.price * (1 - cfg.sl / 100)) return {side: 'VENTA' as const, reason: 'Stop loss'};
    if (price >= book.entry.price * (1 + cfg.tp / 100)) return {side: 'VENTA' as const, reason: 'Take profit'};
  }
  if (signal.action === 'NEUTRAL' || (signal.action === 'COMPRA') === !!book.entry) return;
  return {side: signal.action, reason: signal.reasons.join(' · ')};
}

function replay(bars: CandlePoint[], strategy: BotStrategyId, cfg: Config) {
  let book: Ledger = {cash: cfg.capital, fills: []};
  let peak = cfg.capital, drawdown = 0, equity = peak;
  // La señal sólo conoce la vela cerrada anterior. La ejecución usa la apertura siguiente.
  for (let i = 35; i < bars.length; i++) {
    const past = bars.slice(0,i);
    const signal = evaluateStrategy(past, computeIndicatorSuite(past), strategy);
    const order = decision(book, bars[i-1].close, cfg, signal);
    if (order) book = fill(book, order.side, bars[i].open, bars[i].time, order.reason, cfg);
    equity = book.cash + (book.entry?.qty ?? 0) * bars[i].close;
    peak = Math.max(peak, equity);
    drawdown = Math.max(drawdown, 100 * (peak - equity) / peak);
  }
  const closed = book.fills.filter(t => t.pnl !== undefined);
  return { ...book, equity, drawdown, profit: equity - cfg.capital,
    fees: book.fills.reduce((sum,t) => sum + t.fee,0),
    win: closed.length ? 100 * closed.filter(t => t.pnl! > 0).length / closed.length : null,
    start: bars[35].time, end: bars[bars.length-1].time };
}

function useAssetSetting<T>(key: string, initial: T) {
  const [values, setValues] = useState<Record<string, T>>({});
  const update = (value: T) => setValues(prev => ({...prev, [key]: value}));
  return [values[key] ?? initial, update, values, setValues] as const;
}

const STRATEGIES: BotStrategyId[] = ['confluence', 'macd_dea', 'bollinger_reversion'];
const MODES: Mode[] = ['manual', 'agent', 'auto'];
const SETTING_KEYS = ['qty', 'sl', 'tp', 'fee', 'capital'] as const;
const MAX_FILLS = 200;
const MAX_ASSETS = 100;

type Settings = Record<typeof SETTING_KEYS[number], string>;
const isObj = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
const num = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

function cleanFill(v: unknown): Fill | undefined {
  if (!isObj(v) || !num(v.time) || !(v.side === 'COMPRA' || v.side === 'VENTA') ||
      !num(v.qty) || !num(v.price) || !num(v.fee) || typeof v.reason !== 'string') return;
  return {time: v.time, side: v.side, qty: v.qty, price: v.price, fee: v.fee,
    reason: v.reason.slice(0, 300), ...(num(v.pnl) ? {pnl: v.pnl} : {})};
}

function cleanBooks(raw: unknown): Record<string, Ledger> {
  const out: Record<string, Ledger> = {};
  if (!isObj(raw)) return out;
  for (const [key, value] of Object.entries(raw).slice(0, MAX_ASSETS)) {
    if (!isObj(value) || !num(value.cash) || !Array.isArray(value.fills)) continue;
    const entry = cleanFill(value.entry);
    out[key] = {cash: value.cash, ...(entry ? {entry} : {}),
      fills: value.fills.slice(0, MAX_FILLS).flatMap(f => cleanFill(f) ?? [])};
  }
  return out;
}

function cleanMap<T>(raw: unknown, ok: (v: unknown) => v is T): Record<string, T> {
  const out: Record<string, T> = {};
  if (isObj(raw)) for (const [k, v] of Object.entries(raw).slice(0, MAX_ASSETS)) if (ok(v)) out[k] = v;
  return out;
}

const isStrategy = (v: unknown): v is BotStrategyId => STRATEGIES.includes(v as BotStrategyId);
const isBool = (v: unknown): v is boolean => typeof v === 'boolean';
const isSettings = (v: unknown): v is Settings =>
  isObj(v) && SETTING_KEYS.every(k => typeof v[k] === 'string' && (v[k] as string).length <= 20);

export function usePaper(
  asset: Asset | undefined, bars: CandlePoint[], timeframe: Timeframe, live: boolean,
  onNotice?: (text: string) => void,
) {
  const key = JSON.stringify([asset?.symbol, asset?.category, asset?.currency]);
  const [strategy,setStrategy,strategies,setStrategies] = useAssetSetting<BotStrategyId>(key, 'confluence');
  const [noticesEnabled,setNoticesEnabled,noticeMap,setNoticeMap] = useAssetSetting(key, false);
  const [mode,setMode] = useState<Mode>('manual');
  const [settings,setSettings,settingsMap,setSettingsMap] = useAssetSetting<Settings>(key, {qty: '1', sl: '2.5', tp: '5', fee: '0', capital: '100000'});
  const cfg = useMemo(() => ({qty:+settings.qty, sl:+settings.sl, tp:+settings.tp, fee:+settings.fee, capital:+settings.capital}),[settings]);
  const valid = Object.values(settings).every(v => v !== '' && Number.isFinite(+v)) &&
    Number.isSafeInteger(cfg.qty) && cfg.qty > 0 && cfg.sl >= 0 && cfg.sl < 100 &&
    cfg.tp > 0 && cfg.fee >= 0 && cfg.fee < 100 && cfg.capital > 0;
  const [books,setBooks] = useState<Record<string, Ledger>>({});
  const [armed,setArmed] = useState('');
  const [report,setReport] = useState<ReturnType<typeof replay>>();
  const runKey = JSON.stringify([key,timeframe,strategy,settings,mode]);
  const running = live && armed === runKey && valid;
  const book = books[key] ?? {cash: cfg.capital, fills: []};
  const signal = useMemo(() => evaluateStrategy(bars,computeIndicatorSuite(bars),strategy),[bars,strategy]);
  const price = asset?.price ?? 0;
  const proposal = valid && price > 0 ? decision(book,price,cfg,signal) : undefined;
  const canBuy = valid && !book.entry && price > 0 && price * cfg.qty * (1 + cfg.fee/100) <= book.cash;
  const canSell = valid && !!book.entry && price > 0;
  const ready = !!proposal && (proposal.side === 'COMPRA' ? canBuy : canSell);
  const [last,setLast] = useState('');
  // Estado que se guarda en la cuenta del usuario: estrategia por activo y libros simulados.
  const persisted = useMemo(() => ({
    strategy: {mode, strategies, notices: noticeMap, settings: settingsMap},
    bot: {books: Object.fromEntries(Object.entries(books).map(([k, b]) => [k, {...b, fills: b.fills.slice(0, MAX_FILLS)}]))},
  }), [mode, strategies, noticeMap, settingsMap, books]);
  const hydrate = useCallback((state: {strategy?: unknown; bot?: unknown}) => {
    if (isObj(state.strategy)) {
      if (MODES.includes(state.strategy.mode as Mode)) setMode(state.strategy.mode as Mode);
      setStrategies(cleanMap(state.strategy.strategies, isStrategy));
      setNoticeMap(cleanMap(state.strategy.notices, isBool));
      setSettingsMap(cleanMap(state.strategy.settings, isSettings));
    }
    if (isObj(state.bot)) setBooks(cleanBooks(state.bot.books));
  }, [setStrategies, setNoticeMap, setSettingsMap]);
  const tick = key + ':' + asset?.timestamp;
  const execute = (side: Side, reason: string) => {
    if (!live || !asset || !(side === 'COMPRA' ? canBuy : canSell)) return;
    const next = fill(book,side,price,Date.now(),reason,cfg);
    if (next === book) return;
    setBooks(prev => ({...prev,[key]:next}));
    if (noticesEnabled) {
      onNotice?.(`Simulación · ${side} de ${next.fills[0].qty} ${asset.symbol} a ${price} ${asset.currency} · ${reason}`);
    }
    setLast(tick);
  };
  useEffect(() => {
    setArmed('');
    setReport(undefined);
  }, [runKey,live]);
  useEffect(() => {
    if (mode === 'auto' && running && ready && proposal && last !== tick) {
      execute(proposal.side, proposal.reason);
    }
  });
  return { persisted, hydrate, mode, setMode, strategy, setStrategy, noticesEnabled, setNoticesEnabled, cfg, settings, setSettings, book, valid,
    live, running, toggle: () => setArmed(running ? '' : runKey), signal, proposal, ready,
    canBuy, canSell, execute, report, replay: () => {
      if (valid && bars.length > 35) setReport(replay(bars,strategy,cfg));
    }, reset: () => {
      setArmed(''); setReport(undefined);
      setBooks(prev => {const next = {...prev}; delete next[key]; return next;});
    }};
}
