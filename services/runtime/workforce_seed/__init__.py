"""Workforce packs — install a digital worker + its process + its tools from DATA.

A "pack" is one JSON document describing a team the platform can run: the digital
worker, the MCP servers and tools it may use, any manager-directory rows, and the
published process definition. :func:`seed_worker_pack` installs it.

The loader is GENERIC by rule, not by politeness: rules.md §3.2 forbids production
code named after a use case, so there is no ``seed_leave_request()`` and never will
be. Adding a second process is a new file under ``packs/`` and zero code changes —
which is also the test that the loader really is generic.
"""
from __future__ import annotations

from .loader import (
    PackValidationError,
    available_packs,
    definition_hash,
    load_pack,
    pack_path,
    seed_worker_pack,
)

__all__ = [
    "PackValidationError",
    "available_packs",
    "definition_hash",
    "load_pack",
    "pack_path",
    "seed_worker_pack",
]
