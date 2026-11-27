"""R-6 (spec run-form-inputs-image-preview): the approver opens the file a card row says
approving will attach.

Red when reverted:
  * an attaching card row carries no ``preview_files`` (id, name, type read off the bytes),
    or the row shows the ref / key; a file the card cannot read gets a preview entry;
  * the server-side refs are not kept on the payload, or an authored payload can plant them;
  * ``GET /approvals/{id}/files/{file_id}`` serves a file without the decider gates, an id
    not listed on the card, a held ref whose digest is not the id, a file no run of the
    approval's chain wrote; or answers anything but 404 for an unknown approval / file;
  * the bytes go out without their sniffed type, ``nosniff`` or ``no-store``.
Synthetic data only.
"""
from __future__ import annotations

import contextlib
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from services.runtime.tools import approval_preview, mcp_file_input
from services.tests.test_mcp_file_input import (  # noqa: F401 (fixture)
    BUCKET, CAP, KEY, PNG, REF, RUN, SERVER, TENANT, TOOL, _args, _Conn, _policy, objects,
)

FILE_ID = mcp_file_input.file_id_of(REF)


class _Store:
    def __init__(self, approval=None):
        self.approval, self.audits = approval, []

    def get_run(self, run_id):
        return {"workflow_id": "wf", "tenant_id": TENANT, "initiator": "runner"}

    @contextlib.contextmanager
    def _conn(self):
        yield _Conn()

    def get_approval(self, approval_id):
        return self.approval

    def _fetchone(self, conn, sql, params):  # ``held_refs``: the raw row, refs included
        assert "FROM approvals WHERE approval_id" in sql
        hit = self.approval and self.approval.get("approval_id") == params[0]
        return {"payload_json": json.dumps(self.approval["payload"])} if hit else None

    def audit(self, **kw):
        self.audits.append(kw)


@pytest.fixture
def card(monkeypatch):
    from services.api import config_integrations
    from services.runtime.tools import mcp_credentials_resolve
    from services.runtime.triggers import targets

    monkeypatch.setattr(mcp_file_input, "resolve_tool_policy", lambda *a, **k: _policy())
    monkeypatch.setattr(mcp_credentials_resolve, "usage_strategies",
                        lambda *a, **k: {SERVER: "approver_pat"})
    monkeypatch.setattr(targets, "worker_owner", lambda *a, **k: "owner")
    monkeypatch.setattr(config_integrations, "get_ticket_browse_url", lambda: "")

    def build(arguments):
        payload: dict = {}
        approval_preview.attach_plan(payload, _Store(), RUN, [
            {"step_id": "s06a", "server": SERVER, "tool": TOOL, "arguments": arguments}])
        return payload
    return build


def test_an_attaching_row_lists_its_file_and_the_ref_stays_server_side(objects, card):
    payload = card(_args(mime="application/octet-stream"))
    (row,) = payload[approval_preview.PLANNED_KEY]
    assert row[approval_preview.PREVIEW_FILES_KEY] == [
        {"file_id": FILE_ID, "filename": "payment-evidence.png", "content_type": "image/png"}]
    assert KEY not in json.dumps(row, ensure_ascii=False)
    assert payload[approval_preview.PREVIEW_REFS_KEY] == {
        FILE_ID: {"ref": REF, "max_bytes": CAP}}


def test_a_file_the_card_cannot_read_gets_no_preview(objects, card):
    foreign = f"minio://{BUCKET}/tenants/long_chau/artifacts/x.png"
    payload = card(_args(foreign))
    (row,) = payload[approval_preview.PLANNED_KEY]
    assert approval_preview.PREVIEW_FILES_KEY not in row
    assert approval_preview.PREVIEW_REFS_KEY not in payload


def test_a_row_without_a_file_has_no_preview(monkeypatch):
    row = approval_preview.describe_action(
        {"step_id": "s1", "server": "jira", "tool": "jira_add_comment",
         "arguments": {"issue_key": "FADS-1"}}, strategy=None, owner="", runner="",
        browse_url="")
    assert approval_preview.PREVIEW_FILES_KEY not in row


def _approval(objects, card, **refs_over):
    payload = card(_args())
    payload[approval_preview.PREVIEW_REFS_KEY].update(refs_over)
    return {"approval_id": "ap1", "run_id": RUN, "payload": payload}


def test_preview_file_serves_the_listed_file_with_its_sniffed_type(objects, card):
    approval = _approval(objects, card)
    body, name, ctype = approval_preview.preview_file(_Store(approval), approval, FILE_ID)
    assert (body, name, ctype) == (PNG, "payment-evidence.png", "image/png")


@pytest.mark.parametrize("mutate", ["unlisted", "swapped_ref", "other_run", "no_refs"])
def test_preview_file_refuses_anything_but_a_listed_own_file(objects, card, mutate):
    approval = _approval(objects, card)
    refs = approval["payload"][approval_preview.PREVIEW_REFS_KEY]
    file_id = FILE_ID
    if mutate == "unlisted":
        file_id = "0" * 32
        refs[file_id] = {"ref": REF, "max_bytes": CAP}
    elif mutate == "swapped_ref":  # a held ref whose digest is not the listed id
        other = f"minio://{BUCKET}/tenants/{TENANT}/artifacts/{RUN}/other.png"
        objects[f"{BUCKET}/tenants/{TENANT}/artifacts/{RUN}/other.png"] = PNG
        refs[FILE_ID] = {"ref": other, "max_bytes": CAP}
    elif mutate == "other_run":  # a planted pair for a file no run of this chain wrote
        key = f"tenants/{TENANT}/runs/run_other/x.png"
        objects[f"{BUCKET}/{key}"] = PNG
        ref = f"minio://{BUCKET}/{key}"
        file_id = mcp_file_input.file_id_of(ref)
        refs[file_id] = {"ref": ref, "max_bytes": CAP}
        approval["payload"][approval_preview.PLANNED_KEY][0][
            approval_preview.PREVIEW_FILES_KEY].append(
                {"file_id": file_id, "filename": "x.png", "content_type": "image/png"})
    else:
        approval["payload"].pop(approval_preview.PREVIEW_REFS_KEY)
    with pytest.raises(approval_preview.PreviewFileNotFound):
        approval_preview.preview_file(_Store(approval), approval, file_id)


# ── the route ─────────────────────────────────────────────────────────────────────────────
P = SimpleNamespace(username="approver", tenant_id=TENANT, roles=["ams.approver"])


@pytest.mark.asyncio
async def test_route_serves_a_decider_the_file(objects, card, monkeypatch):
    from services.api import routes_approval_files, routes_approvals

    store = _Store(_approval(objects, card))
    gate: list = []
    monkeypatch.setattr(routes_approvals, "_get_store", lambda: store)
    monkeypatch.setattr(routes_approvals, "_decidable",
                        lambda s, aid, p: gate.append((aid, p)) or s.get_approval(aid))
    res = await routes_approval_files.approval_file("ap1", FILE_ID, P)
    assert res.status_code == 200 and res.body == PNG and res.media_type == "image/png"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert "no-store" in res.headers["cache-control"]
    assert "payment-evidence.png" in res.headers["content-disposition"]
    assert gate == [("ap1", P)]
    assert store.audits[0]["event_type"] == "approval.file_previewed"
    assert KEY not in json.dumps(store.audits, ensure_ascii=False)


@pytest.mark.asyncio
async def test_route_refuses_a_caller_the_decider_gates_refuse(objects, card, monkeypatch):
    from services.api import routes_approval_files, routes_approvals

    store = _Store(_approval(objects, card))

    def refuse(*_a, **_k):
        raise HTTPException(403, "not yours")

    monkeypatch.setattr(routes_approvals, "_get_store", lambda: store)
    monkeypatch.setattr(routes_approvals, "_decidable", refuse)
    monkeypatch.setattr(approval_preview, "preview_file",
                        lambda *a, **k: pytest.fail("read before the gate"))
    with pytest.raises(HTTPException) as err:
        await routes_approval_files.approval_file("ap1", FILE_ID, P)
    assert err.value.status_code == 403 and store.audits == []


@pytest.mark.asyncio
async def test_route_404_for_an_unlisted_file_and_an_unknown_approval(objects, card,
                                                                      monkeypatch):
    from services.api import routes_approval_files, routes_approvals

    store = _Store(_approval(objects, card))
    monkeypatch.setattr(routes_approvals, "_get_store", lambda: store)
    monkeypatch.setattr(routes_approvals, "_decidable", lambda s, aid, p: s.get_approval(aid))
    with pytest.raises(HTTPException) as err:
        await routes_approval_files.approval_file("ap1", "f" * 32, P)
    assert err.value.status_code == 404 and KEY not in str(err.value.detail)

    monkeypatch.undo()
    monkeypatch.setattr(routes_approvals, "_get_store", lambda: _Store(None))
    with pytest.raises(HTTPException) as err:  # the REAL gate: unknown approval
        await routes_approval_files.approval_file("nope", FILE_ID, P)
    assert err.value.status_code == 404


# ── the refs never leave the server (review pass 1) ───────────────────────────────────────
def test_every_approval_read_strips_the_server_side_refs(objects, card):
    """``Store._approval_view`` is the one view every approval read passes (get / list /
    decide / find / pending-signal ⇒ ``/approvals``, ``/runs/{id}``, chat cards): neither the
    decoded ``payload`` nor the raw ``payload_json`` keeps :data:`PREVIEW_REFS_KEY`, while
    the card's ``preview_files`` stay. The files endpoint still finds them (``held_refs``)."""
    from services.runtime.store import PgStore as Store

    payload = card(_args())
    raw = json.dumps(payload)
    for row in ({"approval_id": "ap1", "status": "pending", "payload": json.loads(raw),
                 "payload_json": json.loads(raw)},
                {"approval_id": "ap1", "status": "pending", "payload": json.loads(raw),
                 "payload_json": raw}):
        view = Store._approval_view(row)
        dumped = json.dumps(view, ensure_ascii=False)
        assert approval_preview.PREVIEW_REFS_KEY not in dumped and KEY not in dumped
        assert view["payload"][approval_preview.PLANNED_KEY][0][
            approval_preview.PREVIEW_FILES_KEY][0]["file_id"] == FILE_ID
    approval = {"approval_id": "ap1", "run_id": RUN, "payload": payload}
    assert approval_preview.held_refs(_Store(approval), "ap1") == {
        FILE_ID: {"ref": REF, "max_bytes": CAP}}
    assert approval_preview.held_refs(_Store(approval), "other") == {}


@pytest.mark.asyncio
async def test_list_approvals_response_has_no_server_side_refs(objects, card, monkeypatch):
    """``GET /approvals`` through the real store view: the refs are gone from the response."""
    from services.api import _approval_cross_tenant, _approval_options, routes_approvals
    from services.runtime.store import PgStore as Store

    raw = json.dumps(card(_args()))

    class _ListStore(_Store):
        def list_approvals(self, **_kw):
            return [Store._approval_view({"approval_id": "ap1", "run_id": RUN,
                                          "status": "pending", "payload": json.loads(raw),
                                          "payload_json": raw})]

    monkeypatch.setattr(routes_approvals, "_get_store", lambda: _ListStore())
    monkeypatch.setattr(_approval_cross_tenant, "assigned_elsewhere", lambda *a, **k: [])
    monkeypatch.setattr(_approval_options, "with_editable_inputs", lambda store, rows: rows)
    from services.api.auth import Principal

    admin = Principal(username="admin", email="", name="admin", roles=["platform.admin"],
                      groups=[], tenant_id=TENANT)
    rows = await routes_approvals.list_approvals(None, admin)
    dumped = json.dumps(rows, ensure_ascii=False)
    assert rows and approval_preview.PREVIEW_REFS_KEY not in dumped and KEY not in dumped
