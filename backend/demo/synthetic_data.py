"""Generadores determinísticos de series sintéticas para la demo local de Wiel.

AVISO: Todas las series OHLCV, benchmarks (``^TNX``, ``^GSPC``, ``BTCUSDT``) y
fechas FOMC construidas por este módulo son **DATOS SINTÉTICOS** generados por
fórmulas matemáticas fijas y reproducibles (sin aleatoriedad no determinística,
sin conexión a InvertirOnline, sin red, sin nube y sin base de datos).

Tickers sintéticos claramente etiquetados:
- ``SYN_TREND``: Escenario 1 (tendencia alcista sostenida + volumen creciente).
- ``SYN_SIDEWAYS``: Escenario 2 (consolidación estrecha tras período amplio,
  bloqueada por costos ida y vuelta).
- ``SYN_TECH_FOMC``: Escenario 3 (activo growth con beta negativo alto frente a
  ``^TNX`` y reunión FOMC dentro de ``(0, 48h]``).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
import math

SYNTHETIC_DATA_NOTICE: str = (
    "[DATOS SINTÉTICOS] Todas las series, benchmarks y eventos FOMC de esta demo "
    "son sintéticos y determinísticos (is_synthetic=True). Sin conexión a IOL, "
    "nube ni PostgreSQL; sin emisión de órdenes reales."
)

SYNTHETIC_TICKER_TREND: str = "SYN_TREND"
SYNTHETIC_TICKER_SIDEWAYS: str = "SYN_SIDEWAYS"
SYNTHETIC_TICKER_TECH_FOMC: str = "SYN_TECH_FOMC"

_START_DATE: date = date(2026, 6, 1)
_TOTAL_BARS: int = 130


@dataclass(frozen=True, slots=True)
class SyntheticCandle:
    """Vela diaria OHLCV sintética validada (``0 < low <= min(o, c) <= max(o, c) <= high``)."""

    symbol: str
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    is_synthetic: bool = True


@dataclass(frozen=True, slots=True)
class SyntheticScenarioDataset:
    """Conjunto determinístico de velas, benchmarks y calendario FOMC para un escenario."""

    scenario_id: str
    symbol: str
    title: str
    description: str
    candles: tuple[SyntheticCandle, ...]
    benchmarks: dict[str, dict[datetime, float]]
    fomc_events: tuple[datetime, ...]
    evaluation_index: int
    is_synthetic: bool = True


def _generate_trading_timestamps(start: date, count: int) -> list[datetime]:
    """Genera ``count`` cierres diarios hábiles (lunes a viernes) a las 21:00 UTC."""
    timestamps: list[datetime] = []
    current = start
    while len(timestamps) < count:
        if current.weekday() < 5:
            timestamps.append(
                datetime(current.year, current.month, current.day, 21, 0, tzinfo=UTC)
            )
        current += timedelta(days=1)
    return timestamps


def _build_synthetic_benchmarks(
    timestamps: list[datetime],
) -> dict[str, dict[datetime, float]]:
    """Construye series sintéticas determinísticas para ``^TNX``, ``^GSPC`` y ``BTCUSDT``.

    Convenciones alineadas con ``app.quant.betas``:
    - ``^TNX`` en puntos porcentuales (``tnx_quote_unit="percent"``, ej. ``4.25`` = 4.25 %).
    - ``^GSPC`` y ``BTCUSDT`` en niveles de precio positivos.
    """
    tnx: dict[datetime, float] = {}
    spx: dict[datetime, float] = {}
    btc: dict[datetime, float] = {}

    last_idx = len(timestamps) - 1
    for i, ts in enumerate(timestamps):
        # Tasa 10Y en puntos porcentuales con oscilaciones determinísticas de ~4-10 bps/día.
        tnx_level = (
            4.22
            + 0.0014 * i
            + 0.11 * math.sin(i * 0.52)
            + 0.055 * math.cos(i * 1.13)
        )
        # Aseguramos un repunte claro de ^TNX en la última barra (+9 bps aprox.)
        if i == last_idx:
            tnx_level = tnx[timestamps[i - 1]] + 0.09
        tnx[ts] = round(tnx_level, 4)

        spx_level = 5450.0 * math.exp(
            0.00035 * i + 0.016 * math.sin(i * 0.33) + 0.007 * math.cos(i * 0.87)
        )
        spx[ts] = round(spx_level, 2)

        btc_level = 68500.0 * math.exp(
            0.00045 * i + 0.038 * math.sin(i * 0.41) + 0.019 * math.cos(i * 0.91)
        )
        btc[ts] = round(btc_level, 2)

    return {
        "^TNX": tnx,
        "^GSPC": spx,
        "BTCUSDT": btc,
    }


def _make_candle(
    symbol: str,
    ts: datetime,
    open_p: float,
    high_p: float,
    low_p: float,
    close_p: float,
    volume: float,
) -> SyntheticCandle:
    """Normaliza y redondea una vela sintética garantizando invariantes OHLCV."""
    o = round(max(0.01, open_p), 4)
    c = round(max(0.01, close_p), 4)
    h = round(max(high_p, o, c), 4)
    l_val = round(max(0.01, min(low_p, o, c)), 4)
    v = round(max(1.0, volume), 2)
    return SyntheticCandle(
        symbol=symbol,
        timestamp=ts,
        open=o,
        high=h,
        low=l_val,
        close=c,
        volume=v,
        is_synthetic=True,
    )


def build_trend_scenario_dataset() -> SyntheticScenarioDataset:
    """Escenario 1 (`SYN_TREND`): tendencia alcista sostenida con volumen creciente.

    Estructura de 130 velas diarias:
    - Barras 0..109: tendencia alcista limpia y acelerada con volumen en expansión
      en la barra de evaluación (``evaluation_index = 109``), disparando
      ``TRENDING`` + ``OPEN_LONG`` y señal ``CustomStrategyDSL``.
    - Barras 110..129: continuación alcista durante 11 ruedas (subiendo el pico del
      trailing stop) seguida de una toma de ganancias que activa ``TRAILING_STOP``
      en ``app.execution.risk.simulate_position``.
    """
    timestamps = _generate_trading_timestamps(_START_DATE, _TOTAL_BARS)
    benchmarks = _build_synthetic_benchmarks(timestamps)
    eval_idx = 109

    candles: list[SyntheticCandle] = []
    price = 100.0

    for i, ts in enumerate(timestamps):
        if i <= 94:
            # Base alcista moderada con pequeños respiros para mantener ADX realista
            daily_ret = 0.0022 + 0.0045 * math.sin(i * 0.65)
            open_gap = 0.0005
            wick_up = 0.0055
            wick_down = 0.0045
            volume = 100_000.0 + 4_000.0 * math.sin(i * 0.4)
        elif i <= eval_idx:
            # Ruptura y aceleración alcista (impulsa MACD-DEA, pendiente positiva y ADX > 30)
            step = i - 94  # 1..15
            daily_ret = 0.0045 + 0.00095 * step + 0.0012 * math.sin(step * 0.6)
            open_gap = 0.0012
            wick_up = 0.0045
            wick_down = 0.0022
            if i < eval_idx - 1:
                volume = 110_000.0 + 900.0 * step
            elif i == eval_idx - 1:
                # Justo debajo de RVOL 1.3 en la barra previa para demostrar cruce DSL
                volume = 128_000.0
            else:
                # Expansión clara de volumen en la barra de entrada (RVOL > 1.8)
                volume = 225_000.0
        elif i <= 120:
            # Continuación alcista post-entrada que empuja el trailing stop al alza
            daily_ret = 0.0080 + 0.0015 * math.cos((i - eval_idx) * 0.5)
            open_gap = 0.0012
            wick_up = 0.0050
            wick_down = 0.0025
            volume = 170_000.0 + 3_000.0 * math.sin(i * 0.5)
        elif i <= 125:
            # Retroceso ordenado que perfora el trailing stop con ganancia neta
            daily_ret = -0.0175
            open_gap = -0.0020
            wick_up = 0.0025
            wick_down = 0.0075
            volume = 195_000.0
        else:
            # Estabilización final
            daily_ret = 0.0015 * math.sin(i * 0.7)
            open_gap = 0.0005
            wick_up = 0.0040
            wick_down = 0.0040
            volume = 120_000.0

        open_p = price * (1.0 + open_gap)
        close_p = price * (1.0 + daily_ret)
        high_p = max(open_p, close_p) * (1.0 + wick_up)
        low_p = min(open_p, close_p) * (1.0 - wick_down)

        candles.append(
            _make_candle(
                SYNTHETIC_TICKER_TREND,
                ts,
                open_p,
                high_p,
                low_p,
                close_p,
                volume,
            )
        )
        price = close_p

    # Reunión FOMC fuera de la ventana de 48 h (14 días después de la entrada)
    fomc_events = (timestamps[eval_idx] + timedelta(days=14),)

    return SyntheticScenarioDataset(
        scenario_id="trend",
        symbol=SYNTHETIC_TICKER_TREND,
        title="Escenario 1 · Tendencia alcista (SYN_TREND)",
        description=(
            "Serie sintética alcista sostenida con volumen creciente: clasifica "
            "TRENDING, supera el umbral de score para OPEN_LONG, simula trailing "
            "stop y costos con risk.py y genera BacktestReport con backtest/metrics.py."
        ),
        candles=tuple(candles),
        benchmarks=benchmarks,
        fomc_events=fomc_events,
        evaluation_index=eval_idx,
        is_synthetic=True,
    )


def build_sideways_scenario_dataset() -> SyntheticScenarioDataset:
    """Escenario 2 (`SYN_SIDEWAYS`): rango estrecho tras período amplio, bloqueado por costos.

    Estructura de 130 velas diarias:
    - Barras 0..84: oscilación amplia (amplitud ±7.5 %) que eleva el historial
      de BBW de los últimos 90 días.
    - Barras 85..129: consolidación errática con compresión progresiva de rango
      hacia ±0.25 %, garantizando en la barra final (``evaluation_index = 129``):
      ``ADX(14) < 20``, ``CHOP(14) > 61.8``, ``BBW < percentil 20`` (90 días) y
      ``BBW < 3 × costo ida y vuelta`` -> ``SIDEWAYS`` + ``NOT_VIABLE`` + ``NO_OPERAR``.
    """
    timestamps = _generate_trading_timestamps(_START_DATE, _TOTAL_BARS)
    benchmarks = _build_synthetic_benchmarks(timestamps)
    eval_idx = _TOTAL_BARS - 1

    candles: list[SyntheticCandle] = []
    prev_close = 100.0

    for i, ts in enumerate(timestamps):
        if i <= 84:
            # Fase 1: volatilidad amplia para establecer un historial de BBW elevado
            close_p = 100.0 + 7.5 * math.sin(i * 0.42) + 2.4 * math.cos(i * 0.89)
            open_p = prev_close + 0.25 * (close_p - prev_close)
            half_spread = 1.65
            high_p = max(open_p, close_p) + half_spread
            low_p = min(open_p, close_p) - half_spread
            volume = 110_000.0 + 15_000.0 * math.cos(i * 0.5)
        else:
            # Fase 2: compresión gradual y alternancia errática sin dirección
            progress = (i - 85) / (eval_idx - 85)  # 0.0 -> 1.0
            amp = 1.85 * (1.0 - 0.88 * progress)  # comprime de ~1.85 a ~0.22
            osc = ((-1.0) ** i) * amp + 0.15 * amp * math.sin(i * 1.3)
            close_p = 100.0 + osc
            open_p = 100.0 - 0.5 * osc
            wick = 0.28 + 0.35 * (1.0 - progress)
            high_p = max(open_p, close_p) + wick
            low_p = min(open_p, close_p) - wick
            volume = 78_000.0 + 4_000.0 * math.sin(i * 0.7)

        candles.append(
            _make_candle(
                SYNTHETIC_TICKER_SIDEWAYS,
                ts,
                open_p,
                high_p,
                low_p,
                close_p,
                volume,
            )
        )
        prev_close = close_p

    fomc_events = (timestamps[eval_idx] + timedelta(days=21),)

    return SyntheticScenarioDataset(
        scenario_id="sideways",
        symbol=SYNTHETIC_TICKER_SIDEWAYS,
        title="Escenario 2 · Lateral bloqueado por costos (SYN_SIDEWAYS)",
        description=(
            "Serie sintética en compresión estrecha tras período amplio: "
            "ADX < 20, CHOP > 61.8 y BBW < p20 (90d) con canal menor a 3x costo "
            "ida y vuelta -> SIDEWAYS, NOT_VIABLE, NO_OPERAR y veto HOLD."
        ),
        candles=tuple(candles),
        benchmarks=benchmarks,
        fomc_events=fomc_events,
        evaluation_index=eval_idx,
        is_synthetic=True,
    )


def build_fomc_scenario_dataset() -> SyntheticScenarioDataset:
    """Escenario 3 (`SYN_TECH_FOMC`): beta negativo alto frente a ``^TNX`` ante FOMC < 48 h.

    Los retornos diarios del activo sintético responden con sensibilidad negativa
    marcada a las variaciones en bps de ``^TNX`` (``beta_us_rates < -0.005`` en
    ``decimal_per_bp`` => ``< -0.5`` por punto porcentual, con
    ``|correlation| >= 0.35``). Además, la próxima decisión FOMC ocurre a 24 h
    de la barra final (``(0, 48h]``), disparando ``BetaRecommendation`` para
    ``^TNX``, penalización de ``macro_beta`` y veto ``HIGH_RISK_EVENT`` -> ``HOLD``.
    """
    timestamps = _generate_trading_timestamps(_START_DATE, _TOTAL_BARS)
    benchmarks = _build_synthetic_benchmarks(timestamps)
    tnx_series = benchmarks["^TNX"]
    eval_idx = _TOTAL_BARS - 1

    candles: list[SyntheticCandle] = []
    price = 150.0

    for i, ts in enumerate(timestamps):
        if i == 0:
            daily_ret = 0.0020
        else:
            prev_ts = timestamps[i - 1]
            delta_tnx_bps = (tnx_series[ts] - tnx_series[prev_ts]) * 100.0
            # Sensibilidad -0.0085 decimal por +1 bp (= -0.85 por punto porcentual de tasa)
            # más componente idiosincrático para una correlación realista (|r| ~ 0.85 >= 0.35)
            daily_ret = (
                0.0032
                - 0.0085 * delta_tnx_bps
                + 0.014 * math.sin(i * 1.7)
            )
            daily_ret = max(-0.08, min(0.08, daily_ret))

        open_p = price * (1.0 + 0.25 * daily_ret)
        close_p = price * (1.0 + daily_ret)
        high_p = max(open_p, close_p) * 1.0055
        low_p = min(open_p, close_p) * 0.9945
        volume = 140_000.0 + 18_000.0 * math.sin(i * 0.45)
        if i >= eval_idx - 2:
            volume = 210_000.0

        candles.append(
            _make_candle(
                SYNTHETIC_TICKER_TECH_FOMC,
                ts,
                open_p,
                high_p,
                low_p,
                close_p,
                volume,
            )
        )
        price = close_p

    # Reunión FOMC sintética exactamente 24 h después de la barra evaluada -> dentro de (0, 48h]
    fomc_events = (
        timestamps[eval_idx] - timedelta(days=42),  # FOMC pasado (ignorado causalmente)
        timestamps[eval_idx] + timedelta(hours=24),  # FOMC inminente en 24.0 h
    )

    return SyntheticScenarioDataset(
        scenario_id="fomc",
        symbol=SYNTHETIC_TICKER_TECH_FOMC,
        title="Escenario 3 · Beta negativo ante FOMC (SYN_TECH_FOMC)",
        description=(
            "Activo sintético growth con fuerte correlación negativa frente a ^TNX "
            "(beta < -0.5 por punto porcentual, |r| >= 0.35) y FOMC en 24 h: "
            "emite BetaRecommendation para ^TNX, penaliza macro_beta y veta el LONG."
        ),
        candles=tuple(candles),
        benchmarks=benchmarks,
        fomc_events=fomc_events,
        evaluation_index=eval_idx,
        is_synthetic=True,
    )


def build_all_synthetic_scenarios() -> dict[str, SyntheticScenarioDataset]:
    """Construye los tres escenarios sintéticos indexados por clave CLI."""
    datasets = (
        build_trend_scenario_dataset(),
        build_sideways_scenario_dataset(),
        build_fomc_scenario_dataset(),
    )
    return {ds.scenario_id: ds for ds in datasets}
