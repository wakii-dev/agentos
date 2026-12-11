"""Spec ``workflow-source-edit`` AD-11 (#3095) — a source edit that ADDS a step calling
a ``skill_owner_secret`` system: the publish gate refuses it until the new usage has a
connection, and ``reuse_credentials`` binds the one a running step already uses.

Real PostgreSQL, the real pack install, the real gate and ``bind_credential``; the
vault is the in-memory double of the credential tests.
"""
from __future__ import annotations

import copy
import json

import pytest

from services.runtime.tools import mcp_credentials as mc
from services.runtime.tools.mcp_credentials_ddl import TABLE_BINDINGS
from services.runtime.workforce_seed import seed_worker_pack
from services.tests._dwf_lib_support import (  # noqa: F401 - ``store`` is a fixture
    TENANT, fetch, install_library, library_pack, store, worker_pack_v2,
)
from services.tests._mcp_credentials_support import CONSENT, HEADER, PAT, future

from .test_workflow_lifecycle_api import (  # noqa: F401 - ``api`` is a pytest fixture
    OWNER_USER, api,
)
from .test_workflow_source_edit_pg import (
    WF, _assert_untouched, _post, _row, _source, _with_second_read,
)

SERVER = "inside"
OLD, NEW = "check_balance", "check_balance_again"


def _bindings(store) -> dict[str, str]:  # noqa: F811
    return {r["usage_id"]: r["credential_id"] for r in fetch(
        store, f"SELECT usage_id, credential_id FROM {TABLE_BINDINGS} "
               "WHERE workflow_id=%s AND status='active'", (WF,))}


@pytest.fixture
def cred_pack(api, store, tmp_path, monkeypatch):  # noqa: F811 - pytest fixtures
    """The pack workflow published with its one MCP step bound to the owner's
    connection (the pack declares the owner-credential strategy for that system)."""
    from services.api import routes_sessions
    from services.runtime.workflow_versions import set_published
    from services.runtime.workforce_seed import loader
    from services.tests.conftest import TestSessionVault

    vault = TestSessionVault()
    monkeypatch.setattr(routes_sessions, "_get_vault", lambda: vault)
    install_library(store)
    document = worker_pack_v2(second=False)
    document["workflows"][0]["definition"]["mcp_server_strategies"] = {
        SERVER: "skill_owner_secret"}
    summary = seed_worker_pack(store, copy.deepcopy(document))
    for doc in (library_pack(), document):
        (tmp_path / f"{doc['pack_id']}.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(loader, "PACK_DIR", tmp_path)
    assert _row(store)["status"] == "tested", summary  # refused: no connection yet
    with store._conn() as c:
        store._exec(c, "UPDATE workflows SET owner_sub=%s, visibility='personal' WHERE id=%s",
                    (OWNER_USER, WF))
        store._exec(c, "UPDATE workers SET owner_sub=%s WHERE worker_id="
                       "(SELECT worker_id FROM workflows WHERE id=%s)", (OWNER_USER, WF))
        store._exec(c, "UPDATE mcp_servers SET credential_headers=%s::jsonb "
                       "WHERE tenant_id=%s AND server_key=%s",
                    (json.dumps({HEADER: "secret"}), TENANT, SERVER))
    with store._conn() as c:
        cred = mc.register_credential(
            c, vault, tenant_id=TENANT, owner_sub=OWNER_USER, server_key=SERVER,
            secret=PAT, expires_at=future(), consent_text_version=CONSENT, actor=OWNER_USER)
        mc.bind_credential(c, vault, tenant_id=TENANT, workflow_id=WF, usage_id=OLD,
                           server_key=SERVER, credential_id=cred["id"], actor=OWNER_USER)
    with store._conn() as c:
        set_published(c.cursor(), WF, tenant_id=TENANT,
                      version_id=_row(store)["current_version_id"], actor=OWNER_USER)
    assert _row(store)["status"] == "published" and _bindings(store) == {OLD: cred["id"]}
    return cred["id"]


def test_a_new_system_step_without_a_connection_is_refused_and_listed_by_dry_run(
        api, store, cred_pack):  # noqa: F811
    edited = _with_second_read(_source(api).json()["definition"])
    dry = _post(api, edited, dry_run=True)
    assert dry.status_code == 200, dry.text
    assert [(m["usage_id"], m["server_key"], m["reason"])
            for m in dry.json()["credentials_missing"]] == [(NEW, SERVER, "missing")]
    resp = _post(api, edited)
    assert resp.status_code == 409, resp.text
    assert "mcp_credential" in resp.text and "reuse_credentials" in resp.text
    _assert_untouched(store)
    assert _bindings(store) == {OLD: cred_pack}


def test_the_new_step_reuses_the_connection_of_a_running_step(api, store, cred_pack):  # noqa: F811
    edited = _with_second_read(_source(api).json()["definition"])
    dry = _post(api, edited, dry_run=True, reuse_credentials={NEW: OLD})
    assert dry.status_code == 200, dry.text
    assert dry.json()["credentials_missing"] == []
    assert _bindings(store) == {OLD: cred_pack}  # a dry run binds nothing
    resp = _post(api, edited, reuse_credentials={NEW: OLD})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["status"], body["version"]) == ("published", "2.1.0")
    assert body["credentials_reused"] == [
        {"usage_id": NEW, "server_key": SERVER, "from_usage": OLD}]
    assert _row(store)["status"] == "published" and _row(store)["version"] == "2.1.0"
    assert _bindings(store) == {OLD: cred_pack, NEW: cred_pack}
    bound = fetch(store, "SELECT actor, payload_json FROM audit_events WHERE "
                         "event_type='mcp.credential.bound' AND "
                         "payload_json->>'usage_id'=%s", (NEW,))
    assert [r["actor"] for r in bound] == [OWNER_USER]


@pytest.mark.parametrize("mapping, needle", [
    ({OLD: OLD}, "không phải bước mới"),          # a step the running version has
    ({"no_such_step": OLD}, "không phải bước mới"),
    ({NEW: "no_such_step"}, "không có kết nối đang gắn"),
])
def test_reuse_names_only_new_steps_and_bound_sources(api, store, cred_pack,  # noqa: F811
                                                      mapping, needle):
    edited = _with_second_read(_source(api).json()["definition"])
    for dry_run in (True, False):
        resp = _post(api, edited, dry_run=dry_run, reuse_credentials=mapping)
        assert resp.status_code == 422, resp.text
        assert needle in resp.text
    _assert_untouched(store)
    assert _bindings(store) == {OLD: cred_pack}


def _bound_audits(store) -> list:  # noqa: F811
    return fetch(store, "SELECT id FROM audit_events WHERE event_type="
                        "'mcp.credential.bound' AND payload_json->>'usage_id'<>%s", (OLD,))


def test_a_refusal_after_a_partial_reuse_leaves_nothing_behind(api, store, cred_pack):  # noqa: F811
    edited = _with_second_read(_source(api).json()["definition"])
    third = copy.deepcopy(edited["steps"][-1])
    third.update(id="check_balance_third", depends_on=[NEW])
    edited["steps"].append(third)
    before = _row(store)["current_version_id"]
    resp = _post(api, edited, reuse_credentials={NEW: OLD})
    assert resp.status_code == 409, resp.text
    assert "mcp_credential" in resp.text
    _assert_untouched(store)
    assert _row(store)["current_version_id"] == before
    assert _bindings(store) == {OLD: cred_pack} and _bound_audits(store) == []


def test_reuse_needs_the_right_to_manage_connections(api, store, cred_pack,  # noqa: F811
                                                     monkeypatch):
    from services.api import authz_evaluator
    from services.api._workflows_source_credentials import BIND_PERMISSION

    real = authz_evaluator.authorize

    def _deny_bind(p, key, *a, **kw):
        verdict = real(p, key, *a, **kw)
        return type("Verdict", (), {"allow": False})() if key == BIND_PERMISSION else verdict

    monkeypatch.setattr(authz_evaluator, "authorize", _deny_bind)
    edited = _with_second_read(_source(api).json()["definition"])
    for dry_run in (True, False):
        resp = _post(api, edited, dry_run=dry_run, reuse_credentials={NEW: OLD})
        assert resp.status_code == 403, resp.text
        assert BIND_PERMISSION in resp.text
    _assert_untouched(store)
    assert _bindings(store) == {OLD: cred_pack}


def test_a_connection_that_can_no_longer_be_bound_is_refused_by_the_dry_run_too(
        api, store, cred_pack):  # noqa: F811
    from services.runtime.tools.mcp_credentials_ddl import TABLE_CREDENTIALS

    with store._conn() as c:
        store._exec(c, f"UPDATE {TABLE_CREDENTIALS} SET status='revoked' WHERE id=%s",
                    (cred_pack,))
    edited = _with_second_read(_source(api).json()["definition"])
    for dry_run in (True, False):
        resp = _post(api, edited, dry_run=dry_run, reuse_credentials={NEW: OLD})
        assert resp.status_code in (409, 422), resp.text
        assert "credential_not_active" in resp.text
    _assert_untouched(store)
    assert _bound_audits(store) == []


def test_the_dry_run_reads_the_strategies_of_the_edit_and_writes_none(
        api, store, cred_pack):  # noqa: F811
    from services.runtime.tools.mcp_credentials_ddl import TABLE_USAGE_STRATEGIES

    count = f"SELECT count(*) AS n FROM {TABLE_USAGE_STRATEGIES} WHERE workflow_id=%s"
    with store._conn() as c:
        store._exec(c, f"DELETE FROM {TABLE_USAGE_STRATEGIES} WHERE workflow_id=%s", (WF,))
    edited = _with_second_read(_source(api).json()["definition"])
    dry = _post(api, edited, dry_run=True)
    assert dry.status_code == 200, dry.text
    assert NEW in [m["usage_id"] for m in dry.json()["credentials_missing"]]
    assert fetch(store, count, (WF,))[0]["n"] == 0
