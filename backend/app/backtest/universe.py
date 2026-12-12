"""Resolución causal del universo histórico Top 10 / Top 20 para backtest.

Este módulo resuelve qué símbolos integraban el universo histórico por volumen
para cada sesión UTC simulada, leyendo desde ``app.quant.readings.read_rankings``
(o un lector inyectable con la misma firma) con **mercado (`market`) y ventana
(`window_days`) explícitos**.

Regla anti-lookahead estricta:
    - Para simular una sesión ``session_date`` (fecha calendario UTC), solo se
      admiten rankings con ``ranking_date < session_date``.
    - Jamás se utiliza un ranking con ``ranking_date >= session_date``.
    - Agregar o modificar rankings con fecha ``>= session_date`` nunca altera
      el resultado de ``session_date``.
    - Si un proveedor inyectado incumple el contrato y devuelve filas con
      ``ranking_date >= session_date``, se lanza :class:`LookaheadViolationError`.

Manejo de faltantes:
    - En lugar de completar silenciosamente con datos futuros o símbolos
      arbitrarios, cada sesión informa su estado explícito: ``COMPLETE``,
      ``PARTIAL``, ``MISSING`` o ``STALE`` (cuando supera ``max_staleness_days``),
      junto con un detalle estructurado (:class:`UniverseMissingDetail`) y un
      reporte consolidado por rango (:class:`UniverseMissingReport`).
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal, Protocol

from app.quant.readings import RankingQuery, VolumeRank, read_rankings
from psycopg import Connection

DEFAULT_WINDOW_DAYS = 30
DEFAULT_TOP_N = 10
EXTENDED_TOP_N = 20
MIN_TOP_N = 1
MAX_TOP_N = 20
MAX_WINDOW_DAYS = 2_147_483_647
MAX_RANGE_DAYS = 3660
ALL_MARKETS = "ALL"

UniverseStatus = Literal["COMPLETE", "PARTIAL", "MISSING", "STALE"]
MissingReason = Literal["NO_PRIOR_RANKING", "STALE_RANKING", "INSUFFICIENT_SYMBOLS"]

_UNIVERSE_SPEC_TO_TOP_N: dict[str, int] = {
    "TOP_10_VOLUME": DEFAULT_TOP_N,
    "TOP_20_VOLUME": EXTENDED_TOP_N,
}


class UniverseError(ValueError):
    """Error base al resolver el universo histórico de backtest."""


class LookaheadViolationError(UniverseError):
    """Se detectó un ranking con ``ranking_date >= session_date`` (sesgo futuro)."""


class RankingReader(Protocol):
    """Contrato de lectura compatible con ``app.quant.readings.read_rankings``."""

    def __call__(self, query: RankingQuery) -> Sequence[VolumeRank]: ...


@dataclass(frozen=True, slots=True)
class PostgresRankingReader:
    """Adaptador de solo lectura sobre PostgreSQL delegando en ``read_rankings``."""

    conn: Connection[Any]

    def __call__(self, query: RankingQuery) -> list[VolumeRank]:
        return read_rankings(self.conn, query)


class InMemoryRankingReader:
    """Proveedor en memoria determinístico con la misma semántica que ``read_rankings``.

    Útil para simulaciones offline y validación local sin PostgreSQL activo.
    Selecciona una única ``ranking_date`` máxima estrictamente menor a
    ``query.before`` para ``(query.market, query.window_days)``, ordenada por
    ``rank`` ascendente y acotada a ``query.top_n``.
    """

    def __init__(self, rows: Iterable[VolumeRank | Mapping[str, Any]]) -> None:
        self._rows: list[VolumeRank] = [
            row if isinstance(row, VolumeRank) else VolumeRank.model_validate(row)
            for row in rows
        ]

    @property
    def rows(self) -> tuple[VolumeRank, ...]:
        """Copia inmutable de las filas cargadas en el lector."""
        return tuple(self._rows)

    def __call__(self, query: RankingQuery) -> list[VolumeRank]:
        eligible = [
            row
            for row in self._rows
            if row.market.strip().upper() == query.market
            and row.window_days == query.window_days
            and row.ranking_date < query.before
        ]
        if not eligible:
            return []
        latest_date = max(row.ranking_date for row in eligible)
        selected = [row for row in eligible if row.ranking_date == latest_date]
        selected.sort(key=lambda row: (row.rank, row.symbol))
        return selected[: query.top_n]


@dataclass(frozen=True, slots=True)
class UniverseMissingDetail:
    """Detalle estructurado de un faltante o universo incompleto en una sesión."""

    session_date: date
    reason: MissingReason
    requested_top_n: int
    available_count: int
    shortfall: int
    ranking_date: date | None = None
    stale_ranking_date: date | None = None
    staleness_days: int | None = None
    max_staleness_days: int | None = None
    message: str = ""


@dataclass(frozen=True, slots=True)
class SessionUniverse:
    """Universo histórico resuelto para una sesión UTC sin sesgo futuro."""

    session_date: date
    market: str
    window_days: int
    top_n: int
    status: UniverseStatus
    ranking_date: date | None
    staleness_days: int | None
    symbols: tuple[str, ...]
    entries: tuple[VolumeRank, ...]
    missing: UniverseMissingDetail | None = None

    @property
    def is_complete(self) -> bool:
        """Indica si se obtuvieron exactamente ``top_n`` símbolos vigentes."""
        return self.status == "COMPLETE"

    @property
    def is_usable(self) -> bool:
        """Indica si la sesión cuenta con al menos un símbolo utilizable."""
        return len(self.symbols) > 0

    @property
    def available_count(self) -> int:
        """Cantidad de símbolos efectivamente resueltos para la sesión."""
        return len(self.symbols)

    @property
    def shortfall(self) -> int:
        """Cantidad de símbolos faltantes respecto de ``top_n``."""
        return max(0, self.top_n - len(self.symbols))


@dataclass(frozen=True, slots=True)
class UniverseMissingReport:
    """Resumen consolidado de sesiones con faltantes, vencimiento o cobertura parcial."""

    total_sessions: int
    complete_sessions: int
    partial_sessions: int
    missing_sessions: int
    stale_sessions: int
    missing_dates: tuple[date, ...]
    stale_dates: tuple[date, ...]
    partial_dates: tuple[date, ...]
    details: tuple[UniverseMissingDetail, ...]

    @property
    def has_missing(self) -> bool:
        """True si al menos una sesión fue parcial, faltante o vencida."""
        return bool(self.details)

    @property
    def has_unusable_sessions(self) -> bool:
        """True si existe al menos una sesión sin símbolos utilizables."""
        return (self.missing_sessions + self.stale_sessions) > 0


@dataclass(frozen=True, slots=True)
class HistoricalUniverseRange:
    """Universo histórico resuelto sesión por sesión en un período de backtest."""

    market: str
    window_days: int
    top_n: int
    max_staleness_days: int | None
    start_date: date
    end_date: date
    sessions: tuple[SessionUniverse, ...]
    all_symbols: tuple[str, ...]
    missing_report: UniverseMissingReport

    def for_date(self, session_date: date) -> SessionUniverse | None:
        """Devuelve el universo resuelto para ``session_date``, o ``None`` si no está."""
        for session in self.sessions:
            if session.session_date == session_date:
                return session
        return None

    def symbols_by_date(self) -> dict[date, tuple[str, ...]]:
        """Mapa ``{session_date: symbols}`` preservando el orden de ranking."""
        return {session.session_date: session.symbols for session in self.sessions}


def resolve_top_n_from_symbols_spec(symbols_spec: str) -> int:
    """Traduce un identificador de universo dinámico a ``top_n`` (10 o 20)."""
    if not isinstance(symbols_spec, str):
        raise ValueError("symbols_spec debe ser un texto válido (ej. 'TOP_10_VOLUME').")
    normalized = symbols_spec.strip().upper()
    if normalized not in _UNIVERSE_SPEC_TO_TOP_N:
        allowed = ", ".join(sorted(_UNIVERSE_SPEC_TO_TOP_N))
        raise ValueError(
            f"Especificación de universo no soportada: {symbols_spec!r}. "
            f"Valores admitidos: {allowed}."
        )
    return _UNIVERSE_SPEC_TO_TOP_N[normalized]


def resolve_session_universe(
    session_date: date,
    *,
    market: str,
    window_days: int = DEFAULT_WINDOW_DAYS,
    top_n: int = DEFAULT_TOP_N,
    max_staleness_days: int | None = None,
    conn: Connection[Any] | None = None,
    reader: RankingReader | None = None,
) -> SessionUniverse:
    """Resuelve el universo histórico Top N para una única sesión UTC.

    Garantiza causalidad estricta (``ranking_date < session_date``) delegando la
    consulta en ``app.quant.readings.read_rankings`` (vía ``conn``) o en un
    ``reader`` inyectado, y validando defensivamente todas las filas recibidas.

    Args:
        session_date: Fecha calendario UTC de la sesión a simular.
        market: Mercado específico (ej. ``"BCBA"``, ``"NYSE"``, ``"NASDAQ"``,
            ``"CRYPTO"``). No se admite vacío ni ``"ALL"``.
        window_days: Ventana calendario en días del ranking persistido (default 30).
        top_n: Cantidad de activos solicitados (entero entre 1 y 20; presets 10 y 20).
        max_staleness_days: Antigüedad máxima permitida en días calendario entre
            ``ranking_date`` y ``session_date`` (``>= 1``). Si ``None``, no expira.
        conn: Conexión PostgreSQL (psycopg 3) para usar ``read_rankings``.
        reader: Función lectora inyectable ``(RankingQuery) -> Sequence[VolumeRank]``.

    Returns:
        :class:`SessionUniverse` con símbolos ordenados por ``rank``, metadatos
        de fecha y antigüedad del ranking, y detalle estructurado si hubo faltantes.

    Raises:
        ValueError: Si algún parámetro es inválido o falta ``conn``/``reader``.
        LookaheadViolationError: Si el lector devuelve ``ranking_date >= session_date``.
    """
    _validate_calendar_date(session_date, "session_date")
    normalized_market = _validate_market(market)
    _validate_window_days(window_days)
    _validate_top_n(top_n)
    _validate_max_staleness_days(max_staleness_days)
    active_reader = _resolve_reader(conn=conn, reader=reader)

    query = RankingQuery(
        market=normalized_market,
        window_days=window_days,
        top_n=top_n,
        before=session_date,
    )
    raw_rows = active_reader(query)
    entries = _validate_and_normalize_entries(
        raw_rows,
        session_date=session_date,
        market=normalized_market,
        window_days=window_days,
        top_n=top_n,
    )

    if not entries:
        detail = UniverseMissingDetail(
            session_date=session_date,
            reason="NO_PRIOR_RANKING",
            requested_top_n=top_n,
            available_count=0,
            shortfall=top_n,
            max_staleness_days=max_staleness_days,
            message=(
                f"No existe ranking previo (< {session_date.isoformat()}) para "
                f"market={normalized_market} y window_days={window_days}."
            ),
        )
        return SessionUniverse(
            session_date=session_date,
            market=normalized_market,
            window_days=window_days,
            top_n=top_n,
            status="MISSING",
            ranking_date=None,
            staleness_days=None,
            symbols=(),
            entries=(),
            missing=detail,
        )

    ranking_date = entries[0].ranking_date
    staleness_days = (session_date - ranking_date).days

    if max_staleness_days is not None and staleness_days > max_staleness_days:
        detail = UniverseMissingDetail(
            session_date=session_date,
            reason="STALE_RANKING",
            requested_top_n=top_n,
            available_count=0,
            shortfall=top_n,
            ranking_date=None,
            stale_ranking_date=ranking_date,
            staleness_days=staleness_days,
            max_staleness_days=max_staleness_days,
            message=(
                f"El último ranking previo ({ranking_date.isoformat()}) tiene "
                f"{staleness_days} días de antigüedad y supera "
                f"max_staleness_days={max_staleness_days}."
            ),
        )
        return SessionUniverse(
            session_date=session_date,
            market=normalized_market,
            window_days=window_days,
            top_n=top_n,
            status="STALE",
            ranking_date=None,
            staleness_days=staleness_days,
            symbols=(),
            entries=(),
            missing=detail,
        )

    symbols = tuple(entry.symbol for entry in entries)
    if len(entries) < top_n:
        shortfall = top_n - len(entries)
        detail = UniverseMissingDetail(
            session_date=session_date,
            reason="INSUFFICIENT_SYMBOLS",
            requested_top_n=top_n,
            available_count=len(entries),
            shortfall=shortfall,
            ranking_date=ranking_date,
            staleness_days=staleness_days,
            max_staleness_days=max_staleness_days,
            message=(
                f"El ranking del {ranking_date.isoformat()} para "
                f"market={normalized_market} tiene {len(entries)} símbolos "
                f"(solicitados: {top_n}, faltantes: {shortfall})."
            ),
        )
        return SessionUniverse(
            session_date=session_date,
            market=normalized_market,
            window_days=window_days,
            top_n=top_n,
            status="PARTIAL",
            ranking_date=ranking_date,
            staleness_days=staleness_days,
            symbols=symbols,
            entries=entries,
            missing=detail,
        )

    return SessionUniverse(
        session_date=session_date,
        market=normalized_market,
        window_days=window_days,
        top_n=top_n,
        status="COMPLETE",
        ranking_date=ranking_date,
        staleness_days=staleness_days,
        symbols=symbols,
        entries=entries,
        missing=None,
    )


def resolve_universe(
    conn: Connection[Any],
    *,
    market: str,
    session_date: date,
    window_days: int,
    top_n: int,
) -> list[VolumeRank]:
    """Firma acordada con el integrador: Top N histórico de una sesión UTC.

    Todos los argumentos son explícitos (sin valores por defecto). Lee con
    ``app.quant.readings.read_rankings`` solo rankings con
    ``ranking_date < session_date``. Devuelve las filas ordenadas por ``rank``;
    la lista queda vacía o con menos de ``top_n`` elementos si faltan datos.
    Para conocer el motivo del faltante usar :func:`resolve_session_universe`
    (``status`` y ``missing``).
    """
    return list(
        resolve_session_universe(
            session_date,
            market=market,
            window_days=window_days,
            top_n=top_n,
            conn=conn,
        ).entries
    )


def resolve_universe_for_sessions(
    session_dates: Iterable[date],
    *,
    market: str,
    window_days: int = DEFAULT_WINDOW_DAYS,
    top_n: int = DEFAULT_TOP_N,
    max_staleness_days: int | None = None,
    conn: Connection[Any] | None = None,
    reader: RankingReader | None = None,
) -> HistoricalUniverseRange:
    """Resuelve el universo histórico para un conjunto explícito de sesiones UTC."""
    normalized_market = _validate_market(market)
    _validate_window_days(window_days)
    _validate_top_n(top_n)
    _validate_max_staleness_days(max_staleness_days)
    active_reader = _resolve_reader(conn=conn, reader=reader)

    raw_dates = list(session_dates)
    if not raw_dates:
        raise ValueError("session_dates debe contener al menos una fecha UTC.")
    for item in raw_dates:
        _validate_calendar_date(item, "session_dates")
    if len(set(raw_dates)) != len(raw_dates):
        raise ValueError("session_dates no puede contener fechas duplicadas.")

    ordered_dates = sorted(raw_dates)
    sessions = tuple(
        resolve_session_universe(
            session_date,
            market=normalized_market,
            window_days=window_days,
            top_n=top_n,
            max_staleness_days=max_staleness_days,
            reader=active_reader,
        )
        for session_date in ordered_dates
    )

    all_symbols = tuple(
        sorted({symbol for session in sessions for symbol in session.symbols})
    )
    missing_report = _build_missing_report(sessions)

    return HistoricalUniverseRange(
        market=normalized_market,
        window_days=window_days,
        top_n=top_n,
        max_staleness_days=max_staleness_days,
        start_date=ordered_dates[0],
        end_date=ordered_dates[-1],
        sessions=sessions,
        all_symbols=all_symbols,
        missing_report=missing_report,
    )


def resolve_universe_range(
    start_date: date,
    end_date: date,
    *,
    market: str,
    window_days: int = DEFAULT_WINDOW_DAYS,
    top_n: int = DEFAULT_TOP_N,
    max_staleness_days: int | None = None,
    weekdays_only: bool = True,
    conn: Connection[Any] | None = None,
    reader: RankingReader | None = None,
) -> HistoricalUniverseRange:
    """Resuelve el universo histórico en un rango cerrado ``[start_date, end_date]``.

    Args:
        start_date: Primera fecha UTC inclusiva del período a evaluar.
        end_date: Última fecha UTC inclusiva del período a evaluar.
        market: Mercado específico (ej. ``"BCBA"``, ``"NYSE"``, ``"CRYPTO"``).
        window_days: Ventana calendario en días del ranking persistido (default 30).
        top_n: Cantidad de activos solicitados (1..20; presets 10 y 20).
        max_staleness_days: Antigüedad máxima permitida en días calendario.
        weekdays_only: Si ``True`` (default), evalúa solo lunes a viernes; usar
            ``False`` para mercados continuos (ej. ``"CRYPTO"``).
        conn: Conexión PostgreSQL para usar ``read_rankings``.
        reader: Función lectora inyectable alternativa a ``conn``.
    """
    _validate_calendar_date(start_date, "start_date")
    _validate_calendar_date(end_date, "end_date")
    if end_date < start_date:
        raise ValueError("end_date debe ser igual o posterior a start_date.")
    span_days = (end_date - start_date).days
    if span_days > MAX_RANGE_DAYS:
        raise ValueError(f"El rango máximo es de {MAX_RANGE_DAYS + 1} días.")
    if not isinstance(weekdays_only, bool):
        raise ValueError("weekdays_only debe ser un booleano.")

    dates: list[date] = []
    for offset in range(span_days + 1):
        current = start_date + timedelta(days=offset)
        if weekdays_only and current.weekday() >= 5:
            continue
        dates.append(current)

    if not dates:
        raise ValueError("El rango de fechas no contiene sesiones evaluables.")

    return resolve_universe_for_sessions(
        dates,
        market=market,
        window_days=window_days,
        top_n=top_n,
        max_staleness_days=max_staleness_days,
        conn=conn,
        reader=reader,
    )


def _resolve_reader(
    *,
    conn: Connection[Any] | None,
    reader: RankingReader | None,
) -> RankingReader:
    if conn is not None and reader is not None:
        raise ValueError("Indicá solo 'conn' o 'reader', no ambos a la vez.")
    if conn is None and reader is None:
        raise ValueError("Indicá una conexión 'conn' o un proveedor 'reader'.")
    if reader is not None:
        if not callable(reader):
            raise ValueError("reader debe ser invocable con (RankingQuery).")
        return reader
    assert conn is not None
    return PostgresRankingReader(conn=conn)


def _validate_calendar_date(value: Any, name: str) -> None:
    if not isinstance(value, date) or isinstance(value, datetime):
        raise ValueError(f"{name} debe ser una fecha de calendario (datetime.date).")


def _validate_market(market: Any) -> str:
    if not isinstance(market, str):
        raise ValueError("market debe ser un texto no vacío.")
    normalized = market.strip().upper()
    if not normalized or normalized == ALL_MARKETS:
        raise ValueError("Indicá un mercado específico (no vacío ni 'ALL').")
    if len(normalized) > 64 or "\x00" in normalized:
        raise ValueError("market contiene caracteres o longitud inválidos.")
    return normalized


def _validate_window_days(window_days: Any) -> None:
    if type(window_days) is not int or not 1 <= window_days <= MAX_WINDOW_DAYS:
        raise ValueError(
            f"window_days debe ser un entero entre 1 y {MAX_WINDOW_DAYS}."
        )


def _validate_top_n(top_n: Any) -> None:
    if type(top_n) is not int or not MIN_TOP_N <= top_n <= MAX_TOP_N:
        raise ValueError(
            f"top_n debe ser un entero entre {MIN_TOP_N} y {MAX_TOP_N}."
        )


def _validate_max_staleness_days(max_staleness_days: Any) -> None:
    if max_staleness_days is None:
        return
    if type(max_staleness_days) is not int or max_staleness_days < 1:
        raise ValueError("max_staleness_days debe ser None o un entero >= 1.")


def _validate_and_normalize_entries(
    raw_rows: Sequence[VolumeRank],
    *,
    session_date: date,
    market: str,
    window_days: int,
    top_n: int,
) -> tuple[VolumeRank, ...]:
    if not raw_rows:
        return ()

    validated: list[VolumeRank] = []
    seen_dates: set[date] = set()
    seen_ranks: set[int] = set()
    seen_symbols: set[str] = set()

    for raw in raw_rows:
        entry = raw if isinstance(raw, VolumeRank) else VolumeRank.model_validate(raw)

        # Barrera anti-lookahead defensiva: jamás aceptar ranking_date >= session_date.
        if entry.ranking_date >= session_date:
            raise LookaheadViolationError(
                f"Violación anti-lookahead: se recibió ranking_date="
                f"{entry.ranking_date.isoformat()} para session_date="
                f"{session_date.isoformat()} (se exige ranking_date < session_date)."
            )

        if entry.market.strip().upper() != market:
            raise UniverseError(
                f"El proveedor devolvió market={entry.market!r}, "
                f"pero se solicitó market={market!r}."
            )
        if entry.window_days != window_days:
            raise UniverseError(
                f"El proveedor devolvió window_days={entry.window_days}, "
                f"pero se solicitó window_days={window_days}."
            )
        if entry.rank < 1:
            raise UniverseError(
                f"Rank inválido ({entry.rank}) para símbolo {entry.symbol!r}."
            )

        seen_dates.add(entry.ranking_date)
        if len(seen_dates) > 1:
            raise UniverseError(
                "El proveedor mezcló múltiples ranking_date en una misma consulta."
            )

        if entry.rank in seen_ranks:
            raise UniverseError(
                f"Rank duplicado ({entry.rank}) en ranking_date="
                f"{entry.ranking_date.isoformat()}."
            )
        seen_ranks.add(entry.rank)

        normalized_symbol = entry.symbol.strip().upper()
        if normalized_symbol in seen_symbols:
            raise UniverseError(
                f"Símbolo duplicado ({entry.symbol!r}) en ranking_date="
                f"{entry.ranking_date.isoformat()}."
            )
        seen_symbols.add(normalized_symbol)
        validated.append(entry)

    validated.sort(key=lambda item: (item.rank, item.symbol))
    return tuple(validated[:top_n])


def _build_missing_report(
    sessions: tuple[SessionUniverse, ...],
) -> UniverseMissingReport:
    complete_count = 0
    partial_dates: list[date] = []
    missing_dates: list[date] = []
    stale_dates: list[date] = []
    details: list[UniverseMissingDetail] = []

    for session in sessions:
        if session.status == "COMPLETE":
            complete_count += 1
        elif session.status == "PARTIAL":
            partial_dates.append(session.session_date)
        elif session.status == "MISSING":
            missing_dates.append(session.session_date)
        elif session.status == "STALE":
            stale_dates.append(session.session_date)

        if session.missing is not None:
            details.append(session.missing)

    return UniverseMissingReport(
        total_sessions=len(sessions),
        complete_sessions=complete_count,
        partial_sessions=len(partial_dates),
        missing_sessions=len(missing_dates),
        stale_sessions=len(stale_dates),
        missing_dates=tuple(missing_dates),
        stale_dates=tuple(stale_dates),
        partial_dates=tuple(partial_dates),
        details=tuple(details),
    )
