"""Adaptador local de PaperOrderExecutor para simulaciones con auditoría obligatoria."""

from datetime import UTC, datetime
from typing import Any

import psycopg

from app.execution.audit import PostgresExecutionAuditRepository
from app.execution.paper import (
    AuditRepositoryProtocol,
    LiveExecutionNotAllowedError,
    PaperOrderRequest,
    execute_deterministic_order,
)


class PaperOrderAdapter:
    """Simula una apertura con costos del motor paper y guarda también los rechazos."""

    def __init__(
        self,
        *,
        audit_repo: AuditRepositoryProtocol | None = None,
        max_order_notional: float | None = None,
    ) -> None:
        self._audit_repo = (
            audit_repo if audit_repo is not None else PostgresExecutionAuditRepository()
        )
        self._max_order_notional = max_order_notional

    def execute_deterministic_order(
        self,
        symbol: str,
        *,
        strategy_id: int | None = None,
        dry_run: bool = True,
        price: float | None = None,
        quantity: float | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Requiere precio y cantidad explícitos. Un reintento debe repetir la clave."""
        if dry_run is not True:
            raise LiveExecutionNotAllowedError("Solo se admite PAPER con dry_run=True.")
        if price is None or quantity is None:
            raise ValueError("La simulación requiere price y quantity explícitos.")

        request = PaperOrderRequest(
            symbol=symbol.strip().upper(),
            strategy_id=strategy_id,
            dry_run=True,
            price=price,
            quantity=quantity,
            timestamp=datetime.now(UTC),
            max_order_notional=self._max_order_notional,
            idempotency_key=idempotency_key,
        )
        try:
            result = execute_deterministic_order(request, audit_repo=self._audit_repo)
        except psycopg.errors.ForeignKeyViolation:
            raise ValueError(
                "Verificá que el símbolo y la estrategia existan en la base local."
            ) from None
        except psycopg.Error:
            raise RuntimeError(
                "No se pudo confirmar la auditoría PAPER. Reintentá con la misma clave."
            ) from None
        return result.model_dump(mode="json")
