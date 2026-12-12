"""Evaluador seguro y determinístico de estrategias ``CustomStrategyDSL``.

Módulo puro en Python estándar + Pydantic (usando únicamente los tipos de
contrato definidos en ``app.schemas.contracts``), sin estado global, I/O ni
ejecución dinámica de código o expresiones arbitrarias. Toda operación se
despacha exclusivamente mediante tablas inmutables de operadores permitidos
(``DSLOperator``) e indicadores válidos (``DSLIndicator``).

Operadores soportados (``DSLOperator``)
---------------------------------------
1. **Comparación directa sobre la barra actual** (``current``):
   - ``gt``: ``curr_left > curr_right``
   - ``gte``: ``curr_left >= curr_right``
   - ``lt``: ``curr_left < curr_right``
   - ``lte``: ``curr_left <= curr_right``
   - ``eq``: igualdad con tolerancia absoluta configurable ``abs_tol`` mediante
     ``math.isclose(curr_left, curr_right, rel_tol=0.0, abs_tol=abs_tol)``.
     Por defecto ``abs_tol = 1e-9`` (para absorber ruido IEEE-754); pasar
     ``abs_tol = 0.0`` exige igualdad flotante exacta.
   - ``ne``: negación de ``eq`` bajo la misma tolerancia ``abs_tol``.

2. **Cruces entre barra previa (``previous``) y barra actual (``current``)**:
   - ``crosses_above``: ``prev_left <= prev_right`` y ``curr_left > curr_right``
   - ``crosses_below``: ``prev_left >= prev_right`` y ``curr_left < curr_right``
   Funcionan tanto cuando ``target`` es otro ``DSLIndicator`` (por ejemplo,
   ``macd crosses_above dea`` o ``close crosses_above bb_lower``) como cuando
   ``target`` es un umbral numérico constante ``FiniteFloat`` (por ejemplo,
   ``adx crosses_above 25.0``), aplicándose el mismo umbral en ambas barras.

Lógica booleana, datos ausentes y consistencia de símbolo
---------------------------------------------------------
- **Combinación AND**: ``CustomStrategyDSL.conditions`` se evalúa condición por
  condición sin cortocircuitar para conservar trazabilidad completa. La
  estrategia solo emite señal (``triggered=True``) si **todas** las condiciones
  se cumplen simultáneamente con valores finitos válidos.
- **Datos ausentes o inválidos**: ante ``None``, clave faltante, ``NaN``,
  ``+inf``, ``-inf``, ``bool``, tipos no numéricos o ausencia de barra previa en
  ``crosses_above``/``crosses_below``, la condición resulta ``matched=False``
  con un motivo explícito (``ConditionReason``) y la estrategia no se dispara
  (``triggered=False``).
- **Entradas y unidades**:
  - Se aceptan ``IndicatorSnapshot``, ``Mapping[str, float | None]``,
    ``DSLBar`` u objetos de barra (como ``Candle``). Como ``IndicatorSnapshot``
    no incluye OHLCV (``open``, ``high``, ``low``, ``close``, ``volume``), estos
    pueden pasarse mediante ``current_ohlcv``/``previous_ohlcv`` o ``DSLBar``.
  - Se respeta exactamente el conjunto de 24 indicadores de ``DSLIndicator``.
  - Las unidades son las del indicador/barra de entrada (precios/bandas/MACD en
    moneda del activo; ``bb_width`` y ``adr_pct`` en puntos porcentuales;
    ``rvol`` como ratio; ``adx``/``+DI``/``-DI``/``chop_index`` en ``[0, 100]``;
    ``r2_*`` en ``[0, 1]``; ``trailing_stop_pct`` en puntos porcentuales).
- **Consistencia de símbolo**: cuando ``check_symbol=True`` (por defecto), si
  alguna barra u objeto OHLCV informa un ``symbol`` distinto al de
  ``CustomStrategyDSL.symbol`` (comparación normalizada ``strip().upper()``), la
  evaluación se rechaza explícitamente con ``ValueError``. Pasar
  ``check_symbol=False`` permite reutilizar una estrategia como plantilla sobre
  otros activos.

Ejemplo de uso
--------------
>>> from datetime import datetime, timezone
>>> from app.execution.dsl import DSLBar, evaluate_strategy
>>> from app.schemas.contracts import CustomStrategyDSL, IndicatorSnapshot
>>> strategy = CustomStrategyDSL(
...     symbol="DEMO",
...     conditions=[
...         {"indicator": "macd", "op": "crosses_above", "target": "dea"},
...         {"indicator": "rvol", "op": "gte", "target": 1.3},
...         {"indicator": "close", "op": "gt", "target": "bb_mid"},
...     ],
...     trailing_stop_pct=1.5,
... )
>>> prev_snap = IndicatorSnapshot(
...     symbol="DEMO",
...     timestamp=datetime(2026, 11, 2, 10, 45, tzinfo=timezone.utc),
...     timeframe="15m",
...     macd=0.4,
...     dea=0.5,
...     bb_mid=99.5,
...     rvol=1.1,
... )
>>> curr_snap = IndicatorSnapshot(
...     symbol="DEMO",
...     timestamp=datetime(2026, 11, 2, 11, 0, tzinfo=timezone.utc),
...     timeframe="15m",
...     macd=0.8,
...     dea=0.5,
...     bb_mid=99.5,
...     rvol=1.65,
... )
>>> res = evaluate_strategy(
...     strategy,
...     current=DSLBar(snapshot=curr_snap, ohlcv={"close": 101.0}),
...     previous=DSLBar(snapshot=prev_snap, ohlcv={"close": 99.0}),
... )
>>> res.triggered
True
>>> [c.reason.value for c in res.conditions]
['MATCHED', 'MATCHED', 'MATCHED']
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, is_dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum
import math
from numbers import Real
from types import MappingProxyType
from typing import Any, TypeAlias, get_args

from pydantic import BaseModel

from app.schemas.contracts import (
    CustomStrategyDSL,
    DSLIndicator,
    DSLOperator,
    IndicatorSnapshot,
    StrategyCondition,
)

__all__ = [
    "BarInput",
    "ConditionEvaluation",
    "ConditionReason",
    "DEFAULT_EQ_ABS_TOL",
    "DSLBar",
    "OHLCVInput",
    "OHLCV_INDICATORS",
    "SNAPSHOT_INDICATORS",
    "StrategyEvaluation",
    "VALID_DSL_INDICATORS",
    "VALID_DSL_OPERATORS",
    "evaluate_condition",
    "evaluate_strategy",
    "evaluate_strategy_series",
    "get_required_indicators",
    "strategy_requires_previous_bar",
    "validate_strategy_dsl",
]

DEFAULT_EQ_ABS_TOL: float = 1e-9

VALID_DSL_INDICATORS: frozenset[str] = frozenset(get_args(DSLIndicator))
VALID_DSL_OPERATORS: frozenset[str] = frozenset(get_args(DSLOperator))
OHLCV_INDICATORS: frozenset[str] = frozenset({"open", "high", "low", "close", "volume"})
SNAPSHOT_INDICATORS: frozenset[str] = VALID_DSL_INDICATORS - OHLCV_INDICATORS

_PRIMITIVE_OR_COLLECTION_TYPES = (
    bool,
    int,
    float,
    Decimal,
    complex,
    str,
    bytes,
    bytearray,
    list,
    tuple,
    set,
    frozenset,
)


class ConditionReason(str, Enum):
    """Motivo explícito del resultado de evaluar una condición del DSL."""

    MATCHED = "MATCHED"
    NOT_MATCHED = "NOT_MATCHED"
    MISSING_PREVIOUS_BAR = "MISSING_PREVIOUS_BAR"
    MISSING_VALUE = "MISSING_VALUE"
    INVALID_VALUE = "INVALID_VALUE"


@dataclass(frozen=True, slots=True)
class DSLBar:
    """Barra compuesta que une un snapshot de indicadores y precios OHLCV opcionales.

    Atributos:
        snapshot: Lectura ``IndicatorSnapshot`` o mapeo de indicadores/precios.
        ohlcv: Mapeo u objeto (p. ej. ``Candle``) con claves/atributos OHLCV
            (``open``, ``high``, ``low``, ``close``, ``volume``).
        symbol: Símbolo explícito opcional para validación de consistencia.
        timestamp: Marca temporal explícita opcional de la barra.
    """

    snapshot: IndicatorSnapshot | Mapping[str, Any] | Any | None = None
    ohlcv: Mapping[str, Any] | Any | None = None
    symbol: str | None = None
    timestamp: datetime | None = None


BarInput: TypeAlias = IndicatorSnapshot | Mapping[str, Any] | DSLBar | Any
OHLCVInput: TypeAlias = Mapping[str, Any] | Any


@dataclass(frozen=True, slots=True)
class ConditionEvaluation:
    """Resultado auditable de la evaluación de una ``StrategyCondition``.

    Atributos:
        index: Índice de la condición dentro de ``strategy.conditions``, o
            ``None`` si se evaluó de manera individual.
        indicator: Indicador izquierdo evaluado (``DSLIndicator``).
        op: Operador aplicado (``DSLOperator``).
        target: Operando derecho, ya sea otro ``DSLIndicator`` o un umbral
            numérico finito.
        matched: ``True`` únicamente si los datos requeridos son finitos y la
            comparación o cruce resultó verdadero.
        reason: Código de resultado (``ConditionReason``).
        detail: Descripción legible para depuración y auditoría.
        current_left: Valor finito extraído del operando izquierdo en la barra
            actual, o ``None`` si faltó o fue inválido.
        current_right: Valor finito del operando derecho en la barra actual, o
            ``None`` si faltó o fue inválido.
        previous_left: Valor finito del operando izquierdo en la barra previa
            (solo en cruces), o ``None``.
        previous_right: Valor finito del operando derecho en la barra previa
            (solo en cruces), o ``None``.
    """

    index: int | None
    indicator: DSLIndicator
    op: DSLOperator
    target: DSLIndicator | float
    matched: bool
    reason: ConditionReason
    detail: str
    current_left: float | None = None
    current_right: float | None = None
    previous_left: float | None = None
    previous_right: float | None = None


@dataclass(frozen=True, slots=True)
class StrategyEvaluation:
    """Resultado completo de evaluar una ``CustomStrategyDSL`` por AND lógico.

    Atributos:
        symbol: Símbolo declarado en la estrategia.
        triggered: ``True`` únicamente si todas las condiciones tienen
            ``matched=True``.
        trailing_stop_pct: Porcentaje de trailing stop heredado de la estrategia
            (en puntos porcentuales, ej. ``1.5`` = ``1.5 %``).
        conditions: Tupla ordenada con la traza por condición.
        matched_count: Cantidad de condiciones verdaderas.
        total_conditions: Cantidad total de condiciones de la estrategia.
        failed_indices: Índices (base 0) de las condiciones no cumplidas.
        timestamp: Marca temporal de la barra actual si estaba disponible.
        reason: Resumen legible del veredicto global.
    """

    symbol: str
    triggered: bool
    trailing_stop_pct: float
    conditions: tuple[ConditionEvaluation, ...]
    matched_count: int
    total_conditions: int
    failed_indices: tuple[int, ...]
    timestamp: datetime | None = None
    reason: str = ""


@dataclass(frozen=True, slots=True)
class _OperatorSpec:
    requires_previous: bool
    direct_fn: Callable[[float, float, float], bool] | None = None
    cross_fn: Callable[[float, float, float, float], bool] | None = None


@dataclass(frozen=True, slots=True)
class _ExtractedRead:
    value: float | None
    status: str  # "ok" | "missing" | "invalid"
    note: str | None = None


@dataclass(frozen=True, slots=True)
class _BarSources:
    snapshot_source: Any | None
    ohlcv_source: Any | None
    explicit_symbol: str | None
    explicit_timestamp: datetime | None


def _op_gt(left: float, right: float, abs_tol: float) -> bool:
    del abs_tol
    return left > right


def _op_gte(left: float, right: float, abs_tol: float) -> bool:
    del abs_tol
    return left >= right


def _op_lt(left: float, right: float, abs_tol: float) -> bool:
    del abs_tol
    return left < right


def _op_lte(left: float, right: float, abs_tol: float) -> bool:
    del abs_tol
    return left <= right


def _op_eq(left: float, right: float, abs_tol: float) -> bool:
    return math.isclose(left, right, rel_tol=0.0, abs_tol=abs_tol)


def _op_ne(left: float, right: float, abs_tol: float) -> bool:
    return not math.isclose(left, right, rel_tol=0.0, abs_tol=abs_tol)


def _op_crosses_above(
    prev_left: float,
    prev_right: float,
    curr_left: float,
    curr_right: float,
) -> bool:
    return prev_left <= prev_right and curr_left > curr_right


def _op_crosses_below(
    prev_left: float,
    prev_right: float,
    curr_left: float,
    curr_right: float,
) -> bool:
    return prev_left >= prev_right and curr_left < curr_right


_OPERATOR_TABLE: Mapping[str, _OperatorSpec] = MappingProxyType(
    {
        "gt": _OperatorSpec(requires_previous=False, direct_fn=_op_gt),
        "gte": _OperatorSpec(requires_previous=False, direct_fn=_op_gte),
        "lt": _OperatorSpec(requires_previous=False, direct_fn=_op_lt),
        "lte": _OperatorSpec(requires_previous=False, direct_fn=_op_lte),
        "eq": _OperatorSpec(requires_previous=False, direct_fn=_op_eq),
        "ne": _OperatorSpec(requires_previous=False, direct_fn=_op_ne),
        "crosses_above": _OperatorSpec(requires_previous=True, cross_fn=_op_crosses_above),
        "crosses_below": _OperatorSpec(requires_previous=True, cross_fn=_op_crosses_below),
    }
)


def _normalize_symbol_text(symbol: str) -> str:
    return symbol.strip().upper()


def _validate_abs_tol(abs_tol: float) -> float:
    if isinstance(abs_tol, bool) or not isinstance(abs_tol, (Real, Decimal)):
        raise ValueError(f"abs_tol debe ser un número finito >= 0; se recibió {abs_tol!r}.")
    try:
        numeric = float(abs_tol)
    except OverflowError as exc:
        raise ValueError(f"abs_tol fuera de rango flotante: {abs_tol!r}.") from exc
    if not math.isfinite(numeric) or numeric < 0.0:
        raise ValueError(f"abs_tol debe ser finito y >= 0; se recibió {abs_tol!r}.")
    return numeric


def _validate_check_symbol_flag(check_symbol: bool) -> bool:
    if not isinstance(check_symbol, bool):
        raise TypeError(f"check_symbol debe ser bool; se recibió {type(check_symbol).__name__}.")
    return check_symbol


def _coerce_finite_float(value: Any) -> tuple[float | None, str, str | None]:
    """Convierte valores numéricos finitos a ``float`` rechazando ``bool``, ``NaN`` e infinitos."""
    if value is None:
        return None, "missing", "valor None"
    if isinstance(value, bool):
        return None, "invalid", f"bool ({value!r}) no es un valor numérico válido"
    if isinstance(value, Decimal):
        if not value.is_finite():
            return None, "invalid", f"Decimal no finito ({value!r})"
        try:
            numeric = float(value)
        except OverflowError:
            return None, "invalid", f"desbordamiento al convertir Decimal ({value!r})"
    elif isinstance(value, Real):
        try:
            numeric = float(value)
        except OverflowError:
            return None, "invalid", f"desbordamiento numérico ({value!r})"
    else:
        return None, "invalid", f"tipo no numérico ({type(value).__name__})"

    if not math.isfinite(numeric):
        return None, "invalid", f"valor no finito ({numeric!r})"
    return numeric, "ok", None


def _reject_bool_target_in_raw_condition(raw: Mapping[str, Any]) -> None:
    if "target" in raw and isinstance(raw["target"], bool):
        raise ValueError("El campo 'target' de la condición no puede ser booleano.")


def _validate_condition_model(condition: StrategyCondition) -> StrategyCondition:
    if condition.indicator not in VALID_DSL_INDICATORS:
        raise ValueError(f"Indicador DSL no permitido: {condition.indicator!r}.")
    if condition.op not in _OPERATOR_TABLE:
        raise ValueError(f"Operador DSL no permitido: {condition.op!r}.")

    target = condition.target
    if isinstance(target, str):
        if target not in VALID_DSL_INDICATORS:
            raise ValueError(f"Indicador target DSL no permitido: {target!r}.")
    elif isinstance(target, bool) or not isinstance(target, (Real, Decimal)):
        raise ValueError(f"Target DSL inválido: {target!r}.")
    else:
        numeric, status, err = _coerce_finite_float(target)
        if status != "ok" or numeric is None:
            raise ValueError(f"Target numérico DSL inválido ({err}).")
    return condition


def _normalize_condition(condition: StrategyCondition | Mapping[str, Any]) -> StrategyCondition:
    if isinstance(condition, StrategyCondition):
        return _validate_condition_model(condition)
    if isinstance(condition, Mapping):
        _reject_bool_target_in_raw_condition(condition)
        validated = StrategyCondition.model_validate(condition)
        return _validate_condition_model(validated)
    raise TypeError(
        "condition debe ser StrategyCondition o Mapping; "
        f"se recibió {type(condition).__name__}."
    )


def validate_strategy_dsl(
    strategy: CustomStrategyDSL | Mapping[str, Any],
) -> CustomStrategyDSL:
    """Valida una ``CustomStrategyDSL`` contra la lista blanca de operadores e indicadores.

    Args:
        strategy: Instancia de ``CustomStrategyDSL`` o diccionario JSON
            compatible con el contrato.

    Returns:
        Instancia validada de ``CustomStrategyDSL``.

    Raises:
        TypeError: Si ``strategy`` no es ``CustomStrategyDSL`` ni ``Mapping``.
        ValueError: Si falla la validación estructural o de operadores/indicadores.
    """
    if isinstance(strategy, CustomStrategyDSL):
        model = strategy
    elif isinstance(strategy, Mapping):
        if "trailing_stop_pct" in strategy and isinstance(strategy["trailing_stop_pct"], bool):
            raise ValueError("El campo 'trailing_stop_pct' no puede ser booleano.")
        raw_conditions = strategy.get("conditions")
        if isinstance(raw_conditions, Sequence) and not isinstance(
            raw_conditions, (str, bytes, bytearray)
        ):
            for item in raw_conditions:
                if isinstance(item, Mapping):
                    _reject_bool_target_in_raw_condition(item)
        model = CustomStrategyDSL.model_validate(strategy)
    else:
        raise TypeError(
            "strategy debe ser CustomStrategyDSL o Mapping; "
            f"se recibió {type(strategy).__name__}."
        )

    if not isinstance(model.symbol, str) or not model.symbol.strip():
        raise ValueError("strategy.symbol debe ser un texto no vacío.")
    if not model.conditions:
        raise ValueError("strategy.conditions debe contener al menos una condición.")
    stop_num, stop_status, stop_err = _coerce_finite_float(model.trailing_stop_pct)
    if stop_status != "ok" or stop_num is None or stop_num <= 0.0 or stop_num > 100.0:
        raise ValueError(
            f"strategy.trailing_stop_pct debe ser finito en (0, 100] ({stop_err or stop_num})."
        )
    for condition in model.conditions:
        _validate_condition_model(condition)
    return model


def get_required_indicators(
    strategy: CustomStrategyDSL | Mapping[str, Any],
) -> frozenset[DSLIndicator]:
    """Devuelve el conjunto exacto de ``DSLIndicator`` referenciados por la estrategia."""
    model = validate_strategy_dsl(strategy)
    required: set[DSLIndicator] = set()
    for cond in model.conditions:
        required.add(cond.indicator)
        if isinstance(cond.target, str):
            required.add(cond.target)
    return frozenset(required)


def strategy_requires_previous_bar(
    strategy: CustomStrategyDSL | Mapping[str, Any],
) -> bool:
    """Indica si la estrategia contiene algún operador de cruce que requiere barra previa."""
    model = validate_strategy_dsl(strategy)
    return any(_OPERATOR_TABLE[cond.op].requires_previous for cond in model.conditions)


def _is_supported_source_object(obj: Any, *, allow_ohlcv_only: bool = False) -> bool:
    if isinstance(obj, Mapping):
        return True
    if isinstance(obj, (IndicatorSnapshot, BaseModel)):
        return True
    if is_dataclass(obj) and not isinstance(obj, type):
        return True
    if isinstance(obj, _PRIMITIVE_OR_COLLECTION_TYPES) or isinstance(obj, type) or callable(obj):
        return False
    allowed_names = OHLCV_INDICATORS if allow_ohlcv_only else VALID_DSL_INDICATORS
    return any(hasattr(obj, name) for name in allowed_names)


def _build_bar_sources(
    bar: BarInput,
    ohlcv: OHLCVInput | None,
    *,
    role: str,
) -> _BarSources:
    if ohlcv is not None and not _is_supported_source_object(ohlcv, allow_ohlcv_only=True):
        raise TypeError(
            f"{role}_ohlcv debe ser un Mapping u objeto con campos OHLCV; "
            f"se recibió {type(ohlcv).__name__}."
        )

    if isinstance(bar, DSLBar):
        if bar.ohlcv is not None and ohlcv is not None:
            raise ValueError(
                f"No se puede pasar simultáneamente 'DSLBar.ohlcv' y '{role}_ohlcv'."
            )
        if bar.snapshot is not None and not _is_supported_source_object(bar.snapshot):
            raise TypeError(
                f"{role}.snapshot debe ser IndicatorSnapshot, Mapping u objeto de barra; "
                f"se recibió {type(bar.snapshot).__name__}."
            )
        if bar.ohlcv is not None and not _is_supported_source_object(
            bar.ohlcv, allow_ohlcv_only=True
        ):
            raise TypeError(
                f"{role}.ohlcv debe ser Mapping u objeto con campos OHLCV; "
                f"se recibió {type(bar.ohlcv).__name__}."
            )
        return _BarSources(
            snapshot_source=bar.snapshot,
            ohlcv_source=ohlcv if ohlcv is not None else bar.ohlcv,
            explicit_symbol=bar.symbol,
            explicit_timestamp=bar.timestamp,
        )

    if not _is_supported_source_object(bar):
        raise TypeError(
            f"{role} debe ser IndicatorSnapshot, Mapping, DSLBar u objeto de barra; "
            f"se recibió {type(bar).__name__}."
        )

    return _BarSources(
        snapshot_source=bar,
        ohlcv_source=ohlcv,
        explicit_symbol=None,
        explicit_timestamp=None,
    )


def _has_field(source: Any, name: str) -> bool:
    if isinstance(source, Mapping):
        return name in source
    return hasattr(source, name)


def _get_field(source: Any, name: str) -> Any:
    if isinstance(source, Mapping):
        return source[name]
    return getattr(source, name)


def _extract_symbol_from_source(source: Any, label: str) -> str | None:
    if source is None or not _has_field(source, "symbol"):
        return None
    raw = _get_field(source, "symbol")
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError(f"El símbolo en {label} debe ser texto; se recibió {type(raw).__name__}.")
    stripped = raw.strip()
    if not stripped:
        raise ValueError(f"El símbolo en {label} no puede estar vacío.")
    return _normalize_symbol_text(stripped)


def _collect_bar_symbols(sources: _BarSources, role: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if sources.explicit_symbol is not None:
        if not isinstance(sources.explicit_symbol, str) or not sources.explicit_symbol.strip():
            raise ValueError(f"El símbolo explícito de {role} debe ser un texto no vacío.")
        found.append((f"{role}.symbol", _normalize_symbol_text(sources.explicit_symbol)))

    snap_sym = _extract_symbol_from_source(sources.snapshot_source, role)
    if snap_sym is not None:
        found.append((role, snap_sym))

    ohlcv_sym = _extract_symbol_from_source(sources.ohlcv_source, f"{role}_ohlcv")
    if ohlcv_sym is not None:
        found.append((f"{role}_ohlcv", ohlcv_sym))

    return found


def _verify_symbol_consistency(
    *,
    expected_symbol: str | None,
    bars_with_roles: Sequence[tuple[str, _BarSources]],
) -> None:
    observed: list[tuple[str, str]] = []
    for role, bar_sources in bars_with_roles:
        observed.extend(_collect_bar_symbols(bar_sources, role))

    if not observed:
        return

    reference_label: str
    reference_symbol: str
    if expected_symbol is not None:
        if not isinstance(expected_symbol, str) or not expected_symbol.strip():
            raise ValueError("expected_symbol debe ser un texto no vacío.")
        reference_label = "la estrategia"
        reference_symbol = _normalize_symbol_text(expected_symbol)
    else:
        reference_label, reference_symbol = observed[0]

    for source_label, sym in observed:
        if sym != reference_symbol:
            raise ValueError(
                f"Inconsistencia de símbolo: {source_label} informa '{sym}', "
                f"pero {reference_label} espera '{reference_symbol}'."
            )


def _extract_timestamp(sources: _BarSources) -> datetime | None:
    if isinstance(sources.explicit_timestamp, datetime):
        return sources.explicit_timestamp
    for candidate in (sources.snapshot_source, sources.ohlcv_source):
        if candidate is not None and _has_field(candidate, "timestamp"):
            raw = _get_field(candidate, "timestamp")
            if isinstance(raw, datetime):
                return raw
    return None


def _read_indicator(sources: _BarSources, name: DSLIndicator, bar_label: str) -> _ExtractedRead:
    raw_found = False
    raw_value: Any = None

    if name in OHLCV_INDICATORS:
        if sources.ohlcv_source is not None and _has_field(sources.ohlcv_source, name):
            raw_found = True
            raw_value = _get_field(sources.ohlcv_source, name)
        elif sources.snapshot_source is not None and _has_field(sources.snapshot_source, name):
            raw_found = True
            raw_value = _get_field(sources.snapshot_source, name)
    elif sources.snapshot_source is not None and _has_field(sources.snapshot_source, name):
        raw_found = True
        raw_value = _get_field(sources.snapshot_source, name)

    if not raw_found:
        return _ExtractedRead(
            value=None,
            status="missing",
            note=f"dato faltante en {bar_label}.{name}",
        )

    numeric, status, err = _coerce_finite_float(raw_value)
    if status != "ok":
        detail = "es None" if status == "missing" else err
        return _ExtractedRead(
            value=None,
            status=status,
            note=f"dato inválido en {bar_label}.{name}: {detail}",
        )

    return _ExtractedRead(value=numeric, status="ok", note=None)


def _read_target(
    sources: _BarSources,
    target: DSLIndicator | float,
    bar_label: str,
) -> _ExtractedRead:
    if isinstance(target, str):
        return _read_indicator(sources, target, bar_label)
    return _ExtractedRead(value=float(target), status="ok", note=None)


def _failure_reason_from_reads(reads: Sequence[_ExtractedRead]) -> tuple[ConditionReason, str]:
    has_invalid = any(item.status == "invalid" for item in reads)
    reason = ConditionReason.INVALID_VALUE if has_invalid else ConditionReason.MISSING_VALUE
    notes = [item.note for item in reads if item.status != "ok" and item.note is not None]
    return reason, "; ".join(notes)


def _evaluate_normalized_condition(
    condition: StrategyCondition,
    *,
    index: int | None,
    current_sources: _BarSources,
    previous_sources: _BarSources | None,
    abs_tol: float,
) -> ConditionEvaluation:
    spec = _OPERATOR_TABLE[condition.op]
    target_out: DSLIndicator | float = (
        condition.target if isinstance(condition.target, str) else float(condition.target)
    )

    curr_left = _read_indicator(current_sources, condition.indicator, "current")
    curr_right = _read_target(current_sources, condition.target, "current")

    if spec.requires_previous:
        if previous_sources is None:
            return ConditionEvaluation(
                index=index,
                indicator=condition.indicator,
                op=condition.op,
                target=target_out,
                matched=False,
                reason=ConditionReason.MISSING_PREVIOUS_BAR,
                detail=(
                    f"Falta la barra previa para evaluar '{condition.indicator} "
                    f"{condition.op} {target_out}'."
                ),
                current_left=curr_left.value,
                current_right=curr_right.value,
                previous_left=None,
                previous_right=None,
            )

        prev_left = _read_indicator(previous_sources, condition.indicator, "previous")
        prev_right = _read_target(previous_sources, condition.target, "previous")

        all_reads = (prev_left, prev_right, curr_left, curr_right)
        if any(item.status != "ok" for item in all_reads):
            reason, detail = _failure_reason_from_reads(all_reads)
            return ConditionEvaluation(
                index=index,
                indicator=condition.indicator,
                op=condition.op,
                target=target_out,
                matched=False,
                reason=reason,
                detail=detail,
                current_left=curr_left.value,
                current_right=curr_right.value,
                previous_left=prev_left.value,
                previous_right=prev_right.value,
            )

        assert spec.cross_fn is not None
        assert (
            prev_left.value is not None
            and prev_right.value is not None
            and curr_left.value is not None
            and curr_right.value is not None
        )
        matched = spec.cross_fn(
            prev_left.value,
            prev_right.value,
            curr_left.value,
            curr_right.value,
        )
        reason = ConditionReason.MATCHED if matched else ConditionReason.NOT_MATCHED
        verb = "se cumplió" if matched else "no se cumplió"
        detail = (
            f"Cruce '{condition.op}' {verb}: "
            f"prev=({prev_left.value}, {prev_right.value}), "
            f"curr=({curr_left.value}, {curr_right.value})."
        )
        return ConditionEvaluation(
            index=index,
            indicator=condition.indicator,
            op=condition.op,
            target=target_out,
            matched=matched,
            reason=reason,
            detail=detail,
            current_left=curr_left.value,
            current_right=curr_right.value,
            previous_left=prev_left.value,
            previous_right=prev_right.value,
        )

    direct_reads = (curr_left, curr_right)
    if any(item.status != "ok" for item in direct_reads):
        reason, detail = _failure_reason_from_reads(direct_reads)
        return ConditionEvaluation(
            index=index,
            indicator=condition.indicator,
            op=condition.op,
            target=target_out,
            matched=False,
            reason=reason,
            detail=detail,
            current_left=curr_left.value,
            current_right=curr_right.value,
            previous_left=None,
            previous_right=None,
        )

    assert spec.direct_fn is not None
    assert curr_left.value is not None and curr_right.value is not None
    matched = spec.direct_fn(curr_left.value, curr_right.value, abs_tol)
    reason = ConditionReason.MATCHED if matched else ConditionReason.NOT_MATCHED
    verb = "verdadera" if matched else "falsa"
    detail = (
        f"Comparación {verb}: {condition.indicator} ({curr_left.value}) "
        f"{condition.op} {target_out} ({curr_right.value})."
    )
    return ConditionEvaluation(
        index=index,
        indicator=condition.indicator,
        op=condition.op,
        target=target_out,
        matched=matched,
        reason=reason,
        detail=detail,
        current_left=curr_left.value,
        current_right=curr_right.value,
        previous_left=None,
        previous_right=None,
    )


def evaluate_condition(
    condition: StrategyCondition | Mapping[str, Any],
    current: BarInput,
    previous: BarInput | None = None,
    *,
    current_ohlcv: OHLCVInput | None = None,
    previous_ohlcv: OHLCVInput | None = None,
    abs_tol: float = DEFAULT_EQ_ABS_TOL,
    expected_symbol: str | None = None,
    check_symbol: bool = True,
) -> ConditionEvaluation:
    """Evalúa de forma pura y determinística una condición individual del DSL.

    Args:
        condition: Instancia de ``StrategyCondition`` o diccionario equivalente.
        current: Barra actual (``IndicatorSnapshot``, ``Mapping``, ``DSLBar`` u
            objeto de barra).
        previous: Barra inmediatamente anterior; obligatoria para que los
            operadores ``crosses_above`` y ``crosses_below`` puedan cumplirse.
        current_ohlcv: Precios/volumen OHLCV opcionales para la barra actual
            cuando ``current`` es un ``IndicatorSnapshot`` separado de la vela.
        previous_ohlcv: Precios/volumen OHLCV opcionales para la barra previa.
        abs_tol: Tolerancia absoluta (>= 0) usada por ``eq`` y ``ne``. Por
            defecto ``1e-9``; usar ``0.0`` para igualdad flotante exacta.
        expected_symbol: Símbolo esperado opcional para verificar consistencia
            cuando ``check_symbol=True``.
        check_symbol: Si es ``True`` (por defecto), verifica consistencia de
            símbolo entre ``expected_symbol`` y cualquier símbolo informado en
            las barras/OHLCV.

    Returns:
        ``ConditionEvaluation`` con ``matched``, ``reason``, ``detail`` y los
        valores finitos extraídos.

    Raises:
        TypeError: Si algún argumento tiene un tipo incompatible.
        ValueError: Si la condición, ``abs_tol`` o la consistencia de símbolo
            son inválidos.
    """
    normalized_cond = _normalize_condition(condition)
    validated_tol = _validate_abs_tol(abs_tol)
    verify_sym = _validate_check_symbol_flag(check_symbol)

    if previous is None and previous_ohlcv is not None:
        raise ValueError("No puede especificarse 'previous_ohlcv' si 'previous' es None.")

    current_sources = _build_bar_sources(current, current_ohlcv, role="current")
    previous_sources = (
        _build_bar_sources(previous, previous_ohlcv, role="previous")
        if previous is not None
        else None
    )

    if verify_sym:
        bars_to_check: list[tuple[str, _BarSources]] = [("current", current_sources)]
        if previous_sources is not None:
            bars_to_check.append(("previous", previous_sources))
        _verify_symbol_consistency(
            expected_symbol=expected_symbol,
            bars_with_roles=bars_to_check,
        )

    return _evaluate_normalized_condition(
        normalized_cond,
        index=None,
        current_sources=current_sources,
        previous_sources=previous_sources,
        abs_tol=validated_tol,
    )


def _evaluate_strategy_on_sources(
    model: CustomStrategyDSL,
    *,
    current_sources: _BarSources,
    previous_sources: _BarSources | None,
    abs_tol: float,
) -> StrategyEvaluation:
    evaluations = tuple(
        _evaluate_normalized_condition(
            cond,
            index=idx,
            current_sources=current_sources,
            previous_sources=previous_sources,
            abs_tol=abs_tol,
        )
        for idx, cond in enumerate(model.conditions)
    )
    failed = tuple(
        item.index for item in evaluations if not item.matched and item.index is not None
    )
    total = len(evaluations)
    matched_count = total - len(failed)
    triggered = len(failed) == 0
    timestamp = _extract_timestamp(current_sources)

    if triggered:
        summary = f"Señal activada: todas las condiciones ({matched_count}/{total}) se cumplieron."
    else:
        failed_summary = ", ".join(
            f"[{evaluations[idx].index}: {evaluations[idx].reason.value}]" for idx in failed
        )
        summary = (
            f"Señal no activada ({matched_count}/{total} verdaderas); "
            f"fallaron {failed_summary}."
        )

    return StrategyEvaluation(
        symbol=model.symbol,
        triggered=triggered,
        trailing_stop_pct=float(model.trailing_stop_pct),
        conditions=evaluations,
        matched_count=matched_count,
        total_conditions=total,
        failed_indices=failed,
        timestamp=timestamp,
        reason=summary,
    )


def evaluate_strategy(
    strategy: CustomStrategyDSL | Mapping[str, Any],
    current: BarInput,
    previous: BarInput | None = None,
    *,
    current_ohlcv: OHLCVInput | None = None,
    previous_ohlcv: OHLCVInput | None = None,
    abs_tol: float = DEFAULT_EQ_ABS_TOL,
    check_symbol: bool = True,
) -> StrategyEvaluation:
    """Evalúa todas las condiciones de ``CustomStrategyDSL`` combinadas con AND lógico.

    Args:
        strategy: Estrategia ``CustomStrategyDSL`` o diccionario JSON válido.
        current: Barra actual (``IndicatorSnapshot``, ``Mapping``, ``DSLBar`` u
            objeto de barra).
        previous: Barra previa opcional (necesaria si la estrategia contiene
            ``crosses_above`` o ``crosses_below``).
        current_ohlcv: Datos OHLCV opcionales de la barra actual cuando se
            proveen por separado del ``IndicatorSnapshot``.
        previous_ohlcv: Datos OHLCV opcionales de la barra previa.
        abs_tol: Tolerancia absoluta (>= 0) para operadores ``eq`` y ``ne``.
        check_symbol: Si es ``True`` (por defecto), rechaza con ``ValueError``
            cualquier barra u OHLCV cuyo ``symbol`` difiera de
            ``strategy.symbol``.

    Returns:
        ``StrategyEvaluation`` con ``triggered=True`` únicamente si todas las
        condiciones resultan verdaderas con datos finitos válidos, más la traza
        individual de cada condición.
    """
    model = validate_strategy_dsl(strategy)
    validated_tol = _validate_abs_tol(abs_tol)
    verify_sym = _validate_check_symbol_flag(check_symbol)

    if previous is None and previous_ohlcv is not None:
        raise ValueError("No puede especificarse 'previous_ohlcv' si 'previous' es None.")

    current_sources = _build_bar_sources(current, current_ohlcv, role="current")
    previous_sources = (
        _build_bar_sources(previous, previous_ohlcv, role="previous")
        if previous is not None
        else None
    )

    if verify_sym:
        bars_to_check: list[tuple[str, _BarSources]] = [("current", current_sources)]
        if previous_sources is not None:
            bars_to_check.append(("previous", previous_sources))
        _verify_symbol_consistency(
            expected_symbol=model.symbol,
            bars_with_roles=bars_to_check,
        )

    return _evaluate_strategy_on_sources(
        model,
        current_sources=current_sources,
        previous_sources=previous_sources,
        abs_tol=validated_tol,
    )


def evaluate_strategy_series(
    strategy: CustomStrategyDSL | Mapping[str, Any],
    bars: Sequence[BarInput],
    *,
    ohlcv_bars: Sequence[OHLCVInput | None] | None = None,
    abs_tol: float = DEFAULT_EQ_ABS_TOL,
    check_symbol: bool = True,
) -> list[StrategyEvaluation]:
    """Evalúa causalmente una ``CustomStrategyDSL`` sobre una serie cronológica de barras.

    Las barras deben ordenarse de la más antigua a la más reciente. Cada barra
    en la posición ``t`` usa exclusivamente la barra ``t`` (y ``t - 1`` cuando
    ``t > 0``), sin mirar observaciones futuras ni interpolar datos ausentes.

    Args:
        strategy: Estrategia ``CustomStrategyDSL`` o diccionario JSON válido.
        bars: Secuencia cronológica de barras (``IndicatorSnapshot``,
            ``Mapping``, ``DSLBar`` u objetos compatibles).
        ohlcv_bars: Secuencia opcional de datos OHLCV paralela a ``bars`` (de
            igual longitud) cuando los precios se proveen aparte.
        abs_tol: Tolerancia absoluta (>= 0) para ``eq`` y ``ne``.
        check_symbol: Si es ``True`` (por defecto), verifica que toda barra que
            informe ``symbol`` coincida con ``strategy.symbol``.

    Returns:
        Lista de ``StrategyEvaluation`` alineada 1 a 1 con ``bars``.
    """
    model = validate_strategy_dsl(strategy)
    validated_tol = _validate_abs_tol(abs_tol)
    verify_sym = _validate_check_symbol_flag(check_symbol)

    if isinstance(bars, (str, bytes, bytearray)) or not isinstance(bars, Sequence):
        raise TypeError("bars debe ser una secuencia cronológica de barras.")

    if ohlcv_bars is not None:
        if isinstance(ohlcv_bars, (str, bytes, bytearray)) or not isinstance(
            ohlcv_bars, Sequence
        ):
            raise TypeError("ohlcv_bars debe ser una secuencia paralela a bars.")
        if len(ohlcv_bars) != len(bars):
            raise ValueError(
                f"ohlcv_bars debe tener la misma longitud que bars "
                f"({len(ohlcv_bars)} != {len(bars)})."
            )

    if not bars:
        return []

    parsed_sources = [
        _build_bar_sources(
            bar,
            ohlcv_bars[idx] if ohlcv_bars is not None else None,
            role=f"bars[{idx}]",
        )
        for idx, bar in enumerate(bars)
    ]

    if verify_sym:
        _verify_symbol_consistency(
            expected_symbol=model.symbol,
            bars_with_roles=[(f"bars[{idx}]", src) for idx, src in enumerate(parsed_sources)],
        )

    return [
        _evaluate_strategy_on_sources(
            model,
            current_sources=current_sources,
            previous_sources=parsed_sources[idx - 1] if idx > 0 else None,
            abs_tol=validated_tol,
        )
        for idx, current_sources in enumerate(parsed_sources)
    ]
