"""Spec work-intake T-20 — the ``/work-intake`` HTTP surface on real PostgreSQL.

Mounted on a LOCAL app in the ``_v2_bootstrap`` order (manage router first — the literal
``/manage`` / ``/export`` would otherwise be captured by ``/{intake_id}``), with the real
chain: dev-auth principal → kill switch → permission gate → ``work_intake`` store → error
mapping. Fakes: the object store (as ``test_feedback_api``) and the embedder (down ⇒ every
duplicate check is ``unavailable``, so the submit gate always needs the card answer).

Pinned (each red when its rule is removed): every contract operation is served and nothing
else (both directions) · kill switch on every route, before auth · a service principal is
403 on every route · no capability ⇒ 403 · cross-tenant / stranger ⇒ 404 · stale revision
⇒ 409 · submit without the duplicate answer ⇒ 409 with the check · incomplete ⇒ 422 naming
what is missing · file caps ⇒ 413 · 307 / stream download · manage = manage | view_all,
export / PATCH = manage only · reply: readable-but-not-allowed 403, stranger 404 · export
CSV-injection guard, json, cap 422 with total, audited · duplicate-check rate limit 429 ·
seed examples: per mode = the seed items in order, contract shape, submit gate, 422 mode.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

import services.runtime.work_intake as wi
from services.runtime.work_intake import examples as wi_examples

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "contracts" / "openapi" / "agentos-core.yaml"
EX = wi_examples.load()["examples"][0]
OWNER = "finance.approver"      # fptshop, work_intake.submit
OTHER = "finance.auditor"       # fptshop, same tenant, not the owner
CROSS = "builder.longchau"      # long_chau
ADMIN = "admin.platform"        # long_chau, platform.admin ⇒ manage + view_all
CSV_BYTES = b"ngay,so_tien\n2026-12-01,100\n"
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


class FakeS3:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.fail_presign = False

    def put_object(self, *, Bucket, Key, Body, ContentType):  # noqa: N803 — boto3 names
        self.objects[Key] = Body

    def get_object(self, *, Bucket, Key):  # noqa: N803
        return {"Body": io.BytesIO(self.objects[Key])}

    def generate_presigned_url(self, op, *, Params, ExpiresIn):  # noqa: N803
        if self.fail_presign:
            raise RuntimeError("presign unavailable")
        return "https://minio.example/presigned?sig=1"


def _down(_text):
    raise RuntimeError("embedder down")


def build_app() -> FastAPI:
    from services.api import routes_work_intake, routes_work_intake_bridge
    from services.api import routes_work_intake_manage
    from services.api.error_handlers import app_exception_handler, unexpected_exception_handler
    from services.api.errors import AppException

    app = FastAPI()
    app.include_router(routes_work_intake_manage.router)
    app.include_router(routes_work_intake.router)
    app.include_router(routes_work_intake_bridge.router)
    app.add_exception_handler(AppException, app_exception_handler)
    app.add_exception_handler(Exception, unexpected_exception_handler)
    return app


class Api:
    def __init__(self, client: TestClient, store, s3: FakeS3, monkeypatch) -> None:
        self.client, self.store, self.s3, self.mp = client, store, s3, monkeypatch

    def h(self, user: str = OWNER) -> dict:
        from services.api.auth import make_dev_token
        return {"Authorization": f"Bearer {make_dev_token(user)}"}

    def call(self, method: str, path: str, user: str = OWNER, expect: int | None = None,
             **kw):
        resp = self.client.request(method, f"/work-intake{path}", headers=self.h(user), **kw)
        if expect is not None:
            assert resp.status_code == expect, resp.text
        return resp

    def grant(self, user: str, *keys: str) -> None:
        """Give ``user`` extra work-intake permissions (as test_feedback_lead_export)."""
        from services.api import routes_work_intake as r
        real = r._allowed
        self.mp.setattr(r, "_allowed",
                        lambda p, key: (p.username == user and key in keys) or real(p, key))

    def rows(self, sql: str, params: tuple = ()) -> list[dict]:
        with self.store._conn() as c:
            return [dict(x) for x in self.store._fetchall(c, sql, params)]


@pytest.fixture
def api(pg_store, monkeypatch):
    with pg_store._conn() as c:
        for slug, name in (("fptshop", "FPTShop"), ("long_chau", "Long Châu")):
            pg_store._exec(c, "INSERT INTO tenants (slug, display_name) VALUES (%s, %s) "
                              "ON CONFLICT (slug) DO UPDATE SET display_name = EXCLUDED.display_name", (slug, name))
    monkeypatch.setenv("AGENTOS_WORK_INTAKE_ENABLED", "1")
    monkeypatch.setattr("services.runtime.intent.router.embed", _down)
    s3 = FakeS3()
    with patch("services.api.app._store", pg_store), \
            patch("services.infra.s3_client.get_s3_client", lambda: s3), \
            patch("services.infra.s3_client.get_s3_presign_client", lambda: s3), \
            patch("services.api.config_infra.get_s3_bucket_if_set", lambda: "bucket"):
        yield Api(TestClient(build_app(), raise_server_exceptions=False), pg_store, s3,
                  monkeypatch)


# ── flows over HTTP ───────────────────────────────────────────────────────────

def draft(api: Api, user: str = OWNER, title: str | None = None) -> dict:
    return api.call("POST", "", user, 201,
                    json={"title": title or EX["title"], "workplace_mode": "office"}).json()


def story(api: Api, t: dict, user: str = OWNER, **extra) -> dict:
    body = {"story": {**EX["story"], "pii_attested": True, **extra},
            "expected_revision": t["revision"]}
    return api.call("PUT", f"/{t['intake_id']}/story", user, 200, json=body).json()


def upload(api: Api, intake_id: str, user: str = OWNER, *, expect: int = 201,
           files=None, step_key: str = "s1"):
    files = files or [("files", ("mau.csv", CSV_BYTES, "text/csv"))]
    return api.call("POST", f"/{intake_id}/attachments", user, expect,
                    data={"role": "input", "step_key": step_key}, files=files)


def asking(api: Api, user: str = OWNER, title: str | None = None) -> tuple[str, int]:
    """A ticket in ``asking`` whose only missing piece is the duplicate answer."""
    t = story(api, draft(api, user, title), user)
    rev = upload(api, t["intake_id"], user).json()["revision"]
    t = story(api, {**t, "revision": rev}, user)  # the upload cleared pii_attested (D31)
    out = api.call("POST", f"/{t['intake_id']}/ask", user, 200,
                   json={"expected_revision": t["revision"]}).json()
    rev = out["intake"]["revision"]
    gate = api.call("POST", f"/{t['intake_id']}/submit", user, 422,
                    json={"expected_revision": rev}).json()["detail"]
    assert gate["error"] == "WORK_INTAKE_INCOMPLETE" and not gate["checklist"]
    if gate["six_ro"]:
        rev = api.call("PUT", f"/{t['intake_id']}/six-clear", user, 200,
                       json={"overrides": {f: "đã ghi" for f in gate["six_ro"]},
                             "expected_revision": rev}).json()["revision"]
    return t["intake_id"], rev


def submitted(api: Api, user: str = OWNER, title: str | None = None) -> dict:
    intake_id, rev = asking(api, user, title)
    check = api.call("GET", f"/{intake_id}", user, 200).json()["duplicate_check"]
    api.call("POST", f"/{intake_id}/duplicate-ack", user, 200,
             json={"check_id": check["check_id"], "choice": "proceed_different"})
    rev = api.call("GET", f"/{intake_id}", user, 200).json()["intake"]["revision"]
    return api.call("POST", f"/{intake_id}/submit", user, 200,
                    json={"expected_revision": rev}).json()


# ── routing ───────────────────────────────────────────────────────────────────

def _contract_ops() -> set[tuple[str, str]]:
    spec = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    return {(p, m.upper()) for p, item in spec["paths"].items()
            if p.startswith("/work-intake") for m in item if m in HTTP_METHODS}


def _served_ops(app) -> set[tuple[str, str]]:
    return {(r.path, m) for r in app.routes if isinstance(r, APIRoute)
            and r.path.startswith("/work-intake") for m in r.methods - {"HEAD", "OPTIONS"}}


def test_every_served_route_is_in_the_contract():
    from services.api.app import app
    assert _served_ops(app) - _contract_ops() == set()


def test_every_contract_operation_is_served():
    from services.api.app import app
    assert _contract_ops() - _served_ops(app) == set()


# ── seed examples (AD-17) ─────────────────────────────────────────────────────

def _contract_validator(name: str) -> Draft202012Validator:
    spec = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    return Draft202012Validator({**spec["components"]["schemas"][name],
                                 "components": spec["components"]})


@pytest.mark.parametrize("mode", wi.WORKPLACE_MODES)
def test_examples_are_the_seed_items_of_that_mode_in_order(api, mode):
    seed = wi_examples.load()
    body = api.call("GET", f"/examples?mode={mode}", OWNER, 200).json()
    assert body == {"version": seed["version"], "mode": mode,
                    "items": [e for e in seed["examples"] if e["mode"] == mode]}
    # vaccine / lab have no prototype example: an empty list, the Portal hides the box
    assert bool(body["items"]) is (mode in ("office", "fptshop", "longchau"))
    assert all("expected" not in e for e in body["items"])
    assert list(_contract_validator("WorkIntakeExamples").iter_errors(body)) == []


def test_examples_cover_the_whole_seed_once():
    seed = wi_examples.load()
    served = [e for m in wi.WORKPLACE_MODES for e in wi_examples.list_examples(m)["items"]]
    assert sorted(e["index"] for e in served) == list(range(len(seed["examples"]))) \
        and len(served) == 10


def test_examples_need_submit_and_a_known_mode(api):
    from services.api.auth import Principal
    resp = api.call("GET", "/examples?mode=nowhere", OWNER, 422)
    assert "mode" in resp.text
    api.call("GET", "/examples", OWNER, 422)
    _as(api, Principal(username="nobody", email="", name="", roles=[], groups=[],
                       tenant_id="fptshop"))
    assert api.client.get("/work-intake/examples?mode=office").status_code == 403


def test_literal_paths_are_not_captured_by_the_id_route(api):
    assert api.call("GET", "/settings", OWNER, 200).json()["enabled"] is True
    assert api.call("GET", "/mine", OWNER, 200).json()["items"] == []
    assert "items" in api.call("GET", "/manage", ADMIN, 200).json()
    resp = api.call("GET", "/export?format=csv", ADMIN, 200)
    assert resp.headers["cache-control"] == "no-store"


def test_settings_publish_the_one_sources(api):
    import services.runtime.work_intake as wi
    from services.runtime.work_intake import six_ro, story_schema
    body = api.call("GET", "/settings", OWNER, 200).json()
    assert body["transitions"] == {k: list(v) for k, v in wi.TRANSITIONS.items()}
    assert body["where_vocab"] == list(story_schema.WHERE)
    assert body["six_ro_fields"] == six_ro.field_specs()
    assert set(body["limits"]) == {"max_file_bytes", "max_ticket_bytes", "max_files",
                                   "max_files_per_step"}
    # D37 (review-s3 F-3): the approve form reads the runtime's approve set, not `lanes`
    assert body["approve_lanes"] == list(wi.APPROVE_LANES)
    assert "not_fit" in body["lanes"] and "not_fit" not in body["approve_lanes"]


def _opts(body: dict) -> list[tuple]:
    return [(o["mode"], o["chain"], o["chain_name"]) for o in body["workplace_options"]]


def test_settings_offer_the_workplace_options_of_the_callers_tenant(api):
    """UAT 16-17/12: FPTShop sees Văn phòng + Shop; Long Châu sees Văn phòng + Nhà thuốc +
    Tiêm chủng + Lab (all of chain Long Châu); the frt hub sees one office per chain."""
    from services.api import routes_work_intake as r
    from services.runtime.work_intake import store as wi_store

    body = api.call("GET", "/settings", OWNER, 200).json()
    assert body["workplace_modes"] == ["office", "fptshop"]
    assert _opts(body) == [("office", "fptshop", "FPTShop"), ("fptshop", "fptshop", "FPTShop")]
    api.grant(CROSS, "work_intake.submit")
    body = api.call("GET", "/settings", CROSS, 200).json()
    assert body["workplace_modes"] == ["office", "longchau", "vaccine", "lab"]
    assert _opts(body) == [(m, "long_chau", "Long Châu")
                           for m in ("office", "longchau", "vaccine", "lab")]
    with patch("services.api.app._store", api.store):
        hub = r.get_work_intake_settings(wi_store.Viewer(sub="hub", tenant_id="frt"))
    assert hub["workplace_modes"] == ["office"]
    assert _opts(hub) == [("office", "fptshop", "FPTShop"), ("office", "long_chau", "Long Châu")]
    assert list(_contract_validator("WorkIntakeSettings").iter_errors(body)) == []


def test_create_stores_the_chain_and_a_foreign_chain_is_a_422(api):
    t = draft(api, CROSS)
    assert (t["workplace_chain"], t["workplace_chain_name"]) == ("long_chau", "Long Châu")
    assert api.rows("SELECT workplace_chain FROM work_intake WHERE intake_id = %s",
                    (t["intake_id"],))[0]["workplace_chain"] == "long_chau"
    resp = api.call("POST", "", OWNER, 422, json={"title": "x", "workplace_mode": "office",
                                                  "workplace_chain": "long_chau"})
    assert "workplace_chain" in resp.text
    assert list(_contract_validator("WorkIntake").iter_errors(t)) == []


def test_manage_and_export_filter_by_chain(api):
    mine, theirs = draft(api, OWNER), draft(api, CROSS)
    api.rows("UPDATE work_intake SET submitted_at = now() RETURNING 1")
    api.rows("UPDATE work_intake SET workplace_chain = NULL WHERE intake_id = %s RETURNING 1",
             (mine["intake_id"],))  # an old row: NULL = its own tenant (fptshop)
    got = api.call("GET", "/manage?workplace_chain=fptshop", ADMIN, 200).json()["items"]
    assert [i["intake_id"] for i in got] == [mine["intake_id"]]
    assert (got[0]["workplace_chain"], got[0]["workplace_chain_name"]) == ("fptshop", "FPTShop")
    got = api.call("GET", "/manage?workplace_chain=long_chau", ADMIN, 200).json()["items"]
    assert [i["intake_id"] for i in got] == [theirs["intake_id"]]
    api.call("GET", "/manage?workplace_chain=Long Chau!", ADMIN, 422)
    rows = api.call("GET", "/export?format=json&workplace_chain=long_chau", ADMIN, 200).json()
    assert [d["intake"]["intake_id"] for d in rows] == [theirs["intake_id"]]


def test_a_mode_outside_the_callers_tenant_is_a_422(api):
    for mode in ("longchau", "vaccine", "lab"):
        resp = api.call("POST", "", OWNER, 422, json={"title": "x", "workplace_mode": mode})
        assert "workplace_mode" in resp.text
    t = draft(api)
    body = {"story": {}, "workplace_mode": "vaccine", "expected_revision": t["revision"]}
    api.call("PUT", f"/{t['intake_id']}/story", OWNER, 422, json=body)
    body["workplace_mode"] = "fptshop"
    assert api.call("PUT", f"/{t['intake_id']}/story", OWNER, 200,
                    json=body).json()["workplace_mode"] == "fptshop"


ALL_ROUTES = [("GET", "/settings"), ("GET", "/examples?mode=office"), ("POST", ""),
              ("GET", "/mine"), ("GET", "/manage"), ("GET", "/export"), ("GET", "/wi_x"), ("PATCH", "/wi_x"),
              ("PUT", "/wi_x/story"), ("POST", "/wi_x/attachments"),
              ("GET", "/wi_x/attachments/wia_x"), ("DELETE", "/wi_x/attachments/wia_x"),
              ("POST", "/wi_x/ask"), ("PUT", "/wi_x/answers"), ("PUT", "/wi_x/six-clear"),
              ("POST", "/wi_x/duplicate-check"), ("POST", "/wi_x/duplicate-ack"),
              ("POST", "/wi_x/submit"), ("POST", "/wi_x/withdraw"),
              ("POST", "/wi_x/replies"), ("GET", "/wi_x/teach-brief"),
              ("POST", "/wi_x/teach-link")]


@pytest.mark.parametrize("method,path", ALL_ROUTES)
def test_kill_switch_hides_every_route_before_auth(api, method, path):
    api.mp.setenv("AGENTOS_WORK_INTAKE_ENABLED", "0")
    resp = api.client.request(method, f"/work-intake{path}")  # no token at all
    assert resp.status_code == 404
    assert resp.json()["detail"]["error"] == "WORK_INTAKE_DISABLED"


def _as(api: Api, principal) -> None:
    from services.api.auth import current_principal
    api.client.app.dependency_overrides[current_principal] = lambda: principal


@pytest.mark.parametrize("roles,scopes", [((), ()),
                                          (("platform.admin",), ("work_intake.manage",))])
@pytest.mark.parametrize("method,path", ALL_ROUTES)
def test_a_service_principal_is_refused_everywhere(api, method, path, roles, scopes):
    """Even carrying admin roles + scopes and a tenant: the refusal is the route's own,
    not an accident of an empty role list."""
    from services.api.auth import Principal
    _as(api, Principal(username="svc.worker", email="", name="", roles=list(roles),
                       groups=[], kind="service", scopes=scopes, tenant_id="fptshop"))
    resp = api.client.request(method, f"/work-intake{path}", json={})
    assert resp.status_code == 403, resp.text


def test_no_capability_is_403_not_a_store_call(api):
    from services.api.auth import Principal
    _as(api, Principal(username="nobody", email="", name="", roles=[], groups=[],
                       tenant_id="fptshop"))
    for method, path in (("GET", "/settings"), ("POST", ""), ("GET", "/wi_x")):
        assert api.client.request(method, f"/work-intake{path}",
                                  json={}).status_code == 403
    assert api.rows("SELECT * FROM work_intake") == []


def test_a_submitter_is_not_the_team(api):
    t = submitted(api)
    api.call("GET", "/manage", OWNER, 403)
    api.call("GET", "/export", OWNER, 403)
    api.call("PATCH", f"/{t['intake_id']}", OWNER, 403, json={"status": "triaging"})


def test_view_all_reads_the_queue_but_never_writes(api):
    t = submitted(api)
    api.grant(OTHER, "work_intake.view_all")
    assert [i["intake_id"] for i in api.call("GET", "/manage", OTHER, 200).json()["items"]] \
        == [t["intake_id"]]
    api.call("GET", f"/{t['intake_id']}", OTHER, 200)
    api.call("GET", "/export", OTHER, 403)
    api.call("PATCH", f"/{t['intake_id']}", OTHER, 403, json={"status": "triaging"})
    api.call("POST", f"/{t['intake_id']}/replies", OTHER, 403, json={"body": "xin chào"})


# ── D44: a lead reads only its domain's tickets ───────────────────────────────

def _domains_by_user(api, table: dict) -> None:
    """Answer the domain scope per user (what ``principal_pairs`` — roles + assignment rows —
    would), at the route's one seam; the permission checks stay the real ones."""
    def fake(p, *, skill_type=None):
        return frozenset(d for d, rank in table.get(p.username, ())
                         if skill_type is None or rank == skill_type)
    api.mp.setattr("services.api.routes_work_intake._dom", fake)


def test_create_stores_the_submitters_domains_from_principal_pairs(api):
    _domains_by_user(api, {OWNER: {("finance", "approver"), ("hr", "operator")}})
    t = draft(api)
    row = api.rows("SELECT submitter_domains FROM work_intake WHERE intake_id = %s",
                   (t["intake_id"],))[0]
    assert list(row["submitter_domains"]) == ["finance", "hr"]


def test_the_real_scope_reads_principal_pairs(api):
    from services.api import work_intake_scope
    from services.api.auth import Principal
    api.mp.setattr("services.api.authz_evaluator.principal_pairs",
                   lambda p: {("hr", "lead"), ("finance", "operator")})
    p = Principal(username="x", email="", name="", roles=[], groups=[], tenant_id="fptshop")
    assert work_intake_scope.domains_of(p) == {"hr", "finance"}
    assert work_intake_scope.domains_of(p, skill_type="lead") == {"hr"}


def test_a_lead_sees_its_domain_only_and_admin_sees_all(api):
    _domains_by_user(api, {OWNER: {("finance", "approver")}, OTHER: {("hr", "lead")}})
    api.grant(OTHER, "work_intake.manage")
    fin = submitted(api)["intake_id"]
    # OTHER leads hr, the ticket is finance ⇒ empty queue and export, detail / PATCH are 404
    assert api.call("GET", "/manage", OTHER, 200).json()["items"] == []
    assert api.call("GET", "/export?format=json", OTHER, 200).json() == []
    api.call("GET", f"/{fin}", OTHER, 404)
    api.call("PATCH", f"/{fin}", OTHER, 404, json={"status": "triaging"})
    for method, path, body in (("GET", "/attachments/wia_0000000000000000", None),
                               ("POST", "/replies", {"body": "lead mảng khác"}),
                               ("GET", "/teach-brief", None),
                               ("POST", "/teach-link", {"session_id": "ts_x"})):
        resp = api.call(method, f"/{fin}{path}", OTHER, json=body)
        assert resp.status_code == 404, (path, resp.text)  # every team door, not only _load's
    # the same person leading finance reads and works the ticket
    _domains_by_user(api, {OWNER: {("finance", "approver")}, OTHER: {("finance", "lead")}})
    assert [i["intake_id"] for i in api.call("GET", "/manage", OTHER, 200).json()["items"]] \
        == [fin]
    assert len(api.call("GET", "/export?format=json", OTHER, 200).json()) == 1
    api.call("GET", f"/{fin}", OTHER, 200)
    api.call("PATCH", f"/{fin}", OTHER, 200, json={"status": "triaging"})
    # a ticket without domains: only admin (view_all) reads it
    _domains_by_user(api, {})
    bare = submitted(api, title="Không mảng")["intake_id"]
    assert api.call("GET", "/manage", OTHER, 200).json()["items"] == []
    api.call("GET", f"/{bare}", OTHER, 404)
    ids = [i["intake_id"] for i in api.call("GET", "/manage", ADMIN, 200).json()["items"]]
    assert {fin, bare} <= set(ids)


# ── read rule + revision ─────────────────────────────────────────────────────

def test_cross_tenant_and_strangers_get_404(api):
    t = draft(api)
    for user in (CROSS, OTHER):
        for method, path, body in (("GET", "", None), ("PUT", "/story",
                                   {"story": EX["story"], "expected_revision": 1}),
                                   ("POST", "/withdraw", {}),
                                   ("DELETE", "/attachments/wia_0000000000000000", None)):
            resp = api.call(method, f"/{t['intake_id']}{path}", user, json=body)
            assert resp.status_code == 404, (user, path, resp.text)
            assert resp.json()["detail"]["error"] == "WORK_INTAKE_NOT_FOUND"
    assert api.call("GET", f"/{t['intake_id']}", ADMIN, 200).json()["intake"]["status"] == "draft"


def test_create_needs_a_tenant(api):
    from services.api.auth import Principal
    _as(api, Principal(username=OWNER, email="", name="", roles=["finance.approver"],
                       groups=[]))
    resp = api.client.post("/work-intake", json={"title": "x", "workplace_mode": "office"})
    assert resp.status_code == 403 and resp.json()["detail"]["error"] == "NO_TENANT"


def test_a_stale_revision_is_409(api):
    t = story(api, draft(api))
    resp = api.call("PUT", f"/{t['intake_id']}/story", OWNER, 409,
                    json={"story": EX["story"], "expected_revision": t["revision"] - 1})
    assert resp.json()["detail"]["error"] == "WORK_INTAKE_STALE_REVISION"


def test_unknown_story_key_is_422(api):
    t = draft(api)
    api.call("PUT", f"/{t['intake_id']}/story", OWNER, 422,
             json={"story": {**EX["story"], "nope": 1}, "expected_revision": 1})


# ── files ────────────────────────────────────────────────────────────────────

def test_upload_returns_files_and_revision_and_download_redirects(api):
    t = story(api, draft(api))
    out = upload(api, t["intake_id"]).json()
    assert set(out) == {"attachments", "revision"} and out["revision"] == t["revision"] + 1
    att = out["attachments"][0]["attachment_id"]
    resp = api.call("GET", f"/{t['intake_id']}/attachments/{att}", OWNER, 307,
                    follow_redirects=False)
    assert resp.headers["location"].startswith("https://minio.example/")
    api.s3.fail_presign = True
    resp = api.call("GET", f"/{t['intake_id']}/attachments/{att}", OWNER, 200)
    assert resp.content == CSV_BYTES and resp.headers["x-content-type-options"] == "nosniff"
    api.call("GET", f"/{t['intake_id']}/attachments/{att}", CROSS, 404)
    gone = api.call("DELETE", f"/{t['intake_id']}/attachments/{att}", OWNER, 200).json()
    assert gone == {"revision": out["revision"] + 1}


def test_file_caps_are_413(api):
    t = story(api, draft(api))
    api.mp.setenv("AGENTOS_WORK_INTAKE_MAX_FILE_BYTES", "8")
    resp = upload(api, t["intake_id"], expect=413)
    assert resp.json()["detail"]["error"] == "FILE_TOO_LARGE"
    api.mp.delenv("AGENTOS_WORK_INTAKE_MAX_FILE_BYTES")
    api.mp.setenv("AGENTOS_WORK_INTAKE_MAX_FILES_PER_STEP", "1")
    upload(api, t["intake_id"])
    resp = upload(api, t["intake_id"], expect=413)
    assert resp.json()["detail"]["error"] == "WORK_INTAKE_TOO_LARGE"
    assert len(api.rows("SELECT * FROM work_intake_attachments")) == 1


def test_a_wrong_file_type_is_422(api):
    t = story(api, draft(api))
    resp = upload(api, t["intake_id"], expect=422,
                  files=[("files", ("x.exe", b"MZ\x90\x00", "application/octet-stream"))])
    assert resp.json()["detail"]["error"] == "WORK_INTAKE_FILE_TYPE"


# ── submit gate ──────────────────────────────────────────────────────────────

def test_submit_needs_the_duplicate_answer_then_gets_a_code(api):
    intake_id, rev = asking(api)
    body = api.call("POST", f"/{intake_id}/submit", OWNER, 409,
                    json={"expected_revision": rev}).json()["detail"]
    assert body["error"] == "WORK_INTAKE_DUPLICATE_ACK_REQUIRED"
    check = body["duplicate_check"]
    assert check["status"] == "unavailable"
    api.call("POST", f"/{intake_id}/duplicate-ack", OWNER, 409,
             json={"check_id": "chk_stale", "choice": "proceed_different"})
    api.call("POST", f"/{intake_id}/duplicate-ack", OWNER, 200,
             json={"check_id": check["check_id"], "choice": "proceed_different"})
    rev = api.call("GET", f"/{intake_id}", OWNER, 200).json()["intake"]["revision"]
    done = api.call("POST", f"/{intake_id}/submit", OWNER, 200,
                    json={"expected_revision": rev}).json()
    assert done["status"] == "submitted" and done["code"].startswith("OS-")
    assert [i["intake_id"] for i in api.call("GET", "/mine", OWNER, 200).json()["items"]] \
        == [intake_id]


def test_duplicate_check_is_rate_limited_per_person(api):
    from services.api import routes_work_intake as r
    seen = []
    api.mp.setattr(r, "check_tenant_limit",
                   lambda tenant, key, limit, window: seen.append((tenant, key, limit, window))
                   or False)
    t = draft(api)
    resp = api.call("POST", f"/{t['intake_id']}/duplicate-check", OWNER, 429, json={})
    assert resp.json()["detail"]["error"] == "WORK_INTAKE_RATE_LIMITED"
    assert seen == [("fptshop", f"work_intake_dup:{OWNER}", 30, 3600)]
    api.mp.setattr(r, "check_tenant_limit", lambda *a: True)
    out = api.call("POST", f"/{t['intake_id']}/duplicate-check", OWNER, 200, json={}).json()
    assert out["status"] == "unavailable"


# ── team: PATCH, replies ─────────────────────────────────────────────────────

def test_team_patch_and_reply_rules(api):
    t = submitted(api)
    iid = t["intake_id"]
    api.call("PATCH", f"/{iid}", ADMIN, 409, json={"status": "in_build"})  # not a move from submitted
    api.call("PATCH", f"/{iid}", ADMIN, 422, json={"status": "need_info"})  # needs a reason
    out = api.call("PATCH", f"/{iid}", ADMIN, 200,
                   json={"status": "need_info", "reply": "Thiếu file kết quả",
                         "pic_sub": OTHER}).json()
    assert out["status"] == "need_info" and out["pic_sub"] == OTHER
    reply = api.call("POST", f"/{iid}/replies", OWNER, 201, json={"body": "Đã bổ sung"}).json()
    assert set(reply) == {"event", "revision"} and reply["event"]["actor_kind"] == "submitter"
    assert api.call("GET", f"/{iid}", OWNER, 200).json()["intake"]["status"] == "need_info"
    api.call("GET", f"/{iid}", OTHER, 200)  # the PIC reads …
    api.call("POST", f"/{iid}/replies", OTHER, 403, json={"body": "PIC"})  # … never replies
    api.call("POST", f"/{iid}/replies", CROSS, 404, json={"body": "lạ"})
    api.call("POST", f"/{iid}/replies", ADMIN, 201, json={"body": "team"})


# ── export ───────────────────────────────────────────────────────────────────

def test_export_guards_formula_cells_and_is_audited(api):
    evil = "=SUM(1+2) đối soát quỹ"
    submitted(api, title=evil)
    resp = api.call("GET", "/export?format=csv", ADMIN, 200)
    assert resp.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(resp.content.decode("utf-8-sig"))))
    title = rows[0].index("Tiêu đề")
    assert rows[1][title] == "'" + evil
    assert "attachment" in resp.headers["content-disposition"]
    audit = api.rows("SELECT payload_json FROM audit_events WHERE event_type = %s",
                     ("work_intake.exported",))
    assert len(audit) == 1
    detail = api.call("GET", "/export?format=json", ADMIN, 200).json()
    assert len(detail) == 1 and "events" not in detail[0]
    assert api.call("GET", "/export?format=xlsx", ADMIN, 200).content[:2] == b"PK"
    api.call("GET", "/export?format=pdf", ADMIN, 422)
    api.call("GET", "/export?status=nope", ADMIN, 422)


def test_export_over_the_cap_is_a_loud_422(api):
    from services.runtime.work_intake import export as wi_export
    submitted(api)
    api.mp.setattr(wi_export, "MAX_ROWS", 0)
    body = api.call("GET", "/export?format=csv", ADMIN, 422).json()["detail"]
    assert body["total"] == 1 and body["max_rows"] == 0
