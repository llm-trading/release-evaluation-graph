from __future__ import annotations

from signal_strategies.base import BaseSignalStrategy
from signal_strategies.default.strategy import DefaultSignalStrategy

_REGISTRY: dict[str, type[BaseSignalStrategy]] = {
    "default": DefaultSignalStrategy,
}


def get_strategy(name: str) -> BaseSignalStrategy:
    """Instantiate a strategy by its registered name."""
    cls = _REGISTRY.get(name)
    if cls is None:
        raise ValueError(
            f"Unknown signal strategy {name!r}. "
            f"Registered strategies: {list(_REGISTRY)}"
        )
    return cls()


def register_strategy(name: str, cls: type[BaseSignalStrategy]) -> None:
    """Register a custom strategy so it can be referenced by name in CONFIG.py."""
    _REGISTRY[name] = cls
