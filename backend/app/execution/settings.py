"""Persistencia y lectura de estrategias ``CustomStrategyDSL`` y ``system_config``.

Implementa los modelos Pydantic v2, el protocolo ``SettingsStore`` y los
repositorios ``PostgresSettingsRepository`` (PostgreSQL vía ``psycopg`` 3) e
``InMemorySettingsRepository`` (para ejecución local sin base de datos y
validación determinística).

Reglas de seguridad
-------------------
- **Solo modo ``PAPER``**: cualquier intento de habilitar, escribir o leer
  ``execution_mode != "PAPER"`` se rechaza con ``LiveModeNotAllowedError``.
  Nunca se habilita el modo ``LIVE`` desde este módulo.
- **Sin ejecución dinámica de código**: los DSL se validan estrictamente con
  ``CustomStrategyDSL`` (``app.schemas.contracts``) y ``validate_strategy_dsl``
  (``app.execution.dsl``) antes de persistirse o al leerse desde la base.
- **Lista blanca en ``system_config``**: el setter genérico admite únicamente
  claves declaradas en ``EDITABLE_SYSTEM_CONFIG_KEYS`` y bloquea explícitamente
  ``execution_mode``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
import copy
from decimal import Decimal
import json
import math
from numbers import Real
from types import MappingProxyType
from typing import Annotated, Any, Literal, Protocol, Self, runtime_checkable

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import (
    BaseModel,
    ConfigDict,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.db import get_connection
from app.execution.dsl import validate_strategy_dsl
from app.schemas.contracts import (
    CustomStrategyDSL,
    ExitPercent,
    NonNegative,
    ScoreWeights,
    Timeframe,
)

__all__ = [
    "DEFAULT_SYSTEM_CONFIG",
    "EDITABLE_SYSTEM_CONFIG_KEYS",
    "CustomStrategyCreateRequest",
    "DaytradingToggleState",
    "InMemorySettingsRepository",
    "LiveModeNotAllowedError",
    "PostgresSettingsRepository",
    "SettingsStore",
    "StoredStrategy",
    "StrategyType",
    "ensure_paper_execution_mode",
]

StrategyType = Literal["TREND", "MEAN_REVERSION", "CUSTOM_DSL"]
VALID_STRATEGY_TYPES: frozenset[str] = frozenset({"TREND", "MEAN_REVERSION", "CUSTOM_DSL"})
VALID_TIMEFRAMES: frozenset[str] = frozenset({"5m", "15m", "1h", "1d"})

DEFAULT_EXECUTION_MODE: Literal["PAPER"] = "PAPER"
DEFAULT_DAYTRADING_ENABLED: bool = True
DEFAULT_DAYTRADING_TIMEFRAME: Timeframe = "5m"

# Valores por defecto sincronizados con backend/db/schema.sql (tabla system_config).
DEFAULT_SYSTEM_CONFIG: Mapping[str, Any] = MappingProxyType(
    {
        "execution_mode": "PAPER",
        "daytrading_enabled": True,
        "daytrading_timeframe": "5m",
        "entry_delay_minutes": 15,
        "eod_flat_minutes": 15,
        "top_volume_limit": 20,
        "min_rvol": 1.3,
        "min_adr_cost_multiple": 4,
        "daytrading_trailing_stop_pct": 1.5,
        "daytrading_stop_loss_pct": 2.0,
        "weights": {
            "macd": 0.25,
            "adx": 0.25,
            "bollinger": 0.20,
            "rvol": 0.15,
            "macro_beta": 0.15,
        },
        "entry_threshold": 0.60,
        "exit_threshold": 0.10,
        "min_entry_adx": 22,
    }
)

# Claves editables vía set_system_config_value. 'execution_mode' queda fuera
# explícitamente para garantizar que nunca se habilite modo LIVE.
EDITABLE_SYSTEM_CONFIG_KEYS: frozenset[str] = frozenset(
    key for key in DEFAULT_SYSTEM_CONFIG if key != "execution_mode"
)

_NON_EMPTY_NAME = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class LiveModeNotAllowedError(ValueError):
    """Error lanzado ante cualquier intento de habilitar o usar modo ``LIVE``."""


def ensure_paper_execution_mode(mode: Any) -> Literal["PAPER"]:
    """Verifica que ``execution_mode`` sea estrictamente ``"PAPER"``.

    Raises:
        LiveModeNotAllowedError: Si el valor no es ``"PAPER"``.
    """
    if mode != DEFAULT_EXECUTION_MODE:
        raise LiveModeNotAllowedError(
            "Modo de ejecución no permitido: solo se admite 'PAPER' "
            f"(se recibió {mode!r}). El modo LIVE está deshabilitado."
        )
    return "PAPER"


def _ensure_strict_bool(value: Any, *, field_name: str) -> bool:
    if type(value) is not bool:
        raise TypeError(
            f"'{field_name}' debe ser estrictamente bool (True/False); "
            f"se recibió {type(value).__name__} ({value!r})."
        )
    return value


def _ensure_non_bool_number(value: Any, *, field_name: str) -> Any:
    if isinstance(value, bool):
        raise ValueError(f"'{field_name}' no puede ser booleano.")
    return value


def _validate_finite_float(
    value: Any,
    *,
    field_name: str,
    ge: float | None = None,
    gt: float | None = None,
    le: float | None = None,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (Real, Decimal)):
        raise ValueError(
            f"'{field_name}' debe ser un número finito; se recibió {type(value).__name__}."
        )
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError(f"'{field_name}' debe ser un número finito; se recibió {value!r}.")
    if ge is not None and numeric < ge:
        raise ValueError(f"'{field_name}' debe ser >= {ge}; se recibió {numeric}.")
    if gt is not None and numeric <= gt:
        raise ValueError(f"'{field_name}' debe ser > {gt}; se recibió {numeric}.")
    if le is not None and numeric > le:
        raise ValueError(f"'{field_name}' debe ser <= {le}; se recibió {numeric}.")
    return numeric


def _validate_int_range(
    value: Any,
    *,
    field_name: str,
    ge: int | None = None,
    gt: int | None = None,
) -> int:
    if type(value) is not int:
        raise ValueError(
            f"'{field_name}' debe ser un entero (int); se recibió {type(value).__name__}."
        )
    if ge is not None and value < ge:
        raise ValueError(f"'{field_name}' debe ser >= {ge}; se recibió {value}.")
    if gt is not None and value <= gt:
        raise ValueError(f"'{field_name}' debe ser > {gt}; se recibió {value}.")
    return value


def _validate_system_config_entry(key: str, value: Any) -> Any:
    """Valida clave y valor de ``system_config`` contra la lista blanca editable."""
    if not isinstance(key, str) or not key.strip():
        raise ValueError("La clave de system_config debe ser un texto no vacío.")
    normalized_key = key.strip()

    if normalized_key == "execution_mode":
        raise LiveModeNotAllowedError(
            "No está permitido modificar 'execution_mode'; el sistema opera "
            "exclusivamente en modo PAPER."
        )

    if normalized_key not in EDITABLE_SYSTEM_CONFIG_KEYS:
        raise ValueError(
            f"Clave de system_config no editable o desconocida: {normalized_key!r}."
        )

    if normalized_key == "daytrading_enabled":
        return _ensure_strict_bool(value, field_name="daytrading_enabled")

    if normalized_key == "daytrading_timeframe":
        if not isinstance(value, str) or value not in VALID_TIMEFRAMES:
            raise ValueError(
                f"'daytrading_timeframe' debe ser uno de {sorted(VALID_TIMEFRAMES)}; "
                f"se recibió {value!r}."
            )
        return value

    if normalized_key in ("entry_delay_minutes", "eod_flat_minutes"):
        return _validate_int_range(value, field_name=normalized_key, ge=0)

    if normalized_key == "top_volume_limit":
        return _validate_int_range(value, field_name=normalized_key, gt=0)

    if normalized_key in ("min_rvol", "min_adr_cost_multiple"):
        return _validate_finite_float(value, field_name=normalized_key, ge=0.0)

    if normalized_key in ("daytrading_trailing_stop_pct", "daytrading_stop_loss_pct"):
        return _validate_finite_float(value, field_name=normalized_key, gt=0.0, le=100.0)

    if normalized_key == "weights":
        if not isinstance(value, (Mapping, ScoreWeights)):
            raise ValueError("'weights' debe ser un objeto con los pesos del score.")
        validated_weights = (
            value if isinstance(value, ScoreWeights) else ScoreWeights.model_validate(value)
        )
        return validated_weights.model_dump(mode="json")

    if normalized_key in ("entry_threshold", "exit_threshold"):
        return _validate_finite_float(value, field_name=normalized_key, ge=-1.0, le=1.0)

    if normalized_key == "min_entry_adx":
        return _validate_finite_float(value, field_name=normalized_key, ge=0.0, le=100.0)

    raise ValueError(f"Clave de system_config sin validador configurado: {normalized_key!r}.")


def _normalize_rules_json(raw_rules: Any) -> dict[str, Any]:
    if isinstance(raw_rules, str):
        parsed = json.loads(raw_rules)
        if not isinstance(parsed, dict):
            raise ValueError("rules_json debe decodificar a un objeto JSON.")
        return parsed
    if isinstance(raw_rules, Mapping):
        return copy.deepcopy(dict(raw_rules))
    raise ValueError(
        f"rules_json debe ser un diccionario JSON; se recibió {type(raw_rules).__name__}."
    )


def _normalize_symbol_filter(symbol: str | None) -> str | None:
    if symbol is None:
        return None
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("symbol debe ser un texto no vacío.")
    return symbol.strip().upper()


def _normalize_strategy_type_filter(strategy_type: str | None) -> StrategyType | None:
    if strategy_type is None:
        return None
    if not isinstance(strategy_type, str) or strategy_type not in VALID_STRATEGY_TYPES:
        raise ValueError(
            f"strategy_type inválido: {strategy_type!r}. "
            f"Valores permitidos: {sorted(VALID_STRATEGY_TYPES)}."
        )
    return strategy_type  # type: ignore[return-value]


def _validate_strategy_id(strategy_id: int) -> int:
    if type(strategy_id) is not int or strategy_id <= 0:
        raise ValueError(
            f"strategy_id debe ser un entero positivo; se recibió {strategy_id!r}."
        )
    return strategy_id


class StoredStrategy(BaseModel):
    """Representación tipada de una fila de la tabla ``strategies``."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    strategy_type: StrategyType
    dsl: CustomStrategyDSL | None = None
    rules_json: dict[str, Any]
    trailing_stop_pct: ExitPercent | None = None
    stop_loss_pct: ExitPercent | None = None
    commission_bps: NonNegative | None = None
    active: bool = False

    @field_validator("trailing_stop_pct", "stop_loss_pct", "commission_bps", mode="before")
    @classmethod
    def _reject_bool_numbers(cls, value: Any, info: Any) -> Any:
        if value is None:
            return None
        return _ensure_non_bool_number(value, field_name=info.field_name)

    @field_validator("rules_json", mode="before")
    @classmethod
    def _coerce_rules_json(cls, value: Any) -> dict[str, Any]:
        return _normalize_rules_json(value)

    @model_validator(mode="after")
    def _validate_custom_dsl(self) -> Self:
        if self.strategy_type == "CUSTOM_DSL":
            validated_from_rules = validate_strategy_dsl(self.rules_json)
            if self.dsl is None:
                self.dsl = validated_from_rules
            else:
                self.dsl = validate_strategy_dsl(self.dsl)
        elif self.dsl is not None:
            raise ValueError(
                f"Solo las estrategias 'CUSTOM_DSL' pueden incluir 'dsl' "
                f"(strategy_type={self.strategy_type!r})."
            )
        return self


class DaytradingToggleState(BaseModel):
    """Estado del toggle de daytrading, siempre acotado a ``execution_mode="PAPER"``."""

    model_config = ConfigDict(extra="forbid")

    daytrading_enabled: StrictBool
    execution_mode: Literal["PAPER"] = "PAPER"
    timeframe: Timeframe = "5m"


class CustomStrategyCreateRequest(BaseModel):
    """Solicitud validada para crear y persistir una estrategia ``CustomStrategyDSL``."""

    model_config = ConfigDict(extra="forbid")

    name: _NON_EMPTY_NAME
    dsl: CustomStrategyDSL
    stop_loss_pct: ExitPercent | None = 2.0
    commission_bps: NonNegative | None = 20.0
    active: StrictBool = False

    @field_validator("dsl", mode="before")
    @classmethod
    def _validate_dsl_strict(cls, value: Any) -> CustomStrategyDSL:
        return validate_strategy_dsl(value)

    @field_validator("stop_loss_pct", "commission_bps", mode="before")
    @classmethod
    def _reject_bool_numeric_fields(cls, value: Any, info: Any) -> Any:
        if value is None:
            return None
        return _ensure_non_bool_number(value, field_name=info.field_name)


@runtime_checkable
class SettingsStore(Protocol):
    """Contrato de persistencia para estrategias DSL y ``system_config``."""

    def save_custom_strategy(
        self,
        dsl: CustomStrategyDSL | dict[str, Any],
        *,
        name: str | None = None,
        stop_loss_pct: float | None = 2.0,
        commission_bps: float | None = 20.0,
        active: bool = False,
    ) -> StoredStrategy: ...

    def get_strategy(self, strategy_id: int) -> StoredStrategy | None: ...

    def list_strategies(
        self,
        *,
        symbol: str | None = None,
        strategy_type: str | None = None,
        active_only: bool = False,
    ) -> list[StoredStrategy]: ...

    def get_daytrading_enabled(self) -> bool: ...

    def set_daytrading_enabled(self, enabled: bool) -> DaytradingToggleState: ...

    def get_system_config(self) -> dict[str, Any]: ...

    def set_system_config_value(self, key: str, value: Any) -> Any: ...


def _build_create_request(
    dsl: CustomStrategyDSL | Mapping[str, Any],
    *,
    name: str | None,
    stop_loss_pct: float | None,
    commission_bps: float | None,
    active: bool,
) -> CustomStrategyCreateRequest:
    validated_dsl = validate_strategy_dsl(dsl)
    resolved_name = (
        f"custom_dsl:{validated_dsl.symbol.upper()}" if name is None else name
    )
    if not isinstance(resolved_name, str):
        raise TypeError(
            f"'name' debe ser str o None; se recibió {type(resolved_name).__name__}."
        )
    _ensure_strict_bool(active, field_name="active")
    return CustomStrategyCreateRequest(
        name=resolved_name,
        dsl=validated_dsl,
        stop_loss_pct=stop_loss_pct,
        commission_bps=commission_bps,
        active=active,
    )


def _row_to_stored_strategy(row: Mapping[str, Any]) -> StoredStrategy:
    return StoredStrategy.model_validate(
        {
            "id": int(row["id"]),
            "name": row["name"],
            "strategy_type": row["strategy_type"],
            "rules_json": row["rules_json"],
            "trailing_stop_pct": row["trailing_stop_pct"],
            "stop_loss_pct": row["stop_loss_pct"],
            "commission_bps": row["commission_bps"],
            "active": bool(row["active"]),
        }
    )


def _merge_and_validate_system_config(overrides: Mapping[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = copy.deepcopy(dict(DEFAULT_SYSTEM_CONFIG))
    for key, value in overrides.items():
        merged[key] = copy.deepcopy(value)
    ensure_paper_execution_mode(merged.get("execution_mode"))
    return merged


def _extract_daytrading_timeframe(config: Mapping[str, Any]) -> Timeframe:
    raw = config.get("daytrading_timeframe", DEFAULT_DAYTRADING_TIMEFRAME)
    if not isinstance(raw, str) or raw not in VALID_TIMEFRAMES:
        raise ValueError(
            f"'daytrading_timeframe' almacenado es inválido: {raw!r}."
        )
    return raw  # type: ignore[return-value]


class InMemorySettingsRepository:
    """Implementación en memoria de ``SettingsStore`` para uso local sin PostgreSQL."""

    def __init__(
        self,
        *,
        initial_config: Mapping[str, Any] | None = None,
        initial_strategies: Sequence[StoredStrategy] | None = None,
    ) -> None:
        self._config: dict[str, Any] = _merge_and_validate_system_config(
            initial_config or {}
        )
        self._strategies: dict[int, StoredStrategy] = {}
        self._next_id: int = 1

        if initial_strategies:
            for item in initial_strategies:
                validated = StoredStrategy.model_validate(item.model_dump())
                self._strategies[validated.id] = validated
                if validated.id >= self._next_id:
                    self._next_id = validated.id + 1

    def save_custom_strategy(
        self,
        dsl: CustomStrategyDSL | dict[str, Any],
        *,
        name: str | None = None,
        stop_loss_pct: float | None = 2.0,
        commission_bps: float | None = 20.0,
        active: bool = False,
    ) -> StoredStrategy:
        request = _build_create_request(
            dsl,
            name=name,
            stop_loss_pct=stop_loss_pct,
            commission_bps=commission_bps,
            active=active,
        )
        strategy_id = self._next_id
        self._next_id += 1

        stored = StoredStrategy(
            id=strategy_id,
            name=request.name,
            strategy_type="CUSTOM_DSL",
            dsl=request.dsl,
            rules_json=request.dsl.model_dump(mode="json"),
            trailing_stop_pct=request.dsl.trailing_stop_pct,
            stop_loss_pct=request.stop_loss_pct,
            commission_bps=request.commission_bps,
            active=request.active,
        )
        self._strategies[strategy_id] = stored
        return stored.model_copy(deep=True)

    def get_strategy(self, strategy_id: int) -> StoredStrategy | None:
        validated_id = _validate_strategy_id(strategy_id)
        stored = self._strategies.get(validated_id)
        return None if stored is None else stored.model_copy(deep=True)

    def list_strategies(
        self,
        *,
        symbol: str | None = None,
        strategy_type: str | None = None,
        active_only: bool = False,
    ) -> list[StoredStrategy]:
        normalized_symbol = _normalize_symbol_filter(symbol)
        normalized_type = _normalize_strategy_type_filter(strategy_type)
        _ensure_strict_bool(active_only, field_name="active_only")

        results: list[StoredStrategy] = []
        for strategy_id in sorted(self._strategies):
            item = self._strategies[strategy_id]
            if normalized_type is not None and item.strategy_type != normalized_type:
                continue
            if active_only and not item.active:
                continue
            if normalized_symbol is not None:
                raw_symbol = item.rules_json.get("symbol")
                if not isinstance(raw_symbol, str) or raw_symbol.strip().upper() != normalized_symbol:
                    continue
            results.append(item.model_copy(deep=True))
        return results

    def get_daytrading_enabled(self) -> bool:
        value = self._config.get("daytrading_enabled", DEFAULT_DAYTRADING_ENABLED)
        return _ensure_strict_bool(value, field_name="daytrading_enabled")

    def set_daytrading_enabled(self, enabled: bool) -> DaytradingToggleState:
        flag = _ensure_strict_bool(enabled, field_name="enabled")
        ensure_paper_execution_mode(self._config.get("execution_mode"))
        self._config["daytrading_enabled"] = flag
        return DaytradingToggleState(
            daytrading_enabled=flag,
            execution_mode="PAPER",
            timeframe=_extract_daytrading_timeframe(self._config),
        )

    def get_system_config(self) -> dict[str, Any]:
        return _merge_and_validate_system_config(self._config)

    def set_system_config_value(self, key: str, value: Any) -> Any:
        validated = _validate_system_config_entry(key, value)
        self._config[key.strip()] = copy.deepcopy(validated)
        return copy.deepcopy(validated)


class PostgresSettingsRepository:
    """Repositorio PostgreSQL para las tablas ``strategies`` y ``system_config``."""

    def __init__(
        self,
        connection: psycopg.Connection[Any] | None = None,
        *,
        connection_factory: Callable[[], psycopg.Connection[Any]] = get_connection,
    ) -> None:
        self._connection = connection
        self._connection_factory = connection_factory

    @contextmanager
    def _acquire_connection(self) -> Iterator[psycopg.Connection[Any]]:
        if self._connection is not None:
            yield self._connection
            return
        with self._connection_factory() as conn:
            yield conn

    def save_custom_strategy(
        self,
        dsl: CustomStrategyDSL | dict[str, Any],
        *,
        name: str | None = None,
        stop_loss_pct: float | None = 2.0,
        commission_bps: float | None = 20.0,
        active: bool = False,
    ) -> StoredStrategy:
        """Valida y persiste una ``CustomStrategyDSL`` en ``strategies``."""
        request = _build_create_request(
            dsl,
            name=name,
            stop_loss_pct=stop_loss_pct,
            commission_bps=commission_bps,
            active=active,
        )
        rules_payload = request.dsl.model_dump(mode="json")

        with self._acquire_connection() as conn:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    INSERT INTO strategies (
                        name,
                        strategy_type,
                        rules_json,
                        trailing_stop_pct,
                        stop_loss_pct,
                        commission_bps,
                        active
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING
                        id,
                        name,
                        strategy_type,
                        rules_json,
                        trailing_stop_pct,
                        stop_loss_pct,
                        commission_bps,
                        active
                    """,
                    (
                        request.name,
                        "CUSTOM_DSL",
                        Jsonb(rules_payload),
                        request.dsl.trailing_stop_pct,
                        request.stop_loss_pct,
                        request.commission_bps,
                        request.active,
                    ),
                )
                row = cur.fetchone()
        if row is None:
            raise RuntimeError("No se obtuvo la fila insertada desde strategies.")
        return _row_to_stored_strategy(row)

    def get_strategy(self, strategy_id: int) -> StoredStrategy | None:
        """Obtiene una estrategia por ``id`` desde ``strategies``."""
        validated_id = _validate_strategy_id(strategy_id)
        with self._acquire_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    SELECT
                        id,
                        name,
                        strategy_type,
                        rules_json,
                        trailing_stop_pct,
                        stop_loss_pct,
                        commission_bps,
                        active
                    FROM strategies
                    WHERE id = %s
                    """,
                    (validated_id,),
                )
                row = cur.fetchone()
        return None if row is None else _row_to_stored_strategy(row)

    def list_strategies(
        self,
        *,
        symbol: str | None = None,
        strategy_type: str | None = None,
        active_only: bool = False,
    ) -> list[StoredStrategy]:
        """Lista estrategias de ``strategies`` filtrando opcionalmente por símbolo, tipo y estado."""
        normalized_symbol = _normalize_symbol_filter(symbol)
        normalized_type = _normalize_strategy_type_filter(strategy_type)
        _ensure_strict_bool(active_only, field_name="active_only")

        clauses: list[str] = []
        params: list[Any] = []
        if normalized_symbol is not None:
            clauses.append("upper(btrim(rules_json ->> 'symbol')) = %s")
            params.append(normalized_symbol)
        if normalized_type is not None:
            clauses.append("strategy_type = %s")
            params.append(normalized_type)
        if active_only:
            clauses.append("active = true")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"""
            SELECT
                id,
                name,
                strategy_type,
                rules_json,
                trailing_stop_pct,
                stop_loss_pct,
                commission_bps,
                active
            FROM strategies
            {where_sql}
            ORDER BY id ASC
        """

        with self._acquire_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(query, tuple(params))
                rows = cur.fetchall()
        return [_row_to_stored_strategy(row) for row in rows]

    def get_daytrading_enabled(self) -> bool:
        """Lee ``daytrading_enabled`` desde ``system_config`` (default ``True``)."""
        with self._acquire_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT value FROM system_config WHERE key = %s",
                    ("daytrading_enabled",),
                )
                row = cur.fetchone()
        if row is None:
            return DEFAULT_DAYTRADING_ENABLED
        return _ensure_strict_bool(row["value"], field_name="daytrading_enabled")

    def set_daytrading_enabled(self, enabled: bool) -> DaytradingToggleState:
        """Actualiza transaccionalmente ``daytrading_enabled`` en ``system_config``."""
        flag = _ensure_strict_bool(enabled, field_name="enabled")

        with self._acquire_connection() as conn:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    SELECT key, value
                    FROM system_config
                    WHERE key IN ('execution_mode', 'daytrading_timeframe')
                    """
                )
                rows = cur.fetchall()
                config_subset = {row["key"]: row["value"] for row in rows}
                ensure_paper_execution_mode(
                    config_subset.get("execution_mode", DEFAULT_EXECUTION_MODE)
                )
                timeframe = _extract_daytrading_timeframe(config_subset)
                cur.execute(
                    """
                    INSERT INTO system_config (key, value)
                    VALUES (%s, %s)
                    ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
                    """,
                    ("daytrading_enabled", Jsonb(flag)),
                )

        return DaytradingToggleState(
            daytrading_enabled=flag,
            execution_mode="PAPER",
            timeframe=timeframe,
        )

    def get_system_config(self) -> dict[str, Any]:
        """Lee ``system_config`` completo con defaults y valida modo ``PAPER``."""
        with self._acquire_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute("SELECT key, value FROM system_config")
                rows = cur.fetchall()
        overrides = {row["key"]: row["value"] for row in rows}
        return _merge_and_validate_system_config(overrides)

    def set_system_config_value(self, key: str, value: Any) -> Any:
        """Actualiza una clave permitida de ``system_config`` en transacción.

        Bloquea explícitamente ``execution_mode`` con ``LiveModeNotAllowedError``.
        """
        validated = _validate_system_config_entry(key, value)
        normalized_key = key.strip()

        with self._acquire_connection() as conn:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    INSERT INTO system_config (key, value)
                    VALUES (%s, %s)
                    ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
                    """,
                    (normalized_key, Jsonb(validated)),
                )
        return copy.deepcopy(validated)
