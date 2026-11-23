"""The payload an approval row carries — including WHO the manager is.

Routing an approval is done by ROLE (``approvals.approver_role``), which is what
makes a cover-for-your-boss case work. But a human reading the request — and an
auditor reading it a year later — needs the PERSON: "nhờ ai duyệt, và vì sao em
nghĩ là người đó". That is the ``manager`` member written here, a
:class:`~services.runtime.directory.manager_lookup.ManagerRef` with its own
``source`` (``keycloak`` | ``hrm`` | ``user_override``) so the attribution is
never a guess presented as fact.

Fail-SOFT by design: an approval must not fail to exist because the directory is
unreachable — the request still routes by role, the payload simply carries no
``manager`` and the warning says why. (Contrast with ROUTING a message to a
person, where ``ManagerNotFound`` must stop the flow and ask — plan §2.7.)
"""
from __future__ import annotations

import dataclasses
import logging
from typing import Any

logger = logging.getLogger("agentos.runtime.directory.approval_payload")


async def approval_payload(
    store: Any, run_id: str, payload: dict | None, *, summary: str,
    step_id: str | None = None, step: dict | None = None,
) -> dict[str, Any]:
    """The approval payload: the step's own data + ``summary`` + ``manager`` + the
    ticket card (``title`` / ``ticket_view``; fail-soft, see ``approval_ticket``)."""
    base = await _with_manager(store, run_id, payload, summary=summary)
    from ..approval_ticket import enrich_card  # never raises

    return await enrich_card(store, run_id, base, step=step, step_id=step_id)


async def _with_manager(
    store: Any, run_id: str, payload: dict | None, *, summary: str,
) -> dict[str, Any]:
    base = dict(payload or {})
    base.setdefault("summary", summary)
    if "manager" in base:
        return base  # a caller that already attributed wins (never overwritten)
    try:
        run = store.get_run(run_id) or {}
        inputs = run.get("inputs_json") or run.get("inputs") or {}
        tenant_id = str(run.get("tenant_id") or inputs.get("chain") or "")
        username = str(run.get("initiator") or inputs.get("initiator") or "")
        if not tenant_id or not username:
            return base
        from .manager_lookup import ManagerNotFound, resolve_manager

        with store._conn() as conn:
            try:
                manager = await resolve_manager(
                    conn, tenant_id=tenant_id, username=username)
            except ManagerNotFound as exc:
                logger.info("approval %s: no manager for %s (%s)",
                            run_id, username, exc)
                return base
        base["manager"] = dataclasses.asdict(manager)
    except Exception as exc:  # noqa: BLE001 - attribution must never block approval
        logger.warning("approval %s: manager attribution failed: %s", run_id, exc)
    return base


__all__ = ["approval_payload"]
