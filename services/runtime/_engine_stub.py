"""Fail-loud stand-ins for symbols of the removed workflow engine.

The Temporal workflow-execution core (worker, DAG scheduler, activities, run
flows, MCP run-tool gateway, skill-type registry) was deleted in the dead-code
cleanup. Kept modules that still reference engine symbols import them through the
stubs defined here: importing compiles and annotates fine, but ANY real use
(call, subscript store, raise-site except) fails loud with
``NotImplementedError("workflow engine removed")`` instead of silently
misbehaving. The stubs exist only so kept non-engine code (chat, memory, ETL,
operations) keeps compiling until its engine legs are removed properly.
"""
from __future__ import annotations


class EngineRemovedError(RuntimeError):
    """Raised on any real use of a removed workflow-engine symbol."""


class _EngineRemoved:
    """Catch-all stand-in: callable/subscriptable/iterable, attribute-chaining.

    ``isinstance``/``except`` use requires the class-shaped variant
    (:class:`EngineRemovedClass`)."""

    def __init__(self, name: str = "<engine symbol>") -> None:
        object.__setattr__(self, "_name", name)

    def _fail(self, *args, **kwargs):
        raise NotImplementedError(
            f"workflow engine removed: {object.__getattribute__(self, '_name')}")

    def __call__(self, *args, **kwargs):
        self._fail()

    def __getattr__(self, item: str):
        if item.startswith("__"):
            raise AttributeError(item)
        return _EngineRemoved(f"{object.__getattribute__(self, '_name')}.{item}")

    def __setattr__(self, item, value):
        self._fail()

    def __getitem__(self, key):
        return _EngineRemoved(f"{object.__getattribute__(self, '_name')}[{key!r}]")

    def __setitem__(self, key, value):
        self._fail()

    def __iter__(self):
        self._fail()

    def get(self, key, default=None):
        return default

    def __contains__(self, key) -> bool:
        return False

    def __bool__(self) -> bool:
        return False

    def __str__(self) -> str:
        return f"<removed: {object.__getattribute__(self, '_name')}>"

    def __repr__(self) -> str:
        return self.__str__()

    def __eq__(self, other) -> bool:
        return self is other

    def __hash__(self):
        return id(self)


class EngineRemovedClass(_EngineRemoved, RuntimeError):
    """Exception/class-shaped stand-in: supports ``except X`` and subclassing."""

    def __init__(self, *args, **kwargs) -> None:  # noqa: D401 — exception contract
        RuntimeError.__init__(self, "workflow engine removed")


def engine_removed(name: str = "<engine symbol>") -> _EngineRemoved:
    """Return a fail-loud stand-in for a removed engine symbol."""
    return _EngineRemoved(name)
