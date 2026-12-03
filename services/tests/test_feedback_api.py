"""Spec platform-feedback T-5 — the ``/feedback`` HTTP surface on real PostgreSQL.

Mounted on a LOCAL app (same shape as ``test_issues_api.py``): the real dependency
chain (dev-auth principal → kill switch → permission gate → store), the real
schema (``platform_feedback*``, ``audit_events``), the real error mapping. Only
the object store is a fake: ``services.infra.s3_client.get_s3_client`` /
``get_s3_presign_client`` + ``services.api.config_infra.get_s3_bucket_if_set``
(``routes_uploads._store_upload_to_object_store`` imports both lazily).

Pinned: no ``/api`` prefix · deny-by-default · kill switch on EVERY route ·
contract key sets · file rules (count, bytes, type, magic, basename) · 502 leaves
no row · redaction before storage (and a redactor failure stores nothing) ·
reporter isolation (404, not 403) · triage = a human with ``feedback.triage``
(admin-class); ANY service principal is refused, whatever its scopes (AD-5, phase 1)
· list rows carry no
``context`` (``FeedbackSummary``) · one closed rule for both reply doors.
"""
from __future__ import annotations

import io
import json
import re
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

TENANT = "fptshop"
REPORTER = "finance.approver"        # fptshop
OTHER = "finance.auditor"            # fptshop — same tenant, not the reporter
ADMIN = "admin.platform"             # long_chau, platform.admin → feedback.triage
CROSS = "builder.longchau"           # long_chau
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 32
FAKE_EMAIL = "user" + "@" + "example.com"
FAKE_PHONE = "09" + "00000000"
UI_LABELS = "Bấm Lưu thì Màn Hình Phê Duyệt Hóa Đơn treo"
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")

FEEDBACK_KEYS = {"feedback_id", "code", "tenant_id", "reporter_sub", "category",
                 "severity", "status", "description", "context", "ai_category",
                 "ai_summary", "jira_key", "created_at", "updated_at"}
SUMMARY_KEYS = FEEDBACK_KEYS - {"context"}
EVENT_KEYS = {"event_id", "feedback_id", "actor_kind", "kind", "from_status",
              "to_status", "body", "created_at"}
ATTACHMENT_KEYS = {"attachment_id", "feedback_id", "event_id", "kind", "file_name",
                   "content_type", "size_bytes", "created_at"}


class FakeS3:
    """In-memory object store with a failure switch and a presign log."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.presigned: list[dict] = []
        self.fail_put = False
        self.fail_presign = False

    def put_object(self, *, Bucket, Key, Body, ContentType):  # noqa: N803 — boto3 names
        if self.fail_put:
            raise RuntimeError("minio down")
        self.objects[Key] = Body

    def get_object(self, *, Bucket, Key):  # noqa: N803
        return {"Body": io.BytesIO(self.objects[Key])}

    def generate_presigned_url(self, op, *, Params, ExpiresIn):  # noqa: N803
        if self.fail_presign:
            raise RuntimeError("presign unavailable")
        self.presigned.append(Params)
        return "https://minio.example/presigned?sig=1"


@pytest.fixture
def api(pg_store):
    """``(client, headers, store, s3)`` on a local app carrying the /feedback routers, in
    the ``_v2_bootstrap`` order (export first — ``/{feedback_id}`` would capture it)."""
    from services.api import routes_feedback, routes_feedback_export
    from services.api.auth import make_dev_token
    from services.api.error_handlers import app_exception_handler, unexpected_exception_handler
    from services.api.errors import AppException

    app = FastAPI()
    app.include_router(routes_feedback_export.router)
    app.include_router(routes_feedback.router)
    app.add_exception_handler(AppException, app_exception_handler)
    # The app's catch-all (register_error_handlers): an unexpected error is a JSON 500.
    app.add_exception_handler(Exception, unexpected_exception_handler)
    s3 = FakeS3()

    def headers(user: str = REPORTER) -> dict:
        return {"Authorization": f"Bearer {make_dev_token(user)}"}

    with patch("services.api.app._store", pg_store), \
            patch("services.infra.s3_client.get_s3_client", lambda: s3), \
            patch("services.infra.s3_client.get_s3_presign_client", lambda: s3), \
            patch("services.api.config_infra.get_s3_bucket_if_set", lambda: "bucket"):
        yield TestClient(app, raise_server_exceptions=False), headers, pg_store, s3


def submit(api, user: str = REPORTER, *, files=None, expect: int = 201, **over) -> dict:
    client, headers, _, _ = api
    data = {"category": "bug", "severity": "major",
            "description": "Bấm Lưu thì trang trắng", **over}
    resp = client.post("/feedback", data=data, files=files or None, headers=headers(user))
    assert resp.status_code == expect, resp.text
    return resp.json()


def _rows(store, sql: str, params: tuple = ()) -> list[dict]:
    with store._conn() as c:
        return [dict(r) for r in store._fetchall(c, sql, params)]


#: Scope sets a service principal may carry — none of them admits it (AD-5).
SERVICE_SCOPES = [(), ("feedback.triage",), ("openid", "kb-regression-replay"),
                  ("feedback.triage", "feedback.submit")]


def _service_client(api, scopes: tuple[str, ...]):
    """A client whose caller is a ``kind=service`` principal (no roles, no tenant)."""
    from services.api.auth import current_principal
    client = api[0]
    client.app.dependency_overrides[current_principal] = lambda: _service(scopes)
    return client


def _service(scopes: tuple[str, ...]):
    from services.api.auth import Principal
    return Principal(username="svc.ai-team", email="", name="", roles=[], groups=[],
                     kind="service", scopes=scopes)


class TestRouting:
    ROUTES = [("get", "/feedback/settings"), ("post", "/feedback"),
              ("get", "/feedback/mine"), ("get", "/feedback/triage"),
              ("get", "/feedback/domain"), ("get", "/feedback/export"),
              ("get", "/feedback/fb_x"), ("patch", "/feedback/fb_x"),
              ("post", "/feedback/fb_x/replies"),
              ("get", "/feedback/fb_x/attachments/fba_x")]

    def test_routes_are_registered_without_the_api_prefix(self, api):
        client, headers, _, _ = api
        assert client.get("/api/feedback/settings", headers=headers()).status_code == 404
        assert client.get("/feedback/settings", headers=headers()).status_code == 200

    @pytest.mark.parametrize("method,path", ROUTES)
    def test_every_route_denies_an_anonymous_caller(self, api, method, path):
        resp = getattr(api[0], method)(path)
        assert resp.status_code == 401, f"{method.upper()} {path} is not gated"

    @pytest.mark.parametrize("method,path", ROUTES)
    def test_the_kill_switch_hides_every_route(self, api, monkeypatch, method, path):
        monkeypatch.setenv("AGENTOS_FEEDBACK_ENABLED", "false")
        client, headers, _, _ = api
        resp = getattr(client, method)(path, headers=headers())
        assert resp.status_code == 404, resp.text
        assert resp.json()["detail"]["error"] == "FEEDBACK_DISABLED"

    def test_static_paths_are_not_swallowed_by_the_id_route(self, api):
        client, headers, _, _ = api
        mine = client.get("/feedback/mine", headers=headers())
        assert mine.status_code == 200 and set(mine.json()) == {
            "items", "next_cursor", "has_more"}

    def test_the_settings_shape_is_the_contract(self, api):
        client, headers, _, _ = api
        body = client.get("/feedback/settings", headers=headers()).json()
        assert body["enabled"] is True
        assert set(body["limits"]) == {"max_files", "max_total_bytes", "max_description",
                                       "max_reply", "max_recording_seconds", "allowed_types",
                                       "attachment_retention_days", "closed_retention_days"}
        assert (body["limits"]["attachment_retention_days"],
                body["limits"]["closed_retention_days"]) == (90, 30)  # R-16 defaults
        assert body["limits"]["max_files"] == 5
        assert body["limits"]["max_reply"] == 4000
        assert body["limits"]["max_total_bytes"] == 50 * 1024 * 1024
        assert "image/svg+xml" not in body["limits"]["allowed_types"]


class TestCreate:
    def test_a_report_gets_a_unique_code_and_the_exact_contract_shape(self, api):
        first = submit(api)
        second = submit(api, category="suggestion", severity="minor")
        assert set(first) == FEEDBACK_KEYS
        assert re.match(r"^FB-\d{4,}$", first["code"])
        assert first["code"] != second["code"]
        assert first["status"] == "received" and first["tenant_id"] == TENANT
        assert first["reporter_sub"] == REPORTER
        assert first["ai_category"] is None and first["jira_key"] is None

    def test_files_land_under_the_tenant_feedback_prefix_with_audit(self, api):
        _, _, store, s3 = api
        fb = submit(api, files=[("files", ("../shot.png", PNG, "image/png")),
                                ("files", ("rec.webm", WEBM, "video/webm;codecs=vp9"))])
        prefix = f"tenants/{TENANT}/feedback/{fb['feedback_id']}/"
        assert len(s3.objects) == 2 and all(k.startswith(prefix) for k in s3.objects)
        rows = _rows(store, "SELECT kind, file_name, content_type, event_id FROM "
                            "platform_feedback_attachments WHERE feedback_id = %s "
                            "ORDER BY kind", (fb["feedback_id"],))
        assert [(r["kind"], r["file_name"]) for r in rows] == [
            ("recording", "rec.webm"), ("screenshot", "shot.png")]
        assert rows[1]["content_type"] == "image/png" and rows[0]["event_id"]
        audit = _rows(store, "SELECT payload_json FROM audit_events WHERE event_type = "
                             "'feedback.created'")
        assert len(audit) == 1

    def test_the_description_and_context_are_stored_redacted(self, api):
        _, _, store, _ = api
        ctx = json.dumps({"route": "/runs", "user_agent": USER_AGENT, "console": [
            {"level": "error", "message": f"Workflow Detail Page mail {FAKE_EMAIL}",
             "at": "2026-11-03T10:15:30.123Z"}]})
        fb = submit(api, description=f"{UI_LABELS}, gửi {FAKE_EMAIL} hoặc gọi {FAKE_PHONE}",
                    context=ctx)
        row = _rows(store, "SELECT description, context::text AS ctx FROM "
                           "platform_feedback WHERE feedback_id = %s", (fb["feedback_id"],))[0]
        for raw in (FAKE_EMAIL, FAKE_PHONE):
            assert raw not in row["description"] and raw not in row["ctx"]
        # UI labels and the client-generated fields survive (review pass 1 finding 1).
        assert row["description"].startswith(UI_LABELS + ", gửi «")
        assert fb["context"]["route"] == "/runs"
        assert fb["context"]["user_agent"] == USER_AGENT
        assert fb["context"]["console"][0]["message"].startswith("Workflow Detail Page mail «")

    def test_a_redactor_failure_is_a_500_and_stores_nothing(self, api):
        _, _, store, _ = api
        with patch("services.runtime.feedback.store.redact_text",
                   side_effect=RuntimeError("ner down")):
            submit(api, expect=500)
        assert _rows(store, "SELECT 1 FROM platform_feedback") == []

    def test_a_sixth_file_is_a_422(self, api):
        files = [("files", (f"s{i}.png", PNG, "image/png")) for i in range(6)]
        body = submit(api, files=files, expect=422)
        assert body["detail"]["error"] == "FEEDBACK_INVALID"

    def test_files_over_the_total_budget_are_a_413(self, api):
        with patch("services.api._feedback_forms.MAX_TOTAL_BYTES", 64):
            together = submit(api, expect=413, files=[
                ("files", ("a.png", PNG, "image/png")), ("files", ("b.png", PNG, "image/png"))])
            alone = submit(api, expect=413, files=[
                ("files", ("big.png", PNG + b"\x00" * 64, "image/png"))])
        assert together["detail"]["error"] == "FEEDBACK_TOO_LARGE"
        assert alone["detail"]["error"] == "FILE_TOO_LARGE"

    @pytest.mark.parametrize("name,content,ctype", [
        ("x.svg", b"<svg onload=alert(1)/>", "image/svg+xml"),
        ("x.html", b"<script></script>", "text/html"),
        ("x.exe", b"MZ\x90\x00", "application/octet-stream"),
        ("x.png", b"not a png at all", "image/png"),            # magic bytes
        ("x.png", PNG, "image/jpeg"),                            # declared type ≠ extension
        ("x.log", b"\xff\xfe\xfa", "text/plain"),                # not UTF-8
    ])
    def test_a_disallowed_or_mismatched_file_is_a_422(self, api, name, content, ctype):
        body = submit(api, expect=422, files=[("files", (name, content, ctype))])
        assert body["detail"]["error"] == "FEEDBACK_FILE_TYPE"

    @pytest.mark.parametrize("name", [".hidden.png", ".."])
    def test_a_bad_file_name_is_a_422(self, api, name):
        submit(api, expect=422, files=[("files", (name, PNG, "image/png"))])

    def test_a_log_file_sent_as_octet_stream_is_accepted_as_text(self, api):
        fb = submit(api, files=[("files", ("app.log", b"ERR boom\n", "application/octet-stream"))])
        rows = _rows(api[2], "SELECT kind, content_type FROM platform_feedback_attachments "
                             "WHERE feedback_id = %s", (fb["feedback_id"],))
        assert rows == [{"kind": "file", "content_type": "text/plain"}]

    def test_an_object_store_failure_is_a_502_and_leaves_no_row(self, api):
        _, _, store, s3 = api
        s3.fail_put = True
        body = submit(api, expect=502, files=[("files", ("s.png", PNG, "image/png"))])
        assert body["detail"]["error"] == "OBJECT_STORE_UNAVAILABLE"
        assert _rows(store, "SELECT 1 FROM platform_feedback") == []
        assert _rows(store, "SELECT 1 FROM platform_feedback_attachments") == []

    def test_no_bucket_refuses_files_but_accepts_text_only(self, api):
        with patch("services.api.config_infra.get_s3_bucket_if_set", lambda: None):
            submit(api, expect=502, files=[("files", ("s.png", PNG, "image/png"))])
            assert submit(api)["status"] == "received"

    @pytest.mark.parametrize("over", [
        {"category": "nonsense"}, {"severity": "urgent"}, {"description": "   "},
        {"description": "x" * 4001}, {"context": "[1, 2]"}, {"context": "{not json"},
        {"context": '{"note": {"k": 1}}'},
        {"context": '{"console": [' + ",".join(["{}"] * 51) + "]}"},
    ])
    def test_invalid_fields_are_a_422(self, api, over):
        body = submit(api, expect=422, **over)
        assert body["detail"]["error"] == "FEEDBACK_INVALID"


class TestReadAndScope:
    def test_mine_lists_only_the_callers_reports(self, api):
        client, headers, _, _ = api
        mine = submit(api)
        submit(api, user=OTHER)
        page = client.get("/feedback/mine", headers=headers()).json()
        assert [i["feedback_id"] for i in page["items"]] == [mine["feedback_id"]]
        assert page["has_more"] is False and page["next_cursor"] is None
        assert [set(i) for i in page["items"]] == [SUMMARY_KEYS]   # no context in lists

    @pytest.mark.parametrize("user", [OTHER, CROSS])
    def test_someone_elses_report_is_a_404(self, api, user):
        client, headers, _, _ = api
        fb = submit(api)
        resp = client.get(f"/feedback/{fb['feedback_id']}", headers=headers(user))
        assert resp.status_code == 404, resp.text
        assert resp.json()["detail"]["error"] == "FEEDBACK_NOT_FOUND"

    def test_the_detail_is_the_contract_shape(self, api):
        client, headers, _, _ = api
        fb = submit(api, files=[("files", ("s.png", PNG, "image/png"))])
        body = client.get(f"/feedback/{fb['feedback_id']}", headers=headers()).json()
        assert set(body) == {"feedback", "events", "attachments", "expired_attachments"}
        assert body["expired_attachments"] == 0
        assert set(body["feedback"]) == FEEDBACK_KEYS
        assert [set(e) for e in body["events"]] == [EVENT_KEYS]
        assert body["events"][0]["kind"] == "created"
        assert [set(a) for a in body["attachments"]] == [ATTACHMENT_KEYS]


class TestTriage:
    def test_a_plain_user_gets_permission_denied(self, api):
        client, headers, _, _ = api
        resp = client.get("/feedback/triage", headers=headers())
        assert resp.status_code == 403
        assert resp.json()["code"] == "PERMISSION_DENIED"
        assert resp.json()["permission"] == "feedback.triage"
        fb = submit(api)
        assert client.patch(f"/feedback/{fb['feedback_id']}", json={"status": "triaging"},
                            headers=headers()).status_code == 403

    def test_platform_admin_sees_both_tenants_and_can_filter(self, api):
        client, headers, _, _ = api
        a, b = submit(api), submit(api, user=CROSS)
        page = client.get("/feedback/triage", headers=headers(ADMIN)).json()
        assert {i["feedback_id"] for i in page["items"]} == {a["feedback_id"], b["feedback_id"]}
        assert all(set(i) == SUMMARY_KEYS for i in page["items"])
        only = client.get("/feedback/triage", params={"tenant_id": TENANT},
                          headers=headers(ADMIN)).json()
        assert [i["feedback_id"] for i in only["items"]] == [a["feedback_id"]]
        assert client.get(f"/feedback/{b['feedback_id']}",
                          headers=headers(ADMIN)).status_code == 200

    @pytest.mark.parametrize("scopes", SERVICE_SCOPES)
    def test_any_service_principal_is_refused_on_every_triage_and_viewer_route(
            self, api, scopes):
        fid, aid = TestDownload()._one(api)
        client = _service_client(api, scopes)
        url = f"/feedback/{fid}"
        for resp in (client.get("/feedback/triage"), client.get(url),
                     client.patch(url, json={"status": "triaging"}),
                     client.post(f"{url}/replies", data={"body": "x"}),
                     client.get(f"{url}/attachments/{aid}", follow_redirects=False)):
            assert resp.status_code == 403, resp.text
            assert resp.json()["permission"] == "feedback.triage"
        rows = _rows(api[2], "SELECT status FROM platform_feedback WHERE feedback_id = %s",
                     (fid,))
        assert rows == [{"status": "received"}]

    def test_a_triager_without_feedback_submit_or_tenant_can_read_any_detail(self, api):
        from services.api.auth import Principal, current_principal
        fb = submit(api)
        client = api[0]
        client.app.dependency_overrides[current_principal] = lambda: Principal(
            username="ai.team", email="", name="", roles=["platform.admin"], groups=[])
        with patch("services.api.routes_feedback._allowed",
                   lambda p, perm: perm == "feedback.triage"):   # submit narrowed away
            resp = client.get(f"/feedback/{fb['feedback_id']}")
        assert resp.status_code == 200, resp.text

    def test_an_unknown_patch_field_is_a_422(self, api):
        client, headers, _, _ = api
        fb = submit(api)
        resp = client.patch(f"/feedback/{fb['feedback_id']}", json={"priority": "high"},
                            headers=headers(ADMIN))
        assert resp.status_code == 422, resp.text

    def test_a_legal_move_is_200_and_an_illegal_one_is_409(self, api):
        client, headers, store, _ = api
        fb = submit(api)
        url = f"/feedback/{fb['feedback_id']}"
        assert client.patch(url, json={"status": "resolved"},
                            headers=headers(ADMIN)).status_code == 200
        resp = client.patch(url, json={"status": "need_info"}, headers=headers(ADMIN))
        assert resp.status_code == 409
        assert resp.json()["detail"]["error"] == "FEEDBACK_ILLEGAL_TRANSITION"
        audit = _rows(store, "SELECT 1 FROM audit_events WHERE event_type = "
                             "'feedback.status_changed'")
        assert len(audit) == 1


class TestReplies:
    def test_the_reporter_answering_need_info_moves_it_back_to_triaging(self, api):
        client, headers, _, _ = api
        fb = submit(api)
        url = f"/feedback/{fb['feedback_id']}"
        client.patch(url, json={"status": "need_info"}, headers=headers(ADMIN))
        resp = client.post(f"{url}/replies", data={"body": "Đây là ảnh"},
                           files=[("files", ("s.png", PNG, "image/png"))], headers=headers())
        assert resp.status_code == 201, resp.text
        assert set(resp.json()) == EVENT_KEYS
        assert resp.json()["actor_kind"] == "reporter" and resp.json()["kind"] == "reply"
        detail = client.get(url, headers=headers()).json()
        assert detail["feedback"]["status"] == "triaging"
        tail = [(e["actor_kind"], e["kind"], e["to_status"]) for e in detail["events"][-2:]]
        assert tail == [("reporter", "reply", None), ("system", "status_changed", "triaging")]
        assert detail["attachments"][0]["event_id"] == resp.json()["event_id"]

    def test_a_reply_to_a_closed_report_is_a_409(self, api):
        client, headers, _, _ = api
        fb = submit(api)
        url = f"/feedback/{fb['feedback_id']}"
        client.patch(url, json={"status": "closed"}, headers=headers(ADMIN))
        resp = client.post(f"{url}/replies", data={"body": "còn lỗi"}, headers=headers())
        assert resp.status_code == 409, resp.text

    def test_a_team_patch_reply_on_a_closed_report_is_a_409_unless_it_reopens(self, api):
        client, headers, _, _ = api
        fb = submit(api)
        url = f"/feedback/{fb['feedback_id']}"
        client.patch(url, json={"status": "closed"}, headers=headers(ADMIN))
        resp = client.patch(url, json={"reply": "đã sửa"}, headers=headers(ADMIN))
        assert resp.status_code == 409, resp.text
        assert resp.json()["detail"]["error"] == "FEEDBACK_ILLEGAL_TRANSITION"
        resp = client.patch(url, json={"status": "triaging", "reply": "mở lại"},
                            headers=headers(ADMIN))
        assert resp.status_code == 200 and resp.json()["status"] == "triaging"

    def test_a_stranger_cannot_reply(self, api):
        client, headers, _, _ = api
        fb = submit(api)
        resp = client.post(f"/feedback/{fb['feedback_id']}/replies", data={"body": "x"},
                           headers=headers(OTHER))
        assert resp.status_code == 404


class TestDownload:
    def _one(self, api):
        client, headers, _, _ = api
        fb = submit(api, files=[("files", ("ảnh lỗi.png", PNG, "image/png"))])
        detail = client.get(f"/feedback/{fb['feedback_id']}", headers=headers()).json()
        return fb["feedback_id"], detail["attachments"][0]["attachment_id"]

    def test_the_reporter_is_redirected_to_a_download_only_presigned_url(self, api):
        client, headers, _, s3 = api
        fid, aid = self._one(api)
        resp = client.get(f"/feedback/{fid}/attachments/{aid}", headers=headers(),
                          follow_redirects=False)
        assert resp.status_code == 302
        assert resp.headers["location"].startswith("https://minio.example/")
        params = s3.presigned[-1]
        assert params["Key"].startswith(f"tenants/{TENANT}/feedback/{fid}/")
        assert params["ResponseContentDisposition"].startswith("attachment;")
        assert params["ResponseContentType"] == "image/png"

    def test_presign_failure_streams_with_nosniff(self, api):
        client, headers, _, s3 = api
        fid, aid = self._one(api)
        s3.fail_presign = True
        resp = client.get(f"/feedback/{fid}/attachments/{aid}", headers=headers())
        assert resp.status_code == 200 and resp.content == PNG
        assert resp.headers["x-content-type-options"] == "nosniff"
        assert resp.headers["content-disposition"].startswith("attachment;")

    def test_a_stranger_or_unknown_attachment_is_a_404(self, api):
        client, headers, _, _ = api
        fid, aid = self._one(api)
        assert client.get(f"/feedback/{fid}/attachments/{aid}",
                          headers=headers(OTHER)).status_code == 404
        assert client.get(f"/feedback/{fid}/attachments/fba_nope",
                          headers=headers()).status_code == 404


class TestGates:
    """``require_triage`` / ``require_viewer`` in isolation (no DB)."""

    @pytest.mark.parametrize("scopes", SERVICE_SCOPES)
    @pytest.mark.parametrize("gate", ["require_triage", "require_viewer",
                                      "require_domain_lead"])
    def test_any_service_principal_is_refused(self, gate, scopes):
        from services.api import routes_feedback
        from services.api.errors import AppException
        fn = getattr(routes_feedback, gate)
        # Even if the matrix granted it every permission, a service is not a triager.
        with patch.object(routes_feedback, "_allowed", lambda p, perm: True), \
                pytest.raises(AppException) as err:
            fn(_service(scopes))
        assert err.value.definition.status == 403
        assert err.value.definition.code == "PERMISSION_DENIED"

    def test_a_human_with_feedback_triage_passes_both_gates(self):
        from services.api import routes_feedback
        from services.api.auth import Principal
        human = Principal(username="ai.team", email="", name="", roles=[], groups=[])
        with patch.object(routes_feedback, "_allowed", lambda p, perm: perm == "feedback.triage"):
            assert routes_feedback.require_triage(human) is human
            assert routes_feedback.require_viewer(human).is_triage

    def test_the_viewer_gate_checks_triage_before_submit_and_tenant(self):
        from services.api import routes_feedback
        from services.api.auth import Principal
        human = Principal(username="ai.team", email="", name="", roles=[], groups=[])
        with patch.object(routes_feedback, "_allowed", lambda p, perm: perm == "feedback.triage"):
            viewer = routes_feedback.require_viewer(human)
        assert viewer.is_triage and viewer.tenant_id is None
