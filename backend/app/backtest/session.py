"""Adaptador de sesiones intradiarias y filtros de daytrading para el backtester.

Este módulo adapta :mod:`app.quant.daytrading` y :mod:`app.quant.activity` a una
secuencia de velas intradiarias (``5m`` o ``15m``) para el motor de backtest de
Wiel, operando 100 % en simulación (PAPER, sin órdenes reales, sin red ni base
de datos).

Responsabilidades principales
-----------------------------
1. **Agrupación por sesión local del mercado**:
   Convierte timestamps ``timezone-aware`` (típicamente UTC, compatibles con
   :class:`app.execution.risk.OHLCBar` y :class:`app.schemas.contracts.IndicatorSnapshot`)
   a la zona horaria local del mercado (p. ej. BCBA/BYMA
   ``America/Argentina/Buenos_Aires`` 11:00–17:00, NYSE/NASDAQ
   ``America/New_York`` 09:30–16:00) y agrupa las velas por fecha local de sesión.
2. **Evaluación determinística por vela**:
   Aplica en cada vela las reglas de :func:`app.quant.daytrading.evaluate_daytrading`:
   - Horario local de sesión y bloqueo inicial de 15 minutos (``OPENING_BLACKOUT``).
   - Filtros de actividad: ``RVOL >= 1.3`` y ``ADR% >= 4 * round_trip_cost_pct``,
     convirtiendo ``commission_bps + slippage_bps`` (ida y vuelta) mediante
     :func:`app.quant.activity.bps_to_pct`.
   - Ranking Top 10/20 por volumen cuando se informa (o de forma obligatoria si
     ``require_top_volume=True``).
   - Ventana de cierre EOD (``EOD_FLAT``, últimos 15 minutos antes del cierre)
     con prioridad absoluta sobre nuevas señales.
3. **Prevención de ejecuciones después del cierre (modelo señal en ``i`` → fill en ``i+1``)**:
   Cuando el simulador evalúa la señal al cierre de la vela ``i`` y ejecuta en
   la apertura de la vela ``i+1``:
   - Se bloquea cualquier nueva entrada si la vela ``i+1`` pertenece a otra
     sesión, no existe, cae en ``EOD_FLAT`` o cae fuera del horario regular
     (``CLOSED``).
   - Los cierres forzados (``EOD_FLAT`` o sesión truncada) se ejecutan en el
     ``close`` de la vela ``i`` (``SessionCloseExecution.BAR_CLOSE``), nunca
     diferidos a ``i+1``.
4. **Caso borde crítico — última vela ausente / sesión truncada**:
   Si por feriado media jornada, corte de datos o iliquidez no llega ninguna
   vela dentro de la ventana ``EOD_FLAT`` y la última vela disponible de la
   sesión termina antes de ``eod_flat_start``, el módulo marca
   ``is_truncated_session=True`` y ``missing_eod_window=True``, bloquea nuevas
   entradas y fuerza el cierre al ``close`` de esa última vela disponible para
   no arrastrar posiciones overnight ni ejecutar después del cierre.

Convención de unidades
----------------------
- ``timestamp`` / ``next_bar_timestamp``: ``datetime`` con ``tzinfo`` obligatorio
  (UTC recomendado; se rechazan ``datetime`` naive con ``ValueError``).
- ``adr_pct``: puntos porcentuales (``2.5`` = ``2.5 %``, no ``0.025``).
- ``rvol``: ratio adimensional ``>= 0`` (``1.3`` = 130 % del promedio histórico).
- ``commission_bps`` y ``slippage_bps``: puntos básicos totales **ida y vuelta**
  (``100 bps = 1.0 %``). El costo total ida y vuelta en puntos porcentuales es
  ``bps_to_pct(commission_bps + slippage_bps)``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from enum import Enum
from math import isfinite
from typing import Any, Literal
from zoneinfo import ZoneInfo

from app.execution import risk
from app.quant.activity import NumericInput, bps_to_pct
from app.quant.daytrading import (
    DEFAULT_EOD_FLAT_MINUTES,
    DEFAULT_OPENING_BLACKOUT_MINUTES,
    DaytradingBlockReason,
    DaytradingConfig,
    DaytradingDecision,
    DaytradingEvaluation,
    SessionPhase,
    evaluate_daytrading,
    evaluate_session_window,
    normalize_symbol,
)
from app.schemas.contracts import IndicatorSnapshot

IntradayTimeframe = Literal["5m", "15m"]
SUPPORTED_INTRADAY_TIMEFRAMES: frozenset[str] = frozenset({"5m", "15m"})


class SessionGateReason(str, Enum):
    """Motivos de compuerta/cierre específicos de la secuencia intradiaria."""

    NEXT_BAR_IN_EOD_FLAT = "NEXT_BAR_IN_EOD_FLAT"
    NEXT_BAR_OUTSIDE_SESSION = "NEXT_BAR_OUTSIDE_SESSION"
    LAST_BAR_OF_SESSION = "LAST_BAR_OF_SESSION"
    TRUNCATED_SESSION_LAST_BAR = "TRUNCATED_SESSION_LAST_BAR"


class SessionCloseExecution(str, Enum):
    """Punto de ejecución recomendado para un cierre forzado intradiario."""

    BAR_CLOSE = "BAR_CLOSE"


@dataclass(frozen=True, slots=True)
class MarketSessionSchedule:
    """Horario regular de sesión local para un mercado bursátil."""

    market: str
    timezone_name: str
    open_time: time
    close_time: time

    def __post_init__(self) -> None:
        if not isinstance(self.market, str) or not self.market.strip():
            raise ValueError("market debe ser una cadena no vacía")
        if not isinstance(self.timezone_name, str) or not self.timezone_name.strip():
            raise ValueError("timezone_name debe ser un nombre IANA no vacío")
        if not isinstance(self.open_time, time) or self.open_time.tzinfo is not None:
            raise ValueError("open_time debe ser datetime.time local sin tzinfo")
        if not isinstance(self.close_time, time) or self.close_time.tzinfo is not None:
            raise ValueError("close_time debe ser datetime.time local sin tzinfo")
        if self.close_time <= self.open_time:
            raise ValueError("close_time debe ser estrictamente posterior a open_time")
        # Valida existencia de la zona horaria IANA al instanciar.
        ZoneInfo(self.timezone_name)
        object.__setattr__(self, "market", self.market.strip().upper())

    @property
    def tzinfo(self) -> ZoneInfo:
        """Devuelve la instancia ``ZoneInfo`` del mercado."""
        return ZoneInfo(self.timezone_name)


MARKET_SESSION_SCHEDULES: Mapping[str, MarketSessionSchedule] = {
    "BCBA": MarketSessionSchedule(
        market="BCBA",
        timezone_name="America/Argentina/Buenos_Aires",
        open_time=time(11, 0),
        close_time=time(17, 0),
    ),
    "BYMA": MarketSessionSchedule(
        market="BYMA",
        timezone_name="America/Argentina/Buenos_Aires",
        open_time=time(11, 0),
        close_time=time(17, 0),
    ),
    "NYSE": MarketSessionSchedule(
        market="NYSE",
        timezone_name="America/New_York",
        open_time=time(9, 30),
        close_time=time(16, 0),
    ),
    "NASDAQ": MarketSessionSchedule(
        market="NASDAQ",
        timezone_name="America/New_York",
        open_time=time(9, 30),
        close_time=time(16, 0),
    ),
    "US": MarketSessionSchedule(
        market="US",
        timezone_name="America/New_York",
        open_time=time(9, 30),
        close_time=time(16, 0),
    ),
}


def _require_aware_datetime(value: Any, name: str) -> datetime:
    if not isinstance(value, datetime):
        raise TypeError(
            f"{name} debe ser datetime con zona horaria; se recibió {type(value).__name__}"
        )
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(
            f"{name} debe ser timezone-aware (tzinfo y utcoffset); no se aceptan datetimes naive"
        )
    return value


def _require_non_negative_bps(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise TypeError(f"{name} no puede ser booleano")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"{name} debe ser un número finito >= 0; se recibió {value!r}")
        num = float(value)
    elif isinstance(value, (int, float)):
        num = float(value)
    else:
        raise TypeError(
            f"{name} debe ser numérico (int, float, Decimal); se recibió {type(value).__name__}"
        )
    if not isfinite(num) or num < 0.0:
        raise ValueError(f"{name} debe ser un número finito >= 0; se recibió {value!r}")
    return 0.0 if num == 0.0 else num


def resolve_market_schedule(
    market: str | MarketSessionSchedule,
) -> MarketSessionSchedule:
    """Resuelve un nombre de mercado conocido o retorna un ``MarketSessionSchedule``."""
    if isinstance(market, MarketSessionSchedule):
        return market
    if not isinstance(market, str) or not market.strip():
        raise ValueError("market debe ser un nombre de mercado válido o MarketSessionSchedule")
    key = market.strip().upper()
    if key not in MARKET_SESSION_SCHEDULES:
        supported = ", ".join(sorted(MARKET_SESSION_SCHEDULES))
        raise ValueError(
            f"Mercado no reconocido: {market!r}. Soportados: {supported} "
            "(o pase una instancia de MarketSessionSchedule)."
        )
    return MARKET_SESSION_SCHEDULES[key]


def build_session_bounds(
    session_date: date,
    schedule: str | MarketSessionSchedule,
    *,
    session_overrides: Mapping[date, tuple[time, time]] | None = None,
) -> tuple[datetime, datetime]:
    """Construye ``(session_open, session_close)`` locales timezone-aware para una fecha."""
    if not isinstance(session_date, date) or isinstance(session_date, datetime):
        raise TypeError("session_date debe ser datetime.date (no datetime)")
    resolved = resolve_market_schedule(schedule)
    if session_overrides is not None and session_date in session_overrides:
        open_t, close_t = session_overrides[session_date]
        if not isinstance(open_t, time) or open_t.tzinfo is not None:
            raise ValueError("override open_time debe ser datetime.time local sin tzinfo")
        if not isinstance(close_t, time) or close_t.tzinfo is not None:
            raise ValueError("override close_time debe ser datetime.time local sin tzinfo")
        if close_t <= open_t:
            raise ValueError("override close_time debe ser estrictamente posterior a open_time")
    else:
        open_t, close_t = resolved.open_time, resolved.close_time

    tz = resolved.tzinfo
    session_open = datetime.combine(session_date, open_t, tzinfo=tz)
    session_close = datetime.combine(session_date, close_t, tzinfo=tz)
    if session_close.astimezone(timezone.utc) <= session_open.astimezone(timezone.utc):
        raise ValueError(
            "session_close debe ser estrictamente posterior a session_open en UTC"
        )
    return session_open, session_close


@dataclass(frozen=True, slots=True)
class IntradaySessionConfig:
    """Configuración de evaluación de sesiones intradiarias para el backtester.

    Atributos:
        market: Nombre de mercado (``"BCBA"``, ``"BYMA"``, ``"NYSE"``,
            ``"NASDAQ"``, ``"US"``) o :class:`MarketSessionSchedule`.
        timeframe: Marco temporal intradiario admitido (``"5m"`` o ``"15m"``).
        daytrading: Configuración de filtros de :class:`app.quant.daytrading.DaytradingConfig`.
        commission_bps: Comisión total **ida y vuelta** en puntos básicos.
        slippage_bps: Deslizamiento total **ida y vuelta** en puntos básicos.
        require_top_volume: Si es ``True``, exige informar ranking Top N o
            ``is_in_top_volume`` (bloquea con ``MISSING_TOP_VOLUME`` si falta).
            Si es ``False`` (default), solo aplica el filtro Top N cuando el
            llamador informa ``ranked_symbols`` / ``is_in_top_volume``.
        session_overrides: Mapa opcional ``{fecha_local: (open_time, close_time)}``
            para medias jornadas o horarios especiales conocidos de antemano.
    """

    market: str | MarketSessionSchedule = "BCBA"
    timeframe: IntradayTimeframe = "5m"
    daytrading: DaytradingConfig = field(default_factory=DaytradingConfig)
    commission_bps: float = 0.0
    slippage_bps: float = 0.0
    require_top_volume: bool = False
    session_overrides: Mapping[date, tuple[time, time]] | None = None

    def __post_init__(self) -> None:
        resolved_schedule = resolve_market_schedule(self.market)
        if self.timeframe not in SUPPORTED_INTRADAY_TIMEFRAMES:
            raise ValueError(
                f"timeframe debe ser '5m' o '15m'; se recibió {self.timeframe!r}"
            )
        if not isinstance(self.daytrading, DaytradingConfig):
            raise TypeError(
                f"daytrading debe ser DaytradingConfig; se recibió {type(self.daytrading).__name__}"
            )
        comm = _require_non_negative_bps(self.commission_bps, "commission_bps")
        slip = _require_non_negative_bps(self.slippage_bps, "slippage_bps")
        if not isinstance(self.require_top_volume, bool):
            raise TypeError("require_top_volume debe ser booleano")
        if self.session_overrides is not None and not isinstance(
            self.session_overrides, Mapping
        ):
            raise TypeError("session_overrides debe ser un Mapping o None")

        object.__setattr__(self, "market", resolved_schedule)
        object.__setattr__(self, "commission_bps", comm)
        object.__setattr__(self, "slippage_bps", slip)

    @property
    def schedule(self) -> MarketSessionSchedule:
        """Devuelve el :class:`MarketSessionSchedule` resuelto."""
        assert isinstance(self.market, MarketSessionSchedule)
        return self.market

    @property
    def round_trip_cost_bps(self) -> float:
        """Costo total ida y vuelta (comisión + slippage) en puntos básicos."""
        return self.commission_bps + self.slippage_bps

    @property
    def round_trip_cost_pct(self) -> float:
        """Costo total ida y vuelta en puntos porcentuales (``100 bps = 1.0 %``)."""
        return bps_to_pct(self.round_trip_cost_bps)


@dataclass(frozen=True, slots=True)
class LocalSessionGroup:
    """Resumen de velas agrupadas por fecha local de sesión bursátil."""

    session_date: date
    market: str
    timezone_name: str
    session_open: datetime
    session_close: datetime
    opening_blackout_end: datetime
    eod_flat_start: datetime
    indices: tuple[int, ...]
    timestamps_utc: tuple[datetime, ...]
    timestamps_local: tuple[datetime, ...]
    has_eod_window_bar: bool
    is_truncated_session: bool


@dataclass(frozen=True, slots=True)
class SessionBarEvaluation:
    """Resultado determinístico de evaluar una vela intradiaria en el backtest."""

    index: int
    symbol: str
    timeframe: IntradayTimeframe
    timestamp_utc: datetime
    timestamp_local: datetime
    session_date: date
    session_open: datetime
    session_close: datetime
    phase: SessionPhase
    is_last_bar_of_session: bool
    is_truncated_session: bool
    missing_eod_window: bool
    executable: bool
    next_bar_timestamp_utc: datetime | None
    next_bar_in_same_session: bool
    next_bar_phase: SessionPhase | None
    daytrading_enabled: bool
    has_open_position: bool
    decision: DaytradingDecision
    allow_entry: bool
    can_schedule_next_bar_entry: bool
    must_close_if_open: bool
    force_close: bool
    close_execution: SessionCloseExecution | None
    exit_reason: risk.ExitReason | None
    round_trip_cost_bps: float
    round_trip_cost_pct: float
    top_volume_checked: bool
    block_reasons: tuple[DaytradingBlockReason | SessionGateReason, ...]
    close_reason: DaytradingBlockReason | SessionGateReason | None
    daytrading_evaluation: DaytradingEvaluation

    @property
    def round_trip_cost_rate(self) -> float:
        """Costo ida y vuelta como tasa decimal (``50 bps = 0.005``)."""
        return self.round_trip_cost_bps / 10_000.0


@dataclass(frozen=True, slots=True)
class IntradaySessionEvaluation:
    """Evaluación completa de una serie intradiaria agrupada por sesión local."""

    symbol: str
    market: str
    timezone_name: str
    timeframe: IntradayTimeframe
    daytrading_enabled: bool
    round_trip_cost_bps: float
    round_trip_cost_pct: float
    sessions: tuple[LocalSessionGroup, ...]
    bars: tuple[SessionBarEvaluation, ...]


def _extract_bar_timestamp(item: Any, idx: int) -> datetime:
    """Extrae un timestamp timezone-aware desde OHLCBar, Session, Snapshot, Mapping o datetime."""
    raw: Any
    if isinstance(item, datetime):
        raw = item
    elif isinstance(item, Mapping):
        if "timestamp" not in item:
            raise KeyError(f"Falta 'timestamp' en la vela índice {idx}")
        raw = item["timestamp"]
    elif hasattr(item, "timestamp") and getattr(item, "timestamp") is not None:
        raw = getattr(item, "timestamp")
    elif hasattr(item, "bar") and getattr(item.bar, "timestamp", None) is not None:
        raw = item.bar.timestamp
    elif hasattr(item, "snapshot") and getattr(item.snapshot, "timestamp", None) is not None:
        raw = item.snapshot.timestamp
    else:
        raise ValueError(
            f"La vela índice {idx} debe incluir un timestamp timezone-aware "
            "(atributo .timestamp, .bar.timestamp, .snapshot.timestamp o clave 'timestamp')."
        )
    return _require_aware_datetime(raw, f"bars[{idx}].timestamp")


def _extract_optional_snapshot(item: Any) -> IndicatorSnapshot | None:
    if isinstance(item, IndicatorSnapshot):
        return item
    snap = getattr(item, "snapshot", None)
    if isinstance(snap, IndicatorSnapshot):
        return snap
    return None


def group_bars_by_local_session(
    bars: Sequence[Any],
    schedule: str | MarketSessionSchedule,
    *,
    opening_blackout_minutes: float = DEFAULT_OPENING_BLACKOUT_MINUTES,
    eod_flat_minutes: float = DEFAULT_EOD_FLAT_MINUTES,
    session_overrides: Mapping[date, tuple[time, time]] | None = None,
) -> tuple[LocalSessionGroup, ...]:
    """Agrupa una secuencia cronológica de velas por fecha local de sesión.

    Acepta secuencias de :class:`app.execution.risk.OHLCBar`,
    :class:`app.schemas.contracts.IndicatorSnapshot`, objetos compuestos con
    ``.bar`` / ``.snapshot`` (compatibles con ``runner.Session``), diccionarios
    con ``"timestamp"`` o ``datetime`` timezone-aware.

    Valida que todos los timestamps sean timezone-aware y estén ordenados de
    forma no decreciente en UTC. Detecta además si cada sesión tuvo al menos
    una vela en ventana ``EOD_FLAT`` (``has_eod_window_bar``) o si la sesión
    quedó truncada antes de ``eod_flat_start`` (``is_truncated_session``).
    """
    resolved = resolve_market_schedule(schedule)
    if not bars:
        return ()

    tz = resolved.tzinfo
    grouped_indices: list[tuple[date, list[int], list[datetime], list[datetime]]] = []
    prev_utc: datetime | None = None

    for idx, item in enumerate(bars):
        ts = _extract_bar_timestamp(item, idx)
        ts_utc = ts.astimezone(timezone.utc)
        if prev_utc is not None and ts_utc < prev_utc:
            raise ValueError(
                "Las velas deben estar ordenadas cronológicamente de forma no decreciente "
                f"(índice {idx}: {ts_utc.isoformat()} < {prev_utc.isoformat()})."
            )
        prev_utc = ts_utc
        ts_local = ts_utc.astimezone(tz)
        s_date = ts_local.date()

        if not grouped_indices or grouped_indices[-1][0] != s_date:
            grouped_indices.append((s_date, [idx], [ts_utc], [ts_local]))
        else:
            grouped_indices[-1][1].append(idx)
            grouped_indices[-1][2].append(ts_utc)
            grouped_indices[-1][3].append(ts_local)

    groups: list[LocalSessionGroup] = []
    for s_date, indices, ts_utcs, ts_locals in grouped_indices:
        s_open, s_close = build_session_bounds(
            s_date, resolved, session_overrides=session_overrides
        )
        open_utc = s_open.astimezone(timezone.utc)
        close_utc = s_close.astimezone(timezone.utc)
        blackout_end = min(
            close_utc, open_utc + timedelta(minutes=opening_blackout_minutes)
        ).astimezone(tz)
        eod_start = max(
            open_utc, close_utc - timedelta(minutes=eod_flat_minutes)
        ).astimezone(tz)

        has_eod_bar = False
        last_regular_phase: SessionPhase | None = None
        for ts_utc in ts_utcs:
            win = evaluate_session_window(
                ts_utc,
                s_open,
                s_close,
                opening_blackout_minutes=opening_blackout_minutes,
                eod_flat_minutes=eod_flat_minutes,
            )
            if win.phase == SessionPhase.EOD_FLAT:
                has_eod_bar = True
            if win.phase in (
                SessionPhase.OPENING_BLACKOUT,
                SessionPhase.ACTIVE,
                SessionPhase.EOD_FLAT,
            ):
                last_regular_phase = win.phase

        is_truncated = (
            last_regular_phase is not None
            and last_regular_phase in (SessionPhase.OPENING_BLACKOUT, SessionPhase.ACTIVE)
            and not has_eod_bar
        )

        groups.append(
            LocalSessionGroup(
                session_date=s_date,
                market=resolved.market,
                timezone_name=resolved.timezone_name,
                session_open=s_open,
                session_close=s_close,
                opening_blackout_end=blackout_end,
                eod_flat_start=eod_start,
                indices=tuple(indices),
                timestamps_utc=tuple(ts_utcs),
                timestamps_local=tuple(ts_locals),
                has_eod_window_bar=has_eod_bar,
                is_truncated_session=is_truncated,
            )
        )

    return tuple(groups)


def evaluate_intraday_bar(
    symbol: str,
    timestamp: datetime,
    *,
    config: IntradaySessionConfig,
    has_open_position: bool = False,
    rvol: NumericInput | None = None,
    adr_pct: NumericInput | None = None,
    ranked_symbols: Iterable[Any] | Any | None = None,
    is_in_top_volume: bool | None = None,
    next_bar_timestamp: datetime | None = None,
    index: int = 0,
    session_bounds: tuple[datetime, datetime] | None = None,
) -> SessionBarEvaluation:
    """Evalúa los filtros de sesión y cierre EOD para una vela intradiaria.

    Pensada para integrarse barra a barra en el bucle de simulación (señal al
    cierre de la vela ``i``, ejecución en la apertura de la vela ``i+1``).

    Reglas críticas aplicadas cuando ``config.daytrading.daytrading_enabled=True``:
    - Bloquea entradas en ``OPENING_BLACKOUT`` (primeros 15 min), ``EOD_FLAT``
      (últimos 15 min), ``PRE_SESSION`` y ``CLOSED``.
    - Exige ``RVOL >= min_rvol`` (1.3) y ``ADR% >= min_adr_cost_multiple * round_trip_cost_pct``
      (4× costo total ida y vuelta ``commission_bps + slippage_bps``).
    - Aplica Top 10/20 si se informa ``ranked_symbols`` / ``is_in_top_volume`` o
      si ``config.require_top_volume=True``.
    - Bloquea nuevas aperturas si la siguiente vela ``i+1`` cae en ``EOD_FLAT``,
      pertenece a otra sesión, cae fuera de horario regular (``CLOSED``) o no
      existe (evita abrir posiciones que se ejecutarían post-cierre u overnight).
    - Si falta la vela de la ventana ``EOD_FLAT`` (última vela disponible de la
      sesión antes de ``eod_flat_start``), fuerza el cierre al ``close`` de esta
      vela (``TRUNCATED_SESSION_LAST_BAR``) con prioridad absoluta sobre señales.
    """
    if not isinstance(config, IntradaySessionConfig):
        raise TypeError(
            f"config debe ser IntradaySessionConfig; se recibió {type(config).__name__}"
        )
    if not isinstance(has_open_position, bool):
        raise TypeError("has_open_position debe ser booleano")

    norm_symbol = normalize_symbol(symbol)
    ts = _require_aware_datetime(timestamp, "timestamp")
    ts_utc = ts.astimezone(timezone.utc)

    schedule = config.schedule
    tz = schedule.tzinfo
    ts_local = ts_utc.astimezone(tz)
    session_date = ts_local.date()

    if session_bounds is not None:
        session_open = _require_aware_datetime(session_bounds[0], "session_open")
        session_close = _require_aware_datetime(session_bounds[1], "session_close")
    else:
        session_open, session_close = build_session_bounds(
            session_date,
            schedule,
            session_overrides=config.session_overrides,
        )

    next_ts_utc: datetime | None = None
    next_in_same_session = False
    next_phase: SessionPhase | None = None

    if next_bar_timestamp is not None:
        next_ts = _require_aware_datetime(next_bar_timestamp, "next_bar_timestamp")
        next_ts_utc = next_ts.astimezone(timezone.utc)
        if next_ts_utc < ts_utc:
            raise ValueError(
                "next_bar_timestamp no puede ser anterior a timestamp "
                f"({next_ts_utc.isoformat()} < {ts_utc.isoformat()})."
            )
        next_local = next_ts_utc.astimezone(tz)
        next_in_same_session = next_local.date() == session_date
        if next_in_same_session:
            next_win = evaluate_session_window(
                next_ts_utc,
                session_open,
                session_close,
                opening_blackout_minutes=config.daytrading.opening_blackout_minutes,
                eod_flat_minutes=config.daytrading.eod_flat_minutes,
            )
            next_phase = next_win.phase

    top_volume_provided = ranked_symbols is not None or is_in_top_volume is not None
    top_volume_checked = top_volume_provided or config.require_top_volume

    dt_ranked_symbols = ranked_symbols
    dt_is_in_top_volume = is_in_top_volume
    if (
        config.daytrading.daytrading_enabled
        and not top_volume_provided
        and not config.require_top_volume
    ):
        # Si el ranking no se informó y no es obligatorio, evitamos bloquear por MISSING_TOP_VOLUME.
        dt_is_in_top_volume = True

    dt_eval = evaluate_daytrading(
        norm_symbol,
        ts_utc,
        session_open,
        session_close,
        has_open_position=has_open_position,
        rvol=rvol,
        adr_pct=adr_pct,
        commission_bps=config.round_trip_cost_bps,
        ranked_symbols=dt_ranked_symbols,
        is_in_top_volume=dt_is_in_top_volume,
        config=config.daytrading,
    )
    assert dt_eval.session_window is not None
    phase = dt_eval.session_window.phase

    in_regular_session = phase in (
        SessionPhase.OPENING_BLACKOUT,
        SessionPhase.ACTIVE,
        SessionPhase.EOD_FLAT,
    )
    is_last_bar_of_session = (
        next_ts_utc is None
        or not next_in_same_session
        or (in_regular_session and next_phase == SessionPhase.CLOSED)
    )
    missing_eod_window = is_last_bar_of_session and phase in (
        SessionPhase.OPENING_BLACKOUT,
        SessionPhase.ACTIVE,
    )
    is_truncated_session = missing_eod_window

    if not config.daytrading.daytrading_enabled:
        return SessionBarEvaluation(
            index=index,
            symbol=norm_symbol,
            timeframe=config.timeframe,
            timestamp_utc=ts_utc,
            timestamp_local=ts_local,
            session_date=session_date,
            session_open=session_open,
            session_close=session_close,
            phase=phase,
            is_last_bar_of_session=is_last_bar_of_session,
            is_truncated_session=is_truncated_session,
            missing_eod_window=missing_eod_window,
            executable=in_regular_session,
            next_bar_timestamp_utc=next_ts_utc,
            next_bar_in_same_session=next_in_same_session,
            next_bar_phase=next_phase,
            daytrading_enabled=False,
            has_open_position=has_open_position,
            decision=DaytradingDecision.DISABLED,
            allow_entry=True,
            can_schedule_next_bar_entry=True,
            must_close_if_open=False,
            force_close=False,
            close_execution=None,
            exit_reason=None,
            round_trip_cost_bps=config.round_trip_cost_bps,
            round_trip_cost_pct=config.round_trip_cost_pct,
            top_volume_checked=top_volume_checked,
            block_reasons=(),
            close_reason=None,
            daytrading_evaluation=dt_eval,
        )

    extra_reasons: list[SessionGateReason] = []
    if is_last_bar_of_session:
        extra_reasons.append(SessionGateReason.LAST_BAR_OF_SESSION)
        if is_truncated_session:
            extra_reasons.append(SessionGateReason.TRUNCATED_SESSION_LAST_BAR)
    elif next_phase == SessionPhase.EOD_FLAT:
        extra_reasons.append(SessionGateReason.NEXT_BAR_IN_EOD_FLAT)
    elif next_phase in (SessionPhase.CLOSED, SessionPhase.PRE_SESSION):
        extra_reasons.append(SessionGateReason.NEXT_BAR_OUTSIDE_SESSION)

    all_block_reasons: tuple[DaytradingBlockReason | SessionGateReason, ...] = (
        tuple(dt_eval.block_reasons) + tuple(extra_reasons)
    )

    must_close_if_open = (
        dt_eval.session_window.should_close_open_position or is_truncated_session
    )

    close_reason: DaytradingBlockReason | SessionGateReason | None = None
    close_execution: SessionCloseExecution | None = None
    exit_reason: risk.ExitReason | None = None
    if must_close_if_open:
        close_execution = SessionCloseExecution.BAR_CLOSE
        exit_reason = risk.ExitReason.EOD_FLAT
        if phase == SessionPhase.PRE_SESSION:
            close_reason = DaytradingBlockReason.PRE_SESSION
        elif phase == SessionPhase.EOD_FLAT:
            close_reason = DaytradingBlockReason.EOD_FLAT
        elif phase == SessionPhase.CLOSED:
            close_reason = DaytradingBlockReason.SESSION_CLOSED
        else:
            close_reason = SessionGateReason.TRUNCATED_SESSION_LAST_BAR

    # Prioridad absoluta al cierre cuando existe posición abierta.
    if has_open_position and must_close_if_open:
        decision = (
            DaytradingDecision.CLOSE
            if phase == SessionPhase.PRE_SESSION
            else DaytradingDecision.FORCE_CLOSE_EOD
        )
        return SessionBarEvaluation(
            index=index,
            symbol=norm_symbol,
            timeframe=config.timeframe,
            timestamp_utc=ts_utc,
            timestamp_local=ts_local,
            session_date=session_date,
            session_open=session_open,
            session_close=session_close,
            phase=phase,
            is_last_bar_of_session=is_last_bar_of_session,
            is_truncated_session=is_truncated_session,
            missing_eod_window=missing_eod_window,
            executable=in_regular_session,
            next_bar_timestamp_utc=next_ts_utc,
            next_bar_in_same_session=next_in_same_session,
            next_bar_phase=next_phase,
            daytrading_enabled=True,
            has_open_position=True,
            decision=decision,
            allow_entry=False,
            can_schedule_next_bar_entry=False,
            must_close_if_open=True,
            force_close=True,
            close_execution=close_execution,
            exit_reason=exit_reason,
            round_trip_cost_bps=config.round_trip_cost_bps,
            round_trip_cost_pct=config.round_trip_cost_pct,
            top_volume_checked=top_volume_checked,
            block_reasons=all_block_reasons,
            close_reason=close_reason,
            daytrading_evaluation=dt_eval,
        )

    allow_entry = len(all_block_reasons) == 0
    if has_open_position:
        decision = DaytradingDecision.HOLD
    else:
        decision = (
            DaytradingDecision.ALLOW_ENTRY
            if allow_entry
            else DaytradingDecision.BLOCK_ENTRY
        )

    return SessionBarEvaluation(
        index=index,
        symbol=norm_symbol,
        timeframe=config.timeframe,
        timestamp_utc=ts_utc,
        timestamp_local=ts_local,
        session_date=session_date,
        session_open=session_open,
        session_close=session_close,
        phase=phase,
        is_last_bar_of_session=is_last_bar_of_session,
        is_truncated_session=is_truncated_session,
        missing_eod_window=missing_eod_window,
        executable=in_regular_session,
        next_bar_timestamp_utc=next_ts_utc,
        next_bar_in_same_session=next_in_same_session,
        next_bar_phase=next_phase,
        daytrading_enabled=True,
        has_open_position=has_open_position,
        decision=decision,
        allow_entry=allow_entry,
        can_schedule_next_bar_entry=allow_entry,
        must_close_if_open=must_close_if_open,
        force_close=False,
        close_execution=close_execution,
        exit_reason=exit_reason,
        round_trip_cost_bps=config.round_trip_cost_bps,
        round_trip_cost_pct=config.round_trip_cost_pct,
        top_volume_checked=top_volume_checked,
        block_reasons=all_block_reasons,
        close_reason=close_reason,
        daytrading_evaluation=dt_eval,
    )


def evaluate_intraday_session_bars(
    symbol: str,
    bars: Sequence[risk.OHLCBar | Any],
    *,
    config: IntradaySessionConfig,
    snapshots: Sequence[IndicatorSnapshot | None] | None = None,
    rvols: Sequence[NumericInput | None] | None = None,
    adr_pcts: Sequence[NumericInput | None] | None = None,
    has_open_position_by_bar: Sequence[bool] | None = None,
    ranked_symbols_by_date: Mapping[date, Iterable[Any] | Any] | None = None,
    ranked_symbols: Iterable[Any] | Any | None = None,
    is_in_top_volume: bool | None = None,
) -> IntradaySessionEvaluation:
    """Agrupa por sesión local y evalúa toda una secuencia de velas intradiarias.

    Compatible con ``OHLCBar`` + ``IndicatorSnapshot`` (alineados por índice) o
    con objetos compuestos que expongan ``.bar`` y ``.snapshot`` (como
    ``runner.Session``).
    """
    if not isinstance(config, IntradaySessionConfig):
        raise TypeError(
            f"config debe ser IntradaySessionConfig; se recibió {type(config).__name__}"
        )
    norm_symbol = normalize_symbol(symbol)
    n = len(bars)

    if snapshots is not None and len(snapshots) != n:
        raise ValueError("snapshots debe tener la misma longitud que bars")
    if rvols is not None and len(rvols) != n:
        raise ValueError("rvols debe tener la misma longitud que bars")
    if adr_pcts is not None and len(adr_pcts) != n:
        raise ValueError("adr_pcts debe tener la misma longitud que bars")
    if has_open_position_by_bar is not None and len(has_open_position_by_bar) != n:
        raise ValueError("has_open_position_by_bar debe tener la misma longitud que bars")

    sessions = group_bars_by_local_session(
        bars,
        config.schedule,
        opening_blackout_minutes=config.daytrading.opening_blackout_minutes,
        eod_flat_minutes=config.daytrading.eod_flat_minutes,
        session_overrides=config.session_overrides,
    )

    timestamps_utc = [
        _extract_bar_timestamp(item, idx).astimezone(timezone.utc)
        for idx, item in enumerate(bars)
    ]

    tz = config.schedule.tzinfo
    evaluations: list[SessionBarEvaluation] = []
    for idx, item in enumerate(bars):
        ts_utc = timestamps_utc[idx]
        next_ts_utc = timestamps_utc[idx + 1] if idx + 1 < n else None

        snap = snapshots[idx] if snapshots is not None else _extract_optional_snapshot(item)
        if snap is not None:
            snap_ts_utc = _require_aware_datetime(
                snap.timestamp, f"snapshots[{idx}].timestamp"
            ).astimezone(timezone.utc)
            if snap_ts_utc != ts_utc:
                raise ValueError(
                    f"Desalineación temporal en índice {idx}: "
                    f"bar={ts_utc.isoformat()} != snapshot={snap_ts_utc.isoformat()}"
                )

        if rvols is not None:
            rvol_val = rvols[idx]
        elif snap is not None:
            rvol_val = snap.rvol
        elif isinstance(item, Mapping):
            rvol_val = item.get("rvol")
        else:
            rvol_val = getattr(item, "rvol", None)

        if adr_pcts is not None:
            adr_val = adr_pcts[idx]
        elif snap is not None:
            adr_val = snap.adr_pct
        elif isinstance(item, Mapping):
            adr_val = item.get("adr_pct")
        else:
            adr_val = getattr(item, "adr_pct", None)

        has_open = (
            has_open_position_by_bar[idx]
            if has_open_position_by_bar is not None
            else False
        )

        s_date = ts_utc.astimezone(tz).date()
        bar_ranked = (
            ranked_symbols_by_date.get(s_date)
            if ranked_symbols_by_date is not None
            else ranked_symbols
        )

        ev = evaluate_intraday_bar(
            norm_symbol,
            ts_utc,
            config=config,
            has_open_position=has_open,
            rvol=rvol_val,
            adr_pct=adr_val,
            ranked_symbols=bar_ranked,
            is_in_top_volume=is_in_top_volume,
            next_bar_timestamp=next_ts_utc,
            index=idx,
        )
        evaluations.append(ev)

    return IntradaySessionEvaluation(
        symbol=norm_symbol,
        market=config.schedule.market,
        timezone_name=config.schedule.timezone_name,
        timeframe=config.timeframe,
        daytrading_enabled=config.daytrading.daytrading_enabled,
        round_trip_cost_bps=config.round_trip_cost_bps,
        round_trip_cost_pct=config.round_trip_cost_pct,
        sessions=sessions,
        bars=tuple(evaluations),
    )


def _resolve_rank(rank: Any) -> int | None:
    """Acepta ``None``, un entero >= 1 o un objeto con ``.rank`` (``VolumeRank``)."""
    if rank is None:
        return None
    raw = getattr(rank, "rank", rank)
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:
        raise ValueError(f"rank debe ser un entero >= 1 o None; se recibió {rank!r}")
    return raw


def evaluate_session(
    *,
    bars: Sequence[risk.OHLCBar],
    snapshots: Sequence[IndicatorSnapshot],
    session_open: datetime,
    session_close: datetime,
    rank: Any,
    commission_bps: NumericInput,
    slippage_bps: NumericInput = 0.0,
    daytrading: DaytradingConfig | None = None,
    has_open_position_by_bar: Sequence[bool] | None = None,
) -> tuple[SessionBarEvaluation, ...]:
    """Evalúa UNA sesión intradiaria y devuelve una decisión por vela.

    Es el punto de entrada para el integrador (``feat/backtest-integracion``).
    No consulta base de datos ni red y no emite órdenes (solo simulación).

    Args:
        bars: velas cerradas de ``5m`` o ``15m`` de un solo símbolo y de una sola
            sesión local, en orden cronológico, con ``timestamp`` aware.
        snapshots: un :class:`IndicatorSnapshot` por vela, mismo orden, con el
            mismo ``timestamp`` (se valida) y ``timeframe`` ``5m``/``15m``. De
            ahí salen ``rvol`` y ``adr_pct`` (``adr_pct`` en puntos
            porcentuales: ``2.5`` = 2,5 %).
        session_open / session_close: apertura y cierre regular, aware (por
            ejemplo 11:00 y 17:00 de Buenos Aires). Se comparan en UTC.
        rank: posición 1-indexada del símbolo en el ranking de volumen
            **anterior a la sesión** (``int``, objeto con ``.rank`` como
            ``VolumeRank``, o ``None`` si falta, lo que bloquea entradas con
            ``MISSING_TOP_VOLUME``). Pasa si ``rank <= top_volume_limit``
            (20 por defecto).
        commission_bps: comisión total **ida y vuelta** en puntos básicos
            (``50`` = 0,50 %).
        slippage_bps: deslizamiento total ida y vuelta en bps (default 0).
        daytrading: :class:`DaytradingConfig` opcional (default: bloqueo
            inicial 15 min, EOD flat 15 min, RVOL >= 1,3, ADR >= 4x costo).
        has_open_position_by_bar: estado de posición al cierre de cada vela;
            si falta, se asume sin posición y solo se informa
            ``must_close_if_open``.

    Returns:
        Tupla de :class:`SessionBarEvaluation`, una por vela, con horarios en
        UTC (``timestamp_utc``, ``session_open``/``session_close`` en la zona
        recibida) y ``round_trip_cost_bps`` / ``round_trip_cost_pct`` /
        ``round_trip_cost_rate``. Campos clave para el simulador:
        ``can_schedule_next_bar_entry`` (se puede entrar en la apertura de la
        vela siguiente), ``force_close`` / ``must_close_if_open`` (cerrar al
        ``close`` de ESTA vela, nunca en la siguiente) y ``executable``
        (``False`` si la vela cae fuera del horario regular).
    """
    if not bars:
        return ()
    n = len(bars)
    if len(snapshots) != n:
        raise ValueError("snapshots debe tener la misma longitud que bars")
    if has_open_position_by_bar is not None and len(has_open_position_by_bar) != n:
        raise ValueError("has_open_position_by_bar debe tener la misma longitud que bars")
    s_open = _require_aware_datetime(session_open, "session_open")
    s_close = _require_aware_datetime(session_close, "session_close")
    if s_close.astimezone(timezone.utc) <= s_open.astimezone(timezone.utc):
        raise ValueError("session_close debe ser estrictamente posterior a session_open")

    tz = s_open.tzinfo
    tz_name = getattr(tz, "key", None) or "UTC"
    zone = ZoneInfo(tz_name)
    local_open = s_open.astimezone(zone)
    local_close = s_close.astimezone(zone)
    if local_open.date() != local_close.date():
        raise ValueError("session_open y session_close deben caer en la misma fecha local")

    symbols = {snap.symbol for snap in snapshots}
    if len(symbols) != 1:
        raise ValueError(f"snapshots debe tener un único símbolo; se recibió {sorted(symbols)}")
    symbol = symbols.pop()
    timeframes = {snap.timeframe for snap in snapshots}
    if len(timeframes) != 1 or next(iter(timeframes)) not in SUPPORTED_INTRADAY_TIMEFRAMES:
        raise ValueError(f"timeframe de snapshots debe ser '5m' o '15m'; se recibió {sorted(timeframes)}")
    timeframe: IntradayTimeframe = next(iter(timeframes))  # type: ignore[assignment]

    resolved_rank = _resolve_rank(rank)
    dt_cfg = daytrading if daytrading is not None else DaytradingConfig()
    schedule = MarketSessionSchedule(
        market="CUSTOM",
        timezone_name=tz_name,
        open_time=local_open.time().replace(tzinfo=None),
        close_time=local_close.time().replace(tzinfo=None),
    )
    config = IntradaySessionConfig(
        market=schedule,
        timeframe=timeframe,
        daytrading=dt_cfg,
        commission_bps=_require_non_negative_bps(commission_bps, "commission_bps"),
        slippage_bps=_require_non_negative_bps(slippage_bps, "slippage_bps"),
        require_top_volume=True,
    )
    in_top = None if resolved_rank is None else resolved_rank <= dt_cfg.top_volume_limit

    stamps: list[datetime] = []
    for idx, bar in enumerate(bars):
        ts = _extract_bar_timestamp(bar, idx).astimezone(timezone.utc)
        if stamps and ts <= stamps[-1]:
            raise ValueError(f"bars[{idx}] no es estrictamente posterior a la vela previa")
        snap_ts = _require_aware_datetime(snapshots[idx].timestamp, f"snapshots[{idx}].timestamp")
        if snap_ts.astimezone(timezone.utc) != ts:
            raise ValueError(
                f"Desalineación temporal en índice {idx}: bar={ts.isoformat()} "
                f"!= snapshot={snap_ts.astimezone(timezone.utc).isoformat()}"
            )
        if ts.astimezone(zone).date() != local_open.date():
            raise ValueError(f"bars[{idx}] pertenece a otra fecha local; use una sesión por llamada")
        stamps.append(ts)

    result: list[SessionBarEvaluation] = []
    for idx, snap in enumerate(snapshots):
        result.append(
            evaluate_intraday_bar(
                symbol,
                stamps[idx],
                config=config,
                has_open_position=(
                    has_open_position_by_bar[idx] if has_open_position_by_bar is not None else False
                ),
                rvol=snap.rvol,
                adr_pct=snap.adr_pct,
                is_in_top_volume=in_top,
                next_bar_timestamp=stamps[idx + 1] if idx + 1 < n else None,
                index=idx,
                session_bounds=(s_open, s_close),
            )
        )
    return tuple(result)


__all__ = [
    "IntradaySessionConfig",
    "IntradaySessionEvaluation",
    "IntradayTimeframe",
    "LocalSessionGroup",
    "MARKET_SESSION_SCHEDULES",
    "MarketSessionSchedule",
    "SUPPORTED_INTRADAY_TIMEFRAMES",
    "SessionBarEvaluation",
    "SessionCloseExecution",
    "SessionGateReason",
    "build_session_bounds",
    "evaluate_session",
    "evaluate_intraday_bar",
    "evaluate_intraday_session_bars",
    "group_bars_by_local_session",
    "resolve_market_schedule",
]
