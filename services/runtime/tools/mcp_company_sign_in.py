"""A run step refused because the person's sign-in ran out waits for a new one (#3310).

Harness component (rules.md §0): **Governance** (a refusal only a person can clear becomes the
EXISTING resolvable ``awaiting_login`` wait, never a failed run) over **Security** (the wait
names that person; only their own new sign-in clears it).

``token_strategy="user"`` forwards the runner's bearer; aegis reads the company token Keycloak
stored at that person's login, which lives some hours. Once it is gone the hub says so with the
FINAL ``sso_relogin`` (:func:`~.mcp_requester_identity.stale_sign_in_refusal`). That stays the
answer of every door that cannot wait (a chat read, an approval preview, a slot choice). A run
CAN wait, so the one activity that calls tools for a run turns it into
:class:`~.mcp_person_session.PersonSessionExpired` with the ``broker_token`` cause, the same wait
``approver_sso`` and ``item_actor_sso`` already use (#3070). The ledger row keeps
``sso_relogin``. A confirmed chat tool plan is such a run too.

The bearer itself dies sooner (Keycloak's access token): the gateway answers 401 and the hub
marks that it was the person's (``person_bearer_refused``). Same wait, ``bearer`` cause.

Not turned into a wait:

* a step whose ``for_each`` declares ``on_item_error = "continue"``: its workflow reads the
  reason per item and concludes on it, so stopping the run would take that answer away;
* a call with no run, or no person to wait for.
"""
from __future__ import annotations

import logging
from typing import Any

from .mcp_client_hub import McpCallError
from .mcp_person_session import BEARER_CAUSE, BROKER_TOKEN_CAUSE, PersonSessionExpired
from .mcp_requester_identity import REASON_SSO_RELOGIN

logger = logging.getLogger("agentos.runtime.tools.mcp_company_sign_in")


def wait_message(person: str) -> str:
    """What the person reads on the run and in their inbox."""
    return (f"Phiên đăng nhập công ty của {person} không còn dùng được. Đăng xuất Cowork rồi "
            "đăng nhập lại bằng tài khoản công ty của đúng chuỗi, hoặc đăng nhập lại Portal. Quy "
            "trình tự chạy tiếp từ bước này. Đăng nhập lại mà vẫn dừng ở đây thì báo quản trị "
            "hệ thống.")


def _reads_item_errors(conn: Any, run_id: str, step_id: str | None) -> bool:
    """The step's ``for_each`` keeps going past a failed item (``<id>[i]`` is item ``i``)."""
    from .mcp_external_call import run_definition

    definition, _ = run_definition(conn, run_id)
    base = str(step_id or "").split("[", 1)[0]
    for step in definition.get("steps") or []:
        if isinstance(step, dict) and str(step.get("id")) == base:
            loop = step.get("for_each")
            return isinstance(loop, dict) and loop.get("on_item_error") == "continue"
    return False


def as_sign_in_wait(exc: McpCallError, conn: Any, *, person: str | None, run_id: str | None,
                    step_id: str | None) -> McpCallError:
    """``exc`` unchanged, or the wait it becomes (module rules)."""
    stale_bearer = getattr(exc, "person_bearer_refused", False)
    if not (stale_bearer or getattr(exc, "reason", "") == REASON_SSO_RELOGIN):
        return exc
    if not run_id or not person:
        return exc
    if _reads_item_errors(conn, str(run_id), step_id):
        return exc
    logger.info("run %s step %s waits for a new company sign-in", run_id, step_id)
    return PersonSessionExpired(person, message=wait_message(person),
                                cause=BEARER_CAUSE if stale_bearer else BROKER_TOKEN_CAUSE)


async def park_person_wait(exc: McpCallError, store: Any, conn: Any, person: str | None, *,
                           run_id: str | None, tenant_id: str, step_id: str | None,
                           worker_id: str | None) -> McpCallError | None:
    """:func:`~.mcp_person_pat.park_if_person_wait`, with the company sign-in wait first."""
    from .mcp_person_pat import park_if_person_wait

    return await park_if_person_wait(
        as_sign_in_wait(exc, conn, person=person, run_id=run_id, step_id=step_id), store,
        run_id=run_id, tenant_id=tenant_id, step_id=step_id, worker_id=worker_id)


__all__ = ["as_sign_in_wait", "park_person_wait", "wait_message"]
