"""In-pod half of the `cross_tenant_staff` E2E lane (spec cross-tenant-staff E-4 / E-5).

Runs INSIDE the ``agentos-worker`` pod (``python -c <this file> <phase>``, request JSON on
stdin, one ``E2E-RESULT <json>`` line on stdout) so each check goes through the code a run
step really executes there — the real directory (Keycloak admin client of the worker), the
real grant table, the real vault — with no workflow to drive. Same shape as
``external_e2e_inpod.py``. It never prints a token or a PAT: only ids, states, sentences.

Phases (``argv[1]``):
  probe     the cross-tenant-staff modules import + the grant state of given people
  home_pat  ``item_actor_identity`` (step ``item_actor_pat``) for a person whose grant for the
            run tenant was revoked → the refusal it raises (E2E-4)
  deny      a person with no grant named as approver (``resolve_assignee``) and as the
            per-item Monitor whose PAT / session is missing (``park_if_person_wait``) on a
            run of another tenant → the refusal, and whether a wait was parked (E2E-5)
  lead_list for each lead role of ``person``'s departments, whether ``department_people``
            (the list behind "Nhân sự của phòng") of ``home`` lists the person — used
            when the lane has no lead account of that department (E2E-7)
"""
import asyncio
import json
import sys
from types import SimpleNamespace

REQ = json.loads(sys.stdin.read() or "{}")
PHASE = sys.argv[1]


def out(doc):
    print("E2E-RESULT " + json.dumps(doc, ensure_ascii=False, default=str))


def _store():
    from services.runtime.store import Store

    return Store()


def _refusal(exc):
    return {"raised": True, "type": type(exc).__name__, "final": bool(getattr(exc, "final", False)),
            "message": str(exc)}


def probe():
    from services.runtime.workers import cross_tenant_staff as xts

    states = {}
    with _store()._conn() as conn:  # noqa: SLF001 - runtime store boundary
        for person in REQ.get("people") or []:
            found = xts.access(conn, person_sub=person, target_tenant=REQ["target"])
            states[person] = found.state
    out({"ok": True, "states": states})


def home_pat():
    from services.runtime.session_vault import SessionVault
    from services.runtime.tools.mcp_credentials import AUTO_COMMENT_CONSENT_VERSION
    from services.runtime.tools.mcp_person_pat import (
        ITEM_ACTOR_PAT, ITEM_ACTOR_SUB_KEY, item_actor_identity, person_credential, system_of,
    )

    target, person, server = REQ["target"], REQ["person"], REQ["server_key"]
    policy = SimpleNamespace(tenant_id=target, server_key=server, tool_name="e2e_probe",
                             token_strategy=ITEM_ACTOR_PAT)
    usage = {"run_id": REQ["run_id"], "usage_id": "e2e_xts_step", ITEM_ACTOR_SUB_KEY: person}
    with _store()._conn() as conn:  # noqa: SLF001 - runtime store boundary
        system = system_of(conn, tenant_id=target, server_key=server)
        own = person_credential(conn, tenant_id=target, person=person, server_key=server,
                                system=system, consent_text_version=AUTO_COMMENT_CONSENT_VERSION)
        try:
            identity = item_actor_identity(policy, vault=SessionVault(), worker_id=None,
                                           conn=conn, usage=usage)
        except Exception as exc:  # noqa: BLE001 - the refusal IS the result
            out({**_refusal(exc), "own_run_tenant_pat": own is not None})
            return
    out({"raised": False, "own_run_tenant_pat": own is not None, "sub": identity.sub})


async def _park(exc, store, *, run_id, tenant_id):
    from services.runtime.tools.mcp_person_pat import park_if_person_wait

    try:
        refusal = await park_if_person_wait(exc, store, run_id=run_id, tenant_id=tenant_id,
                                            step_id="e2e_xts_step", worker_id=None)
    except Exception as raised:  # noqa: BLE001 - a raise here means a wait WAS parked
        return {"parked": True, **_refusal(raised)}
    if refusal is None:
        return {"parked": False, "raised": False, "type": None, "final": False, "message": ""}
    return {"parked": False, **_refusal(refusal)}


def deny():
    from services.runtime.approval_assignee import ApproverMissing, _works_in, resolve_assignee
    from services.runtime.tools.mcp_person_pat import PersonPatMissing
    from services.runtime.tools.mcp_person_session import PersonSessionExpired

    store, target, person = _store(), REQ["target"], REQ["person"]
    result = {}
    try:
        who = resolve_assignee(run_tenant=target, role=None,
                               spec={"expr": "e2e.monitor", "value": person},
                               works_in=lambda sub, t: _works_in(store, sub, t))
        result["approver"] = {"raised": False, "assigned": who}
    except ApproverMissing as exc:
        result["approver"] = _refusal(exc)
    pat = PersonPatMissing(f"{person} chưa có PAT (E2E)", person=person, system="jira",
                           label="Jira")
    result["monitor_pat"] = asyncio.run(_park(pat, store, run_id=REQ["run_id"], tenant_id=target))
    session = PersonSessionExpired(person, item_actor=True)
    result["monitor_session"] = asyncio.run(
        _park(session, store, run_id=REQ["run_id"], tenant_id=target))
    out(result)


def lead_list():
    from services.api._admin_users_roles import read_app_roles, resolve_namespaces
    from services.api._people_directory import department_people
    from services.api._people_permissions import LEAD_ROLES
    from services.runtime.keycloak_client import find_enabled_user, get_keycloak_admin_client

    person, home = REQ["person"], REQ["home"]
    client = get_keycloak_admin_client()
    user = find_enabled_user(person)
    roles = read_app_roles(client, user["id"], resolve_namespaces(client)) if user else []
    depts = {r.split(".", 1)[0] for r in roles}
    leads = [r for r in LEAD_ROLES if r.split(".", 1)[0] in depts]
    seen = {}
    for role in leads:
        lead = SimpleNamespace(roles=[role], is_admin=False, username=f"e2e.probe.{role}")
        seen[role] = any(p["username"] == person for p in department_people(lead, home=home))
    out({"roles": roles, "leads": leads, "seen": seen})


{"probe": probe, "home_pat": home_pat, "deny": deny, "lead_list": lead_list}[PHASE]()
