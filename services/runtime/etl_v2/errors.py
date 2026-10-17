"""One error family for the ETL, so every failure is reported, never a traceback.

Every exception this package raises is an :class:`EtlError`. The CLI catches exactly
that and prints the message — which is the whole point of the trouble taken to make
those messages name the entity, the column, the offending values and the fix. A
raised builtin, or a new exception type outside this family, would come out as a
stack trace during a cutover window: technically "fail loud", practically unreadable.
"""
from __future__ import annotations


class EtlError(RuntimeError):
    """Base class for every v2 → v3 ETL failure."""


__all__ = ["EtlError"]
