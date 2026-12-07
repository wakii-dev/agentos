"""Token providers (spec R-4).

v1 ships only :class:`StaticTokenProvider` — the caller already holds a token (the probe
script obtained it by device-code sign-in; a test passes a literal). A provider backed by
SessionVault + refresh is a follow-up spec; it will implement the same
:class:`~.connector.TokenProvider` Protocol.

The token is a secret: it is never part of ``repr``/``str``, so it cannot leak through a
log line, an exception message or a debugger's pretty-printer.
"""
from __future__ import annotations

from typing import Sequence

_MODES = ("delegated", "app_only")


class StaticTokenProvider:
    """Hands out one fixed bearer token."""

    __slots__ = ("_token", "mode")

    def __init__(self, token: str, *, mode: str = "delegated") -> None:
        token = (token or "").strip()
        if not token:
            raise ValueError("token must be a non-empty string")
        if mode not in _MODES:
            raise ValueError(f"mode must be one of {_MODES}")
        self._token = token
        self.mode = mode

    async def get_token(self, scopes: Sequence[str]) -> str:  # noqa: ARG002 - fixed token
        return self._token

    def __repr__(self) -> str:
        return f"StaticTokenProvider(mode={self.mode!r}, token=<redacted>)"

    __str__ = __repr__
