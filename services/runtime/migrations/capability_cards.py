"""Migration stub for `capability_cards` (digital-worker-factory Stage 0B/0C/R1).

Pre-registered by the orchestrator so parallel slices never edit
``migrations/__init__.py`` at the same time; the owning slice replaces this body
with its idempotent DDL.
"""
from __future__ import annotations


def apply_postgres(conn) -> None:
    """No-op until the owning slice lands its DDL."""
    return None
