"""Servidor FastMCP local de Wiel con adaptadores inyectables."""

from importlib import import_module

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


def __getattr__(name: str):
    """Cargar el servidor stdio solo cuando se pida una de sus exportaciones."""
    if name not in __all__:
        raise AttributeError(name)
    return getattr(import_module(".server", __name__), name)
