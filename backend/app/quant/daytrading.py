"""Evaluación determinística de filtros para modo daytrading en Wiel.

Este módulo implementa reglas puras de ventana horaria, liquidez (Top N por
volumen) y actividad intradiaria (RVOL y ADR% respecto de comisiones) según
``PLANIFICACION.md`` (sección 11) y ``backend/db/schema.sql``.

Opera exclusivamente con la biblioteca estándar de Python y reutiliza
``backend/app/quant/activity.py`` (sin acceso a base de datos, red, reloj del
sistema ni emisión de órdenes reales). Todas las decisiones son 100 % simuladas
y libres de sesgo de futuro (*look-ahead bias*).

Reglas implementadas (cuando ``daytrading_enabled=True``)
---------------------------------------------------------
1. **Ventana de sesión arbitraria (sin duración fija)**:
   Recibe ``session_open`` y ``session_close`` como ``datetime`` con zona
   horaria (``tzinfo`` obligatorio). No asume duración fija (soporta BYMA, NYSE,
   medias sesiones, feriados o cruces de medianoche). Compara instantes en UTC
   absoluto, permitiendo que ``timestamp``, ``session_open`` y ``session_close``
   tengan distintas zonas horarias.
2. **Bloqueo de apertura (``opening_blackout_minutes=15``)**:
   Bloquea nuevas entradas durante ``[session_open, session_open + blackout)``.
3. **EOD Flat (``eod_flat_minutes=15``)**:
   Desde ``session_close - eod_flat_minutes`` en adelante (y tras el cierre),
   bloquea nuevas entradas y fuerza el cierre de posiciones abiertas.
4. **Sesiones muy cortas**:
   - Si ``session_close <= session_open``, lanza ``ValueError``.
   - Si ``opening_blackout_minutes + eod_flat_minutes >= duración_sesión``, no
     existe ventana activa de entrada (``allow_entry=False`` durante toda la
     jornada) y **EOD Flat tiene prioridad** sobre el blackout de apertura para
     forzar el cierre en la zona solapada.
5. **Top 10/20 por volumen**:
   Verifica pertenencia del símbolo normalizado (``strip().upper()``) dentro
   del ranking Top ``top_volume_limit`` (default ``20``, configurable a ``10``
   o ``20``) recibiendo ``ranked_symbols`` o el booleano ``is_in_top_volume``.
6. **Filtro de actividad (``quant/activity.py``)**:
   Exige ``RVOL >= 1.3`` y ``ADR% >= 4 * comisión_ida_y_vuelta``, convirtiendo
   ``commission_bps`` mediante :func:`app.quant.activity.bps_to_pct`.
7. **Prioridad absoluta al cierre de posiciones**:
   Cuando ``has_open_position=True`` y corresponde EOD Flat (o sesión cerrada /
   por cerrar), la decisión prioriza el cierre (``FORCE_CLOSE_EOD`` o
   ``CLOSE``) incluso si otros filtros de entrada fallan o faltan indicadores
   (``rvol=None``, ``adr_pct=None``, ``ranked_symbols=None``,
   ``commission_bps=None``).
8. **Modo desactivado (``daytrading_enabled=False``)**:
   No aplica ni bloquea por blackout de apertura, EOD Flat, Top N ni filtro de
   actividad de daytrading; retorna ``decision=DaytradingDecision.DISABLED``,
   ``allow_entry=True`` y ``force_close=False``.

Unidades
--------
- ``timestamp``, ``session_open``, ``session_close``: ``datetime`` con
  ``tzinfo`` válido (los ``datetime`` *naive* se rechazan con ``ValueError``).
- ``opening_blackout_minutes``, ``eod_flat_minutes``: minutos no negativos.
- ``commission_bps``: puntos básicos totales de ida y vuelta (``50`` = ``0.50 %``).
- ``adr_pct``: puntos porcentuales (``2.5`` = ``2.5 %``, no ``0.025``).
- ``rvol``: ratio adimensional ``>= 0`` (``1.3`` = 130 % del promedio histórico).

Ejemplo
-------
>>> from datetime import datetime
>>> from zoneinfo import ZoneInfo
>>> from app.quant.daytrading import DaytradingDecision, evaluate_daytrading
>>> tz_ny = ZoneInfo("America/New_York")
>>> tz_utc = ZoneInfo("UTC")
>>> open_ny = datetime(2026, 11, 2, 9, 30, tzinfo=tz_ny)
>>> close_ny = datetime(2026, 11, 2, 16, 0, tzinfo=tz_ny)
>>> # 14:45 UTC == 09:45 EST (justo al terminar los primeros 15 minutos)
>>> ts_utc = datetime(2026, 11, 2, 14, 45, tzinfo=tz_utc)
>>> ev = evaluate_daytrading(
...     " aapl ",
...     ts_utc,
...     open_ny,
...     close_ny,
...     rvol=1.5,
...     adr_pct=2.4,
...     commission_bps=50,
...     ranked_symbols=["NVDA", "AAPL", "MSFT"],
...     top_volume_limit=10,
... )
>>> (ev.decision.value, ev.allow_entry, ev.force_close, ev.symbol)
('ALLOW_ENTRY', True, False, 'AAPL')
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from math import isfinite
from typing import Any

from .activity import (
    DEFAULT_DAYTRADING_MIN_ADR_COST_MULTIPLE,
    DEFAULT_DAYTRADING_MIN_RVOL,
    DaytradingActivityEvaluation,
    NumericInput,
    bps_to_pct,
    evaluate_daytrading_activity,
)

DEFAULT_OPENING_BLACKOUT_MINUTES: float = 15.0
DEFAULT_EOD_FLAT_MINUTES: float = 15.0
DEFAULT_TOP_VOLUME_LIMIT: int = 20
TOP_10_VOLUME_LIMIT: int = 10
TOP_20_VOLUME_LIMIT: int = 20
DEFAULT_MIN_RVOL: float = DEFAULT_DAYTRADING_MIN_RVOL
DEFAULT_MIN_ADR_COST_MULTIPLE: float = DEFAULT_DAYTRADING_MIN_ADR_COST_MULTIPLE

__all__ = [
    "DEFAULT_EOD_FLAT_MINUTES",
    "DEFAULT_MIN_ADR_COST_MULTIPLE",
    "DEFAULT_MIN_RVOL",
    "DEFAULT_OPENING_BLACKOUT_MINUTES",
    "DEFAULT_TOP_VOLUME_LIMIT",
    "DaytradingActivityEvaluation",
    "DaytradingBlockReason",
    "DaytradingConfig",
    "DaytradingDecision",
    "DaytradingEvaluation",
    "SessionPhase",
    "SessionWindowEvaluation",
    "TOP_10_VOLUME_LIMIT",
    "TOP_20_VOLUME_LIMIT",
    "TopVolumeEvaluation",
    "bps_to_pct",
    "evaluate_daytrading",
    "evaluate_daytrading_activity",
    "evaluate_session_window",
    "evaluate_top_volume_filter",
    "normalize_symbol",
]


class SessionPhase(str, Enum):
    """Tramo de la sesión bursátil en un instante dado."""

    PRE_SESSION = "PRE_SESSION"
    OPENING_BLACKOUT = "OPENING_BLACKOUT"
    ACTIVE = "ACTIVE"
    EOD_FLAT = "EOD_FLAT"
    CLOSED = "CLOSED"


class DaytradingDecision(str, Enum):
    """Decisión simulada de compuerta/cierre del modo daytrading."""

    ALLOW_ENTRY = "ALLOW_ENTRY"
    BLOCK_ENTRY = "BLOCK_ENTRY"
    HOLD = "HOLD"
    FORCE_CLOSE_EOD = "FORCE_CLOSE_EOD"
    CLOSE = "CLOSE"
    DISABLED = "DISABLED"


class DaytradingBlockReason(str, Enum):
    """Motivo explícito de bloqueo de entrada o cierre forzado."""

    PRE_SESSION = "PRE_SESSION"
    OPENING_BLACKOUT = "OPENING_BLACKOUT"
    EOD_FLAT = "EOD_FLAT"
    SESSION_CLOSED = "SESSION_CLOSED"
    NOT_IN_TOP_VOLUME = "NOT_IN_TOP_VOLUME"
    MISSING_TOP_VOLUME = "MISSING_TOP_VOLUME"
    LOW_RVOL = "LOW_RVOL"
    MISSING_RVOL = "MISSING_RVOL"
    LOW_ADR = "LOW_ADR"
    MISSING_ADR = "MISSING_ADR"
    MISSING_COMMISSION = "MISSING_COMMISSION"


def _require_aware_datetime(value: Any, name: str) -> datetime:
    """Valida que ``value`` sea ``datetime`` con ``tzinfo`` y offset no nulo."""
    if not isinstance(value, datetime):
        raise TypeError(
            f"{name} debe ser datetime con zona horaria; se recibió {type(value).__name__}"
        )
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(
            f"{name} debe incluir zona horaria (tzinfo y utcoffset); no se aceptan datetimes naive"
        )
    return value


def _require_non_negative_float(value: Any, name: str) -> float:
    """Convierte a ``float`` finito >= 0 rechazando booleanos y NaN/Inf."""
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


def _require_positive_int(value: Any, name: str) -> int:
    """Valida que ``value`` sea entero positivo (>= 1) y no booleano."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} debe ser un entero positivo (>= 1); se recibió {value!r}")
    return value


def _validate_optional_non_negative_indicator(value: Any, name: str) -> float | None:
    """Valida indicadores opcionales >= 0; convierte NaN/Inf a ``None``."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise TypeError(f"{name} no puede ser booleano")
    if isinstance(value, Decimal):
        if not value.is_finite():
            return None
        num = float(value)
    elif isinstance(value, (int, float)):
        num = float(value)
    else:
        raise TypeError(
            f"{name} debe ser numérico (int, float, Decimal) o None; se recibió {type(value).__name__}"
        )
    if not isfinite(num):
        return None
    if num < 0.0:
        raise ValueError(f"{name} debe ser >= 0; se recibió {value!r}")
    return 0.0 if num == 0.0 else num


def _require_bool(value: Any, name: str) -> bool:
    """Valida que ``value`` sea estrictamente ``bool``."""
    if not isinstance(value, bool):
        raise TypeError(f"{name} debe ser booleano; se recibió {type(value).__name__}")
    return value


def normalize_symbol(symbol: str) -> str:
    """Normaliza un ticker eliminando espacios extremos y pasando a mayúsculas.

    Entradas:
        symbol: Símbolo no vacío (ej. ``" ggal "`` o ``"aapl"``).

    Ejemplo:
        >>> normalize_symbol(" ggal.ba ")
        'GGAL.BA'
    """
    if not isinstance(symbol, str):
        raise TypeError(f"symbol debe ser str; se recibió {type(symbol).__name__}")
    normalized = symbol.strip().upper()
    if not normalized:
        raise ValueError("symbol no puede estar vacío")
    return normalized


@dataclass(frozen=True, slots=True)
class DaytradingConfig:
    """Configuración de filtros de modo daytrading alineada con ``schema.sql``.

    Atributos:
        daytrading_enabled: Si es ``False``, desactiva los bloqueos y cierres
            forzados propios de daytrading.
        opening_blackout_minutes: Minutos iniciales desde ``session_open`` sin
            nuevas aperturas (default ``15``).
        eod_flat_minutes: Minutos previos a ``session_close`` desde los cuales
            se fuerza cierre total y se bloquean nuevas entradas (default ``15``).
        top_volume_limit: Tope máximo del ranking por volumen admitido (default
            ``20``, típico ``10`` o ``20``).
        min_rvol: RVOL mínimo adimensional requerido (default ``1.3``).
        min_adr_cost_multiple: Múltiplo mínimo de ``ADR%`` sobre la comisión
            total ida y vuelta en puntos porcentuales (default ``4.0``).
    """

    daytrading_enabled: bool = True
    opening_blackout_minutes: float = DEFAULT_OPENING_BLACKOUT_MINUTES
    eod_flat_minutes: float = DEFAULT_EOD_FLAT_MINUTES
    top_volume_limit: int = DEFAULT_TOP_VOLUME_LIMIT
    min_rvol: float = DEFAULT_MIN_RVOL
    min_adr_cost_multiple: float = DEFAULT_MIN_ADR_COST_MULTIPLE

    def __post_init__(self) -> None:
        _require_bool(self.daytrading_enabled, "daytrading_enabled")
        object.__setattr__(
            self,
            "opening_blackout_minutes",
            _require_non_negative_float(
                self.opening_blackout_minutes, "opening_blackout_minutes"
            ),
        )
        object.__setattr__(
            self,
            "eod_flat_minutes",
            _require_non_negative_float(self.eod_flat_minutes, "eod_flat_minutes"),
        )
        object.__setattr__(
            self,
            "top_volume_limit",
            _require_positive_int(self.top_volume_limit, "top_volume_limit"),
        )
        object.__setattr__(
            self,
            "min_rvol",
            _require_non_negative_float(self.min_rvol, "min_rvol"),
        )
        object.__setattr__(
            self,
            "min_adr_cost_multiple",
            _require_non_negative_float(
                self.min_adr_cost_multiple, "min_adr_cost_multiple"
            ),
        )


@dataclass(frozen=True, slots=True)
class SessionWindowEvaluation:
    """Resultado de evaluar una marca temporal frente a una ventana de sesión.

    Atributos:
        phase: Tramo de sesión (:class:`SessionPhase`).
        timestamp: Timestamp evaluado (timezone-aware).
        session_open: Apertura de sesión (timezone-aware).
        session_close: Cierre de sesión (timezone-aware).
        opening_blackout_end: Fin del blackout de apertura acotado a
            ``[session_open, session_close]``.
        eod_flat_start: Inicio de EOD Flat acotado a
            ``[session_open, session_close]``.
        session_duration_minutes: Duración efectiva de la sesión en minutos.
        has_active_entry_window: ``True`` si ``opening_blackout_end < eod_flat_start``.
        in_opening_blackout: ``True`` cuando ``phase == SessionPhase.OPENING_BLACKOUT``.
        in_eod_flat: ``True`` cuando ``phase == SessionPhase.EOD_FLAT``.
        is_session_closed: ``True`` fuera de sesión (``PRE_SESSION`` o ``CLOSED``).
        allow_entry: ``True`` únicamente en ``SessionPhase.ACTIVE``.
        should_close_open_position: ``True`` en ``EOD_FLAT``, ``CLOSED`` o
            ``PRE_SESSION`` (cuando existe una posición abierta).
    """

    phase: SessionPhase
    timestamp: datetime
    session_open: datetime
    session_close: datetime
    opening_blackout_end: datetime
    eod_flat_start: datetime
    session_duration_minutes: float
    has_active_entry_window: bool
    in_opening_blackout: bool
    in_eod_flat: bool
    is_session_closed: bool
    allow_entry: bool
    should_close_open_position: bool


@dataclass(frozen=True, slots=True)
class TopVolumeEvaluation:
    """Resultado del filtro de pertenencia al Top N por volumen.

    Atributos:
        passed: ``True`` si el símbolo pertenece al Top ``top_n``.
        symbol: Símbolo normalizado en mayúsculas sin espacios laterales.
        top_n: Límite de ranking evaluado (ej. ``10`` o ``20``).
        rank: Posición 1-indexada en el ranking si se proveyó lista/entradas,
            o ``None`` cuando se evaluó por booleano o faltan datos.
        has_data: ``True`` si se informó ``ranked_symbols`` o ``is_in_top_volume``.
        reason: Motivo de rechazo si ``passed=False``, o ``None``.
    """

    passed: bool
    symbol: str
    top_n: int
    rank: int | None
    has_data: bool
    reason: DaytradingBlockReason | None


@dataclass(frozen=True, slots=True)
class DaytradingEvaluation:
    """Resultado integral y determinístico de los filtros de daytrading.

    Atributos:
        daytrading_enabled: Indica si el modo daytrading estuvo activo.
        symbol: Símbolo normalizado evaluado.
        timestamp: Instante evaluado (timezone-aware).
        has_open_position: Estado de posición abierta recibido.
        decision: Decisión simulada (:class:`DaytradingDecision`).
        allow_entry: ``True`` si los filtros permiten abrir posición.
        force_close: ``True`` si debe cerrarse la posición abierta por EOD Flat
            o sesión cerrada.
        session_window: Evaluación de ventana horaria (o ``None`` si
            ``daytrading_enabled=False`` y no se proveyó sesión).
        top_volume: Evaluación de pertenencia al Top N por volumen (o ``None``
            si ``daytrading_enabled=False`` sin datos de ranking).
        activity: Evaluación de ``quant/activity.py`` (o ``None`` si no se
            informó ``commission_bps``).
        round_trip_commission_pct: Comisión ida y vuelta en puntos porcentuales
            obtenida con ``bps_to_pct(commission_bps)``, o ``None``.
        block_reasons: Tupla ordenada de motivos que bloquean nuevas entradas.
        close_reason: Motivo explícito del cierre forzado cuando
            ``force_close=True``, o ``None``.
    """

    daytrading_enabled: bool
    symbol: str
    timestamp: datetime
    has_open_position: bool
    decision: DaytradingDecision
    allow_entry: bool
    force_close: bool
    session_window: SessionWindowEvaluation | None
    top_volume: TopVolumeEvaluation | None
    activity: DaytradingActivityEvaluation | None
    round_trip_commission_pct: float | None
    block_reasons: tuple[DaytradingBlockReason, ...]
    close_reason: DaytradingBlockReason | None


def evaluate_session_window(
    timestamp: datetime,
    session_open: datetime,
    session_close: datetime,
    *,
    opening_blackout_minutes: float = DEFAULT_OPENING_BLACKOUT_MINUTES,
    eod_flat_minutes: float = DEFAULT_EOD_FLAT_MINUTES,
) -> SessionWindowEvaluation:
    """Evalúa blackout de apertura, ventana activa y EOD Flat en una sesión.

    Compara instantes absolutos en UTC para soportar sesiones de cualquier
    duración y zonas horarias distintas entre ``timestamp``, ``session_open`` y
    ``session_close`` (incluyendo DST).

    Entradas:
        timestamp: Instante de evaluación con ``tzinfo`` obligatorio.
        session_open: Apertura de la sesión con ``tzinfo`` obligatorio.
        session_close: Cierre de la sesión con ``tzinfo`` obligatorio
            (debe ser ``> session_open``).
        opening_blackout_minutes: Minutos desde ``session_open`` donde se
            bloquean entradas (default ``15``).
        eod_flat_minutes: Minutos previos a ``session_close`` donde rige
            EOD Flat (default ``15``).

    Casos borde:
        - ``timestamp``, ``session_open`` o ``session_close`` *naive*: ``ValueError``.
        - ``session_close <= session_open``: ``ValueError``.
        - Sesión corta donde ``opening_blackout_minutes + eod_flat_minutes >= duración``:
          ``has_active_entry_window=False`` y en el tramo solapado prevalece
          ``EOD_FLAT`` sobre ``OPENING_BLACKOUT``.

    Ejemplo:
        >>> from datetime import datetime
        >>> from zoneinfo import ZoneInfo
        >>> art = ZoneInfo("America/Argentina/Buenos_Aires")
        >>> s_open = datetime(2026, 11, 2, 11, 0, tzinfo=art)
        >>> s_close = datetime(2026, 11, 2, 17, 0, tzinfo=art)
        >>> evaluate_session_window(datetime(2026, 11, 2, 11, 10, tzinfo=art), s_open, s_close).phase.value
        'OPENING_BLACKOUT'
        >>> evaluate_session_window(datetime(2026, 11, 2, 16, 45, tzinfo=art), s_open, s_close).phase.value
        'EOD_FLAT'
    """
    ts = _require_aware_datetime(timestamp, "timestamp")
    open_dt = _require_aware_datetime(session_open, "session_open")
    close_dt = _require_aware_datetime(session_close, "session_close")
    blackout_mins = _require_non_negative_float(
        opening_blackout_minutes, "opening_blackout_minutes"
    )
    eod_mins = _require_non_negative_float(eod_flat_minutes, "eod_flat_minutes")

    ts_utc = ts.astimezone(timezone.utc)
    open_utc = open_dt.astimezone(timezone.utc)
    close_utc = close_dt.astimezone(timezone.utc)

    if close_utc <= open_utc:
        raise ValueError(
            "session_close debe ser estrictamente posterior a session_open"
        )

    duration_minutes = (close_utc - open_utc).total_seconds() / 60.0
    blackout_end_utc = min(close_utc, open_utc + timedelta(minutes=blackout_mins))
    eod_start_utc = max(open_utc, close_utc - timedelta(minutes=eod_mins))

    # Se prioriza EOD_FLAT antes que OPENING_BLACKOUT ante sesiones muy cortas.
    if ts_utc < open_utc:
        phase = SessionPhase.PRE_SESSION
    elif ts_utc >= close_utc:
        phase = SessionPhase.CLOSED
    elif ts_utc >= eod_start_utc:
        phase = SessionPhase.EOD_FLAT
    elif ts_utc < blackout_end_utc:
        phase = SessionPhase.OPENING_BLACKOUT
    else:
        phase = SessionPhase.ACTIVE

    return SessionWindowEvaluation(
        phase=phase,
        timestamp=ts,
        session_open=open_dt,
        session_close=close_dt,
        opening_blackout_end=blackout_end_utc.astimezone(open_dt.tzinfo),
        eod_flat_start=eod_start_utc.astimezone(close_dt.tzinfo),
        session_duration_minutes=duration_minutes,
        has_active_entry_window=blackout_end_utc < eod_start_utc,
        in_opening_blackout=phase == SessionPhase.OPENING_BLACKOUT,
        in_eod_flat=phase == SessionPhase.EOD_FLAT,
        is_session_closed=phase in (SessionPhase.PRE_SESSION, SessionPhase.CLOSED),
        allow_entry=phase == SessionPhase.ACTIVE,
        should_close_open_position=phase
        in (SessionPhase.EOD_FLAT, SessionPhase.CLOSED, SessionPhase.PRE_SESSION),
    )


def _extract_ranked_item(item: Any) -> tuple[str, int | None]:
    """Extrae ``(symbol_normalizado, rank_opcional)`` desde str, Mapping o atributo."""
    if isinstance(item, str):
        return normalize_symbol(item), None
    if isinstance(item, Mapping):
        if "symbol" not in item:
            raise KeyError("Cada entrada de ranked_symbols debe incluir 'symbol'")
        raw_symbol = item["symbol"]
        raw_rank = item.get("rank")
    elif hasattr(item, "symbol"):
        raw_symbol = getattr(item, "symbol")
        raw_rank = getattr(item, "rank", None)
    else:
        raise TypeError(
            "Cada elemento de ranked_symbols debe ser str, Mapping o un objeto con .symbol"
        )

    sym = normalize_symbol(raw_symbol)
    if raw_rank is None:
        return sym, None
    return sym, _require_positive_int(raw_rank, "rank")


def evaluate_top_volume_filter(
    symbol: str,
    *,
    ranked_symbols: Iterable[Any] | Any | None = None,
    is_in_top_volume: bool | None = None,
    top_n: int = DEFAULT_TOP_VOLUME_LIMIT,
) -> TopVolumeEvaluation:
    """Evalúa si ``symbol`` integra el Top ``top_n`` por volumen (ej. Top 10 o 20).

    Entradas:
        symbol: Ticker a evaluar (se normaliza con ``strip().upper()``).
        ranked_symbols: Iterable de símbolos (``str``), mappings con
            ``"symbol"``/``"rank"``, objetos con ``.symbol``/``.rank`` (como
            ``VolumeRankingEntry``) o un contenedor con ``.entries`` (como
            ``VolumeRankingResult``).
        is_in_top_volume: Alternativa booleana directa si el llamador ya
            resolvió pertenencia en base de datos o cache.
        top_n: Tope máximo de ranking permitido (default ``20``, típico ``10``
            o ``20``).

    Casos borde:
        - Normaliza mayúsculas y espacios (``" ggal "`` coincide con ``"GGAL"``).
        - Si ``ranked_symbols`` y ``is_in_top_volume`` son ambos ``None``,
          retorna ``passed=False``, ``has_data=False`` y
          ``reason=DaytradingBlockReason.MISSING_TOP_VOLUME``.
        - No permite pasar ambos parámetros a la vez (``ValueError``) ni un
          ``set``/``frozenset`` con más elementos que ``top_n``.

    Ejemplo:
        >>> ev = evaluate_top_volume_filter(" ggal ", ranked_symbols=["YPFD", "GGAL"], top_n=10)
        >>> (ev.passed, ev.symbol, ev.rank)
        (True, 'GGAL', 2)
    """
    norm_symbol = normalize_symbol(symbol)
    limit = _require_positive_int(top_n, "top_n")

    if is_in_top_volume is not None:
        _require_bool(is_in_top_volume, "is_in_top_volume")
        if ranked_symbols is not None:
            raise ValueError(
                "Proporcione ranked_symbols o is_in_top_volume, no ambos simultáneamente"
            )
        return TopVolumeEvaluation(
            passed=is_in_top_volume,
            symbol=norm_symbol,
            top_n=limit,
            rank=None,
            has_data=True,
            reason=None if is_in_top_volume else DaytradingBlockReason.NOT_IN_TOP_VOLUME,
        )

    if ranked_symbols is None:
        return TopVolumeEvaluation(
            passed=False,
            symbol=norm_symbol,
            top_n=limit,
            rank=None,
            has_data=False,
            reason=DaytradingBlockReason.MISSING_TOP_VOLUME,
        )

    if isinstance(ranked_symbols, (str, bytes, Mapping)):
        raise TypeError(
            "ranked_symbols debe ser una colección/iterable de símbolos o entradas, no str ni Mapping"
        )
    if isinstance(ranked_symbols, (set, frozenset)) and len(ranked_symbols) > limit:
        raise ValueError(
            "ranked_symbols sin orden (set/frozenset) no puede tener más elementos que top_n"
        )

    items = (
        ranked_symbols.entries
        if hasattr(ranked_symbols, "entries")
        else ranked_symbols
    )
    if isinstance(items, (str, bytes, Mapping)) or not isinstance(items, Iterable):
        raise TypeError("ranked_symbols.entries debe ser un iterable válido")

    ranks_by_symbol: dict[str, int] = {}
    next_seq_rank = 1
    for item in items:
        item_sym, explicit_rank = _extract_ranked_item(item)
        if explicit_rank is not None:
            current = ranks_by_symbol.get(item_sym)
            ranks_by_symbol[item_sym] = (
                explicit_rank if current is None else min(current, explicit_rank)
            )
        elif item_sym not in ranks_by_symbol:
            ranks_by_symbol[item_sym] = next_seq_rank
            next_seq_rank += 1

    found_rank = ranks_by_symbol.get(norm_symbol)
    passed = found_rank is not None and found_rank <= limit
    return TopVolumeEvaluation(
        passed=passed,
        symbol=norm_symbol,
        top_n=limit,
        rank=found_rank,
        has_data=True,
        reason=None if passed else DaytradingBlockReason.NOT_IN_TOP_VOLUME,
    )


def _resolve_config(
    *,
    config: DaytradingConfig | None,
    daytrading_enabled: bool | None,
    opening_blackout_minutes: float | None,
    eod_flat_minutes: float | None,
    top_volume_limit: int | None,
    min_rvol: float | None,
    min_adr_cost_multiple: float | None,
) -> DaytradingConfig:
    if config is not None and not isinstance(config, DaytradingConfig):
        raise TypeError(
            f"config debe ser DaytradingConfig o None; se recibió {type(config).__name__}"
        )
    base = config if config is not None else DaytradingConfig()
    if (
        daytrading_enabled is None
        and opening_blackout_minutes is None
        and eod_flat_minutes is None
        and top_volume_limit is None
        and min_rvol is None
        and min_adr_cost_multiple is None
    ):
        return base

    return DaytradingConfig(
        daytrading_enabled=(
            base.daytrading_enabled
            if daytrading_enabled is None
            else daytrading_enabled
        ),
        opening_blackout_minutes=(
            base.opening_blackout_minutes
            if opening_blackout_minutes is None
            else opening_blackout_minutes
        ),
        eod_flat_minutes=(
            base.eod_flat_minutes if eod_flat_minutes is None else eod_flat_minutes
        ),
        top_volume_limit=(
            base.top_volume_limit if top_volume_limit is None else top_volume_limit
        ),
        min_rvol=base.min_rvol if min_rvol is None else min_rvol,
        min_adr_cost_multiple=(
            base.min_adr_cost_multiple
            if min_adr_cost_multiple is None
            else min_adr_cost_multiple
        ),
    )


def _session_block_reason(phase: SessionPhase) -> DaytradingBlockReason | None:
    if phase == SessionPhase.PRE_SESSION:
        return DaytradingBlockReason.PRE_SESSION
    if phase == SessionPhase.OPENING_BLACKOUT:
        return DaytradingBlockReason.OPENING_BLACKOUT
    if phase == SessionPhase.EOD_FLAT:
        return DaytradingBlockReason.EOD_FLAT
    if phase == SessionPhase.CLOSED:
        return DaytradingBlockReason.SESSION_CLOSED
    return None


def evaluate_daytrading(
    symbol: str,
    timestamp: datetime,
    session_open: datetime | None = None,
    session_close: datetime | None = None,
    *,
    has_open_position: bool = False,
    rvol: NumericInput | None = None,
    adr_pct: NumericInput | None = None,
    commission_bps: NumericInput | None = None,
    ranked_symbols: Iterable[Any] | Any | None = None,
    is_in_top_volume: bool | None = None,
    config: DaytradingConfig | None = None,
    daytrading_enabled: bool | None = None,
    opening_blackout_minutes: float | None = None,
    eod_flat_minutes: float | None = None,
    top_volume_limit: int | None = None,
    min_rvol: float | None = None,
    min_adr_cost_multiple: float | None = None,
) -> DaytradingEvaluation:
    """Evalúa integralmente los filtros y prioridad de cierre de daytrading.

    Combina ventana horaria (blackout inicial + EOD Flat), pertenencia al
    Top 10/20 por volumen y actividad mínima vía ``quant/activity.py``
    (``RVOL >= 1.3`` y ``ADR% >= 4 * comisión ida y vuelta``).

    Entradas y unidades:
        symbol: Ticker del instrumento (normalizado automáticamente).
        timestamp: Instante evaluado (``datetime`` con ``tzinfo``).
        session_open: Apertura de sesión (``datetime`` con ``tzinfo``;
            obligatorio si ``daytrading_enabled=True``).
        session_close: Cierre de sesión (``datetime`` con ``tzinfo`` y
            ``> session_open``; obligatorio si ``daytrading_enabled=True``).
        has_open_position: ``True`` si ya existe una posición abierta sobre el
            símbolo en la simulación.
        rvol: Volumen relativo adimensional ``>= 0`` o ``None``.
        adr_pct: Rango diario promedio en **puntos porcentuales** (``2.5`` =
            ``2.5 %``) ``>= 0`` o ``None``.
        commission_bps: Comisión total ida y vuelta en **puntos básicos**
            (``50`` = ``0.50 %``), convertida internamente con ``bps_to_pct``.
        ranked_symbols: Símbolos o entradas rankeadas por volumen para Top N.
        is_in_top_volume: Pertenencia booleana directa al Top N por volumen.
        config: :class:`DaytradingConfig` base opcional.
        daytrading_enabled: Sobrescribe ``config.daytrading_enabled``.
        opening_blackout_minutes: Sobrescribe ``config.opening_blackout_minutes``.
        eod_flat_minutes: Sobrescribe ``config.eod_flat_minutes``.
        top_volume_limit: Sobrescribe ``config.top_volume_limit`` (ej. ``10`` o ``20``).
        min_rvol: Sobrescribe ``config.min_rvol``.
        min_adr_cost_multiple: Sobrescribe ``config.min_adr_cost_multiple``.

    Comportamiento ante cierre y modo desactivado:
        - **Prioridad al cierre**: si ``daytrading_enabled=True``,
          ``has_open_position=True`` y la sesión está en ``EOD_FLAT`` o
          ``CLOSED`` (o ``PRE_SESSION``), retorna ``force_close=True`` y
          ``decision=FORCE_CLOSE_EOD`` (o ``CLOSE`` en ``PRE_SESSION``), aun si
          faltan indicadores o fallan los filtros de entrada.
        - **Modo desactivado (``daytrading_enabled=False``)**: no bloquea por
          blackout de apertura, EOD Flat, Top N ni RVOL/ADR%; retorna
          ``decision=DISABLED``, ``allow_entry=True`` y ``force_close=False``.

    Ejemplo:
        >>> from datetime import datetime
        >>> from zoneinfo import ZoneInfo
        >>> from app.quant.daytrading import evaluate_daytrading
        >>> art = ZoneInfo("America/Argentina/Buenos_Aires")
        >>> s_open = datetime(2026, 11, 2, 11, 0, tzinfo=art)
        >>> s_close = datetime(2026, 11, 2, 17, 0, tzinfo=art)
        >>> # En EOD Flat con posición abierta, prioriza el cierre aunque falten indicadores
        >>> res = evaluate_daytrading(
        ...     "GGAL",
        ...     datetime(2026, 11, 2, 16, 50, tzinfo=art),
        ...     s_open,
        ...     s_close,
        ...     has_open_position=True,
        ... )
        >>> (res.decision.value, res.force_close, res.allow_entry)
        ('FORCE_CLOSE_EOD', True, False)
    """
    _require_bool(has_open_position, "has_open_position")
    cfg = _resolve_config(
        config=config,
        daytrading_enabled=daytrading_enabled,
        opening_blackout_minutes=opening_blackout_minutes,
        eod_flat_minutes=eod_flat_minutes,
        top_volume_limit=top_volume_limit,
        min_rvol=min_rvol,
        min_adr_cost_multiple=min_adr_cost_multiple,
    )
    norm_symbol = normalize_symbol(symbol)
    ts = _require_aware_datetime(timestamp, "timestamp")

    if (session_open is None) != (session_close is None):
        raise ValueError("session_open y session_close deben proporcionarse juntos")
    if cfg.daytrading_enabled and (session_open is None or session_close is None):
        raise ValueError(
            "session_open y session_close son obligatorios cuando daytrading_enabled=True"
        )

    rvol_val = _validate_optional_non_negative_indicator(rvol, "rvol")
    adr_val = _validate_optional_non_negative_indicator(adr_pct, "adr_pct")
    commission_pct = bps_to_pct(commission_bps) if commission_bps is not None else None

    session_window = (
        evaluate_session_window(
            ts,
            session_open,
            session_close,
            opening_blackout_minutes=cfg.opening_blackout_minutes,
            eod_flat_minutes=cfg.eod_flat_minutes,
        )
        if session_open is not None and session_close is not None
        else None
    )

    activity_eval = (
        evaluate_daytrading_activity(
            rvol_val,
            adr_val,
            commission_pct,
            min_rvol=cfg.min_rvol,
            min_adr_cost_multiple=cfg.min_adr_cost_multiple,
        )
        if commission_pct is not None
        else None
    )

    if not cfg.daytrading_enabled:
        top_eval = (
            evaluate_top_volume_filter(
                norm_symbol,
                ranked_symbols=ranked_symbols,
                is_in_top_volume=is_in_top_volume,
                top_n=cfg.top_volume_limit,
            )
            if (ranked_symbols is not None or is_in_top_volume is not None)
            else None
        )
        return DaytradingEvaluation(
            daytrading_enabled=False,
            symbol=norm_symbol,
            timestamp=ts,
            has_open_position=has_open_position,
            decision=DaytradingDecision.DISABLED,
            allow_entry=True,
            force_close=False,
            session_window=session_window,
            top_volume=top_eval,
            activity=activity_eval,
            round_trip_commission_pct=commission_pct,
            block_reasons=(),
            close_reason=None,
        )

    assert session_window is not None
    top_eval = evaluate_top_volume_filter(
        norm_symbol,
        ranked_symbols=ranked_symbols,
        is_in_top_volume=is_in_top_volume,
        top_n=cfg.top_volume_limit,
    )

    reasons: list[DaytradingBlockReason] = []
    session_reason = _session_block_reason(session_window.phase)
    if session_reason is not None:
        reasons.append(session_reason)
    if not top_eval.passed and top_eval.reason is not None:
        reasons.append(top_eval.reason)
    if activity_eval is None:
        reasons.append(DaytradingBlockReason.MISSING_COMMISSION)
    else:
        if activity_eval.rvol is None:
            reasons.append(DaytradingBlockReason.MISSING_RVOL)
        elif not activity_eval.rvol_ok:
            reasons.append(DaytradingBlockReason.LOW_RVOL)
        if activity_eval.adr_pct is None:
            reasons.append(DaytradingBlockReason.MISSING_ADR)
        elif not activity_eval.adr_ok:
            reasons.append(DaytradingBlockReason.LOW_ADR)

    block_reasons = tuple(reasons)

    # Prioridad al cierre sobre cualquier otro filtro cuando hay posición abierta.
    if has_open_position and session_window.should_close_open_position:
        if session_window.phase == SessionPhase.PRE_SESSION:
            decision = DaytradingDecision.CLOSE
            close_reason = DaytradingBlockReason.PRE_SESSION
        elif session_window.phase == SessionPhase.EOD_FLAT:
            decision = DaytradingDecision.FORCE_CLOSE_EOD
            close_reason = DaytradingBlockReason.EOD_FLAT
        else:
            decision = DaytradingDecision.FORCE_CLOSE_EOD
            close_reason = DaytradingBlockReason.SESSION_CLOSED
        return DaytradingEvaluation(
            daytrading_enabled=True,
            symbol=norm_symbol,
            timestamp=ts,
            has_open_position=True,
            decision=decision,
            allow_entry=False,
            force_close=True,
            session_window=session_window,
            top_volume=top_eval,
            activity=activity_eval,
            round_trip_commission_pct=commission_pct,
            block_reasons=block_reasons,
            close_reason=close_reason,
        )

    allow_entry = len(block_reasons) == 0
    if has_open_position:
        decision = DaytradingDecision.HOLD
    else:
        decision = (
            DaytradingDecision.ALLOW_ENTRY
            if allow_entry
            else DaytradingDecision.BLOCK_ENTRY
        )

    return DaytradingEvaluation(
        daytrading_enabled=True,
        symbol=norm_symbol,
        timestamp=ts,
        has_open_position=has_open_position,
        decision=decision,
        allow_entry=allow_entry,
        force_close=False,
        session_window=session_window,
        top_volume=top_eval,
        activity=activity_eval,
        round_trip_commission_pct=commission_pct,
        block_reasons=block_reasons,
        close_reason=None,
    )
