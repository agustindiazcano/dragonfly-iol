"""Backtest intradiario de solo lectura. Cada rueda termina en efectivo."""

from datetime import UTC, date, datetime, time, timedelta
from math import fsum

from app.backtest.metrics import build_backtest_report
from app.backtest.runner import InsufficientHistory, Session, _daily_signal
from app.backtest.session import (
    build_session_bounds,
    evaluate_session,
    resolve_market_schedule,
)
from app.backtest.universe import resolve_universe
from app.db import get_connection
from app.execution import dsl, risk
from app.quant.score import ScoreRuleConfig
from app.schemas.contracts import (
    BacktestConfig,
    BacktestReport,
    BacktestTrade,
    EquityPoint,
    IndicatorSnapshot,
)
from psycopg import Connection
from psycopg.rows import dict_row


def _validate(config: BacktestConfig) -> None:
    if config.timeframe not in ("5m", "15m") or not config.daytrading_enabled:
        raise ValueError("Usá 5m o 15m con daytrading_enabled=true.")
    if config.end_date >= datetime.now(UTC).date():
        raise ValueError("El último día debe estar cerrado en UTC.")
    if config.commission_bps + config.slippage_bps >= 20_000:
        raise ValueError("El costo por tramo debe ser menor al 100 %.")
    if config.sizing_method != "FIXED":
        raise ValueError("Intradía requiere FIXED.")
    if config.mode == "CUSTOM_DSL":
        if not config.custom_strategy or config.symbols != [
            config.custom_strategy.symbol
        ]:
            raise ValueError("CUSTOM_DSL requiere el símbolo de la estrategia.")
        dsl.validate_strategy_dsl(config.custom_strategy)
    elif config.mode != "WEIGHTED_SCORE" or config.custom_strategy:
        raise ValueError("Intradía admite WEIGHTED_SCORE o CUSTOM_DSL.")
    elif config.exit_threshold >= config.entry_threshold:
        raise ValueError("exit_threshold debe ser menor que entry_threshold.")


def _market(conn: Connection, config: BacktestConfig) -> str:
    requested = getattr(config, "market", None)
    if isinstance(config.symbols, str):
        if not requested:
            raise ValueError("Indicá market para TOP_10_VOLUME.")
        return requested
    if len(config.symbols) > 20 or len(set(config.symbols)) != len(config.symbols):
        raise ValueError("Indicá hasta 20 símbolos sin repetir.")
    rows = conn.execute(
        "SELECT market FROM assets WHERE symbol = ANY(%s)", (config.symbols,)
    ).fetchall()
    if len(rows) != len(config.symbols):
        raise InsufficientHistory("Faltan símbolos en assets.")
    markets = {row[0] for row in rows}
    if len(markets) != 1 or (requested and requested not in markets):
        raise ValueError(
            "Todos los símbolos deben pertenecer al mismo mercado indicado."
        )
    return markets.pop()


def _calendar(conn: Connection, config: BacktestConfig, market: str) -> list[date]:
    # Las sesiones regulares de los mercados soportados no cruzan medianoche UTC.
    start = datetime.combine(config.start_date, time.min, UTC)
    end = datetime.combine(config.end_date + timedelta(days=1), time.min, UTC)
    symbols = config.symbols if isinstance(config.symbols, list) else None
    rows = conn.execute(
        """SELECT DISTINCT (c.timestamp AT TIME ZONE 'UTC')::date AS day
           FROM ohlcv_candles c JOIN assets a USING (symbol)
           WHERE a.market = %s AND c.timeframe = %s AND c.timestamp >= %s AND c.timestamp < %s
             AND (%s::text[] IS NULL OR c.symbol = ANY(%s::text[]))
           ORDER BY day""",
        (market, config.timeframe, start, end, symbols, symbols),
    ).fetchall()
    if not rows:
        raise InsufficientHistory("No hay ruedas intradiarias en el período.")
    return [row[0] for row in rows]


def _load(
    conn: Connection,
    config: BacktestConfig,
    market: str,
    symbols: list[str],
    opening: datetime,
    cutoff: datetime,
    step: timedelta,
) -> dict[str, list[Session]]:
    series: dict[str, list[Session]] = {symbol: [] for symbol in symbols}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """SELECT c.symbol AS ticker, c.open, c.high, c.low, c.close, c.volume, s.*
               FROM ohlcv_candles c JOIN assets a USING (symbol)
               LEFT JOIN indicators_snapshot s USING (symbol, timeframe, timestamp)
               WHERE a.market = %s AND c.symbol = ANY(%s) AND c.timeframe = %s
                 AND c.timestamp >= %s AND c.timestamp < %s
               ORDER BY c.symbol,c.timestamp""",
            (market, symbols, config.timeframe, opening, cutoff),
        )
        for row in cur:
            symbol = row["ticker"]
            current = series[symbol]
            if row["timestamp"] != opening + len(current) * step:
                raise InsufficientHistory(
                    f"Falta vela o snapshot de {symbol} el {opening.date()}."
                )
            # La clave en SQL es la apertura. Tanto la señal como el riesgo observan el cierre.
            row["timestamp"] += step
            snapshot = IndicatorSnapshot.model_validate(row)
            bar = risk.OHLCBar(
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
                timestamp=snapshot.timestamp,
            )
            current.append(Session(bar, snapshot, float(row["volume"])))
    for symbol, candles in series.items():
        if not candles or candles[-1].snapshot.timestamp != cutoff:
            raise InsufficientHistory(
                f"Rueda incompleta para {symbol} el {opening.date()}."
            )
    return series


def _simulate(
    config: BacktestConfig,
    series: list[Session],
    capital: float,
    rank: int | None,
    opening: datetime,
    closing: datetime,
) -> tuple[list[float], list[BacktestTrade]]:
    symbol = series[0].snapshot.symbol
    gates = evaluate_session(
        bars=[x.bar for x in series],
        snapshots=[x.snapshot for x in series],
        session_open=opening,
        session_close=closing,
        rank=rank,
        commission_bps=config.commission_bps,
        slippage_bps=config.slippage_bps,
    )
    strategy = config.custom_strategy or ScoreRuleConfig.from_backtest_config(config)
    costs = risk.TradingCostModel.from_backtest_config(config)
    limits = risk.RiskConfig.from_backtest_config(
        config.model_copy(
            update={"trailing_stop_pct": config.custom_strategy.trailing_stop_pct}
        )
        if config.custom_strategy
        else config
    )
    position = None
    pending = "HOLD"
    usable = False
    trades = []
    equity = []
    for i, (item, gate) in enumerate(zip(series, gates, strict=True)):
        bar = item.bar
        opened = series[i - 1].snapshot.timestamp if i else opening
        trade = None
        if pending == "OPEN_LONG" and capital > 0:
            position = risk.open_position(
                bar.open,
                capital / (bar.open * (1 + costs.one_way_total_rate)),
                config=limits,
                cost_model=costs,
                symbol=symbol,
                entry_timestamp=opened,
            )
        if position is not None:
            if pending == "CLOSE":
                trade = risk.close_position(
                    position, exit_price=bar.open, exit_timestamp=opened
                )
            else:
                result = risk.evaluate_bar(position, bar, limits)
                position, trade = result.updated_state, result.trade
                if trade is None and gate.must_close_if_open:
                    trade = risk.close_position(
                        position,
                        exit_price=bar.close,
                        exit_timestamp=item.snapshot.timestamp,
                        exit_reason=risk.ExitReason.EOD_FLAT,
                    )
        if trade is not None:
            trades.append(
                BacktestTrade(
                    symbol=symbol,
                    entry_timestamp=trade.entry_timestamp,
                    exit_timestamp=trade.exit_timestamp,
                    quantity=trade.quantity,
                    entry_price=trade.effective_entry_price,
                    exit_price=trade.effective_exit_price,
                    commission=trade.commission,
                    net_pnl=trade.net_pnl,
                )
            )
            capital += trade.net_pnl
            position = None
        unrealized = 0.0
        if position is not None:
            unrealized = (
                bar.close - position.entry_price
            ) * position.quantity - position.entry_leg_cost.total_cost
        equity.append(capital + unrealized)
        if gate.must_close_if_open:
            break
        pending, valid = _daily_signal(
            strategy, item, series[i - 1] if i else None, position is not None
        )
        usable |= (
            valid
            and item.snapshot.rvol is not None
            and item.snapshot.adr_pct is not None
        )
        if pending == "OPEN_LONG" and not gate.can_schedule_next_bar_entry:
            pending = "HOLD"
    if position is not None or len(equity) != len(series):
        raise ValueError("No se pudo garantizar el cierre intradiario.")
    if not usable:
        raise InsufficientHistory(
            f"Faltan indicadores utilizables de {symbol} el {opening.date()}."
        )
    return equity, trades


def run_intraday(config: BacktestConfig) -> BacktestReport:
    """Divide el saldo por igual al inicio de cada sesión. Nunca arrastra posiciones."""
    _validate(config)
    step = timedelta(minutes=5 if config.timeframe == "5m" else 15)
    curve: list[EquityPoint] = []
    trades: list[BacktestTrade] = []
    capital = config.initial_capital
    with get_connection() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        conn.execute("SET LOCAL TIME ZONE 'UTC'")
        market = _market(conn, config)
        schedule = resolve_market_schedule(market)
        days = _calendar(conn, config, market)
        for day in days:
            opening, closing = build_session_bounds(day, schedule)
            cutoff = closing - timedelta(minutes=15)
            dynamic = isinstance(config.symbols, str)
            ranks = resolve_universe(
                conn,
                market=market,
                session_date=day,
                window_days=getattr(config, "ranking_window_days", 30),
                top_n=10 if dynamic else 20,
            )
            if not ranks or (dynamic and len(ranks) != 10):
                raise InsufficientHistory(
                    f"Falta ranking previo de {market} para {day}."
                )
            by_symbol = {row.symbol: row.rank for row in ranks}
            symbols = (
                list(by_symbol) if isinstance(config.symbols, str) else config.symbols
            )
            series = _load(conn, config, market, symbols, opening, cutoff, step)
            balances = []
            for symbol, candles in series.items():
                values, closed = _simulate(
                    config,
                    candles,
                    capital / len(symbols),
                    by_symbol.get(symbol),
                    opening,
                    closing,
                )
                balances.append(values)
                trades.extend(closed)
            for candle, amounts in zip(
                series[symbols[0]], zip(*balances, strict=True), strict=True
            ):
                curve.append(
                    EquityPoint(
                        timestamp=candle.snapshot.timestamp, equity=fsum(amounts)
                    )
                )
            capital = curve[-1].equity
    trades.sort(key=lambda trade: (trade.exit_timestamp, trade.symbol))
    return build_backtest_report(
        curve,
        trades,
        initial_capital=config.initial_capital,
        periods_per_year=252 * (len(curve) // len(days)),
    )
