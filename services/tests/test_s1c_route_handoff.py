"""Stage S1c-route — cross-worker handoff (W1 G-4 / W3 I-2, ADR-0093).

Failing pilot case: W1-01's hand-off step allows the use-case workflows of W3/W6/W7
(``wf_ams_inc_01_1``, ``wf_ams_sr_09_1``, ``wf_ams_sr_07_1`` …). Lint refused them (only
the pack's own workflows), and at run time the canonical id named no row — an HO-shared
pack installs ``<id>.<tenant>`` and ``instance_view`` re-points only its OWN ids. Fix:

* lint accepts a workflow of any known worker pack sharing a tenant with the caller (S1d:
  a per-workflow tenant scope may leave a caller tenant without it — refused there);
* ``activities.handoff.tenant_instance`` resolves an allowed canonical id to the CALLER
  tenant's instance (the row whose ``_pack_ref`` is that workflow) — never another
  tenant's — before the unchanged loop/depth, permission and readiness checks;
* the in-process executor now sends the SAME payload as the Temporal body
  (``triggers.workflows.handoff_payload``): before, it dropped ``allowed_targets`` and the
  target binding, so the dev engine skipped the allowlist entirely.
"""
from __future__ import annotations

import asyncio
import copy
import json
import sys

import pytest

from services.tests._dwf_wire_support import (  # noqa: F401 — fixtures
    store, temporal,
)
from services.tests.test_s1c_route_support import (
    ROOT, definition, install, make_runnable, pack, runs,
)

#: The W3 / W6 pilots are Long Châu use cases (template Project, S1d G-c); W1 runs in both.
TENANT = "long_chau"
#: in the sync manifest order: W7 before W6 (#2954 AD-20 — SR-09.1 binds W7's ams_data_export_words /
#: ams_title_rank BY NAME at install)
PACKS = ("ams-w1-ticket-coordination", "ams-w3-finance-reconciliation",
         "ams-w7-data-export", "ams-w6-access-config-admin")
#: One target per other worker → (its pack, what W1's extraction found on the ticket,
#: the inputs the target must receive). W1-01's INSTALLED hand-off maps the ticket +
#: extraction onto the dispatcher contract (S1d) — synthetic values.
TARGETS = {
    "wf_ams_inc_01_1": ("ams-w3-finance-reconciliation",
                        {"order_code": "SO-0001", "payment_method": "COD"},
                        {"issue_key": "TADS-1", "order_code": "SO-0001",
                         "payment_method": "COD", "project_key": "VADS"}),
    "wf_ams_sr_09_1": ("ams-w6-access-config-admin",
                       {"target_user": "user.demo", "requested_role": "viewer",
                        "requested_scope": "store"},
                       {"issue_key": "TADS-1", "username": "user.demo", "role": "viewer",
                        "scope": "store"}),
    # #2613 (spec ams-sr-data-export R-2): W7's Long Châu instance — SR-06.1 is FPT Shop only now.
    # The 2.0.0 envelope: W1-01 still hands the four 1.1.7 inputs over (declared, handoff_carried).
    "wf_ams_sr_07_1": ("ams-w7-data-export",
                       {"export_purpose": "doi soat", "export_period": "2026-09",
                        "requester_email": "requester@example.test"},
                       {"issue_key": "TADS-1", "attachment_id": "att-1", "period": "2026-09",
                        "export_purpose": "doi soat",
                        "requester_email": "requester@example.test"}),
}
PARENT = "wf_s1c_route_parent"


# ── offline: lint ────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def lint():
    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_lint_context import build_context
    from pack_lint import lint_pack

    ctx = build_context()
    return lambda doc, c=ctx: [f for f in lint_pack(doc, c) if f.check == "handoff"]


def _handoff_step(doc: dict) -> dict:
    wf = next(w for w in doc["workflows"] if w["id"] == "wf_ams_w1_01")
    return next(s for s in wf["definition"]["steps"]
                if "allowed_targets" in (s.get("params") or {}))


def test_w1_cross_worker_targets_pass_lint(lint):
    assert lint(pack(PACKS[0])) == []


def test_an_unknown_target_is_still_a_lint_finding(lint):
    doc = pack(PACKS[0])
    _handoff_step(doc)["params"]["allowed_targets"].append("wf_does_not_exist")
    found = lint(doc)
    assert len(found) == 1 and "wf_does_not_exist" in found[0].message


def test_a_target_installed_in_no_tenant_of_the_caller_is_a_lint_finding(lint):
    """A per-workflow tenant scope (S1d G-c) may leave one caller tenant without a target
    (refused there at run time, never routed elsewhere); a target in NO caller tenant
    could never run and is a finding."""
    import dataclasses

    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_lint_context import build_context

    ctx = build_context()
    narrowed = dataclasses.replace(ctx, workflows={**ctx.workflows,
                                                   "wf_ams_sr_09_1": frozenset({"other"})})
    found = lint(pack(PACKS[0]), narrowed)
    assert len(found) == 1 and "installed in no tenant" in found[0].message


# ── PG: the in-process executor runs W1's hand-off to W3 / W6 / W7 ───────────


@pytest.fixture
def db(store, monkeypatch):  # noqa: F811
    from services.runtime import store as store_mod

    monkeypatch.setattr(store_mod, "Store", lambda: store)
    # Operator config (#2613): W7 reads template / confirm pictures on the vision tier; publish
    # refuses a personal-data workflow whose model step is not on a self-hosted endpoint.
    monkeypatch.setenv("LLM_PROVIDER_VISION", "openai_compat")
    monkeypatch.setenv("LLM_BASE_URL_VISION", "http://vision.test/v1")
    install(store, PACKS)
    return store


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


@pytest.fixture
def started(monkeypatch):
    """The child start is recorded + ledger-marked, not executed: what is under test is
    which run the hand-off mints; the pilot's own steps are their slices' goldens."""
    from services.runtime import executor_handoff
    from services.runtime.triggers.spawn import mark_dispatched

    seen: list[str] = []

    def fake(executor, spawned):
        seen.append(str(spawned["workflow_id"]))
        mark_dispatched(executor.store, [str(spawned["spawn_key"])])

    monkeypatch.setattr(executor_handoff, "_start_child", fake)
    return seen


def _parent(db) -> dict:
    """The W1-01 hand-off step AS INSTALLED for the tenant (compiled: allowlist, target
    binding AND the dispatcher input mapping from the instance definition)."""
    stored = definition(db, f"wf_ams_w1_01.{TENANT}")
    step = copy.deepcopy(next(s for s in stored["steps"] if s.get("type") == "handoff"))
    step.pop("guard", None)
    step.pop("degrade_when_skipped", None)
    step.pop("depends_on", None)
    body = {"id": PARENT, "name": PARENT, "version": "1", "steps": [step]}
    with db._conn() as conn:
        db._exec(conn, "INSERT INTO workflows (id, tenant_id, name, status, worker_id, "
                       "created_by, definition_json) VALUES (%s,%s,%s,'published',%s,%s,"
                       "%s::jsonb) ON CONFLICT (id) DO NOTHING",
                 (PARENT, TENANT, PARENT, f"wk_ams_w1.{TENANT}", "seed", json.dumps(body)))
    return body


def _upstream(db, *, use_case: str, found: dict) -> dict:
    """W1-01's upstream results AS THE INSTALLED STEPS NAME THEM (by role, #1604 — never a
    positional id): the issue read (aegis contract: flat ``issuetype`` + ``attachments``),
    the extraction (``found``), the project key derived from the ticket key, and the route
    lookup (use case → ``use_case`` id)."""
    from services.tests.test_s1c_data_support import step_id

    steps = definition(db, f"wf_ams_w1_01.{TENANT}")["steps"]
    out = {
        step_id(steps, "jira_get_issue"): {"key": "TADS-1", "issuetype": "Incident",
                                           "summary": "Ticket mẫu",
                                           "attachments": [{"id": "att-1"}]},
        step_id(steps, "detect"): {"extraction": {"data": found}},
        step_id(steps, "project_key"): {"rows_derived": [{"project_key": "VADS"}]},
        step_id(steps, "route"): {"rows_mapped": [{"workflow_id": use_case}]}}
    # The shipped dispatcher now consumes the confirmation-data derive step.
    confirm = next((s for s in steps if s.get("id") == "s08m_confirm_data"), None)
    if confirm:
        out[confirm["id"]] = {"rows_derived": [{"confirmed": 0}]}
    return out


def _run(db, tmp_path, body: dict, *, use_case: str, subject: str, found: dict) -> dict:
    """W1-01's upstream results as the hand-off reads them: the ticket + :func:`_upstream`."""
    from services.runtime import parse_workflow
    from services.runtime.executor import Executor

    async def go() -> str:
        return await Executor(db, tmp_path).run_sync(parse_workflow(body), {
            "chain": TENANT, "_on_behalf_of": subject, "ticket": {"key": "TADS-1"},
            **_upstream(db, use_case=use_case, found=found)},
            initiator=subject)

    return db.get_run(asyncio.run(go()))


def _owner(pack_id: str) -> str:
    return pack(pack_id)["worker"]["owner_sub"]


def _runnable(db, vault, *, pack_id: str, workflow_id: str, tenant: str, owner: str) -> None:
    """``make_runnable``, but a usage on a ``token_strategy: user`` server (W7's Inside title
    reads run on the Monitor's own SSO, #2613) gets no owner credential — there is nothing to
    bind and ``register_credential`` refuses it (as ``_golden_fake_faults.bind_owner_credentials``).
    A pack without such a server goes through ``make_runnable`` unchanged."""
    from datetime import datetime, timedelta, timezone

    from services.runtime.tools import mcp_credentials as mc
    from services.runtime.tools.mcp_credentials_resolve import definition_usages
    from services.runtime.workflow_versions import (
        Published, refresh_published_examples, set_published,
    )
    from services.tests.test_s1c_route_support import HEADERS, PAT

    user = {s["server_key"] for s in pack(pack_id)["mcp_servers"]
            if s.get("token_strategy") == "user"}
    if not user:
        make_runnable(db, vault, workflow_id=workflow_id, tenant=tenant, owner=owner)
        return
    usages = [u for u in definition_usages(definition(db, workflow_id))
              if u["server_key"] not in user]
    with db._conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE mcp_servers SET credential_headers = %s::jsonb "
                        "WHERE tenant_id = %s AND server_key = ANY(%s)",
                        (json.dumps(HEADERS), tenant, sorted({u["server_key"] for u in usages})))
        conn.commit()
        creds: dict[str, str] = {}
        for usage in usages:
            server = usage["server_key"]
            if server not in creds:
                creds[server] = mc.register_credential(
                    conn, vault, tenant_id=tenant, owner_sub=owner, server_key=server,
                    secret=PAT, expires_at=datetime.now(timezone.utc) + timedelta(days=30),
                    consent_text_version="consent-v1", actor=owner)["id"]
            mc.bind_credential(conn, vault, tenant_id=tenant, workflow_id=workflow_id,
                               usage_id=usage["usage_id"], server_key=server,
                               credential_id=creds[server], actor=owner)
        with conn.cursor() as cur:
            set_published(cur, workflow_id, tenant_id=tenant, actor=owner, source="test")
        conn.commit()
    refresh_published_examples(
        [Published(workflow_id=workflow_id, tenant_id=tenant, version_id=None)], db._conn)


@pytest.mark.parametrize("target", sorted(TARGETS))
def test_w1_hands_off_to_the_callers_instance_of_another_worker(db, vault, temporal, started,
                                                                tmp_path, target):
    from services.runtime.workforce_seed import pack_v2

    pack_id, found, want = TARGETS[target]
    owner = _owner(pack_id)
    scope = pack_v2.workflow_scope(pack(pack_id), target)
    for tenant in scope:  # every installed instance runnable: only ours may run
        _runnable(db, vault, pack_id=pack_id, workflow_id=f"{target}.{tenant}", tenant=tenant,
                  owner=owner)
    parent = _run(db, tmp_path, _parent(db), use_case=target, subject=owner, found=found)
    assert parent["status"] == "succeeded", parent.get("error")  # the contract held
    assert started == [f"{target}.{TENANT}"]
    child = runs(db, f"{target}.{TENANT}")
    assert len(child) == 1 and child[0]["tenant_id"] == TENANT
    assert child[0]["parent_run_id"] == parent["run_id"]
    assert {k: child[0]["inputs_json"][k] for k in want} == want
    for other in set(scope) - {TENANT}:
        assert runs(db, f"{target}.{other}") == []


def test_the_allowlist_is_enforced_on_the_dev_executor(db, vault, temporal, started, tmp_path):
    """Before the shared payload, the in-process engine dropped ``allowed_targets``."""
    # #2293: INC-13.1 (W3, no route) moved to W2 and is now a route — the W6 grant child is
    # the shipped workflow W1-01 never lists
    target, pack_id = "wf_ams_access_grant", PACKS[2]
    make_runnable(db, vault, workflow_id=f"{target}.{TENANT}", tenant=TENANT,
                  owner=_owner(pack_id))
    parent = _run(db, tmp_path, _parent(db), use_case=target,
                  subject=_owner(pack_id), found={})
    assert parent["status"] == "failed" and "không nằm trong allowed_targets" in parent["error"]
    assert started == [] and runs(db, f"{target}.{TENANT}") == []


def test_a_resolved_instance_is_still_permission_and_readiness_gated(db, vault, temporal,
                                                                    started, tmp_path):
    target, (pack_id, found, _want) = "wf_ams_sr_09_1", TARGETS["wf_ams_sr_09_1"]
    body = _parent(db)
    unbound = _run(db, tmp_path, body, use_case=target, subject=_owner(pack_id),
                   found=found)  # tested, no credential ⇒ not ready
    assert unbound["status"] == "failed"  # TargetNotReady, on the RESOLVED instance
    assert f"'{target}.{TENANT}' chưa phát hành" in unbound["error"]
    make_runnable(db, vault, workflow_id=f"{target}.{TENANT}", tenant=TENANT,
                  owner=_owner(pack_id))
    from services.runtime.workers import membership_store as ms

    ms.add_member(db, worker_id=f"wk_ams_w6.{TENANT}", member_kind="user",  # a roster
                  member_ref=_owner(pack_id), role="user", granted_by="test",
                  tenant_id=TENANT)
    stranger = _run(db, tmp_path, body, use_case=target, subject="someone.unassigned",
                    found=found)
    assert stranger["status"] == "failed"  # TargetForbidden (assignment)
    assert stranger["error"].startswith(f"{target}.{TENANT}: ")
    assert started == []


def test_tenant_instance_needs_the_pack_ref_of_that_workflow(db):
    from services.runtime.activities.handoff import tenant_instance

    assert tenant_instance(db, "wf_ams_sr_09_1", TENANT) == f"wf_ams_sr_09_1.{TENANT}"
    assert tenant_instance(db, f"wf_ams_sr_09_1.{TENANT}", TENANT) == f"wf_ams_sr_09_1.{TENANT}"
    with db._conn() as conn:  # a same-named row that is NOT that workflow's instance
        db._exec(conn, "INSERT INTO workflows (id, tenant_id, name, status, definition_json)"
                       " VALUES (%s, %s, 'x', 'published', '{}'::jsonb)",
                 (f"wf_lookalike.{TENANT}", TENANT))
    assert tenant_instance(db, "wf_lookalike", TENANT) == "wf_lookalike"
    assert tenant_instance(db, "wf_ams_sr_09_1", "") == "wf_ams_sr_09_1"
