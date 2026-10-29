"""digital-worker-factory S1e — TD-1976: Portal admin of pack tables (``/admin/pack-tables``).

Red when reverted:
  * the routes are mounted and default-DENY (403 for a non-admin);
  * an edit is a NEW version (patch bump) with an audit row — never in place;
  * a stale base version / unchanged rows ⇒ 409, a person-like or wrongly typed cell ⇒
    422 — nothing written;
  * every workflow whose current version binds an older version is flagged for re-publish
    (an ``upgrade_proposals`` row, ``dep_kind = pack_table``) and keeps its rows;
  * re-installing the same workflow version after the edit stays idempotent (it keeps
    the version it was bound to); a NEW workflow version binds the edited rows.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, get_store
from services.api.auth import make_dev_token
from services.runtime.workforce_seed import load_pack, seed_worker_pack

_ADMIN, _NON_ADMIN, _OWNER, _MAINT = "admin.platform", "finance.approver", "finance.lead", "lib.m"
_TENANT, _TABLE = "long_chau", "s1e_pl_route"
_URL = "/admin/pack-tables"
_ROWS = [{"pl": "PL1.1", "team": "Payment"}, {"pl": "Data", "team": "Data platform"}]


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(user: str = _ADMIN) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(user)}"}


def _worker(version: str = "1.0.0") -> dict:
    """One workflow whose only step looks the ticket's PL up in the table."""
    w3 = load_pack("ams-w3-finance-reconciliation")
    step = {"id": "s01_lookup", "depends_on": [], "type": "ai_generated", "title": "Tra PL",
            "skill_ref": {"skill_id": "table_lookup", "version": "1.0.0"},
            "inputs": {"rows": [{"pl": "${pl}"}], "reference": f"${{table.{_TABLE}}}"},
            "params": {"left_on": ["pl"], "right_on": ["pl"]}}
    wf = {k: v for k, v in w3["workflows"][1].items() if k not in ("golden", "source_ref")}
    # status pinned: the W3 workflows declare 'published' since S4; this fixture is 'tested'
    wf.update(id="wf_s1e_tables", name="S1e tra bảng", version=version, triggers=[{"kind": "chat"}],
              status="tested",
              definition={
        "workflow_id": "wf_s1e_tables", "name": "S1e tra bảng", "domain": "ams",
        "steps": [step], "inputs": [{"name": "pl", "type": "string", "label": "PL",
                                     "required": True}]})
    return {"pack_id": "ams-w9-s1e-tables", "pack_version": version, "schema": 2,
            "deployment": {"kind": "ho_shared", "tenants": [_TENANT]},
            "worker": {**w3["worker"], "worker_id": "wk_s1e_tables"},
            "intent_labels": ["workflow:wf_s1e_tables"], "workflows": [wf],
            "tables": [{"name": _TABLE, "version": "1.0.0", "description": "PL → nhóm",
                        "columns": [{"name": "pl", "type": "string"},
                                    {"name": "team", "type": "string"}], "rows": _ROWS}]}


@pytest.fixture
def seeded(monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod
    from services.runtime.skills.maintainer_cli import main as maintainer_cli

    store = get_store()
    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: store)
    seed_worker_pack(store, "library-table", owner_sub=_MAINT, tenant_id=_TENANT)
    assert maintainer_cli(["trial", "--pack", "library-table", "--maintainer-sub", _MAINT,
                           "--tenant", _TENANT]) == 0
    seed_worker_pack(store, "library-table", maintainer_sub=_MAINT, tenant_id=_TENANT)
    seed_worker_pack(store, _worker(), owner_sub=_OWNER)
    return store


def _bound(store, wf_id: str) -> list[dict]:
    with store._conn() as c:
        row = store._fetchone(c, "SELECT wv.definition_json FROM workflows w JOIN "
                                 "workflow_versions wv ON wv.id = w.current_version_id "
                                 "WHERE w.id = %s", (wf_id,))
    definition = row["definition_json"]
    definition = json.loads(definition) if isinstance(definition, str) else definition
    return definition["steps"][0]["config"]["tables"]


def _post(client, rows, base="1.0.0", user=_ADMIN):
    return client.post(f"{_URL}/{_TABLE}/versions", headers=_hdr(user),
                       json={"tenant_id": _TENANT, "base_version": base, "rows": rows})


def test_routes_are_mounted_and_deny_a_non_admin(client, seeded):
    assert client.get(_URL, params={"tenant_id": _TENANT}, headers=_hdr(_NON_ADMIN)).status_code == 403
    assert _post(client, _ROWS, user=_NON_ADMIN).status_code == 403
    body = client.get(_URL, params={"tenant_id": _TENANT}, headers=_hdr()).json()
    assert {"name": _TABLE, "version": "1.0.0", "pack_id": "ams-w9-s1e-tables",
            "description": "PL → nhóm", "row_count": 2} in body["tables"]


def test_an_edit_is_a_new_audited_version_that_flags_bound_workflows(client, seeded):
    wf = f"wf_s1e_tables.{_TENANT}"
    view = client.get(f"{_URL}/{_TABLE}", params={"tenant_id": _TENANT}, headers=_hdr()).json()
    assert view["rows"] == _ROWS and [b["workflow_id"] for b in view["bound_workflows"]] == [wf]
    edited = [_ROWS[0], {"pl": "Data", "team": "Data & BI"}]
    resp = _post(client, edited)
    assert resp.status_code == 200, resp.text
    out = resp.json()
    assert (out["version"], out["rows"]) == ("1.0.1", edited)
    assert [v["version"] for v in out["versions"]] == ["1.0.1", "1.0.0"]
    assert out["bound_workflows"] == [{"workflow_id": wf, "workflow_name": "S1e tra bảng",
                                       "workflow_status": "tested", "bound_version": "1.0.0",
                                       "stale": True}]
    assert [(f["target_id"], f["dep_kind"], f["from_version"], f["to_version"])
            for f in out["flagged"]] == [(wf, "pack_table", "1.0.0", "1.0.1")]
    audits = [r for r in seeded.list_audit(page_size=200)[0]
              if r.get("event_type") == "pack_table.version_created"]
    assert len(audits) == 1
    assert _bound(seeded, wf)[0]["version"] == "1.0.0"  # the published version keeps its rows
    # re-installing the SAME workflow version stays idempotent (keeps 1.0.0) …
    seed_worker_pack(seeded, _worker(), owner_sub=_OWNER)
    assert _bound(seeded, wf)[0]["version"] == "1.0.0"
    # … a NEW workflow version binds the edited table
    seed_worker_pack(seeded, _worker("1.1.0"), owner_sub=_OWNER)
    assert _bound(seeded, wf)[0]["version"] == "1.0.1"


@pytest.mark.parametrize(("rows", "base", "status"), [
    (_ROWS, "1.0.0", 409),                                         # unchanged
    ([{"pl": "PL1.1", "team": "x"}], "0.9.0", 409),                # stale base version
    ([{"pl": "PL1.1", "team": "Nguyễn Văn An"}], "1.0.0", 422),    # a person, not a role
    ([{"pl": "PL1.1", "team": 3}], "1.0.0", 422),                  # wrong type
    ([{"pl": "PL1.1"}], "1.0.0", 422),                             # a column missing
])
def test_a_refused_edit_writes_nothing(client, seeded, rows, base, status):
    resp = _post(client, rows, base)
    assert resp.status_code == status, resp.text
    view = client.get(f"{_URL}/{_TABLE}", params={"tenant_id": _TENANT}, headers=_hdr()).json()
    assert view["version"] == "1.0.0" and view["rows"] == _ROWS


def test_an_unknown_table_is_a_validation_error(client, seeded):
    resp = client.get(f"{_URL}/no_such_table", params={"tenant_id": _TENANT}, headers=_hdr())
    assert resp.status_code == 422


# ── "Phát hành lại với bảng mới nhất" ─────────────────────────────────────────

_PUBLISHER = "admin.platform"  # long_chau; a tenant-scope workflow needs workflow.publish_wide
_WF = f"wf_s1e_tables.{_TENANT}"
_EDITED = [_ROWS[0], {"pl": "Data", "team": "Data & BI"}]


def _republish(client, user=_PUBLISHER):
    return client.post(f"/workflows/{_WF}/republish-latest-tables", headers=_hdr(user))


def _state(store) -> dict:
    with store._conn() as c:
        wf = store._fetchone(c, "SELECT status FROM workflows WHERE id = %s", (_WF,))
        n = store._fetchone(c, "SELECT COUNT(*) AS n FROM workflow_versions "
                               "WHERE workflow_id = %s", (_WF,))
        prop = store._fetchall(c, "SELECT status FROM upgrade_proposals WHERE target_id = %s "
                                  "AND dep_kind = 'pack_table'", (_WF,))
    current = _bound(store, _WF)
    with store._conn() as c:
        row = store._fetchone(c, "SELECT definition_json FROM workflows WHERE id = %s", (_WF,))
    definition = row["definition_json"]
    definition = json.loads(definition) if isinstance(definition, str) else definition
    return {"status": wf["status"], "versions": n["n"], "bound": current[0]["version"],
            "rows": definition["steps"][0]["inputs"]["reference"],
            "proposals": sorted(r["status"] for r in prop)}


def _audit_events(store, kind: str) -> list[dict]:
    return [r for r in store.list_audit(page_size=200)[0] if r.get("event_type") == kind]


def test_republish_binds_the_newest_table_through_the_publish_door_once(client, seeded):
    assert _post(client, _EDITED).status_code == 200
    before = _state(seeded)
    assert (before["bound"], before["rows"], before["proposals"]) == ("1.0.0", _ROWS, ["open"])
    resp = _republish(client)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["status"], body["changed"]) == ("published", [
        {"name": _TABLE, "from_version": "1.0.0", "to_version": "1.0.1"}])
    after = _state(seeded)
    assert after == {"status": "published", "versions": before["versions"] + 1,
                     "bound": "1.0.1", "rows": _EDITED, "proposals": ["accepted"]}
    assert len(_audit_events(seeded, "workflow.republished_latest_tables")) == 1
    # a double click: nothing left to move — no second version, no second audit row
    again = _republish(client)
    assert again.status_code == 200 and again.json()["status"] == "unchanged"
    assert _state(seeded)["versions"] == after["versions"]
    assert len(_audit_events(seeded, "workflow.republished_latest_tables")) == 1
    view = client.get(f"{_URL}/{_TABLE}", params={"tenant_id": _TENANT}, headers=_hdr()).json()
    assert view["bound_workflows"][0]["stale"] is False


def test_a_publish_gate_refusal_is_surfaced_and_changes_nothing(client, seeded):
    from services.runtime.workflow_versions import PublishRefused
    from services.runtime.workflow_versions.published import (
        register_pre_publish_hook, unregister_pre_publish_hook)

    def gate(cur, ctx):
        if ctx.source == "pack_table_republish":
            raise PublishRefused("mcp_binding", "bước s01_lookup chưa gắn mã truy cập")

    assert _post(client, _EDITED).status_code == 200
    before = _state(seeded)
    register_pre_publish_hook("s1e_test_gate", gate)
    try:
        resp = _republish(client)
    finally:
        unregister_pre_publish_hook("s1e_test_gate")
    assert resp.status_code == 409
    assert "mcp_binding" in resp.text and "chưa gắn mã truy cập" in resp.text
    assert _state(seeded) == before  # still tested, bound to 1.0.0, proposal open
    assert len(_audit_events(seeded, "pack_table.republish_refused")) == 1


def test_only_who_may_publish_it_can_republish(client, seeded):
    assert _post(client, _EDITED).status_code == 200
    assert _republish(client, user="finance.lead").status_code == 404  # another tenant
    assert _state(seeded)["bound"] == "1.0.0"


def test_a_tenant_scope_workflow_needs_the_wide_publish_permission(client, seeded):
    assert _post(client, _EDITED).status_code == 200
    resp = _republish(client, user="builder.longchau")  # workflow.publish, not publish_wide
    assert resp.status_code == 403 and "workflow.publish_wide" in resp.text
    assert _state(seeded)["bound"] == "1.0.0"


# ── TD-2219 / R-14: re-installing the pack keeps a NEWER current version ─────────

def _current_version(store) -> str:
    with store._conn() as c:
        row = store._fetchone(c, "SELECT w.version, wv.version AS current FROM workflows w "
                                 "JOIN workflow_versions wv ON wv.id = w.current_version_id "
                                 "WHERE w.id = %s", (_WF,))
    assert row["version"] == row["current"]  # the row and its pointer never disagree
    return row["current"]


def _has_version(store, version: str) -> bool:
    with store._conn() as c:
        return store._fetchone(c, "SELECT 1 FROM workflow_versions WHERE workflow_id = %s "
                                  "AND version = %s", (_WF, version)) is not None


def test_reinstalling_the_pack_keeps_a_republished_newer_version(client, seeded):
    assert _post(client, _EDITED).status_code == 200
    assert _republish(client).json()["status"] == "published"
    republished = _state(seeded)
    assert (republished["status"], republished["bound"], _current_version(seeded)) == (
        "published", "1.0.1", "1.1.0")
    # the pack sync re-installs the SAME pack (1.0.0): no revert to 1.0.0 / tested / old rows
    seed_worker_pack(seeded, _worker(), owner_sub=_OWNER)
    assert _state(seeded) == republished and _current_version(seeded) == "1.1.0"
    # … also when the pack declares the workflow 'published' (the seed never publishes 1.0.0)
    declared = _worker()
    declared["workflows"][0]["status"] = "published"
    summary = seed_worker_pack(seeded, declared, owner_sub=_OWNER)
    assert _state(seeded) == republished and _current_version(seeded) == "1.1.0"
    assert summary["instances"][0]["published"] == [_WF]
    # an older pack version not seen before is recorded in workflow_versions only
    seed_worker_pack(seeded, _worker("1.0.5"), owner_sub=_OWNER)
    assert _has_version(seeded, "1.0.5")
    assert {**_state(seeded), "versions": 0} == {**republished, "versions": 0}
    assert _current_version(seeded) == "1.1.0"
    # a pack version NEWER than the current one still moves the workflow forward
    seed_worker_pack(seeded, _worker("1.2.0"), owner_sub=_OWNER)
    assert (_current_version(seeded), _state(seeded)["bound"]) == ("1.2.0", "1.0.1")
