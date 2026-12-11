"""Spec ``workflow-text-edit`` R-1, R-2, R-5, R-6, R-7 — the two routes on real
PostgreSQL: ``GET /workflows/{id}/texts`` and ``POST /workflows/{id}/text-edits``.

Same harness as the restore/publish tests (``api`` fixture of
``test_workflow_lifecycle_api``): the production ``/workflows`` router, the real
permission gate, ``workflow_versions`` with its immutability trigger, ``audit_events``.
The definition is synthetic and names no use case.
"""
from __future__ import annotations

import copy

import pytest

from .test_workflow_lifecycle_api import (  # noqa: F401 - ``api`` is a pytest fixture
    ADMIN_USER, OWNER_USER, STRANGER_USER, TENANT, api, make_workflow, publish, set_definition,
)

DEFINITION = {
    "inputs": [{"name": "from_date", "type": "date", "source": "user",
                "label": "Từ ngày", "note": "Ngày đầu kỳ"}],
    "steps": [
        {"id": "s01_read", "skill_id": "skl_read", "title": "Đọc dữ liệu",
         "params": {"mode": "csv", "title": "cột dữ liệu"}},
        {"id": "s02_review", "skill_id": "skl_review", "title": "Xem kết quả",
         "payload": {"title": "Kết quả kỳ ${from_date}",
                     "summary": "Có ${s01_read.count} dòng cần xem.",
                     "approver_hint": "Trưởng nhóm xem trước"}},
    ],
}
EDITS = [
    {"path": "steps.s01_read.title", "text": "Đọc dữ liệu đầu vào"},
    {"path": "inputs.from_date.label", "text": "Ngày bắt đầu"},
    {"path": "steps.s02_review.payload.summary",
     "text": "Cần xem ${s01_read.count} dòng trước khi duyệt."},
]


@pytest.fixture
def wf(api):  # noqa: F811 - pytest fixture
    """A published workflow at 1.0.0 carrying ``DEFINITION``."""
    wf_id = make_workflow(api, definition=DEFINITION)
    first = publish(api, wf_id)
    assert first["version"] == "1.0.0"
    return wf_id


def _post(api, wf_id, body, user=OWNER_USER):  # noqa: F811
    client, headers, _ = api
    return client.post(f"/{wf_id}/text-edits", json=body, headers=headers(user))


def _edit(api, wf_id, edits=None, base="1.0.0", user=OWNER_USER, **extra):  # noqa: F811
    return _post(api, wf_id, {"base_version": base, "edits": edits or EDITS, **extra}, user)


def _texts(api, wf_id, user=OWNER_USER):  # noqa: F811
    client, headers, _ = api
    return client.get(f"/{wf_id}/texts", headers=headers(user))


def _versions(api, wf_id) -> list[dict]:  # noqa: F811
    client, headers, _ = api
    resp = client.get(f"/{wf_id}/versions", headers=headers(ADMIN_USER))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _row(store, wf_id) -> dict:
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT status, version, current_version_id, definition_json, tenant_id "
               "FROM workflows WHERE id=%s", (wf_id,))
    return store._row(row, json_cols=["definition_json"])


def _audits(store, wf_id, event="workflow.text_edited") -> list[dict]:
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT tenant_id, actor, payload_json FROM audit_events WHERE event_type=%s "
               "AND payload_json->>'workflow_id'=%s ORDER BY id", (event, wf_id))
    return [dict(r) for r in rows]


def _assert_untouched(api, wf_id, version="1.0.0", count=1):  # noqa: F811
    """A refused request wrote nothing: same version, same history, no audit row."""
    _client, _headers, store = api
    row = _row(store, wf_id)
    assert (row["status"], row["version"]) == ("published", version), row
    assert len(_versions(api, wf_id)) == count
    assert len(_audits(store, wf_id)) == count - 1


def _publish_direct(store, wf_id, definition, **kw) -> dict:
    """Publish a version the way a seed/pack install does (``publish_version`` +
    ``set_published``) — the only producer of a version row with given ``skill_refs``
    or a stored grant, since the version table is append-only."""
    from services.runtime.workflow_versions import publish_version, set_published
    with store._conn() as c:
        with c.cursor() as cur:
            out = publish_version(cur, wf_id, definition, published_by="seed",
                                  tenant_id=TENANT, **kw)
            set_published(cur, wf_id, tenant_id=TENANT, version_id=out["version_id"],
                          version=out["version"], definition=definition, actor="seed",
                          source="test")
    return out


def _deny(monkeypatch, permission: str) -> None:
    """Remap ONE permission to nobody through the RBAC matrix resolver."""
    from services.runtime import rbac_permissions_store
    real = rbac_permissions_store.get_roles
    monkeypatch.setattr(rbac_permissions_store, "get_roles",
                        lambda key: [] if key == permission else real(key))


# ── R-1: list ────────────────────────────────────────────────────────────────

def test_texts_lists_the_running_version(api, wf):  # noqa: F811
    resp = _texts(api, wf)
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"workflow_id": wf, "version": "1.0.0", "texts": [
        {"path": "steps.s01_read.title", "text": "Đọc dữ liệu"},
        {"path": "steps.s02_review.title", "text": "Xem kết quả"},
        {"path": "steps.s02_review.payload.title", "text": "Kết quả kỳ ${from_date}"},
        {"path": "steps.s02_review.payload.summary", "text": "Có ${s01_read.count} dòng cần xem."},
        {"path": "steps.s02_review.payload.approver_hint", "text": "Trưởng nhóm xem trước"},
        {"path": "inputs.from_date.label", "text": "Từ ngày"},
        {"path": "inputs.from_date.note", "text": "Ngày đầu kỳ"},
    ]}


def test_texts_visibility_follows_get_workflow(api, wf):  # noqa: F811
    assert _texts(api, wf, user="builder.longchau").status_code == 404   # another tenant
    assert _texts(api, wf, user=ADMIN_USER).status_code == 200           # platform admin
    assert _texts(api, "finance.no_such_workflow").status_code == 404
    client, _headers, _ = api
    assert client.get(f"/{wf}/texts").status_code == 401


def test_texts_and_edits_of_an_unpublished_workflow_are_409(api):  # noqa: F811
    wf_id = make_workflow(api, definition=DEFINITION)                    # still a draft
    for resp in (_texts(api, wf_id), _edit(api, wf_id)):
        assert resp.status_code == 409, resp.text
        assert resp.json()["code"] == "RESOURCE_CONFLICT"
        assert "PUT /workflows" in resp.json()["resolution"]["detail"]
    _client, _headers, store = api
    assert _row(store, wf_id)["status"] == "draft"
    assert _versions(api, wf_id) == []


# ── R-2, R-7: edit → new version ─────────────────────────────────────────────

def test_edit_publishes_the_next_minor_version(api, wf):  # noqa: F811
    _client, _headers, store = api
    [v1] = _versions(api, wf)
    resp = _edit(api, wf)
    assert resp.status_code == 200, resp.text
    out = resp.json()
    assert set(out) == {"workflow_id", "status", "version", "version_id", "definition_hash",
                        "changed"}
    assert (out["workflow_id"], out["status"], out["version"]) == (wf, "published", "1.1.0")
    assert out["changed"] == [
        {"path": "steps.s01_read.title", "before": "Đọc dữ liệu",
         "after": "Đọc dữ liệu đầu vào"},
        {"path": "inputs.from_date.label", "before": "Từ ngày", "after": "Ngày bắt đầu"},
        {"path": "steps.s02_review.payload.summary",
         "before": "Có ${s01_read.count} dòng cần xem.",
         "after": "Cần xem ${s01_read.count} dòng trước khi duyệt."},
    ]
    # the whole new definition equals the old one with exactly those three strings swapped
    expected = copy.deepcopy(v1["definition"])
    expected["steps"][0]["title"] = "Đọc dữ liệu đầu vào"
    expected["inputs"][0]["label"] = "Ngày bắt đầu"
    expected["steps"][1]["payload"]["summary"] = "Cần xem ${s01_read.count} dòng trước khi duyệt."
    newest, oldest = _versions(api, wf)
    assert newest["id"] == out["version_id"] and newest["version"] == "1.1.0"
    assert newest["definition"] == expected
    assert newest["definition_hash"] == out["definition_hash"] != v1["definition_hash"]
    assert newest["published_by"] == OWNER_USER
    assert newest["changelog"] == "sửa câu chữ: 3 chỗ"
    # the old version is still there, untouched
    assert oldest == v1
    # the workflow row follows the new version
    row = _row(store, wf)
    assert (row["status"], row["version"], row["current_version_id"]) == (
        "published", "1.1.0", out["version_id"])
    assert row["definition"] == expected


def test_a_new_shift_runs_the_new_text(api, wf):  # noqa: F811
    """The run path: ``ensure_pin`` picks the version a new shift is pinned to and the
    worker loads THAT definition (``load_pinned_definition``)."""
    from services.runtime.workflow_versions import ensure_pin, load_pinned_definition
    _client, _headers, store = api
    out = _edit(api, wf).json()
    with store._conn() as c:
        with c.cursor() as cur:
            version_id, version = ensure_pin(cur, wf)
            pinned = load_pinned_definition(cur, version_id)
    assert (version_id, version) == (out["version_id"], "1.1.0")
    assert pinned["steps"][0]["title"] == "Đọc dữ liệu đầu vào"
    assert pinned["inputs"][0]["label"] == "Ngày bắt đầu"
    listed = _texts(api, wf).json()
    assert listed["version"] == "1.1.0"
    assert {"path": "steps.s01_read.title", "text": "Đọc dữ liệu đầu vào"} in listed["texts"]


def test_the_edit_is_based_on_the_version_that_runs_not_the_live_row(api, wf):  # noqa: F811
    """The live row can drift from the published version (read-time heal, a schedule
    re-stamp). A shift runs the VERSION, so that is what is listed and edited."""
    _client, _headers, store = api
    drifted = copy.deepcopy(DEFINITION)
    drifted["steps"][0]["title"] = "Tiêu đề chỉ có trên hàng sống"
    drifted["steps"][0]["params"]["mode"] = "xlsx"
    set_definition(store, wf, drifted)
    assert {"path": "steps.s01_read.title", "text": "Đọc dữ liệu"} in _texts(api, wf).json()["texts"]
    resp = _edit(api, wf, edits=[{"path": "inputs.from_date.note", "text": "Ngày đầu tiên"}])
    assert resp.status_code == 200, resp.text
    newest = _versions(api, wf)[0]["definition"]
    assert newest["steps"][0] == DEFINITION["steps"][0]
    assert newest["inputs"][0]["note"] == "Ngày đầu tiên"
    assert _row(store, wf)["definition"] == newest


def test_changelog_is_kept_when_given(api, wf):  # noqa: F811
    resp = _edit(api, wf, edits=EDITS[:1], changelog="  đổi tiêu đề bước 1  ")
    assert resp.status_code == 200, resp.text
    assert _versions(api, wf)[0]["changelog"] == "đổi tiêu đề bước 1"


def test_an_unchanged_edit_next_to_a_changed_one_is_not_reported(api, wf):  # noqa: F811
    resp = _edit(api, wf, edits=[{"path": "steps.s01_read.title", "text": "Đọc dữ liệu"},
                                 {"path": "steps.s02_review.title", "text": "Xem lại kết quả"}])
    assert resp.status_code == 200, resp.text
    assert [c["path"] for c in resp.json()["changed"]] == ["steps.s02_review.title"]
    assert _versions(api, wf)[0]["changelog"] == "sửa câu chữ: 1 chỗ"


def test_skill_refs_are_carried_from_the_base_version(api, wf):  # noqa: F811
    _client, _headers, store = api
    refs = [{"skill_id": "skl_row_1", "version": "2.0.0", "ref": "skl_read@2.0.0"}]
    base = _publish_direct(store, wf, DEFINITION, skill_refs=refs)
    assert base["version"] == "1.1.0"
    resp = _edit(api, wf, base="1.1.0")
    assert resp.status_code == 200, resp.text
    newest, previous, _first = _versions(api, wf)
    assert newest["version"] == "1.2.0"
    assert newest["skill_refs"] == refs == previous["skill_refs"]


def test_a_stored_grant_is_carried_unchanged(api, wf):  # noqa: F811
    """A text edit neither drops nor re-issues the raw-dataset grant stored in the
    definition: it stays attributed to whoever authorised it."""
    _client, _headers, store = api
    grant = {"datasets.raw_read": {"version": 1, "issuer": "agentos", "actor": "data.owner",
                                   "permission": "datasets.raw_read", "role": "finance.lead",
                                   "tenant_id": TENANT}}
    _publish_direct(store, wf, {**DEFINITION, "_authorization_grants": grant})
    resp = _edit(api, wf, base="1.1.0", edits=EDITS[:1])
    assert resp.status_code == 200, resp.text
    assert _versions(api, wf)[0]["definition"]["_authorization_grants"] == grant
    assert _row(store, wf)["definition"]["_authorization_grants"] == grant


@pytest.mark.parametrize("version_has_grant", [True, False])
def test_the_live_row_keeps_its_own_grant(api, wf, version_has_grant):  # noqa: F811
    """A scheduled firing checks the grant on the LIVE row, and the schedule route
    re-stamps it there only. An edit must not put the version's grant (an earlier
    authoriser, or none) back on the live row; the version row keeps the base's."""
    _client, _headers, store = api

    def grant(actor: str) -> dict:
        return {"datasets.raw_read": {"version": 1, "issuer": "agentos", "actor": actor,
                                      "permission": "datasets.raw_read",
                                      "role": "finance.lead", "tenant_id": TENANT}}

    base = {**DEFINITION, "_authorization_grants": grant("data.owner")} \
        if version_has_grant else DEFINITION
    _publish_direct(store, wf, base)
    set_definition(store, wf, {**DEFINITION, "_authorization_grants": grant("schedule.owner")})
    resp = _edit(api, wf, base="1.1.0", edits=EDITS[:1])
    assert resp.status_code == 200, resp.text
    newest = _versions(api, wf)[0]["definition"]
    assert newest.get("_authorization_grants") == base.get("_authorization_grants")
    live = _row(store, wf)["definition"]
    assert live["_authorization_grants"] == grant("schedule.owner")
    assert {k: v for k, v in live.items() if k != "_authorization_grants"} == \
        {k: v for k, v in newest.items() if k != "_authorization_grants"}


def test_audit_row_records_versions_and_each_sentence(api, wf):  # noqa: F811
    _client, _headers, store = api
    [v1] = _versions(api, wf)
    out = _edit(api, wf).json()
    [audit] = _audits(store, wf)
    assert (audit["tenant_id"], audit["actor"]) == (TENANT, OWNER_USER)
    assert audit["payload_json"] == {
        "workflow_id": wf, "base_version_id": v1["id"], "base_version": "1.0.0",
        "new_version_id": out["version_id"], "new_version": "1.1.0",
        "changes": out["changed"]}
    assert all(set(c) == {"path", "before", "after"} for c in audit["payload_json"]["changes"])


# ── R-5: no overwrite, no empty version ──────────────────────────────────────

def test_a_stale_base_version_is_409_and_writes_nothing(api, wf):  # noqa: F811
    resp = _edit(api, wf, base="0.9.0")
    assert resp.status_code == 409, resp.text
    body = resp.json()
    assert body["code"] == "RESOURCE_CONFLICT" and "1.0.0" in body["detail"]
    _assert_untouched(api, wf)
    # …and once somebody else published, the version I read is stale too
    assert _edit(api, wf).status_code == 200
    again = _edit(api, wf, edits=[{"path": "steps.s02_review.title", "text": "Khác"}])
    assert again.status_code == 409, again.text
    assert "1.1.0" in again.json()["detail"]
    _assert_untouched(api, wf, version="1.1.0", count=2)


def test_nothing_changed_is_409_and_creates_no_version(api, wf):  # noqa: F811
    resp = _edit(api, wf, edits=[{"path": "steps.s01_read.title", "text": "Đọc dữ liệu"},
                                 {"path": "inputs.from_date.label", "text": "Từ ngày"}])
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "RESOURCE_CONFLICT"
    assert "Không có gì thay đổi" in resp.json()["detail"]
    _assert_untouched(api, wf)


# ── R-3, R-4: 422 names every bad edit ───────────────────────────────────────

def test_invalid_edits_are_422_listing_each_one_and_nothing_is_written(api, wf):  # noqa: F811
    resp = _edit(api, wf, edits=[
        {"path": "steps.s01_read.title", "text": "Câu hợp lệ"},
        {"path": "steps.s01_read.params.title", "text": "x"},
        {"path": "steps.s09_missing.title", "text": "x"},
        {"path": "steps.s01_read.payload.summary", "text": "x"},
        {"path": "inputs.from_date.note", "text": "   "},
        {"path": "steps.s02_review.title", "text": "d" * 2001},
        {"path": "steps.s02_review.payload.summary", "text": "Có ${other} dòng."},
        {"path": "steps.s01_read.title", "text": "Lặp"},
    ])
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert [(e["pointer"], e["code"]) for e in body["errors"]] == [
        ("steps.s01_read.params.title", "PATH_NOT_ALLOWED"),
        ("steps.s09_missing.title", "UNKNOWN_ITEM"),
        ("steps.s01_read.payload.summary", "FIELD_MISSING"),
        ("inputs.from_date.note", "EMPTY_TEXT"),
        ("steps.s02_review.title", "TEXT_TOO_LONG"),
        ("steps.s02_review.payload.summary", "PLACEHOLDERS_CHANGED"),
        ("steps.s01_read.title", "DUPLICATE_PATH"),
    ]
    placeholder = body["errors"][5]["detail"]
    assert "${s01_read.count}" in placeholder and "${other}" in placeholder
    _assert_untouched(api, wf)


@pytest.mark.parametrize("body", [
    {"edits": EDITS},                                              # no base_version
    {"base_version": "1.0.0", "edits": []},
    {"base_version": "1.0.0"},
    {"base_version": "1.0.0", "edits": EDITS, "definition": {}},   # nothing else gets in
    {"base_version": "1.0.0", "edits": [{"path": "steps.s01_read.title", "text": "x",
                                         "value": 1}]},
    {"base_version": "1.0.0", "edits": [{"path": "steps.s01_read.title", "text": "x"}] * 101},
    {"base_version": "1.0.0", "edits": [{"path": "steps.s01_read.title", "text": "x" * 4001}]},
    {"base_version": "1.0.0", "edits": EDITS, "changelog": "c" * 501},
])
def test_a_malformed_body_is_422(api, wf, body):  # noqa: F811
    assert _post(api, wf, body).status_code == 422
    _assert_untouched(api, wf)


# ── R-6: same permissions, same gate as Publish ──────────────────────────────

@pytest.mark.parametrize("permission", ["workflow.edit", "workflow.publish"])
def test_each_permission_is_required(api, wf, monkeypatch, permission):  # noqa: F811
    _deny(monkeypatch, permission)
    resp = _edit(api, wf)
    assert resp.status_code == 403, resp.text
    assert resp.json()["code"] == "PERMISSION_DENIED"
    assert resp.json()["permission"] == permission
    monkeypatch.undo()
    _assert_untouched(api, wf)


def test_texts_requires_workflow_read(api, wf, monkeypatch):  # noqa: F811
    _deny(monkeypatch, "workflow.read")
    resp = _texts(api, wf)
    assert resp.status_code == 403 and resp.json()["permission"] == "workflow.read"


def test_a_wide_visibility_needs_publish_wide(api, wf):  # noqa: F811
    _client, _headers, store = api
    with store._conn() as c:
        store._exec(c, "UPDATE workflows SET visibility='department' WHERE id=%s", (wf,))
    resp = _edit(api, wf)                       # the owner holds no workflow.publish_wide
    assert resp.status_code == 403, resp.text
    assert "workflow.publish_wide" in resp.json()["detail"]
    _assert_untouched(api, wf)
    # a platform admin holds it — and may edit a workflow of ANY tenant, as with restore
    resp = _edit(api, wf, user=ADMIN_USER)
    assert resp.status_code == 200, resp.text
    [audit] = _audits(store, wf)
    assert (audit["tenant_id"], audit["actor"]) == (TENANT, ADMIN_USER)
    assert _row(store, wf)["tenant_id"] == TENANT


def test_only_the_owner_or_an_admin(api, wf):  # noqa: F811
    stranger = _edit(api, wf, user=STRANGER_USER)          # same tenant, not the owner
    assert stranger.status_code == 403, stranger.text
    assert stranger.json()["code"] == "PERMISSION_DENIED"
    foreign = _edit(api, wf, user="builder.longchau")      # another tenant: no existence leak
    assert foreign.status_code == 404, foreign.text
    assert _edit(api, "finance.no_such_workflow").status_code == 404
    client, _headers, _ = api
    assert client.post(f"/{wf}/text-edits",
                       json={"base_version": "1.0.0", "edits": EDITS}).status_code == 401
    _assert_untouched(api, wf)


def test_a_workflow_without_an_owning_digital_employee_is_409(api, wf):  # noqa: F811
    _client, _headers, store = api
    with store._conn() as c:
        store._exec(c, "UPDATE workflows SET worker_id=NULL WHERE id=%s", (wf,))
    resp = _edit(api, wf)
    assert resp.status_code == 409, resp.text
    assert "nhân viên số" in resp.json()["detail"]
    _assert_untouched(api, wf)


def test_a_deprecated_workflow_is_409(api, wf):  # noqa: F811
    client, headers, store = api
    assert client.post(f"/{wf}/deprecate", json={"reason": "thay bản mới"},
                       headers=headers()).status_code == 200
    resp = _edit(api, wf)
    assert resp.status_code == 409, resp.text
    assert _row(store, wf)["status"] == "deprecated"
    assert len(_versions(api, wf)) == 1


def test_a_publish_gate_refusal_is_409_and_keeps_the_old_version(api, wf):  # noqa: F811
    """The edit goes through ``set_published`` — the door every pre-publish gate sits
    on. A refusal rolls the whole transaction back, the inserted version included."""
    from services.runtime.workflow_versions import (
        PublishRefused, register_pre_publish_hook, unregister_pre_publish_hook)
    seen: list[str] = []

    def refuse(_cur, ctx):
        seen.append(ctx.source)
        if ctx.source == "text_edit":
            raise PublishRefused("test_gate", "cổng thử từ chối")

    register_pre_publish_hook("test_gate", refuse)
    try:
        resp = _edit(api, wf)
    finally:
        unregister_pre_publish_hook("test_gate")
    assert seen == ["text_edit"]
    assert resp.status_code == 409, resp.text
    body = resp.json()
    assert body["code"] == "RESOURCE_CONFLICT"
    assert "test_gate" in body["detail"] and "cổng thử từ chối" in body["detail"]
    _assert_untouched(api, wf)
    assert _edit(api, wf).status_code == 200      # and without the refusal it publishes
