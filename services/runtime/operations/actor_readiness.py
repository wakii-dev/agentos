"""``actor_readiness`` operation — split stale tickets by whether their per-item actor can
comment unattended (spec ams-w1-03-monitor-pat-auto R-5).

Context/Validation step (rules §0): BEFORE the per-item ``item_actor_pat`` comment, decide
for each row whether the acting person (e.g. the ticket's Monitor, named by ``actor_field``)
holds a live PAT carrying the auto-comment consent. It attaches, per row:

- ``actor_sub``       — the acting person's sub read from ``actor_field`` (``monitor_name``);
- ``auto_ready``      — ``True`` iff that person can be attributed an unattended comment
                        (``mcp_person_pat.actor_can_comment`` — THE one reading, shared with
                        the run-time credential read so the split and the call never disagree);
- ``fallback_reason`` — ``""`` when ready, else WHY it must go to human approval
                        (``no_actor`` | ``actor_not_ready``), for the approval card (R-5, OQ-3).

This op reads the credential store (``ctx.extra['store']``) — an I/O Context step, not a
pure transform — the same way ``extract``/``report`` read their stores. Generic: the server
and the actor field are params; nothing here names W1-03 or "monitor". Fail-closed: no store,
no server, or a non-DataFrame input raises (:class:`OperationError`).
"""

from __future__ import annotations

import pandas as pd

from .base import OpContext, OperationError, register

KIND = "actor_readiness"

NO_ACTOR = "no_actor"          # the row names no acting person (e.g. ticket without Monitor)
ACTOR_NOT_READY = "actor_not_ready"  # named, but no live consented PAT (not a user / no PAT / no consent)


@register(KIND)
async def execute(params: dict, data, ctx: OpContext) -> pd.DataFrame:
    if not isinstance(data, pd.DataFrame):
        raise OperationError(
            f"{KIND} expects a DataFrame, got {type(data).__name__}", kind=KIND)
    actor_field = str(params.get("actor_field") or "").strip()
    if not actor_field:
        raise OperationError(f"{KIND} requires 'actor_field' (the column naming the acting "
                             "person's username)", kind=KIND)
    server_key = str(params.get("server_key") or "").strip()
    if not server_key:
        raise OperationError(f"{KIND} requires 'server_key' (the MCP server the comment "
                             "writes through)", kind=KIND)
    extra = ctx.extra or {}
    store = extra.get("store")
    tenant_id = str(extra.get("tenant_id") or extra.get("tenant_of") or "").strip()
    if store is None or not tenant_id:
        raise OperationError(f"{KIND} needs the credential store and tenant to check PAT "
                             "readiness", kind=KIND)
    if data.empty:
        return data.assign(actor_sub="", auto_ready=False, fallback_reason="")

    from services.runtime.tools.mcp_person_pat import actor_can_comment

    rows: list[dict] = []
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary, read-only here
        for record in data.to_dict(orient="records"):
            actor = _clean(record.get(actor_field))
            if not actor:
                reason, ready = NO_ACTOR, False
            elif actor_can_comment(conn, tenant_id=tenant_id, person=actor,
                                   server_key=server_key):
                reason, ready = "", True
            else:
                reason, ready = ACTOR_NOT_READY, False
            rows.append({**record, "actor_sub": actor or "", "auto_ready": ready,
                         "fallback_reason": reason})
    return pd.DataFrame(rows)


def _clean(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and pd.isna(value):
        return ""
    return str(value).strip()


__all__ = ["KIND", "NO_ACTOR", "ACTOR_NOT_READY", "execute"]
