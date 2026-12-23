"""HO AgentOS runtime.

The durable workflow engine (``dsl.py`` / ``executor.py`` / ``activities/`` /
``worker.py`` / Temporal) was removed in the dead-code cleanup. What remains is the
store, the chat/KB/guard/LLM harness, and the kept domain stores.

The re-export below is LAZY (PEP 562). Importing this package must stay free of
I/O libraries: ``test_runtime_package_import_is_light`` pins it.
"""
from __future__ import annotations

_EXPORTS = {
    "Store": "store",
}


def __getattr__(name: str):  # PEP 562 — resolved on first access, never at import
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from importlib import import_module

    return getattr(import_module(f".{module}", __name__), name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_EXPORTS))


__all__ = sorted(_EXPORTS)
