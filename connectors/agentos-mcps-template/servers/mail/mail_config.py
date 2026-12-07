"""Operational config of the mail server (spec mail-worker R-7, B 2026-12-07): the recipient
domains the server may mail (``--allowed-domain``, repeatable; ``fpt.com`` on the platform).
CC is not configured here: the calling use case passes ``cc[]``.

Domains are validated once at start-up; any break stops the server.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

_DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")

class AllowedDomainError(ValueError):
    """An ``--allowed-domain`` value is missing or not a domain (raised at start-up)."""

def domain_of(address: str) -> str:
    return address.rsplit("@", 1)[-1].strip().lower()

def parse_allowed_domains(values: Iterable[str] | None) -> frozenset[str]:
    """Normalise the configured domains; none, or any value that is not a domain, refuses."""
    clean: set[str] = set()
    for i, d in enumerate(values or ()):
        value = d.strip().lower() if isinstance(d, str) else ""
        if not _DOMAIN_RE.match(value):
            raise AllowedDomainError(f"--allowed-domain[{i}] is not a domain")
        clean.add(value)
    if not clean:
        raise AllowedDomainError("--allowed-domain is required")
    return frozenset(clean)

def read_secret_file(path: str | None, what: str) -> str:
    """A mounted secret value; missing / unreadable / empty ⇒ refuse to start."""
    if not path:
        raise SystemExit(f"{what} is required")
    try:
        value = Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        raise SystemExit(f"{what}: file is not readable") from None
    if not value:
        raise SystemExit(f"{what}: file is empty")
    return value


__all__ = ["AllowedDomainError", "domain_of", "parse_allowed_domains", "read_secret_file"]
