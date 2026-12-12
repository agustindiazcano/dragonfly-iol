"""Ejecutor determinístico de órdenes en modo simulación (paper trading) para Wiel.

Implementa ``execute_deterministic_order`` exclusivamente para simulación
(``mode="PAPER"``, ``dry_run=True``). No realiza llamadas de red, no importa ni
invoca clientes de InvertirOnline (IOL), no accede a secretos ni envía órdenes
reales bajo ninguna circunstancia.

Responsabilidades
-----------------
1. **Bloqueo duro de ejecución real** (:exc:`LiveExecutionNotAllowedError`):
   - Cualquier intento con ``dry_run is not True`` (incluyendo ``dry_run=False``
     o valores truthy no booleanos) lanza :exc:`LiveExecutionNotAllowedError`
     antes de evaluar costos, límites o auditoría.
2. **Reutilización de costos de ``app.execution.risk``**:
   - Usa :class:`~app.execution.risk.TradingCostModel`,
     :func:`~app.execution.risk.compute_leg_cost`,
     :func:`~app.execution.risk.compute_round_trip_cost` y
     :func:`~app.execution.risk.estimate_net_expected_edge` sin duplicar
     fórmulas de comisiones ni slippage.
3. **Validación determinística de límites y viabilidad por costos**:
   - Límite de nocional por orden (``max_order_notional``).
   - Límite de nocional diario acumulado (``daily_notional_used + notional <= max_daily_notional``).
   - Viabilidad por costos (``net_expected_edge >= min_net_expected_edge`` cuando
     se informa ``expected_exit_price``).
4. **Idempotencia y coordinación con auditoría** (:class:`AuditRepositoryProtocol`):
   - Genera claves determinísticas con prefijo obligatorio ``paper:`` vía
     :func:`build_paper_idempotency_key` (nunca un ID real de IOL ni datos
     sensibles).
   - Soporta deduplicación tanto en memoria (``idempotency_store``) como contra
     un repositorio compatible con ``execution_audit`` (``audit_repo``) mediante
     tipado estructural (``Protocol``), sin importar ``app.execution.audit``.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    field_validator,
)

if __package__:
    from ..schemas.contracts import NonNegative, Positive, Symbol
    from .risk import (
        PositionSide,
        TradeLeg,
        TradingCostModel,
        compute_leg_cost,
        compute_round_trip_cost,
        estimate_net_expected_edge,
    )
else:  # pragma: no cover - soporte directo sin paquete padre
    from app.execution.risk import (
        PositionSide,
        TradeLeg,
        TradingCostModel,
        compute_leg_cost,
        compute_round_trip_cost,
        estimate_net_expected_edge,
    )
    from app.schemas.contracts import NonNegative, Positive, Symbol

__all__ = [
    "PAPER_IDEMPOTENCY_PREFIX",
    "AuditRepositoryProtocol",
    "LiveExecutionNotAllowedError",
    "PaperAuditPayload",
    "PaperExecutionResult",
    "PaperExecutionStatus",
    "PaperOrderAction",
    "PaperOrderRequest",
    "build_paper_idempotency_key",
    "execute_deterministic_order",
]

PAPER_IDEMPOTENCY_PREFIX = "paper:"
_MAX_CUSTOM_KEY_LENGTH = 64
_SAFE_KEY_CHARS_RE = re.compile(r"[^A-Za-z0-9._:-]+")
_MULTI_DASH_RE = re.compile(r"-{2,}")

PaperOrderAction = Literal["OPEN_LONG", "CLOSE", "BUY", "SELL"]
PaperExecutionStatus = Literal["SIMULATED", "REJECTED", "DUPLICATE"]


class LiveExecutionNotAllowedError(ValueError):
    """Error lanzado ante cualquier intento de ejecutar fuera de simulación paper."""


class PaperOrderRequest(BaseModel):
    """Solicitud validada para simular una orden determinística en modo paper.

    ``commission_bps`` y ``slippage_bps`` se expresan **ida y vuelta** en puntos
    básicos (``100 bps = 1 %``), alineados con ``BacktestConfig`` y
    ``app.execution.risk.TradingCostModel.from_bps``.
    """

    model_config = ConfigDict(extra="forbid")

    symbol: Symbol
    strategy_id: int | None = Field(default=None, ge=1)
    action: PaperOrderAction = "OPEN_LONG"
    price: Positive
    quantity: Positive
    expected_exit_price: Positive | None = None
    timestamp: AwareDatetime
    dry_run: bool = True
    commission_bps: NonNegative = 20.0
    slippage_bps: NonNegative = 10.0
    max_order_notional: Positive | None = None
    daily_notional_used: NonNegative = 0.0
    max_daily_notional: Positive | None = None
    min_net_expected_edge: FiniteFloat = 0.0
    idempotency_key: str | None = None


class PaperExecutionResult(BaseModel):
    """Resultado determinístico de una simulación de orden en modo paper."""

    status: PaperExecutionStatus
    mode: Literal["PAPER"] = "PAPER"
    dry_run: Literal[True] = True
    symbol: Symbol
    strategy_id: int | None = None
    action: str
    idempotency_key: str
    price: Positive
    effective_price: Positive | None = None
    quantity: Positive
    notional: NonNegative
    estimated_commission: NonNegative
    slippage_cost: NonNegative
    round_trip_cost: NonNegative
    net_expected_edge: FiniteFloat | None = None
    reasons: list[str] = Field(default_factory=list)
    audit_id: int | None = None
    duplicate_of_audit_id: int | None = None

    @field_validator("idempotency_key")
    @classmethod
    def _validate_paper_prefix(cls, value: str) -> str:
        if not value.startswith(PAPER_IDEMPOTENCY_PREFIX) or len(value) <= len(
            PAPER_IDEMPOTENCY_PREFIX
        ):
            raise ValueError(
                f"idempotency_key debe comenzar con '{PAPER_IDEMPOTENCY_PREFIX}' y no estar vacío."
            )
        return value


class PaperAuditPayload(BaseModel):
    """Payload validado compatible con la tabla ``execution_audit`` (sin secretos)."""

    model_config = ConfigDict(extra="forbid")

    timestamp: AwareDatetime
    symbol: Symbol
    strategy_id: int | None = None
    action: str
    price: Positive
    qty: Positive
    estimated_commission: NonNegative
    net_expected_edge: FiniteFloat | None = None
    mode: Literal["PAPER"] = "PAPER"
    iol_order_id: str


@runtime_checkable
class AuditRepositoryProtocol(Protocol):
    """Contrato estructural compatible con el repositorio de auditoría (``execution/audit.py``).

    Se define como ``Protocol`` para mantener independencia de módulos y evitar
    acoplamiento directo con ``app.execution.audit``.
    """

    def find_by_idempotency_key(
        self,
        idempotency_key: str,
        *,
        mode: Literal["PAPER", "LIVE"] = "PAPER",
    ) -> Any | None:
        """Busca un registro previo por clave de idempotencia y modo de ejecución."""
        ...

    def record_execution(
        self,
        entry: Any,
        *,
        idempotency_key: str | None = None,
    ) -> Any:
        """Persiste un registro de ejecución y devuelve un objeto con ``.entry`` y ``.created``."""
        ...


def _format_canonical_number(value: float | None) -> str:
    """Formatea un número finito de manera canónica y determinística para hashing."""
    if value is None:
        return ""
    return f"{float(value):.12g}"


def _sanitize_custom_idempotency_key(raw_key: str) -> str:
    """Sanitiza una clave provista por el usuario garantizando prefijo ``paper:``."""
    cleaned = raw_key.strip()
    if cleaned.lower().startswith(PAPER_IDEMPOTENCY_PREFIX):
        cleaned = cleaned[len(PAPER_IDEMPOTENCY_PREFIX) :]
    cleaned = _SAFE_KEY_CHARS_RE.sub("-", cleaned)
    cleaned = _MULTI_DASH_RE.sub("-", cleaned).strip("-.:")
    cleaned = cleaned[:_MAX_CUSTOM_KEY_LENGTH]
    if not cleaned:
        raise ValueError(
            "idempotency_key provista no contiene caracteres válidos tras sanitizar."
        )
    return f"{PAPER_IDEMPOTENCY_PREFIX}{cleaned}"


def build_paper_idempotency_key(
    *,
    symbol: str,
    action: str,
    price: float,
    quantity: float,
    timestamp: datetime,
    strategy_id: int | None = None,
    expected_exit_price: float | None = None,
    idempotency_key: str | None = None,
) -> str:
    """Construye una clave determinística con prefijo ``paper:`` sin datos sensibles.

    - Si ``idempotency_key`` se informa (y no es vacía tras ``strip()``), devuelve
      ``paper:<sanitized>`` evitando duplicar el prefijo ``paper:``.
    - Si ``idempotency_key`` es ``None`` o vacía, calcula un SHA-256 determinístico
      sobre los campos canónicos de la orden (con ``timestamp`` normalizado a UTC)
      y devuelve ``paper:<sha256[:24]>``.
    """
    if idempotency_key is not None and idempotency_key.strip():
        return _sanitize_custom_idempotency_key(idempotency_key)

    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("timestamp debe incluir zona horaria (timezone-aware).")

    canonical_ts = timestamp.astimezone(UTC).isoformat()
    canonical_parts = [
        "PAPER",
        symbol.strip().upper(),
        "" if strategy_id is None else str(strategy_id),
        action.strip().upper(),
        canonical_ts,
        _format_canonical_number(price),
        _format_canonical_number(quantity),
        _format_canonical_number(expected_exit_price),
    ]
    digest = hashlib.sha256("|".join(canonical_parts).encode("utf-8")).hexdigest()
    return f"{PAPER_IDEMPOTENCY_PREFIX}{digest[:24]}"


def _resolve_trade_leg(action: PaperOrderAction) -> TradeLeg:
    """Mapea la acción paper a la pata correspondiente de ``app.execution.risk``."""
    if action in ("OPEN_LONG", "BUY"):
        return TradeLeg.ENTRY
    return TradeLeg.EXIT


def _extract_audit_id(obj: Any) -> int | None:
    """Extrae un ``id`` entero desde un registro de auditoría (objeto o mapping)."""
    if obj is None:
        return None
    if isinstance(obj, Mapping):
        raw_id = obj.get("id")
        if raw_id is None and "entry" in obj:
            return _extract_audit_id(obj["entry"])
    else:
        raw_id = getattr(obj, "id", None)
        if raw_id is None and hasattr(obj, "entry"):
            return _extract_audit_id(getattr(obj, "entry"))
    if raw_id is None or isinstance(raw_id, bool):
        return None
    return int(raw_id)


def _extract_record_outcome(result: Any) -> tuple[int | None, bool]:
    """Extrae ``(audit_id, created)`` desde la respuesta de ``record_execution``."""
    if result is None:
        return (None, True)
    if isinstance(result, Mapping):
        entry = result.get("entry", result)
        created = bool(result.get("created", True))
    else:
        entry = getattr(result, "entry", result)
        created = bool(getattr(result, "created", True))
    return (_extract_audit_id(entry), created)


def _build_audit_entry(
    req: PaperOrderRequest,
    *,
    action: str,
    price: float,
    estimated_commission: float,
    net_expected_edge: float | None,
    idempotency_key: str,
) -> dict[str, Any]:
    """Construye un payload validado y sanitizado para ``execution_audit``."""
    payload = PaperAuditPayload(
        timestamp=req.timestamp,
        symbol=req.symbol,
        strategy_id=req.strategy_id,
        action=action,
        price=price,
        qty=req.quantity,
        estimated_commission=estimated_commission,
        net_expected_edge=net_expected_edge,
        mode="PAPER",
        iol_order_id=idempotency_key,
    )
    return payload.model_dump()


def execute_deterministic_order(
    request: PaperOrderRequest | None = None,
    *,
    audit_repo: AuditRepositoryProtocol | None = None,
    idempotency_store: set[str] | None = None,
    **kwargs: Any,
) -> PaperExecutionResult:
    """Simula de forma determinística una orden paper con control de riesgo e idempotencia.

    Acepta tanto una instancia de :class:`PaperOrderRequest` como argumentos por
    nombre equivalentes (``**kwargs``) para uso directo desde FastAPI o FastMCP.

    Reglas de seguridad garantizadas
    --------------------------------
    - Si ``dry_run`` no es estrictamente ``True`` (``dry_run is not True``),
      lanza :exc:`LiveExecutionNotAllowedError` de forma inmediata.
    - Nunca realiza llamadas a IOL ni ejecuta órdenes reales.
    - Reutiliza :mod:`app.execution.risk` para costos ida y vuelta, slippage y
      ``net_expected_edge``.
    - Garantiza idempotencia mediante ``idempotency_store`` en memoria y/o
      ``audit_repo`` compatible con ``execution_audit``.

    Parámetros
    ----------
    request:
        Solicitud tipada :class:`PaperOrderRequest`. Mutuamente excluyente con
        ``kwargs``.
    audit_repo:
        Repositorio opcional que implementa :class:`AuditRepositoryProtocol`.
    idempotency_store:
        Conjunto opcional en memoria para deduplicar claves ``paper:*`` sin DB.
    **kwargs:
        Campos de :class:`PaperOrderRequest` cuando ``request`` es ``None``.
    """
    if request is not None and kwargs:
        raise ValueError(
            "Pase una instancia de PaperOrderRequest o argumentos por nombre, no ambos."
        )

    if request is None:
        if "dry_run" in kwargs and kwargs["dry_run"] is not True:
            raise LiveExecutionNotAllowedError(
                "La ejecución en modo LIVE está prohibida: execute_deterministic_order "
                "solo permite simulación paper con dry_run=True."
            )
        req = PaperOrderRequest(**kwargs)
    else:
        if not isinstance(request, PaperOrderRequest):
            raise TypeError(
                f"request debe ser PaperOrderRequest; se recibió {type(request).__name__}."
            )
        req = request

    if req.dry_run is not True:
        raise LiveExecutionNotAllowedError(
            "La ejecución en modo LIVE está prohibida: execute_deterministic_order "
            "solo permite simulación paper con dry_run=True."
        )

    idempotency_key = build_paper_idempotency_key(
        symbol=req.symbol,
        action=req.action,
        price=req.price,
        quantity=req.quantity,
        timestamp=req.timestamp,
        strategy_id=req.strategy_id,
        expected_exit_price=req.expected_exit_price,
        idempotency_key=req.idempotency_key,
    )

    cost_model = TradingCostModel.from_bps(
        commission_bps=req.commission_bps,
        slippage_bps=req.slippage_bps,
        is_round_trip=True,
    )
    leg = _resolve_trade_leg(req.action)
    leg_cost = compute_leg_cost(
        req.price,
        req.quantity,
        leg=leg,
        side=PositionSide.LONG,
        cost_model=cost_model,
    )
    notional = leg_cost.raw_notional

    if req.expected_exit_price is not None:
        round_trip = compute_round_trip_cost(
            req.price,
            req.expected_exit_price,
            req.quantity,
            side=PositionSide.LONG,
            cost_model=cost_model,
        )
        net_expected_edge: float | None = estimate_net_expected_edge(
            req.price,
            req.expected_exit_price,
            req.quantity,
            side=PositionSide.LONG,
            cost_model=cost_model,
        )
    else:
        round_trip = compute_round_trip_cost(
            req.price,
            req.price,
            req.quantity,
            side=PositionSide.LONG,
            cost_model=cost_model,
        )
        net_expected_edge = None

    estimated_commission = round_trip.total_fees
    slippage_cost = round_trip.total_slippage
    round_trip_cost = round_trip.round_trip_cost

    # 1. Deduplicación previa (memoria y repositorio de auditoría).
    if idempotency_store is not None and idempotency_key in idempotency_store:
        return PaperExecutionResult(
            status="DUPLICATE",
            symbol=req.symbol,
            strategy_id=req.strategy_id,
            action=req.action,
            idempotency_key=idempotency_key,
            price=req.price,
            effective_price=None,
            quantity=req.quantity,
            notional=notional,
            estimated_commission=estimated_commission,
            slippage_cost=slippage_cost,
            round_trip_cost=round_trip_cost,
            net_expected_edge=net_expected_edge,
            reasons=[
                f"Orden duplicada detectada en memoria para idempotency_key '{idempotency_key}'."
            ],
            audit_id=None,
            duplicate_of_audit_id=None,
        )

    if audit_repo is not None:
        existing = audit_repo.find_by_idempotency_key(idempotency_key, mode="PAPER")
        if existing is not None:
            duplicate_id = _extract_audit_id(existing)
            return PaperExecutionResult(
                status="DUPLICATE",
                symbol=req.symbol,
                strategy_id=req.strategy_id,
                action=req.action,
                idempotency_key=idempotency_key,
                price=req.price,
                effective_price=None,
                quantity=req.quantity,
                notional=notional,
                estimated_commission=estimated_commission,
                slippage_cost=slippage_cost,
                round_trip_cost=round_trip_cost,
                net_expected_edge=net_expected_edge,
                reasons=[
                    f"Orden duplicada detectada en auditoría para idempotency_key '{idempotency_key}'."
                ],
                audit_id=None,
                duplicate_of_audit_id=duplicate_id,
            )

    # 2. Validación de límites de riesgo y viabilidad por costos.
    reasons: list[str] = []
    if req.max_order_notional is not None and notional > req.max_order_notional:
        reasons.append(
            f"Nocional de la orden ({notional:.2f}) excede el límite por orden "
            f"max_order_notional ({req.max_order_notional:.2f})."
        )

    if req.max_daily_notional is not None:
        projected_daily = req.daily_notional_used + notional
        if projected_daily > req.max_daily_notional:
            reasons.append(
                f"Nocional diario proyectado ({projected_daily:.2f}) excede "
                f"max_daily_notional ({req.max_daily_notional:.2f})."
            )

    if net_expected_edge is not None and net_expected_edge < req.min_net_expected_edge:
        reasons.append(
            f"Margen neto esperado ({net_expected_edge:.4f}) es inferior al mínimo "
            f"requerido ({req.min_net_expected_edge:.4f}) tras costos ida y vuelta "
            f"({round_trip_cost:.4f})."
        )

    if reasons:
        audit_id: int | None = None
        if audit_repo is not None:
            rejected_entry = _build_audit_entry(
                req,
                action="REJECTED",
                price=req.price,
                estimated_commission=estimated_commission,
                net_expected_edge=net_expected_edge,
                idempotency_key=idempotency_key,
            )
            outcome = audit_repo.record_execution(
                rejected_entry,
                idempotency_key=idempotency_key,
            )
            audit_id, created = _extract_record_outcome(outcome)
            if not created:
                return PaperExecutionResult(
                    status="DUPLICATE",
                    symbol=req.symbol,
                    strategy_id=req.strategy_id,
                    action=req.action,
                    idempotency_key=idempotency_key,
                    price=req.price,
                    effective_price=None,
                    quantity=req.quantity,
                    notional=notional,
                    estimated_commission=estimated_commission,
                    slippage_cost=slippage_cost,
                    round_trip_cost=round_trip_cost,
                    net_expected_edge=net_expected_edge,
                    reasons=[
                        f"Orden duplicada al registrar rechazo en auditoría para idempotency_key '{idempotency_key}'."
                    ],
                    audit_id=None,
                    duplicate_of_audit_id=audit_id,
                )

        return PaperExecutionResult(
            status="REJECTED",
            symbol=req.symbol,
            strategy_id=req.strategy_id,
            action=req.action,
            idempotency_key=idempotency_key,
            price=req.price,
            effective_price=None,
            quantity=req.quantity,
            notional=notional,
            estimated_commission=estimated_commission,
            slippage_cost=slippage_cost,
            round_trip_cost=round_trip_cost,
            net_expected_edge=net_expected_edge,
            reasons=reasons,
            audit_id=audit_id,
            duplicate_of_audit_id=None,
        )

    # 3. Simulación exitosa y registro en auditoría / store en memoria.
    simulated_audit_id: int | None = None
    if audit_repo is not None:
        simulated_entry = _build_audit_entry(
            req,
            action=req.action,
            price=leg_cost.effective_price,
            estimated_commission=estimated_commission,
            net_expected_edge=net_expected_edge,
            idempotency_key=idempotency_key,
        )
        outcome = audit_repo.record_execution(
            simulated_entry,
            idempotency_key=idempotency_key,
        )
        simulated_audit_id, created = _extract_record_outcome(outcome)
        if not created:
            return PaperExecutionResult(
                status="DUPLICATE",
                symbol=req.symbol,
                strategy_id=req.strategy_id,
                action=req.action,
                idempotency_key=idempotency_key,
                price=req.price,
                effective_price=None,
                quantity=req.quantity,
                notional=notional,
                estimated_commission=estimated_commission,
                slippage_cost=slippage_cost,
                round_trip_cost=round_trip_cost,
                net_expected_edge=net_expected_edge,
                reasons=[
                    f"Orden duplicada al registrar en auditoría para idempotency_key '{idempotency_key}'."
                ],
                audit_id=None,
                duplicate_of_audit_id=simulated_audit_id,
            )

    if idempotency_store is not None:
        idempotency_store.add(idempotency_key)

    return PaperExecutionResult(
        status="SIMULATED",
        symbol=req.symbol,
        strategy_id=req.strategy_id,
        action=req.action,
        idempotency_key=idempotency_key,
        price=req.price,
        effective_price=leg_cost.effective_price,
        quantity=req.quantity,
        notional=notional,
        estimated_commission=estimated_commission,
        slippage_cost=slippage_cost,
        round_trip_cost=round_trip_cost,
        net_expected_edge=net_expected_edge,
        reasons=[],
        audit_id=simulated_audit_id,
        duplicate_of_audit_id=None,
    )
