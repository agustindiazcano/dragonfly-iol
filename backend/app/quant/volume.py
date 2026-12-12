"""Cálculo puro del ranking Top N por volumen y detección de candidatos a tracking.

Este módulo implementa la lógica pura y determinística de la tarea 9 de Wiel
(`PLANIFICACION.md`, secciones 9, 11, 13 y 17) sobre velas diarias recibidas
por parámetro, sin acceso a base de datos, red, reloj del sistema ni efectos
secundarios sobre `assets.is_tracked`.

Unidades soportadas (`metric`):
    - ``"volume"`` (por defecto): suma ``candle.volume`` en **nominales /
      unidades / acciones / contratos** tal como proviene de ``ohlcv_candles``
      (consistente con ``volume_rankings.total_volume`` y
      ``volume_rankings.avg_daily_volume``).
    - ``"traded_value"``: aproxima el **monto negociado diario** como
      ``close * volume`` en la moneda de cotización del mercado. No deben
      mezclarse activos en distintas monedas bajo un mismo ranking por monto
      negociado sin normalizar previamente la divisa.

Ventana y fecha de corte:
    - La fecha de corte ``cutoff_date`` es obligatoria y explícita (nunca usa la
      fecha actual del sistema).
    - La ventana calendario cerrada cubre exactamente ``window_days`` días
      terminando en ``cutoff_date`` inclusive:
      ``[cutoff_date - timedelta(days=window_days - 1), cutoff_date]``.
    - Para ``window_days=30`` y ``cutoff_date=2026-04-30``, la ventana abarca
      desde ``2026-04-01`` hasta ``2026-04-30`` inclusive.
    - Toda vela posterior a ``cutoff_date`` se descarta estrictamente para
      evitar sesgo de anticipación (*look-ahead bias*).

Valores faltantes, inválidos y duplicados:
    - Una entrada vacía devuelve un resultado vacío sin lanzar excepciones.
    - Se descartan y contabilizan en ``result.discarded`` las velas ``None``,
      sin símbolo válido, con ``timeframe`` distinto de ``"1d"`` (cuando está
      informado), con fecha/timestamp faltante, malformado o ``datetime`` naive
      (sin zona horaria), con valores no finitos (``NaN``, ``Inf``) o
      booleanos, con ``volume < 0``, precios inválidos u OHLC inconsistentes
      (``low > high``, ``low > min(open, close)``, ``high < max(open, close)``),
      y sin ``close > 0`` cuando ``metric="traded_value"``.
    - Si existen múltiples velas para un mismo ``(symbol, session_date)``, se
      conserva determinísticamente la de timestamp más reciente (o la última en
      el orden recibido ante igualdad de timestamp) para evitar doble conteo.

Criterio de orden y desempate determinista:
    1. ``total_volume`` descendente (liquidez acumulada en la ventana).
    2. ``sessions_count`` descendente (mayor cobertura de sesiones válidas).
    3. ``avg_daily_volume`` descendente (promedio por sesión válida).
    4. ``last_candle_date`` descendente (sesión más reciente en la ventana).
    5. ``symbol`` ascendente alfabético (desempate total único).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from decimal import Decimal, InvalidOperation
import math
from typing import Any, Literal

DEFAULT_WINDOW_DAYS = 30
DEFAULT_TOP_N = 10
EXTENDED_TOP_N = 20
DAILY_TIMEFRAME = "1d"
ALL_MARKETS = "ALL"

VolumeMetric = Literal["volume", "traded_value"]


@dataclass(frozen=True, slots=True)
class DailyCandle:
    """Representación pura de una vela diaria para el cálculo de volumen.

    Cualquier objeto con atributos equivalentes (como ``CandleRow`` o ``Candle``)
    o diccionario con las mismas claves también es aceptado por
    :func:`compute_volume_ranking`.
    """

    symbol: str
    timestamp: datetime | date
    volume: float | int | Decimal
    close: float | int | Decimal | None = None
    open: float | int | Decimal | None = None
    high: float | int | Decimal | None = None
    low: float | int | Decimal | None = None
    timeframe: str | None = DAILY_TIMEFRAME
    market: str | None = None


CandleInput = DailyCandle | Mapping[str, Any] | Any


@dataclass(frozen=True, slots=True)
class VolumeRankingEntry:
    """Fila del ranking Top N compatible con ``volume_rankings``."""

    ranking_date: date
    market: str
    window_days: int
    rank: int
    symbol: str
    total_volume: float
    avg_daily_volume: float
    sessions_count: int
    last_candle_date: date


@dataclass(frozen=True, slots=True)
class DiscardedCandlesSummary:
    """Resumen auditable de velas ignoradas o deduplicadas durante el cálculo."""

    invalid_values: int = 0
    wrong_timeframe: int = 0
    other_market: int = 0
    before_window: int = 0
    after_cutoff: int = 0
    duplicate_sessions: int = 0

    @property
    def total_ignored(self) -> int:
        """Cantidad total de velas descartadas antes de agregar por símbolo."""
        return (
            self.invalid_values
            + self.wrong_timeframe
            + self.other_market
            + self.before_window
            + self.after_cutoff
        )


@dataclass(frozen=True, slots=True)
class VolumeRankingResult:
    """Resultado completo del ranking por volumen y candidatos a tracking."""

    market: str
    ranking_date: date
    window_start: date
    window_days: int
    top_n: int
    metric: VolumeMetric
    entries: tuple[VolumeRankingEntry, ...]
    tracking_candidates: tuple[str, ...]
    already_tracked: tuple[str, ...]
    evaluated_symbols: int
    discarded: DiscardedCandlesSummary


@dataclass(slots=True)
class _DiscardCounts:
    invalid_values: int = 0
    wrong_timeframe: int = 0
    other_market: int = 0
    before_window: int = 0
    after_cutoff: int = 0
    duplicate_sessions: int = 0

    def to_summary(self) -> DiscardedCandlesSummary:
        return DiscardedCandlesSummary(
            invalid_values=self.invalid_values,
            wrong_timeframe=self.wrong_timeframe,
            other_market=self.other_market,
            before_window=self.before_window,
            after_cutoff=self.after_cutoff,
            duplicate_sessions=self.duplicate_sessions,
        )


@dataclass(frozen=True, slots=True)
class _SessionObservation:
    order_key: tuple[int, datetime, int]
    metric_value: Decimal


@dataclass(frozen=True, slots=True)
class _SymbolAggregate:
    symbol: str
    total_volume: Decimal
    avg_daily_volume: Decimal
    sessions_count: int
    last_candle_date: date


def compute_volume_ranking(
    candles: Iterable[CandleInput],
    *,
    cutoff_date: date,
    market: str = ALL_MARKETS,
    window_days: int = DEFAULT_WINDOW_DAYS,
    top_n: int = DEFAULT_TOP_N,
    metric: VolumeMetric = "volume",
    tracked_symbols: Iterable[str] | None = None,
    symbol_markets: Mapping[str, str] | None = None,
    min_sessions: int = 1,
    exclude_zero_volume: bool = False,
    session_tz: tzinfo | None = None,
) -> VolumeRankingResult:
    """Calcula el ranking Top N por volumen en una ventana hasta ``cutoff_date``.

    Args:
        candles: Velas diarias (``DailyCandle``, objetos OHLCV o dicts).
        cutoff_date: Fecha de corte explícita (``date`` o ``datetime`` con tz).
            Toda vela posterior a esta fecha se ignora estrictamente.
        market: Identificador del mercado (ej. ``"BCBA"``, ``"NYSE"``,
            ``"NASDAQ"``, ``"CRYPTO"`` o ``"ALL"``).
        window_days: Cantidad de días calendario de la ventana (default 30).
        top_n: Cantidad máxima de activos a devolver (ej. 10 o 20).
        metric: ``"volume"`` para volumen en nominales/unidades (default) o
            ``"traded_value"`` para monto negociado (``close * volume``).
        tracked_symbols: Símbolos actualmente con ``is_tracked=True`` para
            separar candidatos nuevos a dar de alta en tracking.
        symbol_markets: Mapa opcional ``{symbol: market}`` para filtrar activos
            cuando ``candles`` mezcla mercados y ``market != "ALL"``.
        min_sessions: Mínimo de sesiones diarias válidas dentro de la ventana
            para que un símbolo sea elegible (default 1).
        exclude_zero_volume: Si es ``True``, excluye símbolos cuya suma en la
            ventana sea ``0``. Por defecto ``False`` (alineado con ``>= 0``).
        session_tz: Zona horaria opcional para proyectar timestamps ``datetime``
            al día de sesión correspondiente.

    Returns:
        :class:`VolumeRankingResult` con las entradas ordenadas ``1..k``,
        los símbolos candidatos a alta en tracking (en orden de ranking), los
        ya trackeados y el resumen de velas descartadas.

    Raises:
        ValueError: Si algún parámetro de configuración es inválido.
        TypeError: Si ``cutoff_date`` no es ``date`` o ``datetime``.

    Ejemplo:
        >>> from datetime import date, datetime, timezone
        >>> candles = [
        ...     DailyCandle("GGAL", datetime(2026, 4, 15, tzinfo=timezone.utc), 1_500_000, close=7_200),
        ...     DailyCandle("YPFD", datetime(2026, 4, 15, tzinfo=timezone.utc), 900_000, close=42_000),
        ...     DailyCandle("GGAL", datetime(2026, 4, 16, tzinfo=timezone.utc), 9_999_999, close=7_300),
        ... ]
        >>> res = compute_volume_ranking(
        ...     candles,
        ...     cutoff_date=date(2026, 4, 15),
        ...     market="BCBA",
        ...     window_days=30,
        ...     top_n=10,
        ...     tracked_symbols={"YPFD"},
        ... )
        >>> [(e.rank, e.symbol, e.total_volume) for e in res.entries]
        [(1, 'GGAL', 1500000.0), (2, 'YPFD', 900000.0)]
        >>> res.tracking_candidates
        ('GGAL',)
        >>> res.discarded.after_cutoff
        1
    """
    normalized_cutoff = _coerce_cutoff_date(cutoff_date, session_tz)
    normalized_market = _normalize_market(market)
    _validate_parameters(window_days=window_days, top_n=top_n, metric=metric, min_sessions=min_sessions)

    window_start = normalized_cutoff - timedelta(days=window_days - 1)
    normalized_symbol_markets = _normalize_symbol_markets(symbol_markets)

    discarded = _DiscardCounts()
    sessions_by_symbol = _collect_window_sessions(
        candles=candles,
        window_start=window_start,
        cutoff_date=normalized_cutoff,
        target_market=normalized_market,
        metric=metric,
        symbol_markets=normalized_symbol_markets,
        session_tz=session_tz,
        discarded=discarded,
    )

    aggregates = _aggregate_symbols(
        sessions_by_symbol=sessions_by_symbol,
        min_sessions=min_sessions,
        exclude_zero_volume=exclude_zero_volume,
    )
    aggregates.sort(key=_ranking_sort_key)

    selected = aggregates[:top_n]
    entries = tuple(
        VolumeRankingEntry(
            ranking_date=normalized_cutoff,
            market=normalized_market,
            window_days=window_days,
            rank=index,
            symbol=item.symbol,
            total_volume=_decimal_to_float(item.total_volume),
            avg_daily_volume=_decimal_to_float(item.avg_daily_volume),
            sessions_count=item.sessions_count,
            last_candle_date=item.last_candle_date,
        )
        for index, item in enumerate(selected, start=1)
    )

    tracked_set = _normalize_symbol_set(tracked_symbols)
    tracking_candidates = select_tracking_candidates(entries, tracked_set)
    already_tracked = tuple(entry.symbol for entry in entries if entry.symbol in tracked_set)

    return VolumeRankingResult(
        market=normalized_market,
        ranking_date=normalized_cutoff,
        window_start=window_start,
        window_days=window_days,
        top_n=top_n,
        metric=metric,
        entries=entries,
        tracking_candidates=tracking_candidates,
        already_tracked=already_tracked,
        evaluated_symbols=len(aggregates),
        discarded=discarded.to_summary(),
    )


def select_tracking_candidates(
    ranked_items: Iterable[VolumeRankingEntry | str],
    tracked_symbols: Iterable[str] | None = None,
) -> tuple[str, ...]:
    """Devuelve símbolos del ranking que aún no figuran como trackeados.

    Preserva el orden del ranking y evita duplicados sin modificar estado ni
    persistir altas en base de datos.
    """
    tracked_set = _normalize_symbol_set(tracked_symbols)
    seen: set[str] = set()
    candidates: list[str] = []
    for item in ranked_items:
        raw_symbol = item.symbol if isinstance(item, VolumeRankingEntry) else item
        symbol = _normalize_symbol(raw_symbol)
        if symbol is None or symbol in tracked_set or symbol in seen:
            continue
        seen.add(symbol)
        candidates.append(symbol)
    return tuple(candidates)


def _validate_parameters(
    *,
    window_days: int,
    top_n: int,
    metric: VolumeMetric,
    min_sessions: int,
) -> None:
    if not _is_positive_int(window_days):
        raise ValueError("window_days debe ser un entero positivo")
    if not _is_positive_int(top_n):
        raise ValueError("top_n debe ser un entero positivo")
    if not _is_positive_int(min_sessions):
        raise ValueError("min_sessions debe ser un entero positivo")
    if metric not in ("volume", "traded_value"):
        raise ValueError("metric debe ser 'volume' o 'traded_value'")


def _is_positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _coerce_cutoff_date(cutoff_date: date, session_tz: tzinfo | None) -> date:
    if isinstance(cutoff_date, datetime):
        if cutoff_date.utcoffset() is None:
            raise ValueError("cutoff_date como datetime debe incluir zona horaria")
        if session_tz is not None:
            return cutoff_date.astimezone(session_tz).date()
        return cutoff_date.date()
    if isinstance(cutoff_date, date):
        return cutoff_date
    raise TypeError("cutoff_date debe ser datetime.date o datetime.datetime con zona horaria")


def _normalize_market(market: str) -> str:
    if not isinstance(market, str):
        raise ValueError("market debe ser un texto no vacío")
    normalized = market.strip().upper()
    if not normalized:
        raise ValueError("market no puede estar vacío")
    return normalized


def _normalize_symbol(symbol: Any) -> str | None:
    if not isinstance(symbol, str):
        return None
    normalized = symbol.strip().upper()
    return normalized or None


def _normalize_symbol_set(symbols: Iterable[str] | None) -> set[str]:
    if symbols is None:
        return set()
    normalized: set[str] = set()
    for raw in symbols:
        sym = _normalize_symbol(raw)
        if sym is not None:
            normalized.add(sym)
    return normalized


def _normalize_symbol_markets(symbol_markets: Mapping[str, str] | None) -> dict[str, str] | None:
    if symbol_markets is None:
        return None
    normalized: dict[str, str] = {}
    for raw_symbol, raw_market in symbol_markets.items():
        symbol = _normalize_symbol(raw_symbol)
        if symbol is None or not isinstance(raw_market, str):
            continue
        market_name = raw_market.strip().upper()
        if market_name:
            normalized[symbol] = market_name
    return normalized


def _extract_field(candle: CandleInput, name: str) -> Any:
    if isinstance(candle, Mapping):
        if name in candle:
            return candle.get(name)
        if name == "timestamp":
            return candle.get("date")
        return None
    value = getattr(candle, name, None)
    if value is None and name == "timestamp":
        return getattr(candle, "date", None)
    return value


def _collect_window_sessions(
    *,
    candles: Iterable[CandleInput],
    window_start: date,
    cutoff_date: date,
    target_market: str,
    metric: VolumeMetric,
    symbol_markets: dict[str, str] | None,
    session_tz: tzinfo | None,
    discarded: _DiscardCounts,
) -> dict[str, dict[date, _SessionObservation]]:
    by_symbol: dict[str, dict[date, _SessionObservation]] = {}

    for seq_index, candle in enumerate(candles):
        if candle is None:
            discarded.invalid_values += 1
            continue

        symbol = _normalize_symbol(_extract_field(candle, "symbol"))
        if symbol is None:
            discarded.invalid_values += 1
            continue

        raw_timeframe = _extract_field(candle, "timeframe")
        if raw_timeframe is not None:
            if not isinstance(raw_timeframe, str) or raw_timeframe.strip().lower() != DAILY_TIMEFRAME:
                discarded.wrong_timeframe += 1
                continue

        if not _matches_market(candle, symbol, target_market, symbol_markets):
            discarded.other_market += 1
            continue

        parsed_ts = _parse_session_date(_extract_field(candle, "timestamp"), session_tz, seq_index)
        if parsed_ts is None:
            discarded.invalid_values += 1
            continue
        session_date, order_key = parsed_ts

        if session_date > cutoff_date:
            discarded.after_cutoff += 1
            continue
        if session_date < window_start:
            discarded.before_window += 1
            continue

        metric_value = _compute_candle_metric(candle, metric)
        if metric_value is None:
            discarded.invalid_values += 1
            continue

        symbol_sessions = by_symbol.setdefault(symbol, {})
        previous = symbol_sessions.get(session_date)
        if previous is not None:
            discarded.duplicate_sessions += 1
            if order_key < previous.order_key:
                continue
        symbol_sessions[session_date] = _SessionObservation(
            order_key=order_key,
            metric_value=metric_value,
        )

    return by_symbol


def _matches_market(
    candle: CandleInput,
    symbol: str,
    target_market: str,
    symbol_markets: dict[str, str] | None,
) -> bool:
    if target_market == ALL_MARKETS:
        return True
    if symbol_markets is not None:
        return symbol_markets.get(symbol) == target_market
    raw_market = _extract_field(candle, "market")
    if raw_market is None:
        return True
    if not isinstance(raw_market, str):
        return False
    return raw_market.strip().upper() == target_market


def _parse_session_date(
    raw_ts: Any,
    session_tz: tzinfo | None,
    seq_index: int,
) -> tuple[date, tuple[int, datetime, int]] | None:
    if isinstance(raw_ts, datetime):
        if raw_ts.utcoffset() is None:
            return None
        session_date = raw_ts.astimezone(session_tz).date() if session_tz is not None else raw_ts.date()
        return session_date, (1, raw_ts.astimezone(UTC), seq_index)

    if isinstance(raw_ts, date):
        utc_anchor = datetime(raw_ts.year, raw_ts.month, raw_ts.day, tzinfo=UTC)
        return raw_ts, (0, utc_anchor, seq_index)

    if isinstance(raw_ts, str):
        text = raw_ts.strip()
        if not text:
            return None
        if len(text) == 10 and "T" not in text and " " not in text:
            try:
                parsed_date = date.fromisoformat(text)
            except ValueError:
                return None
            utc_anchor = datetime(parsed_date.year, parsed_date.month, parsed_date.day, tzinfo=UTC)
            return parsed_date, (0, utc_anchor, seq_index)
        try:
            parsed_dt = datetime.fromisoformat(text)
        except ValueError:
            return None
        if parsed_dt.utcoffset() is None:
            return None
        session_date = parsed_dt.astimezone(session_tz).date() if session_tz is not None else parsed_dt.date()
        return session_date, (1, parsed_dt.astimezone(UTC), seq_index)

    return None


def _compute_candle_metric(candle: CandleInput, metric: VolumeMetric) -> Decimal | None:
    volume = _to_non_negative_decimal(_extract_field(candle, "volume"))
    if volume is None:
        return None

    open_price = _parse_optional_price(_extract_field(candle, "open"))
    high_price = _parse_optional_price(_extract_field(candle, "high"))
    low_price = _parse_optional_price(_extract_field(candle, "low"))
    close_price = _parse_optional_price(_extract_field(candle, "close"))
    if any(p is _INVALID_NUM for p in (open_price, high_price, low_price, close_price)):
        return None

    if not _is_ohlc_consistent(open_price, high_price, low_price, close_price):
        return None

    if metric == "volume":
        return volume

    if close_price is None or close_price <= 0:
        return None
    traded_value = close_price * volume
    if not _fits_finite_float(traded_value):
        return None
    return traded_value


_INVALID_NUM = object()


def _parse_optional_price(value: Any) -> Any:
    if value is None:
        return None
    parsed = _to_non_negative_decimal(value)
    return _INVALID_NUM if parsed is None else parsed


def _to_non_negative_decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool):
        return None
    try:
        if isinstance(value, Decimal):
            dec = value
        elif isinstance(value, int):
            dec = Decimal(value)
        elif isinstance(value, float):
            if not math.isfinite(value):
                return None
            dec = Decimal(str(value))
        else:
            return None
    except (InvalidOperation, ValueError):
        return None

    if not dec.is_finite() or dec < 0 or not _fits_finite_float(dec):
        return None
    return Decimal(0) if dec == 0 else dec


def _fits_finite_float(value: Decimal) -> bool:
    try:
        return math.isfinite(float(value))
    except OverflowError:
        return False


def _is_ohlc_consistent(
    open_price: Decimal | None,
    high_price: Decimal | None,
    low_price: Decimal | None,
    close_price: Decimal | None,
) -> bool:
    if low_price is not None and high_price is not None and low_price > high_price:
        return False
    for price in (open_price, close_price):
        if price is None:
            continue
        if low_price is not None and low_price > price:
            return False
        if high_price is not None and high_price < price:
            return False
    return True


def _aggregate_symbols(
    *,
    sessions_by_symbol: dict[str, dict[date, _SessionObservation]],
    min_sessions: int,
    exclude_zero_volume: bool,
) -> list[_SymbolAggregate]:
    aggregates: list[_SymbolAggregate] = []
    for symbol, sessions in sessions_by_symbol.items():
        sessions_count = len(sessions)
        if sessions_count < min_sessions:
            continue

        ordered_dates = sorted(sessions)
        total_volume = sum((sessions[day].metric_value for day in ordered_dates), Decimal(0))
        if not _fits_finite_float(total_volume):
            continue
        if exclude_zero_volume and total_volume == 0:
            continue

        avg_daily_volume = total_volume / Decimal(sessions_count)
        aggregates.append(
            _SymbolAggregate(
                symbol=symbol,
                total_volume=total_volume,
                avg_daily_volume=avg_daily_volume,
                sessions_count=sessions_count,
                last_candle_date=ordered_dates[-1],
            )
        )
    return aggregates


def _ranking_sort_key(item: _SymbolAggregate) -> tuple[Decimal, int, Decimal, int, str]:
    return (
        -item.total_volume,
        -item.sessions_count,
        -item.avg_daily_volume,
        -item.last_candle_date.toordinal(),
        item.symbol,
    )


def _decimal_to_float(value: Decimal) -> float:
    converted = float(value)
    return 0.0 if converted == 0.0 else converted
