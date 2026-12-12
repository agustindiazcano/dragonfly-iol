"""Adaptador causal de señales de backtest para QUANT_MOMENTUM y MEAN_REVERSION.

Reutiliza sin duplicar fórmulas los cálculos puros de ``app.quant.strategies``
(``cross_sectional_momentum`` y ``mean_reversion``), agregando:
- truncamiento causal estricto ``timestamp <= as_of`` (cero lookahead),
- alineación de calendario por universo para ``QUANT_MOMENTUM``,
- traducción determinística a acciones de backtest (``OPEN_LONG``, ``CLOSE``,
  ``HOLD``) respetando el estado actual de posición, reversión a la media y
  time-stop por semivida AR(1),
- flag explícito ``usable: bool`` para integrar con ``app.backtest.runner``.

Sin acceso a IOL, PostgreSQL, red ni envío de órdenes reales (solo simulación).
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from math import ceil, isfinite
from typing import Literal

from app.quant.strategies import (
    MeanReversion,
    MomentumRank,
    Price,
    cross_sectional_momentum,
    mean_reversion,
)

SignalAction = Literal["OPEN_LONG", "CLOSE", "HOLD"]
MomentumReason = Literal[
    "TOP_QUARTILE_ENTRY",
    "TOP_QUARTILE_HOLD",
    "ROTATION_EXIT",
    "OUT_OF_UNIVERSE_EXIT",
    "NOT_IN_TOP_QUARTILE",
    "INSUFFICIENT_HISTORY",
]
MeanReversionReason = Literal[
    "MEAN_REVERSION_ENTRY",
    "MEAN_REVERSION_EXIT",
    "HALF_LIFE_TIME_STOP",
    "HOLD_POSITION",
    "NO_ENTRY_SIGNAL",
    "INSUFFICIENT_HISTORY",
]

DEFAULT_MOMENTUM_LOOKBACK_DAYS: int = 60
DEFAULT_MEAN_REVERSION_WINDOW: int = 60
DEFAULT_MEAN_REVERSION_EXIT_Z: float = 0.0
MAX_MOMENTUM_UNIVERSE_SIZE: int = 20

__all__ = [
    "CloseObservation",
    "DEFAULT_MEAN_REVERSION_EXIT_Z",
    "DEFAULT_MEAN_REVERSION_WINDOW",
    "DEFAULT_MOMENTUM_LOOKBACK_DAYS",
    "MAX_MOMENTUM_UNIVERSE_SIZE",
    "MeanReversionReason",
    "MeanReversionSignal",
    "MomentumReason",
    "MomentumSignalResult",
    "MomentumSymbolSignal",
    "PriceSeriesItem",
    "SignalAction",
    "SignalDecision",
    "SignalMode",
    "evaluate_signal",
    "generate_mean_reversion_signal",
    "generate_momentum_signals",
]


@dataclass(frozen=True, slots=True)
class CloseObservation:
    """Observación causal de cierre de una barra ya cerrada."""

    timestamp: datetime
    close: Price


PriceSeriesItem = CloseObservation | tuple[datetime, Price]


@dataclass(frozen=True, slots=True)
class MomentumSymbolSignal:
    """Señal determinística por símbolo para ``QUANT_MOMENTUM``."""

    symbol: str
    action: SignalAction
    usable: bool
    in_top_quartile: bool
    rank: int | None
    score: float | None
    target_weight: float
    reason: MomentumReason


@dataclass(frozen=True, slots=True)
class MomentumSignalResult:
    """Resultado cross-sectional causal de ``QUANT_MOMENTUM`` en ``as_of``."""

    as_of: datetime
    universe: tuple[str, ...]
    lookback_days: int
    usable: bool
    rankings: tuple[MomentumRank, ...]
    selected_symbols: tuple[str, ...]
    insufficient_history_symbols: tuple[str, ...]
    signals: dict[str, MomentumSymbolSignal]


@dataclass(frozen=True, slots=True)
class MeanReversionSignal:
    """Señal determinística causal por símbolo para ``MEAN_REVERSION``."""

    symbol: str
    as_of: datetime
    action: SignalAction
    usable: bool
    z_score: float | None
    hurst: float | None
    half_life: float | None
    time_stop_bars: int | None
    bars_held: int
    exit_z: float
    reason: MeanReversionReason


def _require_utc_datetime(value: datetime, *, name: str) -> datetime:
    if not isinstance(value, datetime):
        raise TypeError(f"{name} debe ser un datetime con zona horaria.")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} debe ser timezone-aware (UTC).")
    return value.astimezone(UTC)


def _normalize_symbol(raw: str, *, name: str = "symbol") -> str:
    if not isinstance(raw, str):
        raise TypeError(f"{name} debe ser un string no vacío.")
    normalized = raw.strip()
    if not normalized:
        raise ValueError(f"{name} no puede estar vacío.")
    return normalized


def _validate_finite_float(value: int | float | Decimal, *, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise TypeError(f"{name} debe ser un número finito.")
    result = float(value)
    if not isfinite(result):
        raise ValueError(f"{name} debe ser un número finito.")
    return result


def _unpack_observation(item: PriceSeriesItem) -> tuple[datetime, Price]:
    if isinstance(item, CloseObservation):
        return item.timestamp, item.close
    if isinstance(item, tuple) and len(item) == 2:
        return item[0], item[1]
    raise TypeError(
        "Cada observación debe ser CloseObservation o una tupla (datetime, close)."
    )


def _truncate_causal_series(
    series: Sequence[PriceSeriesItem],
    *,
    as_of_utc: datetime,
    symbol: str,
) -> list[tuple[datetime, Price]]:
    """Valida orden cronológico y descarta estrictamente todo dato > as_of."""
    truncated: list[tuple[datetime, Price]] = []
    prev_ts: datetime | None = None
    for item in series:
        ts, close = _unpack_observation(item)
        ts_utc = _require_utc_datetime(ts, name=f"timestamp[{symbol}]")
        if prev_ts is not None and ts_utc <= prev_ts:
            raise ValueError(
                f"La serie de {symbol} debe tener timestamps estrictamente crecientes."
            )
        prev_ts = ts_utc
        if ts_utc <= as_of_utc:
            truncated.append((ts_utc, close))
    return truncated


def generate_momentum_signals(
    universe: Sequence[str],
    series_by_symbol: Mapping[str, Sequence[PriceSeriesItem]],
    *,
    as_of: datetime,
    lookback_days: int = DEFAULT_MOMENTUM_LOOKBACK_DAYS,
    open_positions: Collection[str] = (),
) -> MomentumSignalResult:
    """Genera señales causales de ``QUANT_MOMENTUM`` en el instante ``as_of``.

    - Trunca estrictamente todas las series a ``timestamp <= as_of`` (UTC).
    - Alinea las observaciones del universo sobre el calendario común disponible
      hasta ``as_of`` (representando huecos con ``None``).
    - Delega el cálculo del score ajustado por volatilidad, el ranking y la
      selección del cuartil superior a ``app.quant.strategies.cross_sectional_momentum``.
    - Si un símbolo abierto cae fuera del cuartil superior o fuera del universo
      vigente, emite ``CLOSE``. Si ningún símbolo tiene historial suficiente,
      devuelve ``usable=False`` y ``HOLD`` para todos.
    """
    as_of_utc = _require_utc_datetime(as_of, name="as_of")
    if isinstance(universe, (str, bytes)):
        raise TypeError("universe debe ser una secuencia de símbolos, no un string.")
    if isinstance(open_positions, (str, bytes)):
        raise TypeError(
            "open_positions debe ser una colección de símbolos, no un string."
        )
    if type(lookback_days) is not int or not 20 <= lookback_days <= 120:
        raise ValueError("lookback_days debe ser un entero entre 20 y 120.")

    clean_universe: list[str] = []
    seen_universe: set[str] = set()
    for raw_symbol in universe:
        sym = _normalize_symbol(raw_symbol, name="universe[]")
        if sym in seen_universe:
            raise ValueError(f"Símbolo duplicado en universe: {sym}.")
        seen_universe.add(sym)
        clean_universe.append(sym)

    if not clean_universe:
        raise ValueError("universe debe contener al menos un símbolo.")
    if len(clean_universe) > MAX_MOMENTUM_UNIVERSE_SIZE:
        raise ValueError(
            f"universe admite como máximo {MAX_MOMENTUM_UNIVERSE_SIZE} símbolos."
        )

    clean_open_positions: set[str] = {
        _normalize_symbol(raw_symbol, name="open_positions[]")
        for raw_symbol in open_positions
    }

    truncated_by_symbol: dict[str, dict[datetime, Price]] = {}
    calendar_set: set[datetime] = set()
    for sym in clean_universe:
        raw_series = series_by_symbol.get(sym, ())
        causal_points = _truncate_causal_series(
            raw_series, as_of_utc=as_of_utc, symbol=sym
        )
        point_map = {ts: close for ts, close in causal_points}
        truncated_by_symbol[sym] = point_map
        calendar_set.update(point_map.keys())

    calendar = sorted(calendar_set)
    if calendar:
        aligned_top20: dict[str, list[Price]] = {
            sym: [truncated_by_symbol[sym].get(ts) for ts in calendar]
            for sym in clean_universe
        }
        rankings = cross_sectional_momentum(
            aligned_top20,
            as_of=len(calendar) - 1,
            days=lookback_days,
        )
    else:
        rankings = []

    rank_by_symbol: dict[str, tuple[int, MomentumRank]] = {
        item.symbol: (idx + 1, item) for idx, item in enumerate(rankings)
    }
    selected_symbols = tuple(item.symbol for item in rankings if item.weight > 0.0)
    selected_set = set(selected_symbols)
    insufficient_history_symbols = tuple(
        sym for sym in clean_universe if sym not in rank_by_symbol
    )
    usable = len(rankings) > 0

    signals: dict[str, MomentumSymbolSignal] = {}
    for sym in clean_universe:
        in_pos = sym in clean_open_positions
        ranked = rank_by_symbol.get(sym)
        if not usable:
            signals[sym] = MomentumSymbolSignal(
                symbol=sym,
                action="HOLD",
                usable=False,
                in_top_quartile=False,
                rank=None,
                score=None,
                target_weight=0.0,
                reason="INSUFFICIENT_HISTORY",
            )
            continue

        if ranked is None:
            action: SignalAction = "CLOSE" if in_pos else "HOLD"
            signals[sym] = MomentumSymbolSignal(
                symbol=sym,
                action=action,
                usable=False,
                in_top_quartile=False,
                rank=None,
                score=None,
                target_weight=0.0,
                reason="INSUFFICIENT_HISTORY",
            )
            continue

        rank_pos, item = ranked
        in_top_quartile = sym in selected_set
        if in_top_quartile:
            action = "HOLD" if in_pos else "OPEN_LONG"
            reason: MomentumReason = (
                "TOP_QUARTILE_HOLD" if in_pos else "TOP_QUARTILE_ENTRY"
            )
        else:
            action = "CLOSE" if in_pos else "HOLD"
            reason = "ROTATION_EXIT" if in_pos else "NOT_IN_TOP_QUARTILE"

        signals[sym] = MomentumSymbolSignal(
            symbol=sym,
            action=action,
            usable=True,
            in_top_quartile=in_top_quartile,
            rank=rank_pos,
            score=item.score,
            target_weight=item.weight,
            reason=reason,
        )

    for sym in sorted(clean_open_positions - seen_universe):
        action = "CLOSE" if usable else "HOLD"
        reason = "OUT_OF_UNIVERSE_EXIT" if usable else "INSUFFICIENT_HISTORY"
        signals[sym] = MomentumSymbolSignal(
            symbol=sym,
            action=action,
            usable=False,
            in_top_quartile=False,
            rank=None,
            score=None,
            target_weight=0.0,
            reason=reason,
        )

    return MomentumSignalResult(
        as_of=as_of_utc,
        universe=tuple(clean_universe),
        lookback_days=lookback_days,
        usable=usable,
        rankings=tuple(rankings),
        selected_symbols=selected_symbols,
        insufficient_history_symbols=insufficient_history_symbols,
        signals=signals,
    )


def generate_mean_reversion_signal(
    symbol: str,
    series: Sequence[PriceSeriesItem],
    *,
    as_of: datetime,
    window: int = DEFAULT_MEAN_REVERSION_WINDOW,
    in_position: bool = False,
    bars_held: int = 0,
    half_life: float | None = None,
    exit_z: float = DEFAULT_MEAN_REVERSION_EXIT_Z,
) -> MeanReversionSignal:
    """Genera señal causal por símbolo para ``MEAN_REVERSION`` en ``as_of``.

    - Trunca estrictamente ``series`` a ``timestamp <= as_of`` (UTC).
    - Delega Z-Score, Hurst, semivida AR(1), ``enter_long`` y ``time_stop_bars``
      a ``app.quant.strategies.mean_reversion``.
    - Sin posición abierta: emite ``OPEN_LONG`` únicamente si ``mr.enter_long``
      es verdadero (``Z < -2.0``, ``Hurst < 0.45`` y semivida AR(1) válida).
    - Con posición abierta: cierra (``CLOSE``) si el precio revirtió a la media
      (``Z >= exit_z``) o si se cumplió el time-stop por semivida
      (``bars_held >= time_stop_bars``), usando prioritariamente el ``half_life``
      congelado al abrir la posición.
    - Sin historial suficiente: devuelve ``HOLD`` con ``usable=False`` sin
      lanzar excepción (salvo cierre por time-stop si ya había posición abierta
      con ``half_life`` congelado).
    """
    clean_symbol = _normalize_symbol(symbol, name="symbol")
    as_of_utc = _require_utc_datetime(as_of, name="as_of")
    if type(window) is not int or window < 20:
        raise ValueError("window debe ser un entero de al menos 20 barras.")
    if type(in_position) is not bool:
        raise TypeError("in_position debe ser bool.")
    if type(bars_held) is not int or bars_held < 0:
        raise ValueError("bars_held debe ser un entero no negativo.")
    if not in_position and bars_held != 0:
        raise ValueError("bars_held debe ser 0 cuando in_position es False.")

    frozen_half_life: float | None = None
    if half_life is not None:
        frozen_half_life = _validate_finite_float(half_life, name="half_life")
        if frozen_half_life <= 0:
            raise ValueError("half_life debe ser estrictamente positivo.")

    clean_exit_z = _validate_finite_float(exit_z, name="exit_z")
    if clean_exit_z <= -2.0:
        raise ValueError("exit_z debe ser estrictamente mayor que -2.0.")

    causal_points = _truncate_causal_series(
        series, as_of_utc=as_of_utc, symbol=clean_symbol
    )
    closes = [close for _, close in causal_points]
    mr: MeanReversion | None = (
        mean_reversion(closes, as_of=len(closes) - 1, window=window)
        if closes
        else None
    )
    usable = mr is not None

    if not in_position:
        if mr is None:
            return MeanReversionSignal(
                symbol=clean_symbol,
                as_of=as_of_utc,
                action="HOLD",
                usable=False,
                z_score=None,
                hurst=None,
                half_life=None,
                time_stop_bars=None,
                bars_held=0,
                exit_z=clean_exit_z,
                reason="INSUFFICIENT_HISTORY",
            )

        action: SignalAction = "OPEN_LONG" if mr.enter_long else "HOLD"
        reason: MeanReversionReason = (
            "MEAN_REVERSION_ENTRY" if mr.enter_long else "NO_ENTRY_SIGNAL"
        )
        return MeanReversionSignal(
            symbol=clean_symbol,
            as_of=as_of_utc,
            action=action,
            usable=True,
            z_score=mr.z_score,
            hurst=mr.hurst,
            half_life=mr.half_life,
            time_stop_bars=mr.time_stop_bars,
            bars_held=0,
            exit_z=clean_exit_z,
            reason=reason,
        )

    effective_half_life = (
        frozen_half_life
        if frozen_half_life is not None
        else (mr.half_life if mr is not None else None)
    )
    effective_time_stop_bars = (
        ceil(frozen_half_life)
        if frozen_half_life is not None
        else (mr.time_stop_bars if mr is not None else None)
    )

    if mr is not None and mr.z_score >= clean_exit_z:
        action = "CLOSE"
        reason = "MEAN_REVERSION_EXIT"
    elif (
        effective_time_stop_bars is not None
        and bars_held >= effective_time_stop_bars
    ):
        action = "CLOSE"
        reason = "HALF_LIFE_TIME_STOP"
    elif mr is None:
        action = "HOLD"
        reason = "INSUFFICIENT_HISTORY"
    else:
        action = "HOLD"
        reason = "HOLD_POSITION"

    return MeanReversionSignal(
        symbol=clean_symbol,
        as_of=as_of_utc,
        action=action,
        usable=usable,
        z_score=mr.z_score if mr is not None else None,
        hurst=mr.hurst if mr is not None else None,
        half_life=effective_half_life,
        time_stop_bars=effective_time_stop_bars,
        bars_held=bars_held,
        exit_z=clean_exit_z,
        reason=reason,
    )


SignalMode = Literal["QUANT_MOMENTUM", "MEAN_REVERSION"]


@dataclass(frozen=True, slots=True)
class SignalDecision:
    """Decisión única de ``evaluate_signal``.

    ``exit_after_bars`` es el plazo de salida (time-stop) en barras desde la
    apertura: ``ceil(semivida AR(1))`` en ``MEAN_REVERSION`` (congelado si se
    recibió ``time_stop_bars``) y ``None`` en ``QUANT_MOMENTUM``, que sale por
    rotación fuera del cuartil superior.
    """

    action: SignalAction
    exit_after_bars: int | None
    usable: bool
    reason: str


def evaluate_signal(
    *,
    mode: SignalMode,
    symbol: str,
    closes_by_symbol: Mapping[str, Sequence[PriceSeriesItem]],
    universe: Sequence[str],
    as_of: datetime,
    in_position: bool,
    bars_held: int,
    time_stop_bars: int | None,
) -> SignalDecision:
    """Fachada acordada con el integrador: devuelve HOLD, OPEN_LONG o CLOSE.

    Solo usa cierres con ``timestamp <= as_of`` (UTC). ``universe`` es entrada
    (no se consulta ningún ranking). ``time_stop_bars`` es el plazo congelado al
    abrir (``None`` antes de abrir). Delega en ``generate_*`` y no duplica fórmulas.
    """
    clean_symbol = _normalize_symbol(symbol)
    if type(in_position) is not bool:
        raise TypeError("in_position debe ser bool.")
    if time_stop_bars is not None and (
        type(time_stop_bars) is not int or time_stop_bars < 1
    ):
        raise ValueError("time_stop_bars debe ser un entero >= 1 o None.")

    if mode == "QUANT_MOMENTUM":
        result = generate_momentum_signals(
            universe,
            closes_by_symbol,
            as_of=as_of,
            open_positions=(clean_symbol,) if in_position else (),
        )
        sig = result.signals.get(clean_symbol)
        if sig is None:  # fuera del universo y sin posición
            return SignalDecision("HOLD", None, False, "OUT_OF_UNIVERSE")
        return SignalDecision(sig.action, None, sig.usable, sig.reason)

    if mode == "MEAN_REVERSION":
        mr = generate_mean_reversion_signal(
            clean_symbol,
            closes_by_symbol.get(clean_symbol, ()),
            as_of=as_of,
            in_position=in_position,
            bars_held=bars_held if in_position else 0,
            half_life=float(time_stop_bars)
            if in_position and time_stop_bars is not None
            else None,
        )
        return SignalDecision(mr.action, mr.time_stop_bars, mr.usable, mr.reason)

    raise ValueError("mode debe ser QUANT_MOMENTUM o MEAN_REVERSION.")
