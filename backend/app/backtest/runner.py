"""Simulación diaria de carteras con datos históricos de PostgreSQL."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from math import fsum

from app.backtest.metrics import build_backtest_report
from app.backtest.signals import (
    DEFAULT_MEAN_REVERSION_WINDOW,
    DEFAULT_MOMENTUM_LOOKBACK_DAYS,
    evaluate_signal,
    generate_momentum_signals,
)
from app.backtest.sizing import position_size
from app.backtest.universe import resolve_universe_for_sessions
from app.db import get_connection
from app.execution import dsl, risk
from app.quant.score import ScoreRuleConfig, evaluate_score_from_snapshot
from app.schemas.contracts import (
    BacktestConfig,
    BacktestReport,
    BacktestTrade,
    CustomStrategyDSL,
    EquityPoint,
    IndicatorSnapshot,
)
from psycopg.rows import dict_row


class InsufficientHistory(ValueError):
    """Faltan sesiones o indicadores para simular el período."""


@dataclass(frozen=True)
class Session:
    bar: risk.OHLCBar
    snapshot: IndicatorSnapshot
    volume: float

    def as_dsl_bar(self) -> dsl.DSLBar:
        return dsl.DSLBar(
            snapshot=self.snapshot,
            ohlcv={
                "open": self.bar.open,
                "high": self.bar.high,
                "low": self.bar.low,
                "close": self.bar.close,
                "volume": self.volume,
            },
        )


def _validate_daily(config: BacktestConfig) -> None:
    if config.mode == "CUSTOM_DSL":
        if not config.custom_strategy or config.symbols != [
            config.custom_strategy.symbol
        ]:
            raise ValueError(
                "CUSTOM_DSL requiere únicamente el símbolo de la estrategia."
            )
        dsl.validate_strategy_dsl(config.custom_strategy)
    elif config.custom_strategy is not None:
        raise ValueError("custom_strategy requiere CUSTOM_DSL.")
    if (
        config.mode == "WEIGHTED_SCORE"
        and config.exit_threshold >= config.entry_threshold
    ):
        raise ValueError("exit_threshold debe ser menor que entry_threshold.")
    symbols = config.symbols
    if isinstance(symbols, list) and (
        len(symbols) > 20 or len(set(symbols)) != len(symbols)
    ):
        raise ValueError("Indicá de 1 a 20 símbolos explícitos sin repetir.")
    if config.end_date >= datetime.now(UTC).date():
        raise ValueError("El último día debe estar cerrado en UTC.")
    if (config.end_date - config.start_date).days > 3660:
        raise ValueError("El rango máximo es de 3661 días.")
    if config.commission_bps + config.slippage_bps >= 20_000:
        raise ValueError("El costo por tramo debe ser menor al 100 %.")


@dataclass(frozen=True)
class DailyHistory:
    dates: list[date]
    universe: dict[date, tuple[str, ...]]
    series: dict[str, dict[date, Session]]

    def session(self, symbol: str, today: date) -> Session:
        try:
            return self.series[symbol][today]
        except KeyError as exc:
            raise InsufficientHistory(
                f"Falta la sesión de {symbol} del {today}."
            ) from exc

    def closes(self, symbol: str, dates: list[date]) -> list[float | None]:
        series = self.series[symbol]
        return [series[d].bar.close if d in series else None for d in dates]


def _daily_history(config: BacktestConfig) -> DailyHistory:
    start = datetime.combine(config.start_date, time.min, UTC)
    end = datetime.combine(config.end_date + timedelta(days=1), time.min, UTC)
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        cursor.execute("SET LOCAL TIME ZONE 'UTC'")
        if isinstance(config.symbols, list):
            symbols = config.symbols
        else:
            assert config.market is not None
            cursor.execute(
                """
                SELECT DISTINCT c.timestamp::date AS session_date
                FROM ohlcv_candles c JOIN assets a USING (symbol)
                WHERE upper(btrim(a.market)) = %s AND c.timeframe = '1d'
                  AND c.timestamp >= %s AND c.timestamp < %s
                ORDER BY session_date
                """,
                (config.market, start, end),
            )
            dates = [row["session_date"] for row in cursor]
            if not dates:
                raise InsufficientHistory(f"No hay sesiones de {config.market}.")
            ranked = resolve_universe_for_sessions(
                dates,
                market=config.market,
                window_days=config.ranking_window_days,
                top_n=10,
                conn=conn,
            )
            universe = {}
            for session in ranked.sessions:
                if not session.is_complete:
                    raise InsufficientHistory(
                        f"Falta un Top 10 completo de {config.market} anterior al {session.session_date}."
                    )
                universe[session.session_date] = session.symbols
            symbols = list(ranked.all_symbols)

        history: dict[str, dict[date, Session]] = {symbol: {} for symbol in symbols}
        cursor.execute(
            """
            SELECT c.symbol AS ticker, c.open, c.high, c.low, c.close, c.volume, s.*
            FROM ohlcv_candles c
            LEFT JOIN indicators_snapshot s USING (symbol, timeframe, timestamp)
            WHERE c.symbol = ANY(%s) AND c.timeframe = '1d'
              AND c.timestamp >= %s AND c.timestamp < %s
            ORDER BY c.symbol, c.timestamp
            """,
            (symbols, start, end),
        )
        for row in cursor:
            symbol = row["ticker"]
            if row["timestamp"] is None:
                raise InsufficientHistory(f"Faltan snapshots diarios de {symbol}.")
            snapshot = IndicatorSnapshot.model_validate(row)
            series = history[symbol]
            today = snapshot.timestamp.date()
            if today in series:
                raise InsufficientHistory(
                    f"Hay sesiones diarias duplicadas para {symbol}."
                )
            bar = risk.OHLCBar(
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
                timestamp=snapshot.timestamp,
            )
            series[today] = Session(bar, snapshot, float(row["volume"]))

    if isinstance(config.symbols, list):
        dates = list(history[symbols[0]])
        if any(list(series) != dates for series in history.values()):
            raise InsufficientHistory(
                "Los símbolos deben compartir las mismas sesiones UTC."
            )
        universe = dict.fromkeys(dates, tuple(symbols))
    if len(dates) < 2:
        raise InsufficientHistory("Se necesitan al menos dos sesiones.")
    return DailyHistory(dates, universe, history)


def _daily_signal(
    strategy: CustomStrategyDSL | ScoreRuleConfig,
    day: Session,
    previous: Session | None,
    in_position: bool,
) -> tuple[str, bool]:
    """Devuelve la acción para la próxima apertura y si hubo datos utilizables."""
    if isinstance(strategy, CustomStrategyDSL):
        decision = dsl.evaluate_strategy(
            strategy, day.as_dsl_bar(), previous.as_dsl_bar() if previous else None
        )
        usable = all(
            condition.reason
            in (dsl.ConditionReason.MATCHED, dsl.ConditionReason.NOT_MATCHED)
            for condition in decision.conditions
        )
        if (
            decision.triggered
            and not in_position
            and day.snapshot.regime != "HIGH_RISK_EVENT"
        ):
            return "OPEN_LONG", usable
        return "HOLD", usable

    signal = evaluate_score_from_snapshot(
        day.snapshot,
        close=day.bar.close,
        macro_beta=0.0,
        config=strategy,
        prev_snapshot=previous.snapshot if previous else None,
        in_position=in_position,
    )
    action = signal.action
    if action == "OPEN_LONG" and day.snapshot.regime != "TRENDING":
        action = "HOLD"
    return action, signal.score is not None and day.snapshot.regime is not None


@dataclass
class Allocation:
    """Saldo de un cupo del universo, incluida la parte invertida a costo."""

    capital: float
    position: risk.PositionState | None = None
    pending: str = "HOLD"
    time_stop_bars: int | None = None
    reference_only: bool = False
    weight: float = 0.0

    @property
    def invested(self) -> float:
        if not self.position or self.reference_only:
            return 0.0
        return (
            self.position.entry_price * self.position.quantity
            + self.position.entry_leg_cost.total_cost
        )

    def unrealized(self, close: float) -> float:
        if not self.position or self.reference_only:
            return 0.0
        return (
            close - self.position.entry_price
        ) * self.position.quantity - self.position.entry_leg_cost.total_cost


class DailyPortfolio:
    def __init__(self, config: BacktestConfig, history: DailyHistory):
        self.config = config
        self.history = history
        self.costs = risk.TradingCostModel.from_backtest_config(config)
        self.strategy: CustomStrategyDSL | ScoreRuleConfig | None = config.custom_strategy
        if config.mode == "WEIGHTED_SCORE":
            self.strategy = ScoreRuleConfig.from_backtest_config(config)
        self.limits = risk.RiskConfig.from_backtest_config(
            config.model_copy(
                update={"trailing_stop_pct": config.custom_strategy.trailing_stop_pct}
            )
            if config.custom_strategy
            else config
        )
        first = history.universe[history.dates[0]]
        self.accounts = {
            symbol: Allocation(config.initial_capital / len(first)) for symbol in first
        }
        self.curve: list[EquityPoint] = []
        self.trades: list[BacktestTrade] = []
        self.returns: dict[str, list[float]] = defaultdict(list)
        self.usable: set[str] = set()

    def _settle(self, symbol: str, trade: risk.SimulatedTrade) -> None:
        account = self.accounts[symbol]
        account.position = None
        account.time_stop_bars = None
        self.returns[symbol].append(trade.net_return_pct)
        if account.reference_only:
            account.reference_only = False
            return
        assert trade.entry_timestamp is not None and trade.exit_timestamp is not None
        account.capital += trade.net_pnl
        self.trades.append(
            BacktestTrade(
                symbol=symbol,
                quantity=trade.quantity,
                entry_timestamp=trade.entry_timestamp,
                exit_timestamp=trade.exit_timestamp,
                entry_price=trade.effective_entry_price,
                exit_price=trade.effective_exit_price,
                commission=trade.commission,
                net_pnl=trade.net_pnl,
            )
        )

    def _rotate(self, today: date, universe: tuple[str, ...]) -> None:
        """El ranking previo ya se conoce en la apertura. Cancelar entradas desplazadas."""
        leaving = [symbol for symbol in self.accounts if symbol not in universe]
        entering = [symbol for symbol in universe if symbol not in self.accounts]
        for symbol, account in self.accounts.items():
            if account.position and (symbol in leaving or account.pending == "CLOSE"):
                day = self.history.session(symbol, today)
                self._settle(
                    symbol,
                    risk.close_position(
                        account.position,
                        exit_price=day.bar.open,
                        exit_timestamp=day.snapshot.timestamp,
                    ),
                )
        for old, new in zip(leaving, entering, strict=True):
            self.accounts[new] = Allocation(self.accounts.pop(old).capital)

    def _enter(self, index: int, sessions: dict[str, Session]) -> None:
        config = self.config
        pending = [
            symbol for symbol, a in self.accounts.items() if a.pending == "OPEN_LONG"
        ]
        if not pending:
            return
        # Momentum reparte la caja disponible sin liquidar los ganadores retenidos.
        free = fsum(a.capital - a.invested for a in self.accounts.values())
        dates = self.history.dates[max(0, index - config.volatility_window - 1) : index]
        for symbol in pending:
            account = self.accounts[symbol]
            day = sessions[symbol]
            cash = account.capital
            if config.mode == "QUANT_MOMENTUM":
                cash = min(free / len(pending), self.curve[-1].equity * account.weight)
            quantity = position_size(
                method=config.sizing_method,
                cash=cash,
                price=day.bar.open,
                one_way_total_rate=self.costs.one_way_total_rate,
                closes=self.history.closes(symbol, dates)
                if config.sizing_method == "VOLATILITY_TARGETING"
                else None,
                closed_trades=self.returns[symbol],
                target_vol=config.target_vol,
                window=config.volatility_window,
                min_trades=config.kelly_min_trades,
            )
            if quantity <= 0:
                if config.sizing_method != "QUARTER_KELLY":
                    continue
                # Seguir la señal sin comprometer caja hasta estimar la ventaja.
                quantity = 1.0
                account.reference_only = True
            account.position = risk.open_position(
                day.bar.open,
                quantity,
                config=self.limits,
                cost_model=self.costs,
                symbol=symbol,
                entry_timestamp=day.snapshot.timestamp,
            )

    def _mark(self, sessions: dict[str, Session], last: bool) -> None:
        for symbol, day in sessions.items():
            account = self.accounts[symbol]
            if account.position is None:
                continue
            result = risk.evaluate_bar(account.position, day.bar, self.limits)
            account.position = result.updated_state
            if result.trade is not None:
                self._settle(symbol, result.trade)
            elif last:
                self._settle(
                    symbol,
                    risk.close_position(
                        account.position,
                        exit_price=day.bar.close,
                        exit_timestamp=day.snapshot.timestamp,
                        exit_reason=risk.ExitReason.END_OF_DATA,
                    ),
                )
        self.curve.append(
            EquityPoint(
                timestamp=max(day.snapshot.timestamp for day in sessions.values()),
                equity=fsum(
                    self.accounts[s].capital
                    + self.accounts[s].unrealized(day.bar.close)
                    for s, day in sessions.items()
                ),
            )
        )

    def _signals(self, index: int, sessions: dict[str, Session]) -> None:
        dates = self.history.dates
        mode = self.config.mode
        momentum = None
        if mode in ("QUANT_MOMENTUM", "MEAN_REVERSION"):
            # Alinear las barras diarias por fecha UTC aunque difieran las horas de cierre.
            count = (
                DEFAULT_MOMENTUM_LOOKBACK_DAYS + 1
                if mode == "QUANT_MOMENTUM"
                else DEFAULT_MEAN_REVERSION_WINDOW
            )
            window = dates[max(0, index + 1 - count) : index + 1]
            stamps = [datetime.combine(d, time.max, UTC) for d in window]
            closes = {
                s: list(zip(stamps, self.history.closes(s, window), strict=True))
                for s in sessions
            }
            if mode == "QUANT_MOMENTUM":
                momentum = generate_momentum_signals(
                    tuple(sessions),
                    closes,
                    as_of=stamps[-1],
                    open_positions=[s for s, a in self.accounts.items() if a.position],
                )

        for symbol, day in sessions.items():
            account = self.accounts[symbol]
            if momentum is not None:
                signal = momentum.signals[symbol]
                action, usable = signal.action, signal.usable
                account.weight = signal.target_weight
            elif mode == "MEAN_REVERSION":
                decision = evaluate_signal(
                    mode=mode,
                    symbol=symbol,
                    closes_by_symbol=closes,
                    universe=tuple(sessions),
                    as_of=stamps[-1],
                    in_position=account.position is not None,
                    bars_held=account.position.bars_held if account.position else 0,
                    time_stop_bars=account.time_stop_bars,
                )
                action, usable = decision.action, decision.usable
                if action == "OPEN_LONG":
                    account.time_stop_bars = decision.exit_after_bars
            else:
                assert self.strategy is not None
                action, usable = _daily_signal(
                    self.strategy,
                    day,
                    self.history.series[symbol].get(dates[index - 1])
                    if index
                    else None,
                    account.position is not None,
                )
            if usable:
                self.usable.add(symbol)
            if action == "OPEN_LONG" and day.snapshot.regime == "HIGH_RISK_EVENT":
                action = "HOLD"
            account.pending = action

    def run(self) -> BacktestReport:
        for index, today in enumerate(self.history.dates):
            universe = self.history.universe[today]
            sessions = {s: self.history.session(s, today) for s in universe}
            last = index == len(self.history.dates) - 1
            self._rotate(today, universe)
            self._enter(index, sessions)
            self._mark(sessions, last)
            if not last:
                self._signals(index, sessions)

        if not self.usable:
            raise InsufficientHistory(f"Faltan datos para evaluar {self.config.mode}.")
        if (
            isinstance(self.config.symbols, list)
            and self.config.mode == "WEIGHTED_SCORE"
        ):
            missing = set(self.config.symbols) - self.usable
            if missing:
                raise InsufficientHistory(f"Faltan indicadores para {sorted(missing)}.")
        self.trades.sort(key=lambda trade: (trade.exit_timestamp, trade.symbol))
        return build_backtest_report(
            self.curve,
            self.trades,
            initial_capital=self.config.initial_capital,
            periods_per_year=252,
        )


def run_backtest(config: BacktestConfig) -> BacktestReport:
    """Punto de entrada compartido por HTTP y MCP."""
    if config.timeframe == "1d" and not config.daytrading_enabled:
        _validate_daily(config)
        return DailyPortfolio(config, _daily_history(config)).run()
    if config.timeframe in ("5m", "15m") and config.daytrading_enabled:
        from app.backtest.intraday import run_intraday

        return run_intraday(config)
    raise ValueError("Usá 1d sin daytrading o 5m/15m con daytrading.")
