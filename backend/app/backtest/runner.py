"""Simulación diaria de carteras con datos históricos de PostgreSQL."""

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from math import fsum

from app.backtest.metrics import build_backtest_report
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


def _validate_daily(config: BacktestConfig) -> list[str]:
    if config.sizing_method != "FIXED":
        raise ValueError("El backtest diario requiere FIXED.")
    if config.mode == "CUSTOM_DSL":
        if not config.custom_strategy or config.symbols != [
            config.custom_strategy.symbol
        ]:
            raise ValueError(
                "CUSTOM_DSL requiere únicamente el símbolo de la estrategia."
            )
        dsl.validate_strategy_dsl(config.custom_strategy)
    elif config.mode == "WEIGHTED_SCORE" and config.custom_strategy is None:
        if config.exit_threshold >= config.entry_threshold:
            raise ValueError("exit_threshold debe ser menor que entry_threshold.")
    else:
        raise ValueError(
            "Usá WEIGHTED_SCORE sin custom_strategy o CUSTOM_DSL con ella."
        )
    symbols = config.symbols
    if (
        isinstance(symbols, str)
        or len(symbols) > 20
        or len(set(symbols)) != len(symbols)
    ):
        raise ValueError("Indicá de 1 a 20 símbolos explícitos sin repetir.")
    if config.end_date >= datetime.now(UTC).date():
        raise ValueError("El último día debe estar cerrado en UTC.")
    if (config.end_date - config.start_date).days > 3660:
        raise ValueError("El rango máximo es de 3661 días.")
    if config.commission_bps + config.slippage_bps >= 20_000:
        raise ValueError("El costo por tramo debe ser menor al 100 %.")
    return symbols


def _daily_history(
    config: BacktestConfig, symbols: list[str]
) -> dict[str, list[Session]]:
    start = datetime.combine(config.start_date, time.min, UTC)
    end = datetime.combine(config.end_date + timedelta(days=1), time.min, UTC)
    history: dict[str, list[Session]] = {symbol: [] for symbol in symbols}
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        cursor.execute("SET LOCAL TIME ZONE 'UTC'")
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
            if (
                series
                and series[-1].snapshot.timestamp.date() == snapshot.timestamp.date()
            ):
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
            series.append(Session(bar, snapshot, float(row["volume"])))

    calendar = [day.snapshot.timestamp.date() for day in history[symbols[0]]]
    for symbol, series in history.items():
        if len(series) < 2:
            raise InsufficientHistory(
                f"Se necesitan al menos dos sesiones de {symbol}."
            )
        if [day.snapshot.timestamp.date() for day in series] != calendar:
            raise InsufficientHistory(
                "Los símbolos deben compartir las mismas sesiones UTC."
            )
    return history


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


def _simulate_symbol(
    config: BacktestConfig, series: list[Session], capital: float
) -> tuple[list[float], list[BacktestTrade]]:
    """Cada símbolo reinvierte su propio saldo, sin transferencias ni apalancamiento."""
    costs = risk.TradingCostModel.from_backtest_config(config)
    strategy = config.custom_strategy or ScoreRuleConfig.from_backtest_config(config)
    limits = risk.RiskConfig.from_backtest_config(
        config.model_copy(
            update={"trailing_stop_pct": config.custom_strategy.trailing_stop_pct}
        )
        if config.custom_strategy
        else config
    )
    position: risk.PositionState | None = None
    equity: list[float] = []
    trades: list[BacktestTrade] = []
    pending = "HOLD"
    usable = False

    for index, day in enumerate(series):
        bar, snapshot = day.bar, day.snapshot
        last = index == len(series) - 1
        trade = None
        if pending == "OPEN_LONG" and capital > 0:
            quantity = capital / (bar.open * (1 + costs.one_way_total_rate))
            position = risk.open_position(
                bar.open,
                quantity,
                config=limits,
                cost_model=costs,
                symbol=snapshot.symbol,
                entry_timestamp=snapshot.timestamp,
            )
        if position is not None:
            if pending == "CLOSE":
                trade = risk.close_position(
                    position,
                    exit_price=bar.open,
                    exit_timestamp=snapshot.timestamp,
                )
            else:
                result = risk.evaluate_bar(position, bar, limits)
                position, trade = result.updated_state, result.trade
                if last and trade is None:
                    trade = risk.close_position(
                        position,
                        exit_price=bar.close,
                        exit_timestamp=snapshot.timestamp,
                        exit_reason=risk.ExitReason.END_OF_DATA,
                    )

        if trade is not None:
            assert trade.entry_timestamp is not None
            trades.append(
                BacktestTrade(
                    symbol=snapshot.symbol,
                    quantity=trade.quantity,
                    entry_timestamp=trade.entry_timestamp,
                    exit_timestamp=snapshot.timestamp,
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
            unrealized = (bar.close - position.entry_price) * position.quantity
            unrealized -= position.entry_leg_cost.total_cost
        equity.append(capital + unrealized)
        if last:
            break

        # Se conoce el cierre recién después de evaluar el riesgo de la sesión.
        pending, evaluated = _daily_signal(
            strategy, day, series[index - 1] if index else None, position is not None
        )
        usable |= evaluated

    if not usable:
        raise InsufficientHistory(
            f"Faltan datos para evaluar {config.mode} en {series[0].snapshot.symbol}."
        )
    return equity, trades


def _run_daily(config: BacktestConfig) -> BacktestReport:
    symbols = _validate_daily(config)
    history = _daily_history(config, symbols)
    allocation = config.initial_capital / len(symbols)
    results = [
        _simulate_symbol(config, series, allocation) for series in history.values()
    ]
    curve = [
        EquityPoint(
            timestamp=max(series[i].snapshot.timestamp for series in history.values()),
            equity=fsum(values[i] for values, _ in results),
        )
        for i in range(len(history[symbols[0]]))
    ]
    trades = [trade for _, closed in results for trade in closed]
    trades.sort(key=lambda trade: (trade.exit_timestamp, trade.symbol))
    return build_backtest_report(
        curve,
        trades,
        initial_capital=config.initial_capital,
        periods_per_year=252,
    )


def run_backtest(config: BacktestConfig) -> BacktestReport:
    """Punto de entrada compartido por HTTP y MCP."""
    if config.timeframe == "1d" and not config.daytrading_enabled:
        return _run_daily(config)
    raise ValueError("Usá timeframe=1d y daytrading_enabled=false.")
