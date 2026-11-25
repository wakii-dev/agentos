"""``runner_pat`` on a run nobody started by hand — spec runner-pat-unattended (#2473).

Harness component (rules.md G0): **Security** (WHOSE credential an unattended call presents)
+ **Governance** (only a PAT whose consent lets a digital worker use it on the person's behalf).

A run minted by a trigger (``ticket_poll``), a ``handoff``, a schedule or the system acts for a
person (``_on_behalf_of``: the worker owner, the schedule creator…) but nobody is signed in, so
there is no live Portal bearer of that person to present. Same posture as the auto-approve
branch of ``approver_pat`` and as ``item_actor_pat``: the person's OWN PAT still scopes the
call, the gateway hop carries the platform service JWT. A PAT registered under the
personal-only consent (TD-2089: "only while I run or approve it myself") is never used here —
the step waits on the person to register one (resolvable), it never borrows anyone else's.
"""
from __future__ import annotations

from typing import Any

from ..run_owner import is_person_initiator


def unattended_runner(conn: Any, policy: Any, usage: dict[str, Any]) -> bool:
    """``True`` when ``policy`` is ``runner_pat`` and the run (``runs.initiator``, read from
    the DB — never from step inputs) was not started by a person. An unknown run keeps the
    attended path (a signed-in person's session is required): fail-closed, never widened."""
    from .mcp_person_pat import RUNNER_PAT

    run_id = str(usage.get("run_id") or "").strip()
    if policy.token_strategy != RUNNER_PAT or not run_id:
        return False
    with conn.cursor() as cur:
        cur.execute("SELECT initiator FROM runs WHERE run_id = %s", (run_id,))
        row = cur.fetchone()
    return row is not None and not is_person_initiator(dict(row))


def refuse_personal_only(conn: Any, policy: Any, *, person: str, system: str,
                         cred: dict) -> None:
    """Raise :class:`PersonPatMissing` when ``cred`` was registered under the personal-only
    consent — it may not be used on an unattended run (R-2)."""
    from .mcp_credentials import PERSONAL_PAT_CONSENT_VERSION
    from .mcp_person_pat import PersonPatMissing, missing_message, system_label

    with conn.cursor() as cur:
        cur.execute("SELECT consent_text_version FROM mcp_credentials WHERE id = %s",
                    (cred["id"],))
        row = cur.fetchone()
    if row is not None and dict(row).get("consent_text_version") != PERSONAL_PAT_CONSENT_VERSION:
        return
    label = system_label(conn, tenant_id=policy.tenant_id, system=system)
    raise PersonPatMissing(
        missing_message(person, label) + " PAT chỉ dùng cá nhân không dùng được cho lượt "
        "chạy tự động.", person=person, system=system, label=label)


__all__ = ["refuse_personal_only", "unattended_runner"]
