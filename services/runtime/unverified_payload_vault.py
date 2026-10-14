"""Opaque-key adapter for ER-3 protected payloads using the canonical SessionVault."""
from __future__ import annotations

import json
from typing import Any, Mapping


def protect_payload(vault: Any, payload: Mapping[str, Any]) -> bytes:
    """Encrypt canonical JSON in memory for an atomic caller-owned DB transaction."""
    blob = json.dumps(dict(payload), sort_keys=True, separators=(",", ":")).encode()
    return vault.encrypt_bytes(blob)


def reveal_payload(vault: Any, ciphertext: bytes) -> dict[str, Any]:
    """Decrypt a protected DB value through the canonical vault codec."""
    blob = vault.decrypt_bytes(ciphertext)
    value = json.loads(blob.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("protected payload must be an object")
    return value


__all__ = ["protect_payload", "reveal_payload"]
