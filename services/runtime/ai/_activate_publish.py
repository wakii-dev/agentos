"""Publish step of teach activation — degrade-to-resolvable (GitLab #1585, G0 inv. 4).

Harness components: **Governance** (the pre-publish gates of ``workflow_versions.
set_published`` decide) + **Orchestration** (what survives a refusal).

Activation CREATES the workflow row and publishes it in one transaction. A refusal whose
resolution is an action ON that row (``published.is_row_resolvable`` — e.g. the owner binds
a connection to the workflow's MCP usages, keyed by ``workflow_id``) must not roll the row
back: there would be nothing left to bind against and re-activating would refuse forever.
So only the publish ATTEMPT is undone (savepoint); the row stays ``tested`` with its version,
the caller turns its schedule off, commits, and re-raises the refusal carrying
``workflow_id``. Any other refusal propagates untouched (the whole activation rolls back).
"""
from __future__ import annotations

from typing import Any

from services.runtime.workflow_versions import PublishRefused, is_row_resolvable, set_published

_SAVEPOINT = "teach_activation_publish"


def publish_or_hold(conn: Any, workflow_id: str, *, tenant_id: str | None, published_at: Any,
                    actor: str) -> PublishRefused | None:
    """Publish ``workflow_id`` inside the caller's transaction. ``None`` = published; a
    row-resolvable refusal is RETURNED (publish attempt undone, row kept ``tested``)."""
    cur = conn.cursor()
    cur.execute(f"SAVEPOINT {_SAVEPOINT}")
    try:
        set_published(cur, workflow_id, tenant_id=tenant_id, published_at=published_at,
                      actor=actor, source="teach_activation")
    except PublishRefused as exc:
        if not is_row_resolvable(exc):
            raise
        cur.execute(f"ROLLBACK TO SAVEPOINT {_SAVEPOINT}")
        exc.workflow_id = workflow_id
        return exc
    cur.execute(f"RELEASE SAVEPOINT {_SAVEPOINT}")
    return None


__all__ = ["publish_or_hold"]
