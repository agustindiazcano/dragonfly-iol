"""Servidor FastMCP de Wiel expuesto por Streamable HTTP en `/mcp`.

Compatible en 1 comando / 1 URL con Claude Code, Claude Desktop, ChatGPT,
Gemini CLI y Antigravity. Todas las herramientas son determinísticas y seguras
(solo lectura o simulación `dry_run=True`).
"""

from __future__ import annotations

from typing import Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from .http_engine import (
    analyze_asset_data,
    compute_macro_betas_data,
    evaluate_dsl_data,
    get_top_volume_data,
    run_backtest_data,
    simulate_order_data,
)

mcp = FastMCP(
    name="Wiel Quant & Investments",
    instructions=(
        "Servidor MCP oficial de Wiel para análisis cuantitativo determinístico "
        "(Merval, Bolsa USA, ETFs y Crypto). Todas las herramientas son de solo lectura "
        "o simulación (dry_run=True); nunca ejecutan órdenes reales ni inventan datos."
    ),
    streamable_http_path="/mcp",
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=False,
    ),
)


@mcp.tool()
async def analyze_asset(
    symbol: str,
    market: str = "AUTO",
    days: int = 180,
    commission_bps: float = 50.0,
) -> dict[str, Any]:
    """Analiza un activo con indicadores reales (MACD, Bollinger, ADX, Choppiness, RVOL, ADR%), régimen lateral/tendencia, viabilidad por comisiones y score ponderado."""
    return await analyze_asset_data(
        symbol=symbol,
        market=market,
        days=days,
        commission_bps=commission_bps,
    )


@mcp.tool()
async def get_macro_betas(
    symbol: str,
    days: int = 180,
) -> dict[str, Any]:
    """Calcula betas móviles (60 días) y R² contra tasas de EE. UU. (^TNX), S&P 500 (^GSPC) y Bitcoin (BTCUSDT), más recomendaciones macro y alertas FOMC."""
    return await compute_macro_betas_data(symbol=symbol, days=days)


@mcp.tool()
async def get_top_volume(
    market: Literal["ALL", "MERVAL", "USA", "CRYPTO"] = "ALL",
    limit: int = 10,
) -> dict[str, Any]:
    """Devuelve el ranking Top N de activos por volumen negociado diario (Merval, Bolsa USA y Crypto)."""
    return await get_top_volume_data(market=market, limit=limit)


@mcp.tool()
async def run_configurable_backtest(
    symbol: str,
    days: int = 180,
    initial_capital: float = 10000.0,
    stop_loss_pct: float = 3.0,
    take_profit_pct: float = 6.0,
    trailing_stop_pct: float | None = 2.5,
    commission_bps: float = 50.0,
    strategy_dsl: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Ejecuta un backtest determinístico con costos de ida y vuelta, stop loss, take profit y trailing stop. Devuelve retorno neto, Sharpe, max drawdown, win rate, profit factor y trades."""
    return await run_backtest_data(
        symbol=symbol,
        days=days,
        initial_capital=initial_capital,
        stop_loss_pct=stop_loss_pct,
        take_profit_pct=take_profit_pct,
        trailing_stop_pct=trailing_stop_pct,
        commission_bps=commission_bps,
        strategy_dsl=strategy_dsl,
    )


@mcp.tool()
async def evaluate_strategy_dsl(
    symbol: str,
    dsl: dict[str, Any],
    days: int = 180,
) -> dict[str, Any]:
    """Valida y evalúa una estrategia declarativa (CustomStrategyDSL) sobre los indicadores técnicos reales más recientes de un activo."""
    return await evaluate_dsl_data(symbol=symbol, dsl=dsl, days=days)


@mcp.tool()
async def simulate_deterministic_order(
    symbol: str,
    side: Literal["BUY", "SELL"] = "BUY",
    quantity: float = 10.0,
    stop_loss_pct: float = 3.0,
    take_profit_pct: float = 6.0,
    trailing_stop_pct: float | None = 2.5,
    commission_bps: float = 50.0,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Simula una orden determinística (solo dry_run=True) calculando costos ida y vuelta, precio de breakeven, stop loss, take profit, trailing stop y viabilidad por ADR%."""
    return await simulate_order_data(
        symbol=symbol,
        side=side,
        quantity=quantity,
        stop_loss_pct=stop_loss_pct,
        take_profit_pct=take_profit_pct,
        trailing_stop_pct=trailing_stop_pct,
        commission_bps=commission_bps,
        dry_run=dry_run,
    )


@mcp.tool()
async def get_system_capabilities() -> dict[str, Any]:
    """Devuelve las capacidades, fuentes de datos y reglas de seguridad activas del servidor MCP de Wiel."""
    return {
        "service": "wiel-mcp",
        "transport": "streamable-http",
        "execution_mode": "paper_only_dry_run",
        "live_trading_enabled": False,
        "data_sources": ["postgresql", "yahoo_finance", "binance_spot"],
        "tools": [
            "analyze_asset",
            "get_macro_betas",
            "get_top_volume",
            "run_configurable_backtest",
            "evaluate_strategy_dsl",
            "simulate_deterministic_order",
            "get_system_capabilities",
        ],
    }
