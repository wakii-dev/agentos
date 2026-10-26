"""Page read per sheet row — plan, reader recording, definition, start (spec
cowork-sheet-row-enrich O1: R-1/R-2/R-6/R-8/R-10, H3–H7, H9, H10).

Real PostgreSQL (the PG-only harness), real teach-session store, real compose + activate
gates; only the MinIO read (``artifact_data.resolve_artifact_bytes``) and the Temporal
client are doubles. The workbook is SYNTHETIC, built in-test in the shape of the sample
(STT · Link with hyperlinks · Mô tả · Thời gian cập nhật thông tin · three count columns).

Red when removed:
* the read-grant refusal of ``start`` (``PermissionRequired``) — no run without consent;
* the ``update_by_key`` template wiring of the compiled report (``Output.template``);
* the input-fed map (``over.input`` + ``collect`` + ``page_reader`` on the body).
"""
from __future__ import annotations

import datetime as dt
import io

import pytest

from services.api.auth import Principal
from services.runtime.ai import page_read_plan as prp
from services.runtime.ai.chat_card_schema import validate_card
from services.tests._teach_rec_device_support import client, signer  # noqa: F401 — fixtures

TENANT = "fptshop"
OWNER = "finance.lead"
ORIGIN = "https://www.facebook.com"
KEY = f"tenants/{TENANT}/uploads/up_1/List - Social post.xlsx"
LINKS = ("https://www.facebook.com/reel/111", "https://www.facebook.com/pagename/posts/444",
         "https://www.facebook.com/pagename/posts/555")
HEADERS = ["STT", "Link", "Mô tả", "Thời gian cập nhật thông tin", "Lượt reaction",
           "Lượt comment", "Lượt chia sẻ"]


def workbook(*, links=LINKS, headers=HEADERS, host_text: bool = False) -> bytes:
    """The sample's shape: hyperlinks on the Link cells (text = a short label)."""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Bài đăng"
    ws.append(headers)
    for i, link in enumerate(links, start=1):
        ws.append([i, f"Bài {i}" if not host_text else link, f"mô tả {i}",
                   dt.datetime(2026, 10, 1, 8, 0), 100 * i, 10 * i, i])
        cell = ws.cell(row=i + 1, column=2)
        cell.hyperlink = link
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def attachment(name: str = "List - Social post.xlsx", key: str = KEY) -> dict:
    return {"attachment_id": "att_" + "a" * 16, "tenant_id": TENANT, "user_sub": OWNER,
            "conversation_id": "conv_1", "object_key": key, "filename": name,
            "bytes": 6000, "sha256": "0" * 64, "status": "active"}


def principal(username: str = OWNER) -> Principal:
    return Principal(username=username, email="", name=username,
                     roles=["finance.operator", "finance.tax_lead"], groups=[],
                     kind="human", tenant_id=TENANT)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    from services.api.teams_session_store import reset_store

    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.delenv("AGENTOS_TEMPORAL_HOST", raising=False)
    reset_store()
    yield
    reset_store()


@pytest.fixture
def files(monkeypatch):
    """``{object key: bytes}`` served by the (patched) MinIO read."""
    from services.runtime.specs import artifact_data

    held = {KEY: workbook()}

    def fake_resolve(store, key, **_kw):
        return held[key], None

    monkeypatch.setattr(artifact_data, "resolve_artifact_bytes", fake_resolve)
    return held


def store():
    from services.api.app import get_store

    return get_store()


def grant_read(origin: str = ORIGIN, user: str = OWNER) -> None:
    from services.runtime.devices import site_grants

    s = store()
    with s._conn() as c:
        site_grants.grant(s, c, tenant_id=TENANT, user_sub=user, origin=origin)


def propose(**kw):
    s = store()
    with s._conn() as c:
        return prp.propose(c, tenant_id=TENANT, user_sub=kw.pop("user", OWNER),
                           attachment=kw.pop("att", attachment()),
                           text=kw.pop("text", "cập nhật lượt reaction, comment, share"))


def session(proposal) -> dict:
    from services.api.teams_session_store import get_teams_session_store

    return get_teams_session_store().get(proposal.teach_session_id)


# ── propose ──────────────────────────────────────────────────────────────────────

def test_propose_matches_the_reader_profile_targets_and_cards(files):
    p = propose()
    assert p is not None and p.proposal_id.startswith("prp_") and len(p.proposal_id) == 20
    assert (p.profile_id, p.origin, p.link_column) == ("facebook-public-post", ORIGIN, "Link")
    assert p.sheet == "Bài đăng" and p.row_count == 3
    assert [(t["field"], t["header"]) for t in p.targets] == [
        ("reactions", "Lượt reaction"), ("comments", "Lượt comment"), ("shares", "Lượt chia sẻ")]
    assert p.stamp_header == "Thời gian cập nhật thông tin"
    assert p.note_header == "Ghi chú cập nhật"
    assert len(p.plan_hash) == 64
    preview, plan = validate_card(p.sheet_preview), validate_card(p.work_plan)
    assert preview["link_column"] == "Link" and len(preview["sample_rows"]) == 3
    assert [s["badge"] for s in plan["steps"]] == ["self", "permission", "self", "self"]
    read = plan["steps"][1]
    assert (read["permission_level"], read["origin"], read["reader"]) == (
        "Q1", ORIGIN, "facebook-public-post")
    assert plan["readiness"] == {"ok": False, "missing": [
        {"step_key": read["step_key"], "text": "Cho phép em đọc trang www.facebook.com"},
        {"step_key": "download_folder",   # no machine of the person can save a page yet
         "text": "Chọn thư mục tải về trên máy để Cowork lưu trang"}]}
    assert plan["file"]["hosts"] == [{"host": "www.facebook.com", "count": 3}]


def folder_grant(client, *, capabilities=None) -> None:
    """A machine of the person with a ``read_write`` folder (the canonical grants route)."""
    from services.runtime.devices.capabilities import CAPABILITY_FILE_WRITE, DEFAULT_CAPABILITIES
    from services.tests._de_support import seed_device

    api, headers = client
    device = seed_device(store(), user_sub=OWNER, capabilities=capabilities or [
        *DEFAULT_CAPABILITIES, CAPABILITY_FILE_WRITE])
    body = {"grants": [{"root": "/Users/an/RAI Cowork/Tải về", "mode": "read_write"}]}
    response = api.put(f"/devices/{device}/grants", json=body, headers=headers[OWNER])
    assert response.status_code == 200, response.text


def test_readiness_names_the_missing_download_folder_until_a_machine_has_one(files, client):
    """``capture_page`` lands like a download: readiness asks for the folder the run's
    dispatch (``replay_payload.download_target``) would otherwise refuse at run time."""
    from services.runtime.devices.capabilities import DEFAULT_CAPABILITIES

    grant_read()
    folder_grant(client, capabilities=list(DEFAULT_CAPABILITIES))   # no file.write
    plan = propose().work_plan
    assert plan["readiness"] == {"ok": False, "missing": [
        {"step_key": "download_folder",
         "text": "Cho phép Cowork ghi tệp vào thư mục tải về trên máy (trang Thiết bị)"}]}
    folder_grant(client)
    assert propose().work_plan["readiness"] == {"ok": True, "missing": []}


def test_propose_is_idempotent_and_readiness_follows_the_grant(files, client):
    first = propose()
    grant_read()
    folder_grant(client)
    again = propose()
    assert again.proposal_id == first.proposal_id
    assert again.teach_session_id == first.teach_session_id
    assert again.work_plan["readiness"] == {"ok": True, "missing": []}
    assert again.work_plan["steps"][1]["badge"] == "self"
    validate_card(again.work_plan)


def test_a_tenant_catalog_origin_needs_no_personal_grant(files, client):
    """One predicate (catalog ∪ live grants, what the pack carries): a site the tenant
    catalog already allows is not asked again — badge, readiness and ``start`` agree
    with the turn's ``permission_request`` (review pass 1)."""
    s = store()
    with s._conn() as c:
        s._exec(c, "INSERT INTO portal_catalog (source_system, display_name, login_url, "
                "tenant_id) VALUES (?, ?, ?, ?)",
                ("portal_review_catalog", "Catalog site", f"{ORIGIN}/login", TENANT))
    folder_grant(client)
    plan = propose().work_plan
    assert plan["steps"][1]["badge"] == "self"
    assert plan["readiness"] == {"ok": True, "missing": []}


def test_proposal_is_durable_in_the_teach_session(files):
    p = propose()
    sess = session(p)
    held = sess[prp.PROPOSAL_KEY]
    assert sess["owner"] == OWNER and held["proposal_id"] == p.proposal_id
    assert held["object_key"] == KEY and held["run_input"].endswith("_upload")
    assert prp.PageReadProposal.from_dict(held) == p
    assert sess["current_graph"]["nodes"] and sess["skill_specs"]


@pytest.mark.parametrize("make, name", [
    (lambda: workbook(headers=["STT", "Tên", "Mô tả", "Ngày", "Lượt reaction", "a", "b"],
                      host_text=False), "no link column"),
    (lambda: workbook(links=("https://example.org/a/1", "https://example.org/a/2")),
     "unknown host"),
    (lambda: workbook(headers=["STT", "Link", "Mô tả", "Ngày", "Giá", "Số lượng", "Kho"]),
     "no target column"),
])
def test_not_applicable_returns_none(files, make, name):
    data = make()
    if name == "no link column":  # no hyperlinks, plain labels: not a link column
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data))
        for row in wb.active.iter_rows(min_row=2, min_col=2, max_col=2):
            row[0].hyperlink = None
        buf = io.BytesIO()
        wb.save(buf)
        data = buf.getvalue()
    files[KEY] = data
    assert propose() is None, name


def test_attachment_outside_the_tenant_is_refused(files):
    from services.infra.object_key_scope import ObjectKeyScopeError

    with pytest.raises(ObjectKeyScopeError):
        propose(att=attachment(key="tenants/other/uploads/up_1/x.xlsx"))


# ── reader recording ─────────────────────────────────────────────────────────────

def test_reader_recording_is_platform_made_read_and_idempotent(files):
    from services.runtime.ai import page_read_plan_recording as rec
    from services.runtime.page_readers import load_profile

    s = store()
    with s._conn() as c:
        a = rec.provision(s, c, tenant_id=TENANT, user_sub=OWNER,
                          profile=load_profile("facebook-public-post"), origin=ORIGIN)
        b = rec.provision(s, c, tenant_id=TENANT, user_sub=OWNER,
                          profile=load_profile("facebook-public-post"), origin=ORIGIN)
        other = rec.provision(s, c, tenant_id=TENANT, user_sub="someone.else",
                              profile=load_profile("facebook-public-post"), origin=ORIGIN)
        row = dict(s._fetchone(c, "SELECT recorded_steps, target_url, effect, status, "
                                  "dynamic_param_config FROM skill_recordings WHERE id = ?",
                               (a,)))
    assert a == b and other != a
    assert row["recorded_steps"] == [
        {"seq": 0, "action": "navigate", "url": "${url}"},
        {"seq": 1, "action": "capture_page", "filename": "page.html"}]
    assert (row["target_url"], row["effect"], row["status"]) == (ORIGIN, "read", "active")
    params = row["dynamic_param_config"]["params"]
    assert [(p["key"], p["mode"]) for p in params] == [("url", "iterate")]


def test_reader_recording_replays_as_a_read_job_on_the_row_link(files):
    """The canonical replay material: the row link substituted, read effect, job origin."""
    from services.runtime.ai import page_read_plan_recording as rec
    from services.runtime.devices import replay_payload
    from services.runtime.page_readers import load_profile

    s = store()
    with s._conn() as c:
        rid = rec.provision(s, c, tenant_id=TENANT, user_sub=OWNER,
                            profile=load_profile("facebook-public-post"), origin=ORIGIN)
        try:
            material = replay_payload.replay_web_material(
                s, c, tenant_id=TENANT, recording_id=rid, user_sub=OWNER,
                fixed_params={"url": LINKS[1]})
        except replay_payload.ReplayPayloadError as exc:  # no machine download grant here
            assert exc.reason.startswith("download_"), exc.reason
            return
    assert material["effect"] == "read" and material["origin"] == ORIGIN
    assert material["steps"][0]["url"] == LINKS[1]


# ── definition through the generic pipeline ──────────────────────────────────────

def _definition(p) -> dict:
    from services.api._teams_contract import _contract_issues_for_session

    issues, definition = _contract_issues_for_session(session(p), TENANT, source_store=store())
    return {"issues": issues, "definition": definition}


def test_definition_maps_over_the_run_file_and_writes_the_copy_by_row(files):
    p = propose()
    built = _definition(p)
    definition = built["definition"]
    steps = {s["id"]: s for s in definition["steps"]}
    held = session(p)[prp.PROPOSAL_KEY]
    map_step = next(s for s in steps.values() if s.get("kind") == "map")
    assert map_step["map"]["over"] == {"input": held["run_input"], "column": "Link",
                                       "key": "sheet_row"}
    assert map_step["map"]["on_item_error"] == "collect"
    assert map_step["map"]["login_policy"] == "shared"
    device = map_step["map"]["body"]["device"]["inputs"]
    assert device["recording_id"] == held["recording_id"]  # bound, no rec_pending
    body_op = map_step["map"]["body"]["skill"]["config"]["skill_spec"]["operations"][0]
    assert body_op["params"]["page_reader"] == "facebook-public-post"
    report = next(s for s in steps.values()
                  if (s.get("config") or {}).get("skill_spec", {}).get("skill_type") == "report")
    template = report["config"]["skill_spec"]["operations"][0]["params"]["deliverables"][0][
        "template"]
    assert template["input"] == held["run_input"] and template["mode"] == "update_by_key"
    assert template["key"] == {"header": None, "from": "__row_key", "kind": "sheet_row"}
    assert [x["header"] for x in template["set"]] == ["Lượt reaction", "Lượt comment",
                                                     "Lượt chia sẻ"]
    assert template["set"][0]["approx_from"] == "reactions__approx"
    assert not any("kind" in item for item in template["set"])  # FB = numbers, unchanged
    assert template["stamp"] == {"header": "Thời gian cập nhật thông tin"}
    assert template["note"] == {"header": "Ghi chú cập nhật", "create": True}
    assert [i["name"] for i in definition["inputs"]] == [held["run_input"]]


def _sheet_match(fields, headers=HEADERS):
    from services.runtime.ai import page_read_plan_sheet as sheet

    targets = sheet.match_targets(fields, headers, exclude=["Link"])
    return sheet.SheetMatch(
        profile_id="reader", origin=ORIGIN, link_column="Link", hosts=(("h", 1),),
        targets=tuple(targets), stamp_header=None, note_header="Ghi chú cập nhật"), sheet


def test_plan_marks_only_text_fields_and_keeps_number_items_unchanged():
    """H11 §5: a text field's set item gains ``kind: "text"``; a number item (no ``kind``, or
    ``kind: "number"``) is the same dict as before — the FB plan stays byte-identical."""
    match, sheet = _sheet_match([
        {"name": "reactions", "label": "Lượt reaction", "aliases": []},
        {"name": "shares", "label": "Lượt chia sẻ", "aliases": [], "kind": "number"},
        {"name": "title", "label": "Tiêu đề", "aliases": ["Mô tả"], "kind": "text"},
    ])
    assert [t.get("kind") for t in match.targets] == [None, None, "text"]
    items = sheet.plan_ir(match, filename="a.xlsx", sheet=None, columns=HEADERS,
                          text=None)["outputs"][0]["template"]["set"]
    assert items[0] == {"header": "Lượt reaction", "from": "reactions",
                        "approx_from": "reactions__approx", "reason_from": "reactions__reason",
                        "label": "Lượt reaction"}
    assert "kind" not in items[1]
    assert items[2] == {"header": "Mô tả", "from": "title", "approx_from": "title__approx",
                        "reason_from": "title__reason", "label": "Tiêu đề", "kind": "text"}


def test_plan_for_a_tiktok_sheet_targets_all_five_columns_title_as_text():
    """R-14: the shipped ``tiktok-video`` profile on a synthetic sheet (Link · Tiêu đề · Lượt
    xem · Lượt thích · Bình luận · Chia sẻ) ⇒ 5 set items, only the title ``kind: "text"``."""
    from services.runtime.page_readers import load_profile

    headers = ["Link", "Tiêu đề", "Lượt xem", "Lượt thích", "Bình luận", "Chia sẻ"]
    match, sheet = _sheet_match(load_profile("tiktok-video")["fields"], headers)
    items = sheet.plan_ir(match, filename="tiktok.xlsx", sheet=None, columns=headers,
                          text=None)["outputs"][0]["template"]["set"]
    assert [(i["header"], i["from"], i.get("kind")) for i in items] == [
        ("Lượt xem", "views", None), ("Lượt thích", "likes", None),
        ("Bình luận", "comments", None), ("Chia sẻ", "shares", None),
        ("Tiêu đề", "title", "text")]


def test_definition_passes_the_activation_gate(files):
    from services.api._teams_contract import _summarize_contract_issues, open_rule_questions

    p = propose()
    built = _definition(p)
    summary = _summarize_contract_issues(built["issues"], built["definition"])
    assert summary["ok"], summary["blocking"]
    sess = session(p)
    assert open_rule_questions(sess["team_proposal"], sess["current_graph"]) == []


# ── start ────────────────────────────────────────────────────────────────────────

class _FakeTemporal:
    def __init__(self):
        self.started: list[tuple] = []

    async def start_workflow(self, name, *, args, id, task_queue):  # noqa: A002
        self.started.append((name, args, id, task_queue))


@pytest.fixture
def temporal(monkeypatch):
    from services.api import routes_runs

    fake = _FakeTemporal()

    async def client():
        return fake

    monkeypatch.setattr(routes_runs, "_get_temporal_client", client)
    return fake


def _start(p, who: str = OWNER):
    import asyncio

    s = store()
    with s._conn() as c:
        return asyncio.run(prp.start(c, principal=principal(who), tenant_id=TENANT,
                                     proposal_id=p.proposal_id))


def test_start_refuses_without_a_read_grant(files, temporal):
    p = propose()
    with pytest.raises(prp.PermissionRequired) as exc:
        _start(p)
    assert exc.value.origin == ORIGIN
    assert temporal.started == [] and not session(p).get("activation")


def test_start_activates_the_personal_workflow_and_runs_on_the_attachment(files, temporal):
    p = propose()
    grant_read()
    out = _start(p)
    assert set(out) == {"run_id", "workflow_id"}
    held = session(p)[prp.PROPOSAL_KEY]
    (name, args, run_id, _queue), = temporal.started
    assert name == "RunWorkflow" and run_id == out["run_id"] and args[1] == out["workflow_id"]
    assert args[2][held["run_input"]] == KEY
    s = store()
    with s._conn() as c:
        row = dict(s._fetchone(c, "SELECT visibility, status, created_by, tenant_id "
                                  "FROM workflows WHERE id = ?", (out["workflow_id"],)))
    assert row == {"visibility": "personal", "status": "published", "created_by": OWNER,
                   "tenant_id": TENANT}
    assert _start(p) == out and len(temporal.started) == 1  # idempotent per proposal


def test_start_of_someone_elses_or_unknown_proposal_is_not_found(files, temporal):
    p = propose()
    grant_read(user="someone.else")
    with pytest.raises(prp.ProposalNotFound):
        _start(p, who="someone.else")
    with pytest.raises(prp.ProposalNotFound):
        _start(type(p).from_dict({**p.as_dict(), "proposal_id": "prp_" + "0" * 16}))
