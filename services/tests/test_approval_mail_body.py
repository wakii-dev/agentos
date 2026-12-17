"""R-9 / R-10 (spec approval-mail-row-reject-note, #3314): the approver reads the text of the mail
a mail card asks them to send, through ``GET /approvals/{id}/mail-body``.

Red when reverted:
  * the read is not gated like a decision (``approvals.decide`` + ``_decidable``), serves a card
    that is not a mail card, or takes the ref from anywhere but the card's own run inputs;
  * a file no run of the card's chain wrote, another tenant's file, a foreign bucket, an object
    over 1 MiB, a missing object or text that is not UTF-8 is served instead of a plain 404;
  * the answer is not JSON ``{"html": …}`` with ``private, no-store`` + ``nosniff``, carries the
    ref / key, or leaves no ``approval.mail_body_viewed`` audit (the approval id only).
Synthetic data only.
"""
from __future__ import annotations

import contextlib
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from services.runtime import approval_mail_body
from services.runtime.approval_mail_body import (
    MAIL_BODY_MAX_BYTES,
    MailBodyUnavailable,
    read_mail_body,
)

TENANT, RUN, PARENT, BUCKET = "fptshop", "run_mail_1", "run_ams_0", "platform-bucket"
KEY = f"tenants/{TENANT}/runs/{PARENT}/body.html"
REF = f"minio://{BUCKET}/{KEY}"
HTML = "<p>Kính gửi anh chị,</p><p><b>Mục đích:</b> đối chiếu tồn kho</p>"


class _Conn:
    """The ``runs.parent_run_id`` walk of ``_require_own_file``: RUN was handed work by PARENT."""

    def __init__(self, parents):
        self.parents, self.read = parents, None

    def cursor(self):
        conn = self

        class _Cur:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql, params):
                assert sql.startswith("SELECT parent_run_id FROM runs")
                conn.read = {"parent_run_id": conn.parents.get(params[0])}

            def fetchone(self):
                return conn.read
        return _Cur()


class _Store:
    def __init__(self, inputs, *, tenant=TENANT, approval=None):
        self.inputs, self.tenant, self.approval = inputs, tenant, approval
        self.audits = []

    def get_run(self, run_id):
        if run_id != RUN:
            return None
        return {"workflow_id": "wf_mail_send", "tenant_id": self.tenant,
                "inputs_json": self.inputs}

    @contextlib.contextmanager
    def _conn(self):
        yield _Conn({RUN: PARENT})

    def get_approval(self, approval_id):
        return self.approval if self.approval and approval_id == "ap1" else None

    def audit(self, **kw):
        self.audits.append(kw)


@pytest.fixture
def objects(monkeypatch):
    from services.api import config
    from services.infra import s3_client
    from services.tests._object_store_fixture import InMemoryS3

    store = {f"{BUCKET}/{KEY}": HTML.encode("utf-8")}
    monkeypatch.setattr(s3_client, "get_s3_client", lambda: InMemoryS3(store))
    monkeypatch.setattr(config, "get_s3_bucket", lambda: BUCKET)
    return store


def _inputs(ref=REF):
    return {"mail": {"to": ["an@example.invalid"], "subject": "Thông báo", "body_ref": ref}}


def _approval(**payload):
    payload = payload or {"mail_view": {"to": ["an@example.invalid"], "ticket_key": None}}
    return {"approval_id": "ap1", "run_id": RUN, "status": "pending", "payload": payload}


# ── the read ──────────────────────────────────────────────────────────────────────────────
def test_reads_the_body_of_a_run_of_the_chain(objects):
    """The body is written by the run that handed work down (the AMS flow), not by RUN itself."""
    assert read_mail_body(_Store(_inputs()), _approval()) == HTML


def test_inputs_stored_as_json_text_are_read_too(objects):
    assert read_mail_body(_Store(json.dumps(_inputs())), _approval()) == HTML


def test_a_body_of_exactly_the_cap_is_served(objects):
    objects[f"{BUCKET}/{KEY}"] = b"a" * MAIL_BODY_MAX_BYTES
    assert len(read_mail_body(_Store(_inputs()), _approval())) == MAIL_BODY_MAX_BYTES


def test_a_card_that_is_not_a_mail_card_has_no_body(objects):
    with pytest.raises(MailBodyUnavailable):
        read_mail_body(_Store(_inputs()), _approval(title="Duyệt", summary="x"))
    with pytest.raises(MailBodyUnavailable):  # mail_view must be an object
        read_mail_body(_Store(_inputs()), _approval(mail_view="to: a"))


@pytest.mark.parametrize("case", [
    "no_ref", "blank_ref", "ref_not_text", "no_mail_input", "unknown_run", "other_run",
    "other_tenant_file", "other_tenant_run", "foreign_bucket", "over_cap", "missing_object",
    "not_utf8", "malformed_ref"])
def test_anything_unreadable_is_one_plain_error(objects, case):
    run_tenant, run_id = TENANT, RUN
    inputs = _inputs()
    if case == "no_ref":
        inputs = {"mail": {"to": ["an@example.invalid"]}}
    elif case == "blank_ref":
        inputs = _inputs("   ")
    elif case == "ref_not_text":
        inputs = _inputs(["minio://x"])
    elif case == "no_mail_input":
        inputs = {"body_ref": REF}  # the ref is read from ``mail`` only
    elif case == "unknown_run":
        run_id = "run_gone"
    elif case == "other_run":  # a file of a run outside this chain
        key = f"tenants/{TENANT}/runs/run_other/body.html"
        objects[f"{BUCKET}/{key}"] = HTML.encode("utf-8")
        inputs = _inputs(f"minio://{BUCKET}/{key}")
    elif case == "other_tenant_file":  # the run's own id in another tenant's prefix
        key = f"tenants/long_chau/runs/{PARENT}/body.html"
        objects[f"{BUCKET}/{key}"] = HTML.encode("utf-8")
        inputs = _inputs(f"minio://{BUCKET}/{key}")
    elif case == "other_tenant_run":  # the run belongs to another tenant than the file
        run_tenant = "long_chau"
    elif case == "foreign_bucket":
        inputs = _inputs(f"minio://other-bucket/{KEY}")
    elif case == "over_cap":
        objects[f"{BUCKET}/{KEY}"] = b"a" * (MAIL_BODY_MAX_BYTES + 1)
    elif case == "missing_object":
        objects.pop(f"{BUCKET}/{KEY}")
    elif case == "not_utf8":
        objects[f"{BUCKET}/{KEY}"] = b"<p>\xff\xfe</p>"
    else:
        inputs = _inputs(f"minio://{BUCKET}/tenants/{TENANT}/runs/../body.html")
    approval = {**_approval(), "run_id": run_id}
    with pytest.raises(MailBodyUnavailable) as err:
        read_mail_body(_Store(inputs, tenant=run_tenant), approval)
    assert KEY not in repr(err.value) and not err.value.args


# ── the route ─────────────────────────────────────────────────────────────────────────────
P = SimpleNamespace(username="approver", tenant_id=TENANT, roles=["finance.approver"])


def _decider(monkeypatch, store, gate=None):
    from services.api import routes_approvals

    monkeypatch.setattr(routes_approvals, "_get_store", lambda: store)
    monkeypatch.setattr(routes_approvals, "_decidable",
                        lambda s, aid, p: (gate if gate is not None else []).append((aid, p))
                        or s.get_approval(aid))


@pytest.mark.asyncio
async def test_route_serves_a_decider_the_body_as_json_and_audits_it(objects, monkeypatch):
    from services.api import routes_approval_mail_body

    store = _Store(_inputs(), approval=_approval())
    gate: list = []
    _decider(monkeypatch, store, gate)
    res = await routes_approval_mail_body.approval_mail_body("ap1", P)
    assert res.status_code == 200 and res.media_type == "application/json"
    assert json.loads(res.body) == {"html": HTML}
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["cache-control"] == "private, no-store"
    assert gate == [("ap1", P)]
    assert store.audits == [{"run_id": RUN, "actor": "approver",
                             "event_type": "approval.mail_body_viewed",
                             "payload": {"approval_id": "ap1"}}]
    assert KEY not in res.body.decode() + json.dumps(store.audits)


@pytest.mark.asyncio
async def test_route_refuses_a_caller_the_decider_gates_refuse(objects, monkeypatch):
    from services.api import routes_approval_mail_body

    store = _Store(_inputs(), approval=_approval())

    def refuse(*_a, **_k):
        raise HTTPException(403, "not yours")  # tenant / assigned approver / role / SoD

    from services.api import routes_approvals

    monkeypatch.setattr(routes_approvals, "_get_store", lambda: store)
    monkeypatch.setattr(routes_approvals, "_decidable", refuse)
    monkeypatch.setattr(approval_mail_body, "read_mail_body",
                        lambda *a, **k: pytest.fail("read before the gate"))
    with pytest.raises(HTTPException) as err:
        await routes_approval_mail_body.approval_mail_body("ap1", P)
    assert err.value.status_code == 403 and store.audits == []


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["approved", "rejected", "cancelled"])
async def test_route_serves_the_body_only_while_the_approval_is_pending(
        objects, monkeypatch, status):
    from services.api import routes_approval_mail_body

    store = _Store(_inputs(), approval={**_approval(), "status": status})
    _decider(monkeypatch, store)
    with pytest.raises(HTTPException) as err:
        await routes_approval_mail_body.approval_mail_body("ap1", P)
    assert err.value.status_code == 409 and store.audits == []


@pytest.mark.asyncio
async def test_route_404_for_an_unknown_approval_a_non_mail_card_and_an_unreadable_body(
        objects, monkeypatch):
    from services.api import routes_approval_mail_body, routes_approvals

    monkeypatch.setattr(routes_approvals, "_get_store", lambda: _Store(_inputs()))
    with pytest.raises(HTTPException) as err:  # the REAL gate: unknown approval
        await routes_approval_mail_body.approval_mail_body("nope", P)
    assert err.value.status_code == 404

    for approval in (_approval(title="Duyệt", summary="x"),  # not a mail card
                     {**_approval(), "run_id": "run_gone"}):  # a run that is not there
        store = _Store(_inputs(), approval=approval)
        _decider(monkeypatch, store)
        with pytest.raises(HTTPException) as err:
            await routes_approval_mail_body.approval_mail_body("ap1", P)
        assert err.value.status_code == 404 and KEY not in str(err.value.detail)
        assert REF not in str(err.value.detail) and store.audits == []

    objects.pop(f"{BUCKET}/{KEY}")
    store = _Store(_inputs(), approval=_approval())
    _decider(monkeypatch, store)
    with pytest.raises(HTTPException) as err:
        await routes_approval_mail_body.approval_mail_body("ap1", P)
    assert err.value.status_code == 404 and store.audits == []


# ── mounted on the app, behind the permission ─────────────────────────────────────────────
@pytest.fixture
def client(monkeypatch):
    from services.api.app import app
    from services.api.auth import current_principal
    from services.runtime import rbac_permissions_store as rbac_store

    rbac_store.reset_store()
    yield app, TestClient(app, raise_server_exceptions=False), current_principal
    rbac_store.reset_store()
    app.dependency_overrides.pop(current_principal, None)


def _principal(*roles):
    from services.api.auth import Principal

    return Principal(username="approver", email="", name="Approver", roles=list(roles),
                     groups=[], tenant_id=TENANT)


def test_the_route_is_mounted_and_needs_the_decide_permission(objects, monkeypatch, client):
    app, http, current_principal = client
    _decider(monkeypatch, _Store(_inputs(), approval=_approval()))

    app.dependency_overrides[current_principal] = lambda: _principal("platform.admin")
    res = http.get("/approvals/ap1/mail-body")
    assert res.status_code == 200 and res.json() == {"html": HTML}
    assert res.headers["cache-control"] == "private, no-store"

    app.dependency_overrides[current_principal] = lambda: _principal("no.such.role")
    res = http.get("/approvals/ap1/mail-body")
    assert res.status_code == 403 and HTML not in res.text
