"""Servidor FastMCP estrictamente local para herramientas determinísticas de Wiel.

Expone las tools quant, de configuración, backtest y ejecución simulada (paper)
sobre transporte ``stdio`` local, con adaptadores inyectables (``Protocol``)
para desacoplar la capa MCP de PostgreSQL, el backtester completo y el ejecutor
de órdenes en modo paper.

Seguridad operativa:
- Transporte estrictamente local (``stdio``); nunca expone HTTP en ``0.0.0.0``
  ni hacia internet.
- ``execute_deterministic_order`` rechaza ``dry_run=False`` de forma
  incondicional antes de delegar al adaptador.
- ``configure_custom_strategy`` valida exclusivamente el DSL JSON declarativo
  (:class:`app.schemas.contracts.CustomStrategyDSL`) y nunca ejecuta código.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
import json
import math
from typing import Any, Protocol, runtime_checkable

import psycopg
from pydantic import ValidationError

from app.backtest.runner import run_backtest
from app.db import get_connection
from app.ingestion.fallbacks.fomc import fomc_meetings
from app.quant.macro import MacroEvaluation, RatesBetaUnit, evaluate_macro_rules
from app.quant.regime import (
    RegimeClassification,
    TradingCostBreakdown,
    classify_regime,
    percent_to_fraction,
)
from app.quant.score import (
    ScoreEvaluation,
    ScoreRuleConfig,
    evaluate_score_from_snapshot,
)
from app.schemas.contracts import (
    BacktestConfig,
    BacktestReport,
    CustomStrategyDSL,
    IndicatorSnapshot,
    ScoreWeights,
    Timeframe,
)

try:
    from fastmcp import FastMCP
except ImportError as exc:  # pragma: no cover - depende de requirements-mcp.txt
    raise RuntimeError(
        "Falta instalar las dependencias opcionales de FastMCP. "
        "Ejecutá: pip install -r backend/requirements-mcp.txt"
    ) from exc

VALID_TIMEFRAMES: tuple[Timeframe, ...] = ("5m", "15m", "1h", "1d")
DEFAULT_ROUND_TRIP_COST_BPS: float = 40.0
DEFAULT_FOMC_ANNOUNCEMENT_HOUR_UTC: int = 18


class PendingDependencyError(RuntimeError):
    """Indica que un adaptador requiere un módulo todavía pendiente de integración."""


@dataclass(frozen=True, slots=True)
class MacroContextInputs:
    """Entradas macro y de betas necesarias para evaluar la matriz 10.C."""

    as_of: datetime
    beta_us_rates: float | None = None
    correlation_us_rates: float | None = None
    r2_us_rates: float | None = None
    rates_beta_unit: RatesBetaUnit | None = None
    beta_spx: float | None = None
    correlation_spx: float | None = None
    r2_spx: float | None = None
    beta_btc: float | None = None
    correlation_btc: float | None = None
    r2_btc: float | None = None
    fomc_events: tuple[datetime, ...] = ()
    earnings_events: tuple[datetime, ...] = ()
    tnx_change_bps: float | None = None
    spx_adx: float | None = None
    spx_plus_di: float | None = None
    spx_minus_di: float | None = None
    portfolio_beta: float | None = None
    btc_intraday_return_pct: float | None = None
    spx_change_pct: float | None = None
    nasdaq_change_pct: float | None = None
    btc_change_pct: float | None = None
    correlation_source: str = "direct"


@runtime_checkable
class QuantDataProvider(Protocol):
    """Proveedor inyectable de snapshots de indicadores, BBW, volumen y macro."""

    def get_latest_snapshot(
        self,
        symbol: str,
        timeframe: Timeframe = "1d",
    ) -> IndicatorSnapshot | None:
        """Devuelve el último ``IndicatorSnapshot`` disponible para el activo."""
        ...

    def get_previous_snapshot(
        self,
        symbol: str,
        timeframe: Timeframe = "1d",
        *,
        before: datetime | None = None,
    ) -> IndicatorSnapshot | None:
        """Devuelve el snapshot inmediatamente anterior para calcular pendientes."""
        ...

    def get_latest_close(
        self,
        symbol: str,
        timeframe: Timeframe = "1d",
        *,
        at_or_before: datetime | None = None,
    ) -> float | None:
        """Devuelve el último precio de cierre conocido del activo."""
        ...

    def get_bbw_history(
        self,
        symbol: str,
        timeframe: Timeframe = "1d",
        *,
        lookback: int = 90,
    ) -> list[float]:
        """Devuelve historial cronológico de ``bb_width`` en puntos porcentuales."""
        ...

    def get_volume_ranking(
        self,
        market: str,
        *,
        lookback_days: int = 30,
        top_n: int = 10,
    ) -> list[dict[str, Any]]:
        """Devuelve las filas del último ranking por volumen del mercado."""
        ...

    def get_macro_inputs(
        self,
        symbol: str,
        timeframe: Timeframe = "1d",
    ) -> MacroContextInputs | None:
        """Devuelve betas, eventos FOMC/earnings y contexto de benchmarks."""
        ...


@runtime_checkable
class BacktestRunner(Protocol):
    """Adaptador inyectable del simulador completo de backtest."""

    def run(self, config: BacktestConfig) -> BacktestReport:
        """Ejecuta un backtest validado y devuelve ``BacktestReport``."""
        ...


@runtime_checkable
class SettingsProvider(Protocol):
    """Adaptador inyectable de estrategias custom y configuración del sistema.

    Interfaz alineada con el Agente 5 (persistencia en ``strategies`` y
    ``system_config``).
    """

    def save_custom_strategy(
        self,
        dsl: CustomStrategyDSL,
        *,
        name: str | None = None,
        stop_loss_pct: float | None = 2.0,
        commission_bps: float | None = 20.0,
        active: bool = False,
    ) -> dict[str, Any]:
        """Persiste una estrategia declarativa ``CUSTOM_DSL``."""
        ...

    def get_daytrading_enabled(self) -> bool:
        """Lee el estado actual de ``daytrading_enabled``."""
        ...

    def set_daytrading_enabled(self, enabled: bool) -> bool:
        """Actualiza y devuelve el nuevo estado de ``daytrading_enabled``."""
        ...


@runtime_checkable
class PaperOrderExecutor(Protocol):
    """Adaptador inyectable de ejecución determinística en modo paper (Agente 2)."""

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
        """Evalúa señales/riesgo y registra una orden simulada en ``dry_run=True``."""
        ...


def _normalize_symbol(symbol: str) -> str:
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("symbol debe ser un ticker no vacío.")
    return symbol.strip().upper()


def _validate_timeframe(timeframe: str) -> Timeframe:
    if timeframe not in VALID_TIMEFRAMES:
        valid = ", ".join(VALID_TIMEFRAMES)
        raise ValueError(f"timeframe inválido: {timeframe!r}. Opciones válidas: {valid}.")
    return timeframe  # type: ignore[return-value]


def _normalize_market(market: str) -> str:
    if not isinstance(market, str) or not market.strip():
        raise ValueError("market debe ser un texto no vacío (ej. BCBA, NYSE, NASDAQ, CRYPTO).")
    return market.strip().upper()


def _derive_correlation_from_beta_r2(
    beta: float | None,
    r2: float | None,
) -> float | None:
    if beta is None or r2 is None:
        return None
    if not math.isfinite(beta) or not math.isfinite(r2) or r2 < 0.0 or r2 > 1.0:
        return None
    magnitude = math.sqrt(r2)
    if beta == 0.0:
        return 0.0
    return math.copysign(magnitude, beta)


def _row_to_snapshot(row: tuple[Any, ...]) -> IndicatorSnapshot:
    return IndicatorSnapshot(
        symbol=row[0],
        timeframe=row[1],
        timestamp=row[2],
        macd=row[3],
        dea=row[4],
        macd_hist=row[5],
        bb_upper=row[6],
        bb_mid=row[7],
        bb_lower=row[8],
        bb_width=row[9],
        rvol=row[10],
        adr_pct=row[11],
        adx=row[12],
        plus_di=row[13],
        minus_di=row[14],
        chop_index=row[15],
        beta_spx=row[16],
        beta_us_rates=row[17],
        beta_btc=row[18],
        r2_spx=row[19],
        r2_us_rates=row[20],
        r2_btc=row[21],
        regime=row[22],
    )


_SNAPSHOT_SELECT_COLUMNS = """
    symbol, timeframe, timestamp,
    macd, dea, macd_hist,
    bb_upper, bb_mid, bb_lower, bb_width,
    rvol, adr_pct, adx, plus_di, minus_di, chop_index,
    beta_spx, beta_us_rates, beta_btc,
    r2_spx, r2_us_rates, r2_btc, regime
"""


class PostgresQuantDataProvider:
    """Implementación por defecto que lee PostgreSQL mediante ``app.db.get_connection``."""

    def __init__(
        self,
        connection_factory: Callable[[], Any] = get_connection,
        *,
        rates_beta_unit: RatesBetaUnit = "decimal_per_bp",
    ) -> None:
        self._connection_factory = connection_factory
        self._rates_beta_unit: RatesBetaUnit = rates_beta_unit

    def get_latest_snapshot(
        self,
        symbol: str,
        timeframe: Timeframe = "1d",
    ) -> IndicatorSnapshot | None:
        clean_symbol = _normalize_symbol(symbol)
        tf = _validate_timeframe(timeframe)
        query = f"""
            SELECT {_SNAPSHOT_SELECT_COLUMNS}
            FROM indicators_snapshot
            WHERE symbol = %s AND timeframe = %s
            ORDER BY timestamp DESC
            LIMIT 1
        """
        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(query, (clean_symbol, tf))
                row = cur.fetchone()
        return _row_to_snapshot(row) if row is not None else None

    def get_previous_snapshot(
        self,
        symbol: str,
        timeframe: Timeframe = "1d",
        *,
        before: datetime | None = None,
    ) -> IndicatorSnapshot | None:
        clean_symbol = _normalize_symbol(symbol)
        tf = _validate_timeframe(timeframe)
        if before is None:
            query = f"""
                SELECT {_SNAPSHOT_SELECT_COLUMNS}
                FROM indicators_snapshot
                WHERE symbol = %s AND timeframe = %s
                ORDER BY timestamp DESC
                OFFSET 1
                LIMIT 1
            """
            params: tuple[Any, ...] = (clean_symbol, tf)
        else:
            query = f"""
                SELECT {_SNAPSHOT_SELECT_COLUMNS}
                FROM indicators_snapshot
                WHERE symbol = %s AND timeframe = %s AND timestamp < %s
                ORDER BY timestamp DESC
                LIMIT 1
            """
            params = (clean_symbol, tf, before)
        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(query, params)
                row = cur.fetchone()
        return _row_to_snapshot(row) if row is not None else None

    def get_latest_close(
        self,
        symbol: str,
        timeframe: Timeframe = "1d",
        *,
        at_or_before: datetime | None = None,
    ) -> float | None:
        clean_symbol = _normalize_symbol(symbol)
        tf = _validate_timeframe(timeframe)
        if at_or_before is None:
            query = """
                SELECT close
                FROM ohlcv_candles
                WHERE symbol = %s AND timeframe = %s
                ORDER BY timestamp DESC
                LIMIT 1
            """
            params: tuple[Any, ...] = (clean_symbol, tf)
        else:
            query = """
                SELECT close
                FROM ohlcv_candles
                WHERE symbol = %s AND timeframe = %s AND timestamp <= %s
                ORDER BY timestamp DESC
                LIMIT 1
            """
            params = (clean_symbol, tf, at_or_before)
        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(query, params)
                row = cur.fetchone()
        return float(row[0]) if row is not None and row[0] is not None else None

    def get_bbw_history(
        self,
        symbol: str,
        timeframe: Timeframe = "1d",
        *,
        lookback: int = 90,
    ) -> list[float]:
        clean_symbol = _normalize_symbol(symbol)
        tf = _validate_timeframe(timeframe)
        if lookback < 1:
            raise ValueError("lookback debe ser >= 1.")
        query = """
            SELECT bb_width
            FROM indicators_snapshot
            WHERE symbol = %s AND timeframe = %s AND bb_width IS NOT NULL
            ORDER BY timestamp DESC
            LIMIT %s
        """
        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(query, (clean_symbol, tf, lookback))
                rows = cur.fetchall()
        # Devolver en orden cronológico (más antiguo -> más reciente)
        return [float(row[0]) for row in reversed(rows) if row[0] is not None]

    def get_volume_ranking(
        self,
        market: str,
        *,
        lookback_days: int = 30,
        top_n: int = 10,
    ) -> list[dict[str, Any]]:
        clean_market = _normalize_market(market)
        if lookback_days < 1:
            raise ValueError("lookback_days debe ser >= 1.")
        if top_n < 1:
            raise ValueError("top_n debe ser >= 1.")
        query = """
            WITH latest_date AS (
                SELECT MAX(ranking_date) AS ranking_date
                FROM volume_rankings
                WHERE market = %s AND window_days = %s
            )
            SELECT vr.ranking_date, vr.market, vr.window_days, vr.rank,
                   vr.symbol, vr.total_volume, vr.avg_daily_volume,
                   COALESCE(a.is_tracked, false) AS is_tracked
            FROM volume_rankings vr
            JOIN latest_date ld ON vr.ranking_date = ld.ranking_date
            LEFT JOIN assets a ON a.symbol = vr.symbol
            WHERE vr.market = %s AND vr.window_days = %s
            ORDER BY vr.rank ASC
            LIMIT %s
        """
        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    query,
                    (clean_market, lookback_days, clean_market, lookback_days, top_n),
                )
                rows = cur.fetchall()

        return [
            {
                "ranking_date": row[0].isoformat() if isinstance(row[0], date) else str(row[0]),
                "market": row[1],
                "window_days": int(row[2]),
                "rank": int(row[3]),
                "symbol": row[4],
                "total_volume": float(row[5]),
                "avg_daily_volume": float(row[6]),
                "is_tracked": bool(row[7]),
            }
            for row in rows
        ]

    def _get_last_two_daily_closes(self, conn: Any, symbol: str) -> tuple[float, float] | None:
        query = """
            SELECT close
            FROM ohlcv_candles
            WHERE symbol = %s AND timeframe = '1d'
            ORDER BY timestamp DESC
            LIMIT 2
        """
        with conn.cursor() as cur:
            cur.execute(query, (symbol,))
            rows = cur.fetchall()
        if len(rows) < 2 or rows[0][0] is None or rows[1][0] is None:
            return None
        return float(rows[0][0]), float(rows[1][0])

    def _load_upcoming_fomc(self, as_of: datetime) -> tuple[datetime, ...]:
        start_day = as_of.astimezone(UTC).date()
        end_day = start_day + timedelta(days=90)
        meetings = fomc_meetings(start_day, end_day)
        events = [
            datetime(
                m.end.year,
                m.end.month,
                m.end.day,
                DEFAULT_FOMC_ANNOUNCEMENT_HOUR_UTC,
                0,
                tzinfo=UTC,
            )
            for m in meetings
        ]
        return tuple(events)

    def get_macro_inputs(
        self,
        symbol: str,
        timeframe: Timeframe = "1d",
    ) -> MacroContextInputs | None:
        snapshot = self.get_latest_snapshot(symbol, timeframe=timeframe)
        if snapshot is None:
            return None

        as_of = snapshot.timestamp
        fomc_events = self._load_upcoming_fomc(as_of)

        spx_adx: float | None = None
        spx_plus_di: float | None = None
        spx_minus_di: float | None = None
        tnx_change_bps: float | None = None
        spx_change_pct: float | None = None
        nasdaq_change_pct: float | None = None
        btc_change_pct: float | None = None

        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT adx, plus_di, minus_di
                    FROM indicators_snapshot
                    WHERE symbol = '^GSPC' AND timeframe = '1d'
                    ORDER BY timestamp DESC
                    LIMIT 1
                    """
                )
                spx_row = cur.fetchone()
                if spx_row is not None:
                    spx_adx = float(spx_row[0]) if spx_row[0] is not None else None
                    spx_plus_di = float(spx_row[1]) if spx_row[1] is not None else None
                    spx_minus_di = float(spx_row[2]) if spx_row[2] is not None else None

            tnx_pair = self._get_last_two_daily_closes(conn, "^TNX")
            if tnx_pair is not None:
                latest_tnx, prev_tnx = tnx_pair
                tnx_change_bps = (latest_tnx - prev_tnx) * 100.0

            spx_pair = self._get_last_two_daily_closes(conn, "^GSPC")
            if spx_pair is not None and spx_pair[1] > 0:
                spx_change_pct = ((spx_pair[0] - spx_pair[1]) / spx_pair[1]) * 100.0

            ndx_pair = self._get_last_two_daily_closes(conn, "^IXIC")
            if ndx_pair is not None and ndx_pair[1] > 0:
                nasdaq_change_pct = ((ndx_pair[0] - ndx_pair[1]) / ndx_pair[1]) * 100.0

            btc_pair = self._get_last_two_daily_closes(conn, "BTCUSDT")
            if btc_pair is not None and btc_pair[1] > 0:
                btc_change_pct = ((btc_pair[0] - btc_pair[1]) / btc_pair[1]) * 100.0

        corr_rates = _derive_correlation_from_beta_r2(
            snapshot.beta_us_rates, snapshot.r2_us_rates
        )
        corr_spx = _derive_correlation_from_beta_r2(snapshot.beta_spx, snapshot.r2_spx)
        corr_btc = _derive_correlation_from_beta_r2(snapshot.beta_btc, snapshot.r2_btc)

        return MacroContextInputs(
            as_of=as_of,
            beta_us_rates=snapshot.beta_us_rates,
            correlation_us_rates=corr_rates,
            r2_us_rates=snapshot.r2_us_rates,
            rates_beta_unit=(
                self._rates_beta_unit if snapshot.beta_us_rates is not None else None
            ),
            beta_spx=snapshot.beta_spx,
            correlation_spx=corr_spx,
            r2_spx=snapshot.r2_spx,
            beta_btc=snapshot.beta_btc,
            correlation_btc=corr_btc,
            r2_btc=snapshot.r2_btc,
            fomc_events=fomc_events,
            earnings_events=(),
            tnx_change_bps=tnx_change_bps,
            spx_adx=spx_adx,
            spx_plus_di=spx_plus_di,
            spx_minus_di=spx_minus_di,
            portfolio_beta=None,
            btc_intraday_return_pct=btc_change_pct,
            spx_change_pct=spx_change_pct,
            nasdaq_change_pct=nasdaq_change_pct,
            btc_change_pct=btc_change_pct,
            correlation_source="derived_from_r2_and_beta_sign",
        )


class PostgresSettingsProvider:
    """Implementación por defecto para ``strategies`` y ``system_config`` en PostgreSQL."""

    def __init__(self, connection_factory: Callable[[], Any] = get_connection) -> None:
        self._connection_factory = connection_factory

    def save_custom_strategy(
        self,
        dsl: CustomStrategyDSL,
        *,
        name: str | None = None,
        stop_loss_pct: float | None = 2.0,
        commission_bps: float | None = 20.0,
        active: bool = False,
    ) -> dict[str, Any]:
        strategy_name = (
            name.strip()
            if isinstance(name, str) and name.strip()
            else f"custom_{dsl.symbol.lower()}"
        )
        rules_payload = json.dumps(dsl.model_dump(mode="json"))
        query = """
            INSERT INTO strategies (
                name, strategy_type, rules_json,
                trailing_stop_pct, stop_loss_pct, commission_bps, active
            )
            VALUES (%s, 'CUSTOM_DSL', %s::jsonb, %s, %s, %s, %s)
            RETURNING id, name, strategy_type, trailing_stop_pct,
                      stop_loss_pct, commission_bps, active
        """
        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    query,
                    (
                        strategy_name,
                        rules_payload,
                        dsl.trailing_stop_pct,
                        stop_loss_pct,
                        commission_bps,
                        active,
                    ),
                )
                row = cur.fetchone()
            conn.commit()
        return {
            "id": int(row[0]),
            "name": row[1],
            "strategy_type": row[2],
            "trailing_stop_pct": float(row[3]) if row[3] is not None else None,
            "stop_loss_pct": float(row[4]) if row[4] is not None else None,
            "commission_bps": float(row[5]) if row[5] is not None else None,
            "active": bool(row[6]),
        }

    def get_daytrading_enabled(self) -> bool:
        query = "SELECT value FROM system_config WHERE key = 'daytrading_enabled'"
        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(query)
                row = cur.fetchone()
        if row is None:
            return True
        value = row[0]
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() == "true"
        return bool(value)

    def set_daytrading_enabled(self, enabled: bool) -> bool:
        if not isinstance(enabled, bool):
            raise ValueError("enabled debe ser booleano.")
        query = """
            INSERT INTO system_config (key, value)
            VALUES ('daytrading_enabled', %s::jsonb)
            ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
        """
        with self._connection_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(query, (json.dumps(enabled),))
            conn.commit()
        return enabled


class PostgresBacktestRunner:
    """Comparte con FastAPI la simulación diaria de solo lectura."""

    def run(self, config: BacktestConfig) -> BacktestReport:
        try:
            return run_backtest(config)
        except psycopg.Error:
            raise RuntimeError("Historial temporalmente no disponible.") from None
        except (ValidationError, ArithmeticError):
            raise ValueError("Datos históricos o parámetros fuera de rango.") from None


class PendingBacktestRunner:
    """Adaptador opcional para clientes que deshabilitan el simulador."""

    def run(self, config: BacktestConfig) -> BacktestReport:
        raise PendingDependencyError(
            "El simulador de backtest no está habilitado en esta instancia. "
            "BacktestConfig fue validado correctamente; no se devolvieron "
            "resultados simulados falsos."
        )


class PendingPaperOrderExecutor:
    """Adaptador por defecto mientras el ejecutor paper (Agente 2) no esté integrado."""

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
        if dry_run is not True:
            raise ValueError(
                "Ejecución real (dry_run=False) bloqueada incondicionalmente. "
                "Solo se permite modo simulación/paper (dry_run=True)."
            )
        raise PendingDependencyError(
            "Dependencia pendiente: el ejecutor determinístico en modo paper "
            "(Agente 2 / backend/app/execution/) todavía no está integrado. "
            "No se enviaron órdenes reales ni se simularon ejecuciones ficticias."
        )


def _default_order_executor() -> PaperOrderExecutor:
    """Permite integrar la simulación local en un PR independiente."""
    try:
        from app.mcp_server.paper_adapter import PaperOrderAdapter
    except ModuleNotFoundError as exc:
        if exc.name != "app.mcp_server.paper_adapter":
            raise
        return PendingPaperOrderExecutor()
    return PaperOrderAdapter()


def _serialize_regime_classification(
    symbol: str,
    timeframe: Timeframe,
    snapshot: IndicatorSnapshot,
    classification: RegimeClassification,
    *,
    round_trip_cost_bps: float,
) -> dict[str, Any]:
    viability = classification.commission_viability
    return {
        "status": "ok",
        "symbol": symbol,
        "timeframe": timeframe,
        "timestamp": snapshot.timestamp.isoformat(),
        "regime": classification.regime.value,
        "suggested_action": classification.suggested_action.value,
        "is_sideways": classification.is_sideways,
        "is_bbw_squeeze": classification.is_bbw_squeeze,
        "bbw_state": classification.bbw_state.value,
        "bbw_pct": snapshot.bb_width,
        "bbw_percentile": classification.bbw_percentile,
        "bbw_p20_threshold_pct": (
            classification.bbw_p20_threshold * 100.0
            if classification.bbw_p20_threshold is not None
            else None
        ),
        "trend_strategies_blocked": classification.trend_strategies_blocked,
        "can_run_trend_strategies": classification.can_run_trend_strategies,
        "can_run_mean_reversion": classification.can_run_mean_reversion,
        "round_trip_cost_bps": round_trip_cost_bps,
        "commission_viability": (
            {
                "status": viability.status.value,
                "is_viable": viability.is_viable,
                "expected_range_pct": (
                    viability.expected_range * 100.0
                    if viability.expected_range is not None
                    else None
                ),
                "round_trip_cost_pct": (
                    viability.round_trip_cost * 100.0
                    if viability.round_trip_cost is not None
                    else None
                ),
                "min_cost_multiplier": viability.min_cost_multiplier,
                "minimum_required_range_pct": (
                    viability.minimum_required_range * 100.0
                    if viability.minimum_required_range is not None
                    else None
                ),
                "range_to_cost_ratio": viability.range_to_cost_ratio,
                "reason": viability.reason,
            }
            if viability is not None
            else None
        ),
        "missing_indicators": list(classification.missing_indicators),
        "reasons": list(classification.reasons),
    }


def _serialize_macro_evaluation(
    symbol: str,
    inputs: MacroContextInputs,
    evaluation: MacroEvaluation,
) -> dict[str, Any]:
    ev = evaluation.event_status
    return {
        "status": "ok",
        "symbol": symbol,
        "as_of": ev.as_of.isoformat(),
        "correlation_source": inputs.correlation_source,
        "betas": {
            "beta_us_rates_raw": inputs.beta_us_rates,
            "beta_us_rates_per_pct_point": evaluation.normalized_beta_us_rates,
            "rates_beta_unit": evaluation.rates_beta_unit,
            "r2_us_rates": inputs.r2_us_rates,
            "beta_spx": inputs.beta_spx,
            "r2_spx": inputs.r2_spx,
            "beta_btc": inputs.beta_btc,
            "r2_btc": inputs.r2_btc,
        },
        "benchmarks": {
            "tnx_change_bps": inputs.tnx_change_bps,
            "spx_change_pct": inputs.spx_change_pct,
            "nasdaq_change_pct": inputs.nasdaq_change_pct,
            "btc_change_pct": inputs.btc_change_pct,
            "btc_intraday_return_pct": inputs.btc_intraday_return_pct,
            "spx_adx": inputs.spx_adx,
            "spx_plus_di": inputs.spx_plus_di,
            "spx_minus_di": inputs.spx_minus_di,
        },
        "event_window": {
            "window_hours": ev.window_hours,
            "fomc_within_window": ev.fomc_within_window,
            "next_fomc_at": ev.next_fomc_at.isoformat() if ev.next_fomc_at else None,
            "hours_to_next_fomc": ev.hours_to_next_fomc,
            "days_to_next_fomc": (
                round(ev.hours_to_next_fomc / 24.0, 2)
                if ev.hours_to_next_fomc is not None
                else None
            ),
            "earnings_within_window": ev.earnings_within_window,
            "next_earnings_at": (
                ev.next_earnings_at.isoformat() if ev.next_earnings_at else None
            ),
            "hours_to_next_earnings": ev.hours_to_next_earnings,
            "days_to_next_earnings": (
                round(ev.hours_to_next_earnings / 24.0, 2)
                if ev.hours_to_next_earnings is not None
                else None
            ),
            "any_event_within_window": ev.any_event_within_window,
        },
        "macro_beta_score": evaluation.macro_beta_score,
        "score_adjustment": evaluation.score_adjustment,
        "flags": {
            "block_new_longs": evaluation.block_new_longs,
            "veto_long_imminent_event": evaluation.veto_long_imminent_event,
            "strict_volatility_targeting": evaluation.strict_volatility_targeting,
            "tighten_trailing_stop": evaluation.tighten_trailing_stop,
            "position_size_multiplier": evaluation.position_size_multiplier,
            "prioritize_in_ranking": evaluation.prioritize_in_ranking,
            "prioritize_diversifier": evaluation.prioritize_diversifier,
            "contagion_alert": evaluation.contagion_alert,
        },
        "recommendations": [
            rec.model_dump(mode="json") for rec in evaluation.recommendations
        ],
    }


def _serialize_score_evaluation(
    evaluation: ScoreEvaluation,
    *,
    timeframe: Timeframe,
    weights: ScoreWeights,
    daytrading_enabled: bool,
) -> dict[str, Any]:
    return {
        "status": "ok",
        "symbol": evaluation.symbol,
        "timeframe": timeframe,
        "timestamp": evaluation.timestamp.isoformat() if evaluation.timestamp else None,
        "action": evaluation.action,
        "score": evaluation.score,
        "regime": evaluation.regime,
        "strategy": evaluation.strategy,
        "components": (
            evaluation.components.model_dump(mode="json")
            if evaluation.components is not None
            else None
        ),
        "weights": weights.model_dump(mode="json"),
        "daytrading_enabled": daytrading_enabled,
        "score_result": (
            evaluation.score_result.model_dump(mode="json")
            if evaluation.score_result is not None
            else None
        ),
        "entry_decision": (
            {
                "should_open": evaluation.entry_decision.should_open,
                "action": evaluation.entry_decision.action,
                "insufficient_data": evaluation.entry_decision.insufficient_data,
                "blocked_by_adx": evaluation.entry_decision.blocked_by_adx,
                "blocked_by_event": evaluation.entry_decision.blocked_by_event,
                "blocked_by_sideways": evaluation.entry_decision.blocked_by_sideways,
                "blocked_by_eod": evaluation.entry_decision.blocked_by_eod,
                "blocked_by_threshold": evaluation.entry_decision.blocked_by_threshold,
                "reasons": list(evaluation.entry_decision.reasons),
            }
            if evaluation.entry_decision is not None
            else None
        ),
        "insufficient_data": evaluation.insufficient_data,
        "missing_fields": list(evaluation.missing_fields),
        "reasons": list(evaluation.reasons),
    }


def create_mcp_server(
    *,
    quant_provider: QuantDataProvider | None = None,
    backtest_runner: BacktestRunner | None = None,
    settings_provider: SettingsProvider | None = None,
    order_executor: PaperOrderExecutor | None = None,
    name: str = "wiel-quant-local",
) -> FastMCP:
    """Crea la instancia local de FastMCP con adaptadores inyectables."""

    q_provider: QuantDataProvider = (
        quant_provider if quant_provider is not None else PostgresQuantDataProvider()
    )
    b_runner: BacktestRunner = (
        backtest_runner if backtest_runner is not None else PostgresBacktestRunner()
    )
    s_provider: SettingsProvider = (
        settings_provider if settings_provider is not None else PostgresSettingsProvider()
    )
    o_executor: PaperOrderExecutor = (
        order_executor if order_executor is not None else _default_order_executor()
    )

    mcp = FastMCP(
        name=name,
        instructions=(
            "Servidor MCP local de Wiel para consultas quant determinísticas, "
            "configuración de estrategias DSL y simulación en modo paper "
            "(dry_run=True obligatorio)."
        ),
    )

    @mcp.tool()
    def get_asset_indicators(symbol: str, timeframe: str = "1d") -> dict[str, Any]:
        """Devuelve el último snapshot de indicadores (MACD, BB, RVOL, ADR%, ADX, betas y régimen)."""
        clean_symbol = _normalize_symbol(symbol)
        tf = _validate_timeframe(timeframe)
        snapshot = q_provider.get_latest_snapshot(clean_symbol, timeframe=tf)
        if snapshot is None:
            return {
                "status": "not_found",
                "symbol": clean_symbol,
                "timeframe": tf,
                "snapshot": None,
                "message": (
                    f"No hay snapshot de indicadores para {clean_symbol} "
                    f"en timeframe {tf}."
                ),
            }
        return {
            "status": "ok",
            "symbol": clean_symbol,
            "timeframe": tf,
            "snapshot": snapshot.model_dump(mode="json"),
        }

    @mcp.tool()
    def get_macro_context(symbol: str) -> dict[str, Any]:
        """Evalúa betas macro (^TNX, ^GSPC, BTCUSDT), recomendaciones y ventana FOMC/earnings."""
        clean_symbol = _normalize_symbol(symbol)
        inputs = q_provider.get_macro_inputs(clean_symbol, timeframe="1d")
        if inputs is None:
            return {
                "status": "not_found",
                "symbol": clean_symbol,
                "message": (
                    f"No hay datos de indicadores/betas para evaluar contexto macro de {clean_symbol}."
                ),
            }
        evaluation = evaluate_macro_rules(
            clean_symbol,
            as_of=inputs.as_of,
            beta_us_rates=inputs.beta_us_rates,
            correlation_us_rates=inputs.correlation_us_rates,
            r2_us_rates=inputs.r2_us_rates,
            rates_beta_unit=inputs.rates_beta_unit,
            beta_spx=inputs.beta_spx,
            correlation_spx=inputs.correlation_spx,
            r2_spx=inputs.r2_spx,
            beta_btc=inputs.beta_btc,
            correlation_btc=inputs.correlation_btc,
            r2_btc=inputs.r2_btc,
            fomc_events=inputs.fomc_events,
            earnings_events=inputs.earnings_events,
            tnx_change_bps=inputs.tnx_change_bps,
            spx_adx=inputs.spx_adx,
            spx_plus_di=inputs.spx_plus_di,
            spx_minus_di=inputs.spx_minus_di,
            portfolio_beta=inputs.portfolio_beta,
            btc_intraday_return_pct=inputs.btc_intraday_return_pct,
        )
        return _serialize_macro_evaluation(clean_symbol, inputs, evaluation)

    @mcp.tool()
    def detect_sideways_and_suggest(
        symbol: str,
        timeframe: str = "1d",
        round_trip_cost_bps: float = DEFAULT_ROUND_TRIP_COST_BPS,
    ) -> dict[str, Any]:
        """Detecta mercado lateral (ADX, Choppiness, BBW p20) y evalúa viabilidad por comisiones."""
        clean_symbol = _normalize_symbol(symbol)
        tf = _validate_timeframe(timeframe)
        if round_trip_cost_bps < 0.0 or not math.isfinite(round_trip_cost_bps):
            raise ValueError("round_trip_cost_bps debe ser un número finito >= 0.")

        snapshot = q_provider.get_latest_snapshot(clean_symbol, timeframe=tf)
        if snapshot is None:
            return {
                "status": "not_found",
                "symbol": clean_symbol,
                "timeframe": tf,
                "message": (
                    f"No hay snapshot de indicadores para {clean_symbol} en timeframe {tf}."
                ),
            }

        bbw_history_pct = q_provider.get_bbw_history(clean_symbol, timeframe=tf, lookback=90)
        bbw_fraction = (
            percent_to_fraction(snapshot.bb_width)
            if snapshot.bb_width is not None
            else None
        )
        bbw_history_fraction = [percent_to_fraction(val) for val in bbw_history_pct]
        costs = TradingCostBreakdown.from_bps(
            commission_bps=round_trip_cost_bps,
            is_round_trip=True,
        )
        classification = classify_regime(
            adx=snapshot.adx,
            chop_index=snapshot.chop_index,
            bbw=bbw_fraction,
            bbw_history=bbw_history_fraction if bbw_history_fraction else None,
            costs=costs,
        )
        return _serialize_regime_classification(
            clean_symbol,
            tf,
            snapshot,
            classification,
            round_trip_cost_bps=round_trip_cost_bps,
        )

    @mcp.tool()
    def compute_weighted_score(
        symbol: str,
        weights: dict[str, float] | None = None,
        timeframe: str = "1d",
    ) -> dict[str, Any]:
        """Calcula el score ponderado [-1, +1], componentes normalizados y estrategia sugerida."""
        clean_symbol = _normalize_symbol(symbol)
        tf = _validate_timeframe(timeframe)
        try:
            parsed_weights = (
                ScoreWeights.model_validate(weights)
                if weights is not None
                else ScoreWeights()
            )
        except ValidationError as exc:
            raise ValueError(f"weights inválido: {exc}") from exc

        snapshot = q_provider.get_latest_snapshot(clean_symbol, timeframe=tf)
        if snapshot is None:
            return {
                "status": "not_found",
                "symbol": clean_symbol,
                "timeframe": tf,
                "message": (
                    f"No hay snapshot de indicadores para {clean_symbol} en timeframe {tf}."
                ),
            }

        prev_snapshot = q_provider.get_previous_snapshot(
            clean_symbol,
            timeframe=tf,
            before=snapshot.timestamp,
        )
        latest_close = q_provider.get_latest_close(
            clean_symbol,
            timeframe=tf,
            at_or_before=snapshot.timestamp,
        )

        macro_inputs = q_provider.get_macro_inputs(clean_symbol, timeframe=tf)
        macro_beta_score: float | None = None
        hours_to_fomc: float | None = None
        hours_to_earnings: float | None = None
        if macro_inputs is not None:
            macro_eval = evaluate_macro_rules(
                clean_symbol,
                as_of=macro_inputs.as_of,
                beta_us_rates=macro_inputs.beta_us_rates,
                correlation_us_rates=macro_inputs.correlation_us_rates,
                r2_us_rates=macro_inputs.r2_us_rates,
                rates_beta_unit=macro_inputs.rates_beta_unit,
                beta_spx=macro_inputs.beta_spx,
                correlation_spx=macro_inputs.correlation_spx,
                r2_spx=macro_inputs.r2_spx,
                beta_btc=macro_inputs.beta_btc,
                correlation_btc=macro_inputs.correlation_btc,
                r2_btc=macro_inputs.r2_btc,
                fomc_events=macro_inputs.fomc_events,
                earnings_events=macro_inputs.earnings_events,
                tnx_change_bps=macro_inputs.tnx_change_bps,
                spx_adx=macro_inputs.spx_adx,
                spx_plus_di=macro_inputs.spx_plus_di,
                spx_minus_di=macro_inputs.spx_minus_di,
                portfolio_beta=macro_inputs.portfolio_beta,
                btc_intraday_return_pct=macro_inputs.btc_intraday_return_pct,
            )
            macro_beta_score = macro_eval.macro_beta_score
            hours_to_fomc = macro_eval.event_status.hours_to_next_fomc
            hours_to_earnings = macro_eval.event_status.hours_to_next_earnings

        sideways_viable: bool | None = None
        if snapshot.regime == "SIDEWAYS" and snapshot.bb_width is not None:
            bbw_history_pct = q_provider.get_bbw_history(clean_symbol, timeframe=tf, lookback=90)
            costs = TradingCostBreakdown.from_bps(
                commission_bps=DEFAULT_ROUND_TRIP_COST_BPS,
                is_round_trip=True,
            )
            regime_eval = classify_regime(
                adx=snapshot.adx,
                chop_index=snapshot.chop_index,
                bbw=percent_to_fraction(snapshot.bb_width),
                bbw_history=(
                    [percent_to_fraction(v) for v in bbw_history_pct]
                    if bbw_history_pct
                    else None
                ),
                costs=costs,
            )
            if regime_eval.commission_viability is not None:
                sideways_viable = regime_eval.commission_viability.is_viable

        daytrading_enabled = s_provider.get_daytrading_enabled()
        rule_cfg = ScoreRuleConfig(
            weights=parsed_weights,
            daytrading_enabled=daytrading_enabled,
        )
        evaluation = evaluate_score_from_snapshot(
            snapshot,
            close=latest_close,
            macro_beta=macro_beta_score,
            prev_snapshot=prev_snapshot,
            config=rule_cfg,
            hours_to_fomc=hours_to_fomc,
            hours_to_earnings=hours_to_earnings,
            sideways_range_viable=sideways_viable,
        )
        return _serialize_score_evaluation(
            evaluation,
            timeframe=tf,
            weights=parsed_weights,
            daytrading_enabled=daytrading_enabled,
        )

    @mcp.tool()
    def rank_assets_by_volume(
        market: str,
        lookback_days: int = 30,
        top_n: int = 10,
    ) -> dict[str, Any]:
        """Devuelve el Top N de activos por volumen del mercado consultado."""
        clean_market = _normalize_market(market)
        if lookback_days < 1:
            raise ValueError("lookback_days debe ser un entero positivo.")
        if top_n < 1:
            raise ValueError("top_n debe ser un entero positivo.")

        entries = q_provider.get_volume_ranking(
            clean_market,
            lookback_days=lookback_days,
            top_n=top_n,
        )
        return {
            "status": "ok",
            "market": clean_market,
            "lookback_days": lookback_days,
            "top_n": top_n,
            "count": len(entries),
            "entries": entries,
        }

    @mcp.tool()
    def run_configurable_backtest(config: dict[str, Any]) -> dict[str, Any]:
        """Simula símbolos explícitos con costos de ida y vuelta en puntos básicos.

        Usá timeframe="1d", mode="WEIGHTED_SCORE", sizing_method="FIXED"
        y daytrading_enabled=false. Requiere sesiones cerradas en PostgreSQL.
        """
        try:
            validated = BacktestConfig.model_validate(config)
        except ValidationError as exc:
            raise ValueError(f"BacktestConfig inválido: {exc}") from exc

        try:
            report = b_runner.run(validated)
        except PendingDependencyError as exc:
            return {
                "status": "pending_dependency",
                "message": str(exc),
                "validated_config": validated.model_dump(mode="json"),
                "report": None,
            }

        validated_report = BacktestReport.model_validate(report)
        return {
            "status": "ok",
            "validated_config": validated.model_dump(mode="json"),
            "report": validated_report.model_dump(mode="json"),
        }

    @mcp.tool()
    def configure_custom_strategy(
        symbol: str,
        conditions: list[dict[str, Any]],
        trailing_stop_pct: float = 1.5,
        name: str | None = None,
    ) -> dict[str, Any]:
        """Valida una estrategia JSON declarativa (``CustomStrategyDSL``) y la guarda sin ejecutar código."""
        try:
            dsl = CustomStrategyDSL.model_validate(
                {
                    "symbol": symbol,
                    "conditions": conditions,
                    "trailing_stop_pct": trailing_stop_pct,
                }
            )
        except ValidationError as exc:
            raise ValueError(f"CustomStrategyDSL inválido: {exc}") from exc

        saved = s_provider.save_custom_strategy(dsl, name=name)
        saved_payload = saved.model_dump(mode="json") if hasattr(saved, "model_dump") else saved
        return {
            "status": "saved",
            "dsl": dsl.model_dump(mode="json"),
            "strategy": saved_payload,
        }

    @mcp.tool()
    def set_daytrading_mode(enabled: bool) -> dict[str, Any]:
        """Activa o desactiva ``daytrading_enabled`` en la configuración del sistema."""
        if not isinstance(enabled, bool):
            raise ValueError("enabled debe ser booleano (true/false).")
        new_value = s_provider.set_daytrading_enabled(enabled)
        resolved = (
            new_value.daytrading_enabled
            if hasattr(new_value, "daytrading_enabled")
            else new_value
        )
        return {
            "status": "ok",
            "daytrading_enabled": bool(resolved),
        }

    @mcp.tool()
    def get_daytrading_mode() -> dict[str, Any]:
        """Consulta el estado actual de ``daytrading_enabled``."""
        current = s_provider.get_daytrading_enabled()
        return {
            "status": "ok",
            "daytrading_enabled": bool(current),
        }

    @mcp.tool()
    def execute_deterministic_order(
        symbol: str,
        strategy_id: int | None = None,
        dry_run: bool = True,
        price: float | None = None,
        quantity: float | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Evalúa/registra una orden determinística en modo paper. Rechaza ``dry_run=False`` siempre."""
        if dry_run is not True:
            raise ValueError(
                "Rechazado: ejecución real (dry_run=False) deshabilitada de forma "
                "incondicional en el servidor FastMCP local. Usar dry_run=True."
            )
        clean_symbol = _normalize_symbol(symbol)
        if price is not None and (not math.isfinite(price) or price <= 0.0):
            raise ValueError("price debe ser un número finito > 0.")
        if quantity is not None and (not math.isfinite(quantity) or quantity <= 0.0):
            raise ValueError("quantity debe ser un número finito > 0.")

        try:
            result = o_executor.execute_deterministic_order(
                clean_symbol,
                strategy_id=strategy_id,
                dry_run=True,
                price=price,
                quantity=quantity,
                idempotency_key=idempotency_key,
            )
        except PendingDependencyError as exc:
            return {
                "status": "pending_dependency",
                "dry_run": True,
                "symbol": clean_symbol,
                "strategy_id": strategy_id,
                "message": str(exc),
            }

        return {
            "status": "ok",
            "dry_run": True,
            "symbol": clean_symbol,
            "result": result,
        }

    return mcp


def main() -> None:
    """Inicia el servidor FastMCP estrictamente por ``stdio`` local."""
    server = create_mcp_server()
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
