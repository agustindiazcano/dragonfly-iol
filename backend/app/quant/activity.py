"""Indicadores puros de actividad y rango para Wiel: RVOL y ADR%.

Este módulo implementa cálculos determinísticos exclusivamente con la biblioteca
estándar de Python, sin dependencias externas, red, base de datos ni efectos
secundarios.

Definiciones del plan (`PLANIFICACION.md`, secciones 8 y 11):
- **RVOL (Volumen Relativo)**:
  ``RVOL = Volumen_actual / Promedio_histórico_previo(window)``
  Expresado como **ratio adimensional** (por ejemplo, ``1.3`` equivale a 130 %
  del volumen promedio histórico previo). La vela actual **nunca** se incluye en
  el promedio histórico de referencia para evitar contaminar el baseline ni
  introducir fuga de datos futuros.
  Para velas intradiarias (``5m``, ``15m``, ``1h``), el baseline separa el
  volumen por **franja horaria** (misma ``(hora, minuto)`` o bucket horario de
  sesiones previas).
- **ADR% (Average Daily Range porcentual)**:
  ``ADR%(n) = (1 / n) * sum((High_i - Low_i) / Low_i) * 100``
  Expresado en **puntos porcentuales** (por ejemplo, ``2.5`` representa
  ``2.5 %``, no la fracción ``0.025``), consistente con ``contracts.py`` y
  ``schema.sql``.
  Para velas intradiarias, agrega primero el ``High`` y ``Low`` de cada sesión
  completada estrictamente anterior a la sesión actual.

Uso en daytrading:
- ``RVOL >= 1.3`` y ``ADR% >= 4 * comisión ida y vuelta`` (en puntos
  porcentuales).
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from decimal import Decimal
from math import isfinite
from typing import Any, Literal
from zoneinfo import ZoneInfo

Timeframe = Literal["5m", "15m", "1h", "1d"]
NumericInput = int | float | Decimal
TimestampInput = datetime | str

DEFAULT_RVOL_WINDOW = 20
DEFAULT_ADR_WINDOW = 14
DEFAULT_DAYTRADING_MIN_RVOL = 1.3
DEFAULT_DAYTRADING_MIN_ADR_COST_MULTIPLE = 4.0

_INTRADAY_TIMEFRAMES = frozenset({"5m", "15m", "1h"})
_VALID_TIMEFRAMES = frozenset({"5m", "15m", "1h", "1d"})
_INTRADAY_GAP_THRESHOLD = timedelta(hours=12)

__all__ = [
    "ActivityPoint",
    "DEFAULT_ADR_WINDOW",
    "DEFAULT_DAYTRADING_MIN_ADR_COST_MULTIPLE",
    "DEFAULT_DAYTRADING_MIN_RVOL",
    "DEFAULT_RVOL_WINDOW",
    "DaytradingActivityEvaluation",
    "NumericInput",
    "Timeframe",
    "TimestampInput",
    "bps_to_pct",
    "compute_activity_from_candles",
    "compute_adr_pct",
    "compute_daily_adr_pct",
    "compute_daily_rvol",
    "compute_intraday_adr_pct",
    "compute_intraday_rvol",
    "compute_rvol",
    "evaluate_daytrading_activity",
    "passes_daytrading_activity_filter",
]


@dataclass(frozen=True, slots=True)
class ActivityPoint:
    """Lectura puntual de RVOL y ADR% correspondiente a una vela.

    Atributos:
        timestamp: Timestamp asociado a la vela (o ``None`` si la entrada no
            incluía marcas temporales).
        rvol: Volumen relativo como ratio adimensional (``None`` durante el
            calentamiento, ante volumen faltante o baseline cero).
        adr_pct: Rango diario promedio en puntos porcentuales (``None`` durante
            el calentamiento o ante precios inválidos/faltantes).
    """

    timestamp: datetime | None
    rvol: float | None
    adr_pct: float | None


@dataclass(frozen=True, slots=True)
class DaytradingActivityEvaluation:
    """Resultado detallado del filtro de actividad para modo daytrading.

    Atributos:
        passed: ``True`` si cumple simultáneamente ``rvol_ok`` y ``adr_ok``.
        rvol: Valor evaluado de RVOL (ratio) o ``None``.
        adr_pct: Valor evaluado de ADR% (puntos porcentuales) o ``None``.
        min_rvol: Umbral mínimo exigido para RVOL (default ``1.3``).
        min_adr_pct: Umbral mínimo exigido para ADR% en puntos porcentuales
            (``min_adr_cost_multiple * round_trip_commission_pct``).
        rvol_ok: ``True`` si ``rvol`` es válido y ``>= min_rvol``.
        adr_ok: ``True`` si ``adr_pct`` es válido y ``>= min_adr_pct``.
    """

    passed: bool
    rvol: float | None
    adr_pct: float | None
    min_rvol: float
    min_adr_pct: float
    rvol_ok: bool
    adr_ok: bool


def _validate_positive_int(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} debe ser un entero positivo (>= 1); se recibió {value!r}")
    return value


def _validate_bucket_minutes(bucket_minutes: int | None) -> int | None:
    if bucket_minutes is None:
        return None
    _validate_positive_int(bucket_minutes, "bucket_minutes")
    if bucket_minutes > 1440:
        raise ValueError(
            f"bucket_minutes debe estar entre 1 y 1440; se recibió {bucket_minutes!r}"
        )
    return bucket_minutes


def _as_finite_float(value: Any, *, field_name: str = "valor") -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise TypeError(f"{field_name} no puede ser booleano")
    if isinstance(value, Decimal):
        if not value.is_finite():
            return None
        number = float(value)
        return number if isfinite(number) else None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if isfinite(number) else None
    raise TypeError(
        f"{field_name} debe ser numérico (int, float, Decimal) o None; se recibió {type(value).__name__}"
    )


def _as_valid_volume(value: Any) -> float | None:
    volume = _as_finite_float(value, field_name="volume")
    if volume is None or volume < 0.0:
        return None
    return volume


def _compute_bar_range_pct(
    high_raw: Any,
    low_raw: Any,
    close_raw: Any = None,
    *,
    check_close: bool = False,
) -> float | None:
    """Calcula ``((high - low) / low) * 100`` validando precios positivos."""
    high = _as_finite_float(high_raw, field_name="high")
    low = _as_finite_float(low_raw, field_name="low")
    if high is None or low is None or low <= 0.0 or high <= 0.0 or high < low:
        return None
    if check_close:
        close = _as_finite_float(close_raw, field_name="close")
        if close is None or close <= 0.0:
            return None
    range_pct = ((high - low) / low) * 100.0
    return range_pct if isfinite(range_pct) else None


def _resolve_tz(session_tz: tzinfo | str | None) -> tzinfo | None:
    if session_tz is None:
        return None
    if isinstance(session_tz, str):
        return ZoneInfo(session_tz)
    if isinstance(session_tz, tzinfo):
        return session_tz
    raise TypeError(
        f"session_tz debe ser tzinfo, str IANA o None; se recibió {type(session_tz).__name__}"
    )


def _coerce_timestamp(raw: Any) -> datetime:
    if isinstance(raw, datetime):
        return raw
    if isinstance(raw, str):
        return datetime.fromisoformat(raw)
    raise TypeError(
        f"Cada timestamp debe ser datetime o str ISO 8601; se recibió {type(raw).__name__}"
    )


def _normalize_timestamps(
    timestamps: Sequence[TimestampInput],
    session_tz: tzinfo | str | None,
) -> list[datetime]:
    """Valida orden cronológico y coherencia de zona horaria."""
    resolved_tz = _resolve_tz(session_tz)
    normalized: list[datetime] = []
    expected_aware: bool | None = None
    prev_dt: datetime | None = None

    for raw in timestamps:
        dt = _coerce_timestamp(raw)
        is_aware = dt.tzinfo is not None and dt.utcoffset() is not None
        if expected_aware is None:
            expected_aware = is_aware
        elif is_aware != expected_aware:
            raise ValueError(
                "No se pueden mezclar timestamps naive y timezone-aware en la misma serie"
            )
        if prev_dt is not None and dt < prev_dt:
            raise ValueError(
                "Los timestamps deben estar ordenados cronológicamente de forma no decreciente"
            )
        prev_dt = dt
        if resolved_tz is not None and is_aware:
            normalized.append(dt.astimezone(resolved_tz))
        else:
            normalized.append(dt)

    return normalized


def _is_intraday_mode(
    *,
    timeframe: Timeframe | None,
    bucket_minutes: int | None,
    normalized_timestamps: Sequence[datetime] | None,
) -> bool:
    if timeframe is not None:
        if timeframe not in _VALID_TIMEFRAMES:
            raise ValueError(
                f"timeframe inválido: {timeframe!r}. Valores permitidos: '5m', '15m', '1h', '1d'"
            )
        if timeframe == "1d":
            if bucket_minutes is not None:
                raise ValueError("bucket_minutes solo aplica a series intradiarias, no a '1d'")
            return False
        if normalized_timestamps is None:
            raise ValueError(
                f"Se requieren timestamps para separar por franja horaria en timeframe {timeframe!r}"
            )
        return True

    if bucket_minutes is not None:
        if normalized_timestamps is None:
            raise ValueError("Se requieren timestamps cuando se especifica bucket_minutes")
        return True

    if normalized_timestamps is None or len(normalized_timestamps) <= 1:
        return False

    seen_dates: set[date] = set()
    prev_dt: datetime | None = None
    for dt in normalized_timestamps:
        current_date = dt.date()
        if current_date in seen_dates:
            return True
        seen_dates.add(current_date)
        if prev_dt is not None and (dt - prev_dt) < _INTRADAY_GAP_THRESHOLD:
            return True
        prev_dt = dt
    return False


def _time_bucket(dt: datetime, bucket_minutes: int | None) -> tuple[int, int]:
    if bucket_minutes is None:
        return (dt.hour, dt.minute)
    total_minutes = dt.hour * 60 + dt.minute
    bucket_start = (total_minutes // bucket_minutes) * bucket_minutes
    return (bucket_start // 60, bucket_start % 60)


def compute_daily_rvol(
    volumes: Sequence[NumericInput | None],
    window: int = DEFAULT_RVOL_WINDOW,
) -> list[float | None]:
    """Calcula el Volumen Relativo (RVOL) diario o secuencial estándar.

    Para cada vela ``t``, divide su volumen por la media aritmética de los
    ``window`` volúmenes válidos **estrictamente previos** (``< t``), sin
    incorporar nunca ``volumes[t]`` ni datos futuros al baseline histórico.

    Entradas:
        volumes: Secuencia cronológica de volúmenes (>= 0). Acepta ``int``,
            ``float``, ``Decimal`` o ``None``.
        window: Cantidad de períodos históricos previos requeridos para formar
            el promedio de referencia (default ``20`` según ``PLANIFICACION.md``).

    Salidas y unidades:
        Lista alineada con ``volumes`` donde cada valor es un **ratio
        adimensional** (por ejemplo, ``1.5`` significa 1.5x del volumen medio
        histórico; ``0.0`` indica volumen actual cero frente a un baseline > 0).

    Manejo de casos borde y calentamiento:
        - **Calentamiento**: devuelve ``None`` mientras existan menos de
          ``window`` observaciones válidas previas.
        - **Valores faltantes / inválidos**: ``None``, ``NaN``, ``Inf`` o
          volúmenes negativos (``< 0``) devuelven ``None`` en su posición y no
          se incorporan al historial de referencia.
        - **Volumen cero**: el volumen ``0`` es válido; si el volumen actual es
          ``0`` y el promedio previo es ``> 0``, devuelve ``0.0``. Si todos los
          valores de la ventana histórica son ``0`` (promedio ``0``), devuelve
          ``None`` para evitar división por cero.

    Ejemplo:
        >>> vols = [100.0] * 20 + [250.0]
        >>> rvols = compute_daily_rvol(vols, window=20)
        >>> rvols[:20] == [None] * 20
        True
        >>> rvols[20]
        2.5
    """
    _validate_positive_int(window, "window")
    history: deque[float] = deque(maxlen=window)
    result: list[float | None] = []

    for raw_vol in volumes:
        vol = _as_valid_volume(raw_vol)
        if vol is None or len(history) < window:
            result.append(None)
        else:
            baseline = sum(history) / len(history)
            if baseline <= 0.0:
                result.append(None)
            else:
                rvol = vol / baseline
                result.append(rvol if isfinite(rvol) else None)

        if vol is not None:
            history.append(vol)

    return result


def compute_intraday_rvol(
    timestamps: Sequence[TimestampInput],
    volumes: Sequence[NumericInput | None],
    window: int = DEFAULT_RVOL_WINDOW,
    *,
    bucket_minutes: int | None = None,
    session_tz: tzinfo | str | None = None,
) -> list[float | None]:
    """Calcula el RVOL intradiario separando el baseline por franja horaria.

    Evita comparar franjas con distinto perfil intradiario (por ejemplo,
    apertura vs mediodía). Para cada vela en una fecha de sesión ``D`` y franja
    horaria ``B``, divide su volumen actual por el promedio de esa **misma
    franja ``B`` en las ``window`` sesiones previas** (``< D``).

    Ni la vela actual ni otras velas de la misma sesión ``D`` ingresan en el
    promedio histórico de referencia hasta que la fecha avanza a una nueva
    sesión.

    Entradas:
        timestamps: Secuencia cronológica no decreciente de ``datetime`` o
            cadenas ISO 8601. No se permite mezclar ``naive`` y ``aware``.
        volumes: Secuencia de volúmenes alineada con ``timestamps``.
        window: Cantidad de sesiones previas requeridas por franja horaria
            (default ``20``).
        bucket_minutes: Tamaño opcional del bucket horario en minutos (``1`` a
            ``1440``). Si es ``None`` (default), agrupa por ``(hora, minuto)``
            exacta; con ``bucket_minutes=60`` agrupa por hora completa. Si
            hubiera múltiples velas en el mismo bucket dentro de una misma
            sesión, dicha sesión aporta su promedio por vela al historial.
        session_tz: Zona horaria de mercado opcional (``tzinfo`` o nombre IANA
            como ``"America/New_York"`` o ``"America/Argentina/Buenos_Aires"``)
            para convertir timestamps ``aware`` antes de extraer fecha y franja,
            evitando desfasajes por cambios de horario (DST) o almacenamiento UTC.

    Salidas y unidades:
        Lista alineada con ``volumes`` con valores de **ratio adimensional** o
        ``None``.

    Manejo de casos borde:
        - **Calentamiento independiente por franja**: cada franja horaria
          necesita ``window`` sesiones previas válidas propias.
        - **Valores faltantes / negativos**: producen ``None`` en su posición y
          no contaminan la franja.
        - **Volumen cero**: el ``0`` es válido en el historial y frente a un
          baseline positivo produce ``0.0``; si el baseline de la franja es
          ``0.0``, devuelve ``None``.

    Ejemplo:
        >>> from datetime import datetime, timedelta, timezone
        >>> tz = timezone(timedelta(hours=-3))
        >>> ts = [
        ...     datetime(2026, 11, 2 + d, 11, 0, tzinfo=tz)
        ...     for d in range(3)
        ... ]
        >>> # Con 2 sesiones previas para las 11:00, la 3ra sesión obtiene RVOL=2.0
        >>> compute_intraday_rvol(ts, [100, 100, 200], window=2)
        [None, None, 2.0]
    """
    _validate_positive_int(window, "window")
    _validate_bucket_minutes(bucket_minutes)
    if len(timestamps) != len(volumes):
        raise ValueError("timestamps y volumes deben tener la misma longitud")
    if not timestamps:
        return []

    normalized_ts = _normalize_timestamps(timestamps, session_tz)
    history_by_bucket: dict[tuple[int, int], deque[float]] = defaultdict(
        lambda: deque(maxlen=window)
    )
    pending_by_bucket: dict[tuple[int, int], list[float]] = defaultdict(list)
    current_session_date: date | None = None
    result: list[float | None] = []

    def _flush_pending_session() -> None:
        for bucket_key, session_vols in pending_by_bucket.items():
            if session_vols:
                session_mean = sum(session_vols) / len(session_vols)
                history_by_bucket[bucket_key].append(session_mean)
        pending_by_bucket.clear()

    for dt, raw_vol in zip(normalized_ts, volumes):
        session_date = dt.date()
        if current_session_date is None:
            current_session_date = session_date
        elif session_date != current_session_date:
            _flush_pending_session()
            current_session_date = session_date

        bucket = _time_bucket(dt, bucket_minutes)
        vol = _as_valid_volume(raw_vol)
        bucket_history = history_by_bucket[bucket]

        if vol is None or len(bucket_history) < window:
            result.append(None)
        else:
            baseline = sum(bucket_history) / len(bucket_history)
            if baseline <= 0.0:
                result.append(None)
            else:
                rvol = vol / baseline
                result.append(rvol if isfinite(rvol) else None)

        if vol is not None:
            pending_by_bucket[bucket].append(vol)

    return result


def compute_rvol(
    volumes: Sequence[NumericInput | None],
    window: int = DEFAULT_RVOL_WINDOW,
    *,
    timestamps: Sequence[TimestampInput] | None = None,
    timeframe: Timeframe | None = None,
    bucket_minutes: int | None = None,
    session_tz: tzinfo | str | None = None,
) -> list[float | None]:
    """Calcula RVOL en modo diario estándar o intradiario por franja horaria.

    Despacha automáticamente entre ``compute_daily_rvol`` y
    ``compute_intraday_rvol`` según ``timeframe`` o las marcas temporales:
    - Si ``timeframe`` es ``"5m"``, ``"15m"`` o ``"1h"`` (o se pasa
      ``bucket_minutes``), exige ``timestamps`` y separa por franja horaria de
      sesiones previas.
    - Si ``timeframe == "1d"`` o no hay ``timestamps``, usa el cálculo diario
      secuencial estándar.
    - Si ``timeframe is None`` y se pasan ``timestamps``, detecta modo
      intradiario cuando existen múltiples velas en una misma fecha o saltos
      menores a 12 horas; en caso contrario usa el cálculo diario estándar.

    En todos los casos el baseline excluye estrictamente la vela actual y
    cualquier dato futuro. Unidad de salida: **ratio adimensional**.
    """
    _validate_positive_int(window, "window")
    _validate_bucket_minutes(bucket_minutes)
    normalized_ts: list[datetime] | None = None

    if timestamps is not None:
        if len(timestamps) != len(volumes):
            raise ValueError("timestamps y volumes deben tener la misma longitud")
        normalized_ts = _normalize_timestamps(timestamps, session_tz)

    if _is_intraday_mode(
        timeframe=timeframe,
        bucket_minutes=bucket_minutes,
        normalized_timestamps=normalized_ts,
    ):
        assert timestamps is not None
        return compute_intraday_rvol(
            timestamps,
            volumes,
            window=window,
            bucket_minutes=bucket_minutes,
            session_tz=session_tz,
        )

    return compute_daily_rvol(volumes, window=window)


def compute_daily_adr_pct(
    highs: Sequence[NumericInput | None],
    lows: Sequence[NumericInput | None],
    window: int = DEFAULT_ADR_WINDOW,
    *,
    include_current: bool = True,
    closes: Sequence[NumericInput | None] | None = None,
) -> list[float | None]:
    """Calcula el ADR porcentual (ADR%) sobre una serie de velas diarias.

    Implementa exactamente la fórmula de ``PLANIFICACION.md``:
    ``ADR%(n) = (1 / n) * sum((High_i - Low_i) / Low_i) * 100``

    Entradas:
        highs: Secuencia cronológica de máximos diarios (``> 0``).
        lows: Secuencia cronológica de mínimos diarios (``> 0`` y ``<= high``).
        window: Cantidad ``n`` de sesiones diarias de la media (default ``14``).
        include_current: Si es ``True`` (default para velas diarias cerradas),
            promedia las ``window`` sesiones válidas terminando en la vela ``t``
            (``t`` incluida). Si es ``False`` (útil al evaluar antes del cierre
            de la jornada ``t``), promedia estrictamente las ``window`` sesiones
            válidas previas (``< t``) sin incluir la vela actual.
        closes: Secuencia opcional de precios de cierre para validar integridad
            OHLC en la vela (cierre cero o negativo invalida la vela).

    Salidas y unidades:
        Lista alineada con ``highs`` expresada en **puntos porcentuales**
        (por ejemplo, ``2.8`` equivale a ``2.8 %``, NO a la fracción ``0.028``).

    Manejo de casos borde:
        - **Calentamiento**: devuelve ``None`` hasta acumular ``window`` sesiones
          válidas.
        - **Valores faltantes / precios inválidos / low cero / cierre cero**:
          si ``high`` o ``low`` son ``None``, no finitos o ``<= 0``, si
          ``high < low``, o si ``closes`` está presente con ``close`` faltante
          o ``<= 0``, esa vela produce ``None`` y no entra en la ventana.
        - **Rango cero (``high == low > 0``)**: es válido y aporta ``0.0 %``.

    Ejemplo:
        >>> highs = [105.0, 110.0, 103.0]
        >>> lows = [100.0, 100.0, 100.0]
        >>> compute_daily_adr_pct(highs, lows, window=2)
        [None, 7.5, 6.5]
        >>> compute_daily_adr_pct(highs, lows, window=2, include_current=False)
        [None, None, 7.5]
    """
    _validate_positive_int(window, "window")
    if len(highs) != len(lows):
        raise ValueError("highs y lows deben tener la misma longitud")
    if closes is not None and len(closes) != len(highs):
        raise ValueError("closes debe tener la misma longitud que highs y lows")

    history: deque[float] = deque(maxlen=window)
    result: list[float | None] = []
    check_close = closes is not None

    for idx, (raw_high, raw_low) in enumerate(zip(highs, lows)):
        raw_close = closes[idx] if closes is not None else None
        bar_range_pct = _compute_bar_range_pct(
            raw_high,
            raw_low,
            raw_close,
            check_close=check_close,
        )

        if bar_range_pct is None:
            result.append(None)
            continue

        if include_current:
            history.append(bar_range_pct)
        if len(history) < window:
            result.append(None)
        else:
            adr = sum(history) / len(history)
            result.append(adr if isfinite(adr) else None)
        if not include_current:
            history.append(bar_range_pct)

    return result


def compute_intraday_adr_pct(
    timestamps: Sequence[TimestampInput],
    highs: Sequence[NumericInput | None],
    lows: Sequence[NumericInput | None],
    window: int = DEFAULT_ADR_WINDOW,
    *,
    session_tz: tzinfo | str | None = None,
    closes: Sequence[NumericInput | None] | None = None,
) -> list[float | None]:
    """Calcula el ADR% para velas intradiarias usando sesiones previas cerradas.

    En daytrading (velas de ``5m``, ``15m`` o ``1h``), calcular rango sobre una
    sola vela intradiaria daría el rango de 5/15 minutos en lugar del **Average
    Daily Range %**, y mirar el máximo/mínimo final del día actual introduciría
    sesgo de futuro (*lookahead*).

    Por eso, esta función agrega ``day_high = max(high)`` y ``day_low = min(low)``
    por cada fecha de sesión y, para todas las velas válidas de la sesión ``D``,
    calcula ``ADR%(window)`` exclusivamente sobre las ``window`` sesiones
    **completadas estrictamente previas** (``< D``).

    Entradas:
        timestamps: Secuencia cronológica no decreciente de marcas temporales.
        highs: Secuencia de máximos de cada vela intradiaria.
        lows: Secuencia de mínimos de cada vela intradiaria.
        window: Cantidad ``n`` de sesiones diarias previas completas (default ``14``).
        session_tz: Zona horaria de mercado opcional para delimitar correctamente
            cada sesión diaria.
        closes: Secuencia opcional de cierres para validar integridad de precios
            (``close <= 0`` o faltante invalida esa vela).

    Salidas y unidades:
        Lista alineada con las velas de entrada en **puntos porcentuales**
        (por ejemplo, ``3.2`` representa ``3.2 %``) o ``None``.

    Manejo de casos borde:
        - Las primeras ``window`` sesiones completas de historia devuelven
          ``None`` por calentamiento.
        - Si una vela individual tiene datos faltantes, ``low <= 0``,
          ``high < low`` o ``close <= 0`` (cuando se pasa ``closes``), devuelve
          ``None`` en esa posición y no contamina el rango diario de la sesión.
        - Si toda una sesión carece de velas válidas, no entra al historial.

    Ejemplo:
        >>> from datetime import datetime, timedelta, timezone
        >>> tz = timezone(timedelta(hours=-3))
        >>> ts = [
        ...     datetime(2026, 11, 2, 11, 0, tzinfo=tz),
        ...     datetime(2026, 11, 2, 11, 15, tzinfo=tz),
        ...     datetime(2026, 11, 3, 11, 0, tzinfo=tz),
        ...     datetime(2026, 11, 4, 11, 0, tzinfo=tz),
        ... ]
        >>> highs = [102.0, 104.0, 115.5, 120.0]
        >>> lows = [100.0, 101.0, 110.0, 119.0]
        >>> # Día 1 rango=4.0%, Día 2 rango=5.0% -> Día 3 ADR%(2)=4.5%
        >>> compute_intraday_adr_pct(ts, highs, lows, window=2)
        [None, None, None, 4.5]
    """
    _validate_positive_int(window, "window")
    if not (len(timestamps) == len(highs) == len(lows)):
        raise ValueError("timestamps, highs y lows deben tener la misma longitud")
    if closes is not None and len(closes) != len(highs):
        raise ValueError("closes debe tener la misma longitud que highs y lows")
    if not timestamps:
        return []

    normalized_ts = _normalize_timestamps(timestamps, session_tz)
    check_close = closes is not None
    completed_sessions: deque[float] = deque(maxlen=window)
    current_session_date: date | None = None
    session_high: float | None = None
    session_low: float | None = None
    result: list[float | None] = []

    def _finalize_current_session() -> None:
        if session_high is not None and session_low is not None and session_low > 0.0:
            daily_range_pct = ((session_high - session_low) / session_low) * 100.0
            if isfinite(daily_range_pct):
                completed_sessions.append(daily_range_pct)

    for idx, (dt, raw_high, raw_low) in enumerate(zip(normalized_ts, highs, lows)):
        session_date = dt.date()
        if current_session_date is None:
            current_session_date = session_date
        elif session_date != current_session_date:
            _finalize_current_session()
            current_session_date = session_date
            session_high = None
            session_low = None

        raw_close = closes[idx] if closes is not None else None
        bar_range_pct = _compute_bar_range_pct(
            raw_high,
            raw_low,
            raw_close,
            check_close=check_close,
        )

        if bar_range_pct is None or len(completed_sessions) < window:
            result.append(None)
        else:
            adr = sum(completed_sessions) / len(completed_sessions)
            result.append(adr if isfinite(adr) else None)

        if bar_range_pct is not None:
            high_val = float(raw_high)  # ya validado en _compute_bar_range_pct
            low_val = float(raw_low)
            session_high = high_val if session_high is None else max(session_high, high_val)
            session_low = low_val if session_low is None else min(session_low, low_val)

    return result


def compute_adr_pct(
    highs: Sequence[NumericInput | None],
    lows: Sequence[NumericInput | None],
    window: int = DEFAULT_ADR_WINDOW,
    *,
    timestamps: Sequence[TimestampInput] | None = None,
    timeframe: Timeframe | None = None,
    session_tz: tzinfo | str | None = None,
    include_current: bool = True,
    closes: Sequence[NumericInput | None] | None = None,
) -> list[float | None]:
    """Calcula ADR% en puntos porcentuales para series diarias o intradiarias.

    Despacha automáticamente entre ``compute_daily_adr_pct`` y
    ``compute_intraday_adr_pct``:
    - En modo intradiario (``timeframe`` en ``5m``/``15m``/``1h`` o múltiples
      velas por sesión), agrega el rango diario por sesión completada y usa
      estrictamente sesiones previas (ignora ``include_current=True`` para
      garantizar ausencia de sesgo intradiario y de futuro).
    - En modo diario (``timeframe == "1d"`` o sin ``timestamps`` intradiarios),
      aplica ``compute_daily_adr_pct`` respetando ``include_current``.

    Unidad de salida: **puntos porcentuales** (``2.5`` = ``2.5 %``).
    """
    _validate_positive_int(window, "window")
    if len(highs) != len(lows):
        raise ValueError("highs y lows deben tener la misma longitud")
    if closes is not None and len(closes) != len(highs):
        raise ValueError("closes debe tener la misma longitud que highs y lows")

    normalized_ts: list[datetime] | None = None
    if timestamps is not None:
        if len(timestamps) != len(highs):
            raise ValueError("timestamps, highs y lows deben tener la misma longitud")
        normalized_ts = _normalize_timestamps(timestamps, session_tz)

    if _is_intraday_mode(
        timeframe=timeframe,
        bucket_minutes=None,
        normalized_timestamps=normalized_ts,
    ):
        assert timestamps is not None
        return compute_intraday_adr_pct(
            timestamps,
            highs,
            lows,
            window=window,
            session_tz=session_tz,
            closes=closes,
        )

    return compute_daily_adr_pct(
        highs,
        lows,
        window=window,
        include_current=include_current,
        closes=closes,
    )


def _has_field(candle: Any, name: str) -> bool:
    if isinstance(candle, Mapping):
        return name in candle
    return hasattr(candle, name)


def _extract_field(candle: Any, name: str, *, required: bool = True) -> Any:
    if isinstance(candle, Mapping):
        if name in candle:
            return candle[name]
        if required:
            raise KeyError(f"Falta el campo requerido {name!r} en la vela")
        return None
    if hasattr(candle, name):
        return getattr(candle, name)
    if required:
        raise AttributeError(f"Falta el atributo requerido {name!r} en la vela")
    return None


def compute_activity_from_candles(
    candles: Sequence[Mapping[str, Any] | Any],
    *,
    timeframe: Timeframe | None = None,
    rvol_window: int = DEFAULT_RVOL_WINDOW,
    adr_window: int = DEFAULT_ADR_WINDOW,
    bucket_minutes: int | None = None,
    session_tz: tzinfo | str | None = None,
    include_current_adr: bool = True,
) -> list[ActivityPoint]:
    """Calcula RVOL y ADR% en una pasada coherente sobre velas OHLCV.

    Acepta diccionarios/mappings o instancias con atributos (como filas de DB,
    dataclasses o modelos Pydantic) con campos ``high``, ``low``, ``volume`` y
    opcionalmente ``timestamp`` y ``close``.

    Si las velas incluyen ``close`` (en al menos una vela), se valida
    ``close > 0``: un **cierre cero**, negativo o faltante invalida el cálculo
    de ``adr_pct`` en esa vela (retorna ``None`` y no entra al historial de
    rango diario).

    Ejemplo:
        >>> velas = [
        ...     {"high": 105, "low": 100, "close": 103, "volume": 1000},
        ...     {"high": 110, "low": 100, "close": 108, "volume": 1500},
        ... ]
        >>> pts = compute_activity_from_candles(
        ...     velas, rvol_window=1, adr_window=2
        ... )
        >>> (pts[1].rvol, pts[1].adr_pct)
        (1.5, 7.5)
    """
    if not candles:
        return []

    highs: list[Any] = []
    lows: list[Any] = []
    volumes: list[Any] = []
    raw_timestamps: list[Any] = []
    raw_closes: list[Any] = []
    has_any_timestamp = False
    has_any_close = False

    for candle in candles:
        highs.append(_extract_field(candle, "high", required=True))
        lows.append(_extract_field(candle, "low", required=True))
        volumes.append(_extract_field(candle, "volume", required=True))

        if _has_field(candle, "timestamp"):
            has_any_timestamp = True
        ts_val = _extract_field(candle, "timestamp", required=False)
        if ts_val is not None:
            has_any_timestamp = True
        raw_timestamps.append(ts_val)

        if _has_field(candle, "close"):
            has_any_close = True
        close_val = _extract_field(candle, "close", required=False)
        if close_val is not None:
            has_any_close = True
        raw_closes.append(close_val)

    timestamps_arg: list[datetime] | None = None
    if has_any_timestamp:
        if any(ts is None for ts in raw_timestamps):
            raise ValueError(
                "Todas las velas deben tener timestamp cuando alguna incluye timestamp"
            )
        timestamps_arg = _normalize_timestamps(raw_timestamps, session_tz)

    closes_arg = raw_closes if has_any_close else None

    rvols = compute_rvol(
        volumes,
        window=rvol_window,
        timestamps=raw_timestamps if has_any_timestamp else None,
        timeframe=timeframe,
        bucket_minutes=bucket_minutes,
        session_tz=session_tz,
    )
    adrs = compute_adr_pct(
        highs,
        lows,
        window=adr_window,
        timestamps=raw_timestamps if has_any_timestamp else None,
        timeframe=timeframe,
        session_tz=session_tz,
        include_current=include_current_adr,
        closes=closes_arg,
    )

    return [
        ActivityPoint(
            timestamp=timestamps_arg[idx] if timestamps_arg is not None else None,
            rvol=rvols[idx],
            adr_pct=adrs[idx],
        )
        for idx in range(len(candles))
    ]


def bps_to_pct(bps: NumericInput) -> float:
    """Convierte puntos básicos (bps) a puntos porcentuales (100 bps = 1.0 %).

    Ejemplo:
        >>> bps_to_pct(50)
        0.5
    """
    value = _as_finite_float(bps, field_name="bps")
    if value is None or value < 0.0:
        raise ValueError(f"bps debe ser un número finito >= 0; se recibió {bps!r}")
    return value / 100.0


def evaluate_daytrading_activity(
    rvol: NumericInput | None,
    adr_pct: NumericInput | None,
    round_trip_commission_pct: NumericInput,
    *,
    min_rvol: float = DEFAULT_DAYTRADING_MIN_RVOL,
    min_adr_cost_multiple: float = DEFAULT_DAYTRADING_MIN_ADR_COST_MULTIPLE,
) -> DaytradingActivityEvaluation:
    """Evalúa las condiciones cuantitativas de actividad para modo daytrading.

    Según ``PLANIFICACION.md`` (sección 11) y ``schema.sql``:
    - ``RVOL >= 1.3`` (ratio)
    - ``ADR% >= 4 * comisión_ida_y_vuelta`` (en puntos porcentuales)

    Si ``rvol`` o ``adr_pct`` son ``None`` (por calentamiento o datos faltantes)
    o no finitos, la evaluación retorna ``passed=False``.

    Entradas:
        rvol: RVOL calculado (ratio adimensional) o ``None``.
        adr_pct: ADR% calculado (en puntos porcentuales, ej. ``2.8`` = ``2.8 %``)
            o ``None``.
        round_trip_commission_pct: Costo total ida y vuelta en **puntos
            porcentuales** (ej. ``0.5`` para ``0.50 %`` = ``50 bps``; usar
            ``bps_to_pct`` si se parte de bps).
        min_rvol: Umbral mínimo de RVOL (default ``1.3``).
        min_adr_cost_multiple: Múltiplo mínimo de ADR% respecto del costo ida y
            vuelta (default ``4.0``).

    Ejemplo:
        >>> ev = evaluate_daytrading_activity(1.5, 2.4, bps_to_pct(50))
        >>> (ev.passed, ev.min_adr_pct)
        (True, 2.0)
    """
    commission_pct = _as_finite_float(
        round_trip_commission_pct, field_name="round_trip_commission_pct"
    )
    if commission_pct is None or commission_pct < 0.0:
        raise ValueError(
            "round_trip_commission_pct debe ser un número finito >= 0"
        )
    min_rvol_val = _as_finite_float(min_rvol, field_name="min_rvol")
    if min_rvol_val is None or min_rvol_val < 0.0:
        raise ValueError("min_rvol debe ser un número finito >= 0")
    multiple_val = _as_finite_float(
        min_adr_cost_multiple, field_name="min_adr_cost_multiple"
    )
    if multiple_val is None or multiple_val < 0.0:
        raise ValueError("min_adr_cost_multiple debe ser un número finito >= 0")

    rvol_val = _as_finite_float(rvol, field_name="rvol")
    adr_val = _as_finite_float(adr_pct, field_name="adr_pct")
    min_adr_pct = multiple_val * commission_pct

    rvol_ok = rvol_val is not None and rvol_val >= min_rvol_val
    adr_ok = adr_val is not None and adr_val >= min_adr_pct
    return DaytradingActivityEvaluation(
        passed=rvol_ok and adr_ok,
        rvol=rvol_val,
        adr_pct=adr_val,
        min_rvol=min_rvol_val,
        min_adr_pct=min_adr_pct,
        rvol_ok=rvol_ok,
        adr_ok=adr_ok,
    )


def passes_daytrading_activity_filter(
    rvol: NumericInput | None,
    adr_pct: NumericInput | None,
    round_trip_commission_pct: NumericInput,
    *,
    min_rvol: float = DEFAULT_DAYTRADING_MIN_RVOL,
    min_adr_cost_multiple: float = DEFAULT_DAYTRADING_MIN_ADR_COST_MULTIPLE,
) -> bool:
    """Atajo booleano de ``evaluate_daytrading_activity``."""
    return evaluate_daytrading_activity(
        rvol,
        adr_pct,
        round_trip_commission_pct,
        min_rvol=min_rvol,
        min_adr_cost_multiple=min_adr_cost_multiple,
    ).passed
