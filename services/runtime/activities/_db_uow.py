"""Generic transaction ownership for database-backed activities.

Production activities normally own a short transaction through ``store._conn``.
An in-process trial may instead inject one rollback-only unit of work into the
activity context so several activities can observe the same uncommitted rows.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator

from ..tenant_stamp import inherited_tenant_params, inherited_tenant_sql


@dataclass(frozen=True)
class ActivityUnitOfWork:
    connection: Any
    rollback_only: bool = True


@contextmanager
def activity_connection(ctx: dict, store: Any) -> Iterator[Any]:
    """Yield the injected shared connection, or an activity-owned connection."""
    uow = ctx.get("activity_uow")
    if uow is not None:
        if not isinstance(uow, ActivityUnitOfWork):
            raise TypeError("ctx.activity_uow must be an ActivityUnitOfWork")
        yield uow.connection
        return
    with store._conn() as connection:
        yield connection


@contextmanager
def transaction_sandbox(store: Any) -> Iterator[ActivityUnitOfWork]:
    """Open a shared transaction and unconditionally roll it back on exit."""
    with store._conn() as connection:
        uow = ActivityUnitOfWork(connection=connection, rollback_only=True)
        try:
            yield uow
        finally:
            connection.rollback()


def activity_audit(ctx: dict, store: Any, *, connection: Any | None = None, **event: Any) -> None:
    """Write business audit inside a shared trial transaction when present."""
    uow = ctx.get("activity_uow")
    if connection is None and uow is None:
        store.audit(**event)
        return
    if connection is None and not isinstance(uow, ActivityUnitOfWork):
        raise TypeError("ctx.activity_uow must be an ActivityUnitOfWork")
    audit_connection = connection if connection is not None else uow.connection
    store._exec(
        audit_connection,
        "INSERT INTO audit_events "
        "(run_id, actor, event_type, payload_json, created_at, tenant_id) "
        # Same tenant rule as ``Store.audit`` (TD-1207): explicit → run's → head office.
        f"VALUES (%s,%s,%s,%s,%s,{inherited_tenant_sql('runs', 'run_id')})",
        (
            event.get("run_id"), event.get("actor"), event["event_type"],
            store._json(event.get("payload") or {}), store._now(),
            *inherited_tenant_params(event.get("tenant_id"), event.get("run_id")),
        ),
    )


__all__ = [
    "ActivityUnitOfWork", "activity_audit", "activity_connection",
    "transaction_sandbox",
]
