"""Servidor FastMCP local de Wiel con adaptadores inyectables."""

from app.mcp_server.server import (
    BacktestRunner,
    MacroContextInputs,
    PaperOrderExecutor,
    PendingBacktestRunner,
    PendingDependencyError,
    PendingPaperOrderExecutor,
    PostgresBacktestRunner,
    PostgresQuantDataProvider,
    PostgresSettingsProvider,
    QuantDataProvider,
    SettingsProvider,
    create_mcp_server,
)

__all__ = [
    "BacktestRunner",
    "MacroContextInputs",
    "PaperOrderExecutor",
    "PendingBacktestRunner",
    "PendingDependencyError",
    "PendingPaperOrderExecutor",
    "PostgresBacktestRunner",
    "PostgresQuantDataProvider",
    "PostgresSettingsProvider",
    "QuantDataProvider",
    "SettingsProvider",
    "create_mcp_server",
]
