"""Contratos compartidos de indicadores, estrategias y backtest."""

from datetime import date
from math import isclose
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    StringConstraints,
    model_validator,
)

Symbol = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Timeframe = Literal["5m", "15m", "1h", "1d"]
Regime = Literal["TRENDING", "SIDEWAYS", "HIGH_RISK_EVENT"]
BacktestMode = Literal["WEIGHTED_SCORE", "QUANT_MOMENTUM", "MEAN_REVERSION", "CUSTOM_DSL"]
SizingMethod = Literal["FIXED", "VOLATILITY_TARGETING", "QUARTER_KELLY"]
MacroFactor = Literal["^TNX", "^GSPC", "BTCUSDT"]
Score = Annotated[FiniteFloat, Field(ge=-1, le=1)]
Ratio = Annotated[FiniteFloat, Field(ge=0, le=1)]
NonNegative = Annotated[FiniteFloat, Field(ge=0)]
Positive = Annotated[FiniteFloat, Field(gt=0)]
ExitPercent = Annotated[FiniteFloat, Field(gt=0, le=100)]


class IndicatorSnapshot(BaseModel):
    """Lectura de indicadores, con valores nulos durante el calentamiento."""

    model_config = ConfigDict(from_attributes=True)

    symbol: Symbol
    timestamp: AwareDatetime
    timeframe: Timeframe = "1d"
    macd: FiniteFloat | None = None
    dea: FiniteFloat | None = None
    macd_hist: FiniteFloat | None = None
    bb_upper: FiniteFloat | None = None
    bb_mid: FiniteFloat | None = None
    bb_lower: FiniteFloat | None = None
    bb_width: FiniteFloat | None = None
    rvol: FiniteFloat | None = None
    adr_pct: FiniteFloat | None = None
    adx: FiniteFloat | None = None
    plus_di: FiniteFloat | None = None
    minus_di: FiniteFloat | None = None
    chop_index: FiniteFloat | None = None
    beta_spx: FiniteFloat | None = None
    beta_us_rates: FiniteFloat | None = None
    beta_btc: FiniteFloat | None = None
    r2_spx: Ratio | None = None
    r2_us_rates: Ratio | None = None
    r2_btc: Ratio | None = None
    regime: Regime | None = None


class BetaRecommendation(BaseModel):
    """Recomendación de riesgo asociada a un factor macro."""

    symbol: Symbol
    factor: MacroFactor
    beta: FiniteFloat
    correlation: Score
    r2: Ratio
    action: str
    reason: str


class ScoreComponents(BaseModel):
    model_config = ConfigDict(extra="forbid")

    macd: Score
    adx: Score
    bollinger: Score
    rvol: Score
    macro_beta: Score


class ScoreWeights(BaseModel):
    model_config = ConfigDict(extra="forbid")

    macd: Ratio = 0.25
    adx: Ratio = 0.25
    bollinger: Ratio = 0.20
    rvol: Ratio = 0.15
    macro_beta: Ratio = 0.15

    @model_validator(mode="after")
    def check_weight_sum(self) -> Self:
        total = self.macd + self.adx + self.bollinger + self.rvol + self.macro_beta
        if not isclose(total, 1.0, abs_tol=1e-9):
            raise ValueError("Los pesos del score deben sumar 1")
        return self


class ScoreResult(BaseModel):
    """Score ponderado, componentes normalizados y estrategia resultante."""

    symbol: Symbol
    score: Score
    components: ScoreComponents
    regime: Regime
    strategy: Literal["TREND", "MEAN_REVERSION", "CUSTOM_DSL"] | None = None


DSLIndicator = Literal[
    "open", "high", "low", "close", "volume",
    "macd", "dea", "macd_hist",
    "bb_upper", "bb_mid", "bb_lower", "bb_width",
    "rvol", "adr_pct", "adx", "plus_di", "minus_di", "chop_index",
    "beta_spx", "beta_us_rates", "beta_btc", "r2_spx", "r2_us_rates", "r2_btc",
]
DSLOperator = Literal[
    "gt", "gte", "lt", "lte", "eq", "ne", "crosses_above", "crosses_below",
]


class StrategyCondition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    indicator: DSLIndicator
    op: DSLOperator
    target: DSLIndicator | FiniteFloat


class CustomStrategyDSL(BaseModel):
    """Estrategia JSON declarativa cuyas condiciones se combinan con AND."""

    model_config = ConfigDict(extra="forbid")

    symbol: Symbol
    conditions: list[StrategyCondition] = Field(min_length=1)
    trailing_stop_pct: ExitPercent = 1.5


class BacktestConfig(BaseModel):
    """Parámetros de simulación. Los porcentajes usan puntos porcentuales."""

    model_config = ConfigDict(extra="forbid")

    symbols: Annotated[list[Symbol], Field(min_length=1)] | Literal["TOP_10_VOLUME"]
    market: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, to_upper=True, min_length=1, max_length=64,
            pattern=r"^[^\x00]+$",
        ),
    ] | None = None
    ranking_window_days: int = Field(default=30, ge=1, le=2147483647)
    timeframe: Timeframe
    start_date: date
    end_date: date
    initial_capital: Positive
    mode: BacktestMode = "WEIGHTED_SCORE"
    daytrading_enabled: bool = True
    weights: ScoreWeights = Field(default_factory=ScoreWeights)
    entry_threshold: Score = 0.60
    exit_threshold: Score = 0.10
    trailing_stop_pct: ExitPercent | None = 1.5
    stop_loss_pct: ExitPercent | None = 2.0
    take_profit_pct: ExitPercent | None = None
    commission_bps: NonNegative = Field(description="Comisión total de ida y vuelta, en puntos básicos.")
    slippage_bps: NonNegative = Field(description="Deslizamiento total de ida y vuelta, en puntos básicos.")
    sizing_method: SizingMethod = "FIXED"
    target_vol: Positive = Field(default=0.01, description="Volatilidad objetivo decimal por barra")
    volatility_window: int = Field(default=20, ge=2)
    kelly_min_trades: int = Field(default=10, ge=2)
    custom_strategy: CustomStrategyDSL | None = None

    @model_validator(mode="after")
    def check_configuration(self) -> Self:
        if self.end_date < self.start_date:
            raise ValueError("end_date debe ser igual o posterior a start_date")
        if self.symbols == "TOP_10_VOLUME" and self.market in (None, "ALL"):
            raise ValueError("TOP_10_VOLUME requiere un mercado específico en market")
        if self.mode == "CUSTOM_DSL" and self.custom_strategy is None:
            raise ValueError("El modo CUSTOM_DSL requiere custom_strategy")
        return self


class EquityPoint(BaseModel):
    timestamp: AwareDatetime
    equity: FiniteFloat


class BacktestTrade(BaseModel):
    symbol: Symbol
    entry_timestamp: AwareDatetime
    exit_timestamp: AwareDatetime
    entry_price: Positive
    exit_price: Positive
    quantity: Positive
    commission: NonNegative
    net_pnl: FiniteFloat


class BacktestReport(BaseModel):
    """Resultados netos y métricas nulas cuando no pueden calcularse."""

    equity_curve: list[EquityPoint]
    net_return_pct: FiniteFloat
    sharpe: FiniteFloat | None
    max_drawdown_pct: NonNegative
    win_rate: Ratio | None
    profit_factor: NonNegative | None
    total_commissions: NonNegative
    trades: list[BacktestTrade]
