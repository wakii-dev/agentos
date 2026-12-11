"""Spec ``kb-chat-intent-access`` Rev 2 — R-7 / AD-7 on the remaining doors.

Every caller of ``routes_workflows._load_owned_workflow`` / ``_assert_owned`` passes the
caller's principal, so a workflow hidden by the assignment rule is the same 404 as
another tenant's: schedule (create / preview / get / put / delete), publish
(``_workflow_in_acting_tenant``), clone, delete → ``archive_workflow``.

Two lanes:

* ``test_pure_*`` — no DB (``--noconftest -o addopts=''``): the tenant row EXISTS in a
  fake store and ``workflow_visible`` says "hidden". Only a door that hands its
  principal down reaches ``workflow_visible``, so each test is RED when the door
  drops ``principal`` (the row would then be returned and no 404 raised).
* ``test_pg_*`` — the real visibility SQL on PostgreSQL, reusing the Rev 2 truth-table
  world (``test_workflow_visibility_rev2.world``): a non-member of an HR-rostered
  worker gets 404; a role member, the owner and an admin get the normal answer.
"""
from __future__ import annotations

import asyncio
import contextlib

import pytest

TENANT = "long_chau"
WF = "wf_hidden"


def _principal(sub: str, roles=("tenant.member",)):
    from services.api.auth import Principal

    return Principal(username=sub, email="", name=sub, roles=list(roles), groups=[],
                     tenant_id=TENANT)


# ── pure lane ────────────────────────────────────────────────────────────────

class _Store:
    """A tenant row exists for every id; writes/audits are recorded, never executed."""

    def __init__(self):
        self.audits: list = []

    def _conn(self):
        return contextlib.nullcontext(None)

    def _fetchone(self, _c, _sql, params):
        return {"id": params[0], "tenant_id": TENANT, "worker_id": "wk_hr",
                "owner_sub": "owner.x", "definition_json": {}}

    def _row(self, row, json_cols=None):
        return dict(row) if row else None

    def audit(self, **kw):
        self.audits.append(kw)


@pytest.fixture
def hidden(monkeypatch):
    """``workflow_visible`` ⇒ False for everyone; records who was asked about what."""
    from services.api import routes_workflows as rw

    seen: list = []

    def fake_visible(_target, principal, workflow_id, *, tenant_id):
        seen.append((principal.username, workflow_id, tenant_id))
        return False

    store = _Store()
    monkeypatch.setattr(rw, "workflow_visible", fake_visible)
    monkeypatch.setattr(rw, "_get_store", lambda: store)
    return seen


def _not_found(coro_or_call):
    """Run a door; return the ``AppException`` it raised (must be a 404)."""
    from services.api.errors import AppException

    with pytest.raises(AppException) as exc:
        result = coro_or_call()
        if asyncio.iscoroutine(result):
            asyncio.run(result)
    assert exc.value.definition.status == 404
    return exc.value


def _assert_404(coro_or_call):
    """The WORKFLOW 404 (same body as another tenant's), not "no schedule"."""
    exc = _not_found(coro_or_call)
    assert exc.definition.code == "WORKFLOW_NOT_FOUND"
    assert "lịch chạy" not in exc.safe_detail


def _schedule_doors():
    from services.api import routes_workflows_schedule as s
    from services.api._schedule_preview import SchedulePreviewBody

    return {
        "create": lambda p: s.create_schedule(
            WF, s.ScheduleCreateBody(cron_expression="0 8 * * *"), p),
        "preview": lambda p: s.preview_schedule_dates(WF, SchedulePreviewBody(), p),
        "get": lambda p: s.get_schedule(WF, p),
        "update": lambda p: s.update_schedule(WF, s.ScheduleUpdateBody(), p),
        "delete": lambda p: s.delete_schedule(WF, p),
    }


@pytest.mark.parametrize("door", ["create", "preview", "get", "update", "delete"])
def test_pure_schedule_door_404_when_hidden(hidden, door):
    p = _principal("plain.x")
    _assert_404(lambda: _schedule_doors()[door](p))
    assert hidden == [("plain.x", WF, TENANT)]


def test_pure_schedule_wrapper_requires_a_principal():
    """The schedule module's own guard cannot be called without a principal."""
    import inspect

    from services.api import routes_workflows_schedule as s

    param = inspect.signature(s._assert_owned).parameters["principal"]
    assert param.default is inspect.Parameter.empty


def test_pure_publish_home_tenant_hides_like_cross_tenant(hidden):
    from services.api import _workflows_publish as pub
    from services.api import routes_workflows as rw

    wf, acting = pub._workflow_in_acting_tenant(rw._get_store(), _principal("plain.x"),
                                                WF, None)
    assert wf is None and acting is None  # publish_workflow turns None into its 404
    assert hidden == [("plain.x", WF, TENANT)]


def test_pure_publish_route_404_when_hidden(hidden):
    from services.api import _workflows_publish as pub

    _assert_404(lambda: pub.publish_workflow(WF, _principal("plain.x"), None))
    assert hidden and hidden[0][0] == "plain.x"


def test_pure_clone_404_when_hidden(hidden):
    from services.api import _workflows_lifecycle_routes as lr

    _assert_404(lambda: lr.clone_workflow(WF, {"name": "copy"}, _principal("plain.x")))
    assert hidden == [("plain.x", WF, TENANT)]


def test_pure_archive_workflow_404_when_hidden(hidden):
    from services.api import _workflow_lifecycle as lc

    _assert_404(lambda: lc.archive_workflow(WF, tenant_id=TENANT,
                                            principal=_principal("plain.x")))
    assert hidden == [("plain.x", WF, TENANT)]


def test_pure_archive_workflow_without_principal_keeps_tenant_only_check(hidden):
    """Internal callers (team deactivate, guarded archive) pass no principal: unchanged."""
    from services.api import _workflow_lifecycle as lc
    from services.api import routes_workflows as rw

    lc_assert = []
    orig = rw._assert_owned

    def spy(*a, **kw):
        lc_assert.append(kw.get("principal"))
        orig(*a, **kw)
        raise RuntimeError("stop after the guard")

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(rw, "_assert_owned", spy)
        with pytest.raises(RuntimeError):
            asyncio.run(lc.archive_workflow(WF, tenant_id=TENANT))
    assert lc_assert == [None] and hidden == []


def test_pure_delete_route_hands_its_principal_to_archive(monkeypatch):
    from services.api import _workflow_lifecycle as lc
    from services.api import _workflows_lifecycle_routes as lr
    from services.api import routes_workflows as rw

    store = _Store()
    monkeypatch.setattr(rw, "_get_store", lambda: store)
    monkeypatch.setattr(lr, "load_for_write", lambda *_a, **_k: {
        "id": WF, "tenant_id": TENANT, "owner_sub": "owner.x"})
    got = {}

    async def fake_archive(wf_id, *, tenant_id, principal=None):
        got.update(wf_id=wf_id, tenant_id=tenant_id, principal=principal)

    monkeypatch.setattr(lc, "archive_workflow", fake_archive)
    p = _principal("owner.x")
    assert asyncio.run(lr.delete_workflow(WF, p))["status"] == "archived"
    assert got == {"wf_id": WF, "tenant_id": TENANT, "principal": p}


@pytest.mark.parametrize("door", ["create", "preview", "get", "update", "delete"])
def test_pure_admin_passes_the_guard_on_schedule_doors(monkeypatch, door):
    """Admin behaviour unchanged: the real ``workflow_visible`` short-circuits to True."""
    from services.api import routes_workflows as rw
    from services.runtime.workers import membership_access as ma

    store, loaded = _Store(), []
    orig = rw._load_owned_workflow

    def spy(*a, **kw):
        loaded.append(orig(*a, **kw))
        raise _PastGuard

    monkeypatch.setattr(rw, "_get_store", lambda: store)
    monkeypatch.setattr(rw, "workflow_visible", ma.workflow_visible)
    monkeypatch.setattr(rw, "_load_owned_workflow", spy)
    with pytest.raises(_PastGuard):
        asyncio.run(_schedule_doors()[door](_principal("admin.x", roles=("platform.admin",))))
    assert loaded and loaded[0] and loaded[0]["id"] == WF


class _PastGuard(Exception):
    """Raised by the guard spy once the row was resolved."""


# ── Rev 3 (#3038, OQ-6): the other read doors of ONE workflow ────────────────
# versions (list / diff / one), stored templates (list / download link), param sets,
# the regression suite (``GET /issues/regressions``) — all through
# ``_workflows_lifecycle_state._load(principal=…)``; ``v2 input-options`` composes
# ``GET /workflows/{id}`` (already R-7).

@pytest.fixture
def hidden_lc(hidden, monkeypatch):
    """``hidden`` + the lifecycle reader's own ``workflow_visible`` + every door's store."""
    from services.api import _workflows_lifecycle_state as st
    from services.api import routes_issues, routes_workflow_param_sets
    from services.api import routes_workflow_templates
    from services.api import routes_workflows as rw

    def fake_visible(_target, principal, workflow_id, *, tenant_id):
        hidden.append((principal.username, workflow_id, tenant_id))
        return False

    store = rw._get_store()
    monkeypatch.setattr(st, "workflow_visible", fake_visible)
    for mod in (routes_workflow_param_sets, routes_workflow_templates):
        monkeypatch.setattr(mod, "_store", lambda: store)
    monkeypatch.setattr(routes_issues, "_get_store", lambda: store)
    return hidden


def _read_doors():
    from services.api import _workflows_lifecycle_routes as lr
    from services.api import routes_issues as ri
    from services.api import routes_workflow_param_sets as ps
    from services.api import routes_workflow_templates as tp

    return {
        "versions": lambda p: lr.list_workflow_versions(WF, p),
        "versions_diff": lambda p: lr.diff_workflow_versions(WF, "1.0.0", "1.1.0", p),
        "version": lambda p: lr.get_workflow_version(WF, "1.0.0", p),
        "templates": lambda p: tp.list_stored_templates(WF, "stored", p),
        "template_link": lambda p: tp.stored_template_download_url(WF, "mau", 1, "stored", p),
        "param_set": lambda p: ps.get_workflow_param_set(WF, "loop", p),
        "regressions": lambda p: ri.list_regressions(WF, p),
    }


@pytest.mark.parametrize("door", sorted(_read_doors()))
def test_pure_read_door_404_when_hidden(hidden_lc, door):
    """RED when the door reads the row by tenant only (OQ-6 before Rev 3)."""
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        asyncio.run(_read_doors()[door](_principal("plain.x")))
    assert exc.value.status_code == 404
    assert hidden_lc and hidden_lc[0] == ("plain.x", WF, TENANT)


def test_pure_v2_input_options_404_when_hidden(hidden):
    from services.api import routes_v2_workflows as v2

    _assert_404(lambda: v2.v2_workflow_input_options(WF, _principal("plain.x"), None))
    assert hidden == [("plain.x", WF, TENANT)]


def test_pure_lifecycle_load_keeps_admin_and_internal_callers(hidden_lc):
    """Admin and callers without a principal (teach activation) are unchanged."""
    from services.api import _workflows_lifecycle_state as st
    from services.api import routes_workflows as rw

    store = rw._get_store()
    assert st._load(store, TENANT, WF)["id"] == WF
    admin = _principal("admin.x", roles=("platform.admin",))
    assert st._load(store, TENANT, WF, is_admin=True, principal=admin)["id"] == WF
    assert hidden_lc == []
    with pytest.raises(st.WorkflowNotFound):
        st._load(store, TENANT, WF, principal=_principal("plain.x"))


# ── PG lane (runs on EKS; rules G13) ─────────────────────────────────────────

from services.tests.test_workflow_visibility_rev2 import world  # noqa: E402,F401 — fixture

HR_WF = "wf_roster_hr"  # rostered: role hr.operator + user member.x
VISIBLE_TO = {"owner": ("owner.x", ()), "member": ("member.x", ()),
              "admin": ("admin.x", ("platform.admin",))}


@pytest.fixture
def pg_routes(world, monkeypatch):  # noqa: F811 — pytest fixture injection
    from services.api import routes_workflows as rw

    monkeypatch.setattr(rw, "_get_store", lambda: world)
    return world


def _who(name):
    sub, extra = VISIBLE_TO[name]
    return _principal(sub, roles=("tenant.member", *extra))


def test_pg_get_schedule_404_for_a_non_member(pg_routes):
    from services.api import routes_workflows_schedule as s

    _assert_404(lambda: s.get_schedule(HR_WF, _principal("plain.x")))


@pytest.mark.parametrize("name", list(VISIBLE_TO))
def test_pg_get_schedule_normal_for_member_owner_admin(pg_routes, name):
    from services.api import routes_workflows_schedule as s

    assert asyncio.run(s.get_schedule(HR_WF, _who(name))) == {"schedule": None}


def test_pg_preview_and_mutating_schedule_doors_404_for_a_non_member(pg_routes):
    doors = _schedule_doors()
    for door in ("preview", "create", "update", "delete"):
        _assert_404(lambda door=door: doors[door](_principal("plain.x")))


@pytest.mark.parametrize("name", list(VISIBLE_TO))
def test_pg_delete_schedule_reaches_the_schedule_lookup_for_visible(pg_routes, name):
    """Past the guard: the only 404 left is "no schedule for this workflow"."""
    from services.api import routes_workflows_schedule as s

    exc = _not_found(lambda: s.delete_schedule(HR_WF, _who(name)))
    assert "lịch chạy" in exc.safe_detail


def test_pg_publish_lookup_hides_from_a_non_member(pg_routes):
    from services.api import _workflows_publish as pub

    assert pub._workflow_in_acting_tenant(pg_routes, _principal("plain.x"), HR_WF,
                                          None) == (None, None)


@pytest.mark.parametrize("name", list(VISIBLE_TO))
def test_pg_publish_lookup_finds_it_for_member_owner_admin(pg_routes, name):
    from services.api import _workflows_publish as pub

    wf, acting = pub._workflow_in_acting_tenant(pg_routes, _who(name), HR_WF, None)
    assert wf and wf["id"] == HR_WF and acting is None


def test_pg_clone_and_archive_404_for_a_non_member(pg_routes):
    from services.api import _workflow_lifecycle as lc
    from services.api import _workflows_lifecycle_routes as lr

    p = _principal("plain.x")
    _assert_404(lambda: lr.clone_workflow(HR_WF, {"name": "x"}, p))
    _assert_404(lambda: lc.archive_workflow(HR_WF, tenant_id=TENANT, principal=p))


def test_pg_version_history_404_for_a_non_member(pg_routes):
    from fastapi import HTTPException

    from services.api import _workflows_lifecycle_routes as lr

    with pytest.raises(HTTPException) as exc:
        asyncio.run(lr.list_workflow_versions(HR_WF, _principal("plain.x")))
    assert exc.value.status_code == 404


@pytest.mark.parametrize("name", list(VISIBLE_TO))
def test_pg_version_history_normal_for_member_owner_admin(pg_routes, name):
    from services.api import _workflows_lifecycle_routes as lr

    assert isinstance(asyncio.run(lr.list_workflow_versions(HR_WF, _who(name))), list)
