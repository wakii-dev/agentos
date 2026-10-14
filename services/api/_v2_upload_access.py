"""Portal-v2 ownership gate for object keys supplied to a workflow run."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from .auth import Principal, tenant_of


def _get_store():
    from .app import get_store

    return get_store()


def register_upload(key: str, principal: Principal) -> None:
    store = _get_store()
    with store._conn() as conn:
        store._exec(
            conn,
            "INSERT INTO v2_upload_objects (object_key, tenant_id, owner_username) "
            "VALUES (?, ?, ?) ON CONFLICT (object_key) DO NOTHING",
            (key, tenant_of(principal), principal.username),
        )


def require_owned_uploads(inputs: dict[str, Any], declarations: list[dict],
                          principal: Principal) -> None:
    """Authorize every supplied file key against the durable upload registry."""
    names = {
        item.get("name") for item in declarations if isinstance(item, dict)
        and (item.get("source") == "upload"
             or str(item.get("type") or "").lower() in {"file", "file[]"})
    }
    keys: set[str] = set()
    for name in names:
        if name not in inputs:
            continue
        value = inputs[name]
        refs = value if isinstance(value, list) else [value]
        if not refs or any(not isinstance(ref, str) or not ref for ref in refs):
            raise HTTPException(422, "Invalid uploaded file input")
        keys.update(refs)
    if not keys:
        return

    store = _get_store()
    with store._conn() as conn:
        rows = store._fetchall(
            conn,
            "SELECT object_key FROM v2_upload_objects WHERE object_key = ANY(?) "
            "AND tenant_id = ? AND owner_username = ?",
            (list(keys), tenant_of(principal), principal.username),
        )
    owned = {row["object_key"] for row in rows}
    if owned != keys:
        raise HTTPException(403, "Uploaded file does not belong to this user")
