"""Schema Registry — versioned Pydantic models for worker I/O contracts.

SCHEMA_REGISTRY maps ref strings (e.g. 'tax.transform_cqt.input.v1') to
Pydantic BaseModel classes. The @schema decorator auto-registers on import.
"""
from __future__ import annotations

import importlib
import re

from pydantic import BaseModel

_REF_PATTERN = re.compile(r"^[a-z_]+\.[a-z_]+\.(input|output)\.v\d+$")

SCHEMA_REGISTRY: dict[str, type[BaseModel]] = {}
_loaded = False


def schema(ref: str):
    """Decorator that registers a BaseModel class in SCHEMA_REGISTRY."""
    if not _REF_PATTERN.match(ref):
        raise ValueError(
            f"Invalid schema ref '{ref}'. "
            f"Expected format: <domain>.<name>.<direction>.v<n>"
        )

    def _decorator(cls: type[BaseModel]) -> type[BaseModel]:
        SCHEMA_REGISTRY[ref] = cls
        return cls

    return _decorator


def resolve(ref: str) -> type[BaseModel]:
    """Resolve a schema ref to its BaseModel class."""
    _ensure_loaded()
    if ref not in SCHEMA_REGISTRY:
        raise KeyError(f"Schema ref '{ref}' not found in registry")
    return SCHEMA_REGISTRY[ref]


def _ensure_loaded() -> None:
    """Trigger import of seed schema packages on first access."""
    global _loaded
    if _loaded:
        return
    _loaded = True
    try:
        importlib.import_module("services.runtime.schemas.tax")
    except ImportError:
        pass
