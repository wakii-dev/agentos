"""Idempotency key management for worker invocations.

Keys are SHA-256 hashes of (run_id, task_id, action, entity_type, entity_id).
Operations persist to the idempotency_keys table via Store dialect dispatch.
"""
from __future__ import annotations

import hashlib
from typing import Any

from services.runtime.workers.db import as_dict
from services.runtime.store import Store


def compute_key(
    run_id: str,
    task_id: str,
    action: str,
    entity_type: str | None = None,
    entity_id: str | None = None,
) -> str:
    """Deterministic SHA-256 key from invocation + entity coordinates."""
    parts = f"{run_id}:{task_id}:{action}"
    if entity_type:
        parts += f":{entity_type}"
    if entity_id:
        parts += f":{entity_id}"
    return hashlib.sha256(parts.encode()).hexdigest()


def register_pending(key: str, invocation_id: str, *, store: Store) -> None:
    """Insert a pending idempotency key row."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO idempotency_keys (key, invocation_id, status) "
            "VALUES (?, ?, 'pending') "
            "ON CONFLICT (key) DO UPDATE SET invocation_id=?, status='pending'",
            (key, invocation_id, invocation_id),
        )


def mark_succeeded(key: str, result_hash: str, *, store: Store) -> None:
    """Mark key as succeeded with result hash."""
    with store._conn() as c:
        store._exec(
            c,
            "UPDATE idempotency_keys SET status='succeeded', result_hash=? WHERE key=?",
            (result_hash, key),
        )


def mark_failed(key: str, *, store: Store) -> None:
    """Mark key as failed."""
    with store._conn() as c:
        store._exec(
            c,
            "UPDATE idempotency_keys SET status='failed' WHERE key=?",
            (key,),
        )


def check_existing(key: str, *, store: Store) -> dict[str, Any] | None:
    """Check if key exists. Returns row dict or None."""
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT * FROM idempotency_keys WHERE key=?", (key,)
        )
    if row is None:
        return None
    return as_dict(row)
