"""Repositorio transaccional y paginado para la tabla ``execution_audit``.

Provee contratos Pydantic v2 con exclusión estricta de datos sensibles,
un repositorio PostgreSQL (psycopg 3) con idempotencia segura mediante
``pg_advisory_xact_lock`` y un repositorio en memoria con la misma interfaz
para validación local sin base de datos.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
import re
from threading import RLock
from typing import Any, Literal, Protocol, runtime_checkable

import psycopg
from psycopg.rows import dict_row
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    field_validator,
)

from app.db import get_connection
from app.schemas.contracts import NonNegative, Symbol

ExecutionMode = Literal["PAPER", "LIVE"]

DEFAULT_PAGE_LIMIT = 50
MAX_PAGE_LIMIT = 200
MAX_AUDIT_TEXT_LENGTH = 128
PAPER_IDEMPOTENCY_PREFIX = "paper:"

AUDIT_PUBLIC_FIELDS: tuple[str, ...] = (
    "id",
    "timestamp",
    "symbol",
    "strategy_id",
    "action",
    "price",
    "qty",
    "estimated_commission",
    "net_expected_edge",
    "mode",
    "iol_order_id",
)
_AUDIT_PUBLIC_FIELD_SET = frozenset(AUDIT_PUBLIC_FIELDS)
_VALID_MODES = frozenset(("PAPER", "LIVE"))

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_SENSITIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("bearer", re.compile(r"(?i)bearer\s+\S+|\bbearer\b")),
    ("password", re.compile(r"(?i)(?:password|passwd)")),
    ("secret", re.compile(r"(?i)secret")),
    ("token", re.compile(r"(?i)token")),
    ("api_key", re.compile(r"(?i)api[_-]?key")),
    ("authorization", re.compile(r"(?i)authorization")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}\b")),
)

_SELECT_COLUMNS = (
    "id, timestamp, symbol, strategy_id, action, price, qty, "
    "estimated_commission, net_expected_edge, mode, iol_order_id"
)


def _validate_safe_text(
    value: Any,
    *,
    field_name: str,
    max_length: int = MAX_AUDIT_TEXT_LENGTH,
) -> str:
    """Valida que un texto de auditoría no esté vacío ni contenga secretos o saltos de línea."""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} debe ser una cadena de texto")
    if _CONTROL_CHARS_RE.search(value):
        raise ValueError(
            f"{field_name} no puede contener saltos de línea ni caracteres de control"
        )
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} no puede estar vacío")
    if len(cleaned) > max_length:
        raise ValueError(f"{field_name} excede el máximo permitido de {max_length} caracteres")
    for label, pattern in _SENSITIVE_PATTERNS:
        if pattern.search(cleaned):
            raise ValueError(
                f"{field_name} contiene un patrón sensible prohibido ({label})"
            )
    return cleaned


def format_paper_idempotency_key(raw_key: str) -> str:
    """Normaliza una clave de idempotencia en modo PAPER con prefijo ``paper:``."""
    cleaned = _validate_safe_text(raw_key, field_name="idempotency_key")
    if cleaned.lower().startswith(PAPER_IDEMPOTENCY_PREFIX):
        suffix = cleaned[len(PAPER_IDEMPOTENCY_PREFIX) :].strip()
        if not suffix:
            raise ValueError("idempotency_key en modo PAPER requiere contenido luego de 'paper:'")
        normalized = f"{PAPER_IDEMPOTENCY_PREFIX}{suffix}"
    else:
        normalized = f"{PAPER_IDEMPOTENCY_PREFIX}{cleaned}"
    return _validate_safe_text(normalized, field_name="idempotency_key")


def _normalize_idempotency_key(raw_key: str, *, mode: ExecutionMode) -> str:
    """Valida y normaliza una clave de idempotencia según el modo de ejecución."""
    if mode not in _VALID_MODES:
        raise ValueError("mode debe ser 'PAPER' o 'LIVE'")
    if mode == "PAPER":
        return format_paper_idempotency_key(raw_key)
    return _validate_safe_text(raw_key, field_name="idempotency_key")


def sanitize_audit_metadata(
    payload: Mapping[str, Any],
    *,
    strict: bool = True,
) -> dict[str, Any]:
    """Valida y filtra un diccionario de auditoría para excluir campos y valores sensibles.

    Con ``strict=True`` (por defecto) rechaza cualquier clave fuera de las columnas
    permitidas de ``execution_audit``. Con ``strict=False`` descarta claves extra y
    valida los textos restantes contra patrones sensibles.
    """
    if not isinstance(payload, Mapping):
        raise ValueError("El payload de auditoría debe ser un diccionario")

    unknown_keys = sorted(key for key in payload if key not in _AUDIT_PUBLIC_FIELD_SET)
    if unknown_keys and strict:
        raise ValueError(
            "Campos no permitidos en auditoría: " + ", ".join(str(k) for k in unknown_keys)
        )

    sanitized: dict[str, Any] = {
        key: payload[key] for key in AUDIT_PUBLIC_FIELDS if key in payload
    }
    for text_field in ("symbol", "action", "iol_order_id"):
        if text_field in sanitized and sanitized[text_field] is not None:
            sanitized[text_field] = _validate_safe_text(
                sanitized[text_field],
                field_name=text_field,
            )
    return sanitized


class ExecutionAuditEntry(BaseModel):
    """Registro tipado de la tabla ``execution_audit`` sin campos extra ni secretos."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: int | None = None
    timestamp: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))
    symbol: Symbol
    strategy_id: int | None = None
    action: str
    price: FiniteFloat | None = None
    qty: NonNegative | None = None
    estimated_commission: NonNegative | None = None
    net_expected_edge: FiniteFloat | None = None
    mode: ExecutionMode = "PAPER"
    iol_order_id: str | None = None

    @field_validator("symbol", mode="before")
    @classmethod
    def _validate_symbol(cls, value: Any) -> str:
        return _validate_safe_text(value, field_name="symbol", max_length=32)

    @field_validator("action", mode="before")
    @classmethod
    def _validate_action(cls, value: Any) -> str:
        return _validate_safe_text(value, field_name="action")

    @field_validator("iol_order_id", mode="before")
    @classmethod
    def _validate_iol_order_id(cls, value: Any) -> str | None:
        if value is None:
            return None
        return _validate_safe_text(value, field_name="iol_order_id")

    def to_public_dict(self) -> dict[str, Any]:
        """Devuelve solo las columnas públicas permitidas de ``execution_audit``."""
        raw = self.model_dump()
        return {field: raw[field] for field in AUDIT_PUBLIC_FIELDS}


class AuditRecordResult(BaseModel):
    """Resultado de registrar una ejecución, indicando si se creó o ya existía."""

    model_config = ConfigDict(extra="forbid")

    entry: ExecutionAuditEntry
    created: bool


class AuditPage(BaseModel):
    """Página de resultados de ``execution_audit`` con metadatos de paginación."""

    model_config = ConfigDict(extra="forbid")

    items: list[ExecutionAuditEntry]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=MAX_PAGE_LIMIT)
    offset: int = Field(ge=0)
    has_more: bool


def _coerce_entry(
    entry: ExecutionAuditEntry | Mapping[str, Any],
    *,
    idempotency_key: str | None = None,
) -> ExecutionAuditEntry:
    """Valida el registro y resuelve ``iol_order_id`` con la clave de idempotencia."""
    if isinstance(entry, ExecutionAuditEntry):
        validated = ExecutionAuditEntry.model_validate(entry.model_dump())
    elif isinstance(entry, Mapping):
        validated = ExecutionAuditEntry.model_validate(entry)
    else:
        raise TypeError("entry debe ser ExecutionAuditEntry o un diccionario compatible")

    if idempotency_key is None:
        return validated

    normalized_key = _normalize_idempotency_key(idempotency_key, mode=validated.mode)
    if validated.iol_order_id is not None and validated.iol_order_id != normalized_key:
        raise ValueError(
            "iol_order_id del registro no coincide con idempotency_key provista"
        )
    return validated.model_copy(update={"iol_order_id": normalized_key})


def _validate_aware_datetime(value: datetime | None, *, field_name: str) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} debe ser un datetime con zona horaria (timezone-aware)")
    return value


def _validate_list_filters(
    *,
    symbol: str | None,
    strategy_id: int | None,
    mode: ExecutionMode | None,
    action: str | None,
    since: AwareDatetime | None,
    until: AwareDatetime | None,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    if type(limit) is not int or not (1 <= limit <= MAX_PAGE_LIMIT):
        raise ValueError(f"limit debe ser un entero entre 1 y {MAX_PAGE_LIMIT}")
    if type(offset) is not int or offset < 0:
        raise ValueError("offset debe ser un entero mayor o igual a 0")
    if strategy_id is not None and type(strategy_id) is not int:
        raise ValueError("strategy_id debe ser un entero")
    if mode is not None and mode not in _VALID_MODES:
        raise ValueError("mode debe ser 'PAPER' o 'LIVE'")

    clean_symbol = (
        _validate_safe_text(symbol, field_name="symbol", max_length=32)
        if symbol is not None
        else None
    )
    clean_action = (
        _validate_safe_text(action, field_name="action")
        if action is not None
        else None
    )
    clean_since = _validate_aware_datetime(since, field_name="since")
    clean_until = _validate_aware_datetime(until, field_name="until")
    if clean_since is not None and clean_until is not None and clean_until < clean_since:
        raise ValueError("until debe ser igual o posterior a since")

    return {
        "symbol": clean_symbol,
        "strategy_id": strategy_id,
        "mode": mode,
        "action": clean_action,
        "since": clean_since,
        "until": clean_until,
        "limit": limit,
        "offset": offset,
    }


def _row_to_entry(row: Mapping[str, Any]) -> ExecutionAuditEntry:
    filtered = {field: row[field] for field in AUDIT_PUBLIC_FIELDS if field in row}
    return ExecutionAuditEntry.model_validate(filtered)


@runtime_checkable
class ExecutionAuditRepository(Protocol):
    """Interfaz común para repositorios de auditoría de ejecuciones."""

    def record_execution(
        self,
        entry: ExecutionAuditEntry | Mapping[str, Any],
        *,
        idempotency_key: str | None = None,
    ) -> AuditRecordResult: ...

    def find_by_idempotency_key(
        self,
        idempotency_key: str,
        *,
        mode: ExecutionMode = "PAPER",
    ) -> ExecutionAuditEntry | None: ...

    def list_executions(
        self,
        *,
        symbol: str | None = None,
        strategy_id: int | None = None,
        mode: ExecutionMode | None = None,
        action: str | None = None,
        since: AwareDatetime | None = None,
        until: AwareDatetime | None = None,
        limit: int = DEFAULT_PAGE_LIMIT,
        offset: int = 0,
    ) -> AuditPage: ...


class PostgresExecutionAuditRepository:
    """Repositorio PostgreSQL transaccional y paginado para ``execution_audit``."""

    def __init__(
        self,
        connection: psycopg.Connection[Any] | None = None,
        *,
        connection_factory: Callable[[], psycopg.Connection[Any]] | None = None,
    ) -> None:
        if connection is not None and connection_factory is not None:
            raise ValueError("Indicá connection o connection_factory, pero no ambos")
        self._connection = connection
        self._connection_factory = (
            connection_factory
            if connection is None and connection_factory is not None
            else (get_connection if connection is None else None)
        )

    @contextmanager
    def _acquire_connection(self) -> Iterator[psycopg.Connection[Any]]:
        if self._connection is not None:
            yield self._connection
            return
        assert self._connection_factory is not None
        with self._connection_factory() as conn:
            yield conn

    def record_execution(
        self,
        entry: ExecutionAuditEntry | Mapping[str, Any],
        *,
        idempotency_key: str | None = None,
    ) -> AuditRecordResult:
        """Persiste una fila de auditoría en una transacción con idempotencia segura.

        Como ``execution_audit`` no define un constraint ``UNIQUE`` sobre ``iol_order_id``,
        serializa escrituras por ``(mode, iol_order_id)`` usando ``pg_advisory_xact_lock``
        dentro de ``connection.transaction()``.
        """
        resolved = _coerce_entry(entry, idempotency_key=idempotency_key)
        dedup_key = resolved.iol_order_id

        with self._acquire_connection() as conn:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cursor:
                if dedup_key is not None:
                    lock_token = f"wiel.execution_audit:{resolved.mode}:{dedup_key}"
                    cursor.execute(
                        "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        (lock_token,),
                    )
                    cursor.execute(
                        f"""
                        SELECT {_SELECT_COLUMNS}
                        FROM execution_audit
                        WHERE mode = %s AND iol_order_id = %s
                        ORDER BY id ASC
                        LIMIT 1
                        """,
                        (resolved.mode, dedup_key),
                    )
                    existing = cursor.fetchone()
                    if existing is not None:
                        return AuditRecordResult(
                            entry=_row_to_entry(existing),
                            created=False,
                        )

                cursor.execute(
                    f"""
                    INSERT INTO execution_audit (
                        timestamp,
                        symbol,
                        strategy_id,
                        action,
                        price,
                        qty,
                        estimated_commission,
                        net_expected_edge,
                        mode,
                        iol_order_id
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING {_SELECT_COLUMNS}
                    """,
                    (
                        resolved.timestamp,
                        resolved.symbol,
                        resolved.strategy_id,
                        resolved.action,
                        resolved.price,
                        resolved.qty,
                        resolved.estimated_commission,
                        resolved.net_expected_edge,
                        resolved.mode,
                        resolved.iol_order_id,
                    ),
                )
                inserted = cursor.fetchone()
                if inserted is None:
                    raise RuntimeError("PostgreSQL no devolvió la fila insertada en execution_audit")
                return AuditRecordResult(entry=_row_to_entry(inserted), created=True)

    def find_by_idempotency_key(
        self,
        idempotency_key: str,
        *,
        mode: ExecutionMode = "PAPER",
    ) -> ExecutionAuditEntry | None:
        """Busca un registro de auditoría por ``(mode, iol_order_id)``."""
        normalized_key = _normalize_idempotency_key(idempotency_key, mode=mode)
        with self._acquire_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cursor:
                cursor.execute(
                    f"""
                    SELECT {_SELECT_COLUMNS}
                    FROM execution_audit
                    WHERE mode = %s AND iol_order_id = %s
                    ORDER BY id ASC
                    LIMIT 1
                    """,
                    (mode, normalized_key),
                )
                row = cursor.fetchone()
        return _row_to_entry(row) if row is not None else None

    def list_executions(
        self,
        *,
        symbol: str | None = None,
        strategy_id: int | None = None,
        mode: ExecutionMode | None = None,
        action: str | None = None,
        since: AwareDatetime | None = None,
        until: AwareDatetime | None = None,
        limit: int = DEFAULT_PAGE_LIMIT,
        offset: int = 0,
    ) -> AuditPage:
        """Consulta paginada parametrizada ordenada por ``timestamp DESC, id DESC``."""
        filters = _validate_list_filters(
            symbol=symbol,
            strategy_id=strategy_id,
            mode=mode,
            action=action,
            since=since,
            until=until,
            limit=limit,
            offset=offset,
        )

        clauses: list[str] = []
        params: list[Any] = []
        if filters["symbol"] is not None:
            clauses.append("symbol = %s")
            params.append(filters["symbol"])
        if filters["strategy_id"] is not None:
            clauses.append("strategy_id = %s")
            params.append(filters["strategy_id"])
        if filters["mode"] is not None:
            clauses.append("mode = %s")
            params.append(filters["mode"])
        if filters["action"] is not None:
            clauses.append("action = %s")
            params.append(filters["action"])
        if filters["since"] is not None:
            clauses.append("timestamp >= %s")
            params.append(filters["since"])
        if filters["until"] is not None:
            clauses.append("timestamp <= %s")
            params.append(filters["until"])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        count_sql = f"SELECT COUNT(*) AS total FROM execution_audit {where_sql}"
        page_sql = (
            f"SELECT {_SELECT_COLUMNS} "
            f"FROM execution_audit {where_sql} "
            "ORDER BY timestamp DESC, id DESC "
            "LIMIT %s OFFSET %s"
        )

        with self._acquire_connection() as conn:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cursor:
                cursor.execute(count_sql, tuple(params))
                count_row = cursor.fetchone()
                total = int(count_row["total"]) if count_row is not None else 0

                cursor.execute(
                    page_sql,
                    (*params, filters["limit"], filters["offset"]),
                )
                rows = cursor.fetchall()

        items = [_row_to_entry(row) for row in rows]
        has_more = (filters["offset"] + len(items)) < total
        return AuditPage(
            items=items,
            total=total,
            limit=filters["limit"],
            offset=filters["offset"],
            has_more=has_more,
        )


class InMemoryExecutionAuditRepository:
    """Repositorio en memoria con idempotencia y paginación para validación local."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._entries: list[ExecutionAuditEntry] = []
        self._index_by_key: dict[tuple[ExecutionMode, str], ExecutionAuditEntry] = {}
        self._next_id = 1

    def record_execution(
        self,
        entry: ExecutionAuditEntry | Mapping[str, Any],
        *,
        idempotency_key: str | None = None,
    ) -> AuditRecordResult:
        """Registra una ejecución en memoria respetando idempotencia por ``(mode, iol_order_id)``."""
        resolved = _coerce_entry(entry, idempotency_key=idempotency_key)
        dedup_key = resolved.iol_order_id

        with self._lock:
            if dedup_key is not None:
                composite_key = (resolved.mode, dedup_key)
                existing = self._index_by_key.get(composite_key)
                if existing is not None:
                    return AuditRecordResult(
                        entry=existing.model_copy(deep=True),
                        created=False,
                    )

            stored = resolved.model_copy(update={"id": self._next_id}, deep=True)
            self._next_id += 1
            self._entries.append(stored)
            if dedup_key is not None:
                self._index_by_key[(stored.mode, dedup_key)] = stored
            return AuditRecordResult(entry=stored.model_copy(deep=True), created=True)

    def find_by_idempotency_key(
        self,
        idempotency_key: str,
        *,
        mode: ExecutionMode = "PAPER",
    ) -> ExecutionAuditEntry | None:
        """Busca un registro en memoria por ``(mode, iol_order_id)``."""
        normalized_key = _normalize_idempotency_key(idempotency_key, mode=mode)
        with self._lock:
            existing = self._index_by_key.get((mode, normalized_key))
            return existing.model_copy(deep=True) if existing is not None else None

    def list_executions(
        self,
        *,
        symbol: str | None = None,
        strategy_id: int | None = None,
        mode: ExecutionMode | None = None,
        action: str | None = None,
        since: AwareDatetime | None = None,
        until: AwareDatetime | None = None,
        limit: int = DEFAULT_PAGE_LIMIT,
        offset: int = 0,
    ) -> AuditPage:
        """Filtra, ordena por ``timestamp DESC, id DESC`` y pagina registros en memoria."""
        filters = _validate_list_filters(
            symbol=symbol,
            strategy_id=strategy_id,
            mode=mode,
            action=action,
            since=since,
            until=until,
            limit=limit,
            offset=offset,
        )

        with self._lock:
            matched: list[ExecutionAuditEntry] = []
            for item in self._entries:
                if filters["symbol"] is not None and item.symbol != filters["symbol"]:
                    continue
                if (
                    filters["strategy_id"] is not None
                    and item.strategy_id != filters["strategy_id"]
                ):
                    continue
                if filters["mode"] is not None and item.mode != filters["mode"]:
                    continue
                if filters["action"] is not None and item.action != filters["action"]:
                    continue
                if filters["since"] is not None and item.timestamp < filters["since"]:
                    continue
                if filters["until"] is not None and item.timestamp > filters["until"]:
                    continue
                matched.append(item)

            matched.sort(
                key=lambda item: (item.timestamp.astimezone(UTC), item.id or 0),
                reverse=True,
            )
            total = len(matched)
            start = filters["offset"]
            end = start + filters["limit"]
            page_items = [item.model_copy(deep=True) for item in matched[start:end]]

        has_more = (filters["offset"] + len(page_items)) < total
        return AuditPage(
            items=page_items,
            total=total,
            limit=filters["limit"],
            offset=filters["offset"],
            has_more=has_more,
        )
