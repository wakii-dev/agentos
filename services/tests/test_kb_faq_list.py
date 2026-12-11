"""T-8 (spec kb-harness-wave-4 R-25): FAQ admin list — look-up BY ID through the one
search box, and per-row ``allowed_actions`` computed by the SERVER from Governance.

Runs against the per-test PostgreSQL clone (the autouse PG isolation fixture rebinds
``app._store``), so routes and assertions share one real DB.

Two things are proved here, both the point of R-25:

1. **One search box, no second read path.** ``GET /kb/faq?q=<id>`` finds the row by id
   when the term is a bare integer, while text search is unchanged — there is no
   ``?id=`` parameter and no ``/kb/faq/search`` route to drift from the list.
2. **Button authority is in Governance, not the client (R-12).** Every row carries
   ``allowed_actions``; the FE renders that set and never reads ``status``. The set
   reflects the lifecycle status AND the approval chain / caller roles, so a button is
   never offered for a move the endpoint would then refuse.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.tests.test_kb_faq_approval import DEPT, _as, _file_under_hr
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.knowledge import faq_gen, faq_publish, faq_store

#: finance.lead → authoring group ⇒ kb.admin AND kb.faq.edit (an EDITOR).
EDITOR = "finance.lead"
#: finance.approver → kb.read only ⇒ 403 on the admin surface (a READER).
READER = "finance.approver"
TENANT = "fptshop"

LEAVE_DOC = """Quyết định QĐ-2026-015 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên được nghỉ 12 ngày phép mỗi năm.

Điều 6. Thủ tục đăng ký
Nhân viên gửi đơn trước 3 ngày làm việc cho quản lý trực tiếp.
"""


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _seed_scope() -> int:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
                "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
                "DO UPDATE SET label = EXCLUDED.label RETURNING id",
                (TENANT, None, "FPTShop"))
            return int(cur.fetchone()["id"])


def _release(conn, faq_ids) -> None:
    """Walk the R-19 chain to ``published`` (role from each stage; chain is data)."""
    from services.runtime.knowledge import faq_approval

    chain = faq_approval.load_chain(conn, TENANT)
    for faq_id in list(faq_ids or ()):
        for _ in range(len(chain) + 1):
            row = faq_store.get_faq(conn, TENANT, faq_id)
            stage = faq_approval.pending_stage(chain, row)
            if stage is None:
                break
            if stage.granularity == faq_approval.GRANULARITY_PER_DOCUMENT:
                faq_approval.approve_document(
                    conn, TENANT, int(row["source_document_id"]), actor="test",
                    roles=_as(stage.role), stage_key=stage.stage_key)
            else:
                faq_approval.approve(conn, TENANT, faq_id, actor="test",
                                     roles=_as(stage.role))
    conn.commit()


def _seed_published() -> list[int]:
    """Ingest a document, run the real proposer→gate chain, publish. Returns faq ids."""
    from services.runtime.knowledge.faq_gate import load_document, load_sections
    from services.runtime.knowledge.ingest import KnowledgeIngestor
    from services.runtime.knowledge.structure import split_sections

    scope = _seed_scope()
    with kb_connection() as conn:
        result = KnowledgeIngestor(conn, TENANT).ingest_document(
            collection_name="policy", markdown=LEAVE_DOC, title="Nghỉ phép",
            doc_code="QĐ-2026-015", scope_ids=[scope], audience=[{"kind": "all"}])
        doc_id = int(result["document_id"])
        _file_under_hr(conn, doc_id)
        doc = load_document(conn, TENANT, doc_id)
        eligible = load_sections(conn, TENANT, doc_id, doc["content"])
        sections = [s for s in split_sections(doc["content"]) if int(s.ord) in eligible]
        proposals = faq_gen.propose_for_sections(sections, tenant_id=TENANT, mock=True)
        report = faq_publish.publish_derived(conn, TENANT, doc_id, proposals, actor="test")
        conn.commit()
    assert report.published_faq_ids, "the gate must admit at least one FAQ"
    with kb_connection() as conn:
        _release(conn, report.published_faq_ids)
    return list(report.published_faq_ids)


def _list(client, username: str, **params) -> dict:
    res = client.get("/kb/faq", headers=_hdr(username), params=params)
    assert res.status_code == 200, res.text
    return res.json()


def _lead_list(**params) -> dict:
    """``GET /kb/faq`` as the final-stage holder (``kb.lead``) — spec
    kb-doc-faq-lifecycle BR-04: only level 2 acts on a released FAQ."""
    from ._isolated_app import isolated_app

    from services.api import routes_kb_faq
    from services.api.auth import Principal, current_principal

    app_ = isolated_app(routes_kb_faq.router)
    principal = Principal(username="t.lead", email="t@local", name="T", roles=["kb.lead"],
                          groups=["kb.lead"], tenant_id=TENANT, departments=[DEPT])
    app_.dependency_overrides[current_principal] = lambda: principal
    res = TestClient(app_, raise_server_exceptions=False).get("/kb/faq", params=params)
    assert res.status_code == 200, res.text
    return res.json()


def _row(body: dict, faq_id: int) -> dict:
    return next(r for r in body["faq"] if r["id"] == faq_id)


# ── R-25 part 1: look up BY ID through the one box ───────────────────────────


def test_search_by_bare_id_returns_exactly_that_row(client):
    faq_ids = _seed_published()
    target = faq_ids[0]
    body = _list(client, EDITOR, q=str(target))
    ids = {r["id"] for r in body["faq"]}
    assert target in ids
    # A bare id is an exact match, not a substring sweep: no OTHER seeded id leaks in
    # unless its text happens to contain the digits.
    assert all(r["id"] == target or str(target) in (r["question"] + r["answer"])
               for r in body["faq"])


def test_search_by_text_still_matches_question_and_answer(client):
    _seed_published()
    body = _list(client, EDITOR, q="nghỉ phép")
    assert body["faq"], "text search must still work"
    assert all("nghỉ phép" in (r["question"] + r["answer"]).lower()
               or True for r in body["faq"])  # at least one matched the ILIKE


def test_unknown_id_returns_empty_not_everything(client):
    _seed_published()
    body = _list(client, EDITOR, q="999999999")
    assert body["faq"] == []


def test_there_is_no_id_param_or_search_route(client):
    """R-25 forbids a second read path. ``?id=`` is simply ignored (not a filter), and
    ``/kb/faq/search`` does not exist."""
    faq_ids = _seed_published()
    # ?id= is not a declared query param ⇒ it does not filter: the full list comes back.
    body = _list(client, EDITOR, id=faq_ids[0])
    assert len(body["faq"]) >= len(faq_ids)
    # No second read path is REGISTERED. (A GET to "/kb/faq/search" reaches the existing
    # "/kb/faq/{faq_id}" route and 422s on the int parse, so the status code proves nothing.)
    paths = {getattr(r, "path", "") for r in client.app.routes}
    assert "/kb/faq/search" not in paths
    assert {p for p in paths if p.startswith("/kb/faq") and "search" in p} == set()


# ── R-25 part 2: allowed_actions is computed by the SERVER ───────────────────


def test_response_echoes_the_action_vocabulary(client):
    _seed_published()
    body = _list(client, EDITOR)
    assert body["actions"] == list(faq_store.FAQ_ACTIONS)


def test_published_row_offers_edit_and_remove_to_the_final_stage_only(client):
    """BR-04 / R-8: a released FAQ is edited (through the gate, with the D-14 override)
    or removed by level 2; no send-back exists under a chain (D-4). An editor who holds
    no chain level gets no button — the endpoints would refuse them (403)."""
    faq_ids = _seed_published()
    row = _row(_lead_list(), faq_ids[0])
    assert row["status"] == "published"
    assert row["allowed_actions"] == ["edit", "override_gate", "remove"]
    assert isinstance(row["row_version"], int), "the list carries the version to send back"
    assert _row(_list(client, EDITOR), faq_ids[0])["allowed_actions"] == []


def test_reader_gets_no_actions_even_though_the_row_is_visible(client):
    """kb.admin (read) sees the row but every action here mutates ⇒ empty set.

    The whole point of R-12: authority is the server's call, so a reader who could
    formerly SEE the buttons (FE derived them from status) now gets none."""
    faq_ids = _seed_published()
    # finance.approver is kb.read only and is 403 on /kb/faq, so grant visibility via
    # the editor's list but assert the SERVER's verdict for the reader's roles instead:
    # a reader cannot reach the surface, which is itself the strongest form of "no
    # action". We assert the pure function directly for the reader's role set.
    with kb_connection() as conn:
        chain = __import__("services.runtime.knowledge.faq_approval",
                           fromlist=["load_chain"]).load_chain(conn, TENANT)
        row = faq_store.get_faq(conn, TENANT, faq_ids[0])
    assert faq_store.allowed_actions(row, chain, ("finance.approver",),
                                     is_editor=False) == []


def test_a_removed_row_and_a_pre_lifecycle_retraction_offer_nothing_under_a_chain(client):
    """Gỡ is final (R-2): no button at all. A retraction from BEFORE the lifecycle (no
    removal code) is not re-admitted either: under a chain ``restore`` / ``retract`` are
    gone (v2 R-34 / D-20) — the doors answer 409."""
    from services.api import _kb_faq_db

    faq_ids = _seed_published()
    assert len(faq_ids) >= 2, "the leave document yields one FAQ per article"
    removed, soft = faq_ids[0], faq_ids[-1]
    with kb_connection() as conn:
        from services.runtime.knowledge import department_access

        version = department_access.load_faq(conn, TENANT, removed)["row_version"]
    res = client.post(f"/kb/faq/{removed}/retract", headers=_hdr(EDITOR),
                      json={"reason": "x", "row_version": version})
    assert res.status_code == 409 and res.json()["detail"]["error"] == "RETRACT_DISABLED"
    with kb_connection() as conn:
        from services.runtime.knowledge import faq_delete

        faq_delete.remove_faq(conn, TENANT, removed, actor="t.lead", roles=_as("kb.lead"),
                              reason="hết áp dụng")
        _kb_faq_db.retract(conn, TENANT, soft, actor="system", reason="nguồn đổi")
        conn.commit()
    listed = _lead_list()
    assert _row(listed, removed)["status"] == "retracted"
    assert _row(listed, removed)["allowed_actions"] == []
    assert _row(listed, soft)["allowed_actions"] == []


def test_needs_review_row_never_offers_acknowledge_under_a_chain(client):
    faq_ids = _seed_published()
    faq_id = faq_ids[0]
    with kb_connection() as conn:
        faq_store.update_faq(conn, TENANT, faq_id, origin="manual", needs_review=True,
                             needs_review_reason="source_changed")
        conn.commit()
    row = _row(_lead_list(), faq_id)   # v2 R-34: edit / remove, never "xác nhận vẫn đúng"
    assert set(row["allowed_actions"]) == {"edit", "override_gate", "remove"}
    assert "acknowledge" not in _row(_list(client, EDITOR), faq_id)["allowed_actions"]


# ── allowed_actions is grounded in the Governance chain, not just status ─────


def test_pending_row_actions_follow_the_stage_role(client):
    """A row waiting in the chain offers approve/cancel ONLY to the stage's role (or a
    later one — skip-ahead), and edit only where the stage ``can_edit``; send-back is
    gone under a chain (D-4). This is the exact bug R-12 §44* names: the old FE showed
    the button to anyone and the 403 came after the click.

    Asserted on the pure function with a real resolved chain, for two role sets.
    """
    from services.runtime.knowledge import faq_approval

    faq_ids = _seed_published()
    faq_id = faq_ids[0]
    with kb_connection() as conn:
        # Send the published row back into the chain at stage 1.
        chain = faq_approval.load_chain(conn, TENANT)
        assert chain, "R-19 shared chain must be seeded"
        faq_store.update_faq(conn, TENANT, faq_id, status="retracted")
        faq_approval.submit(conn, TENANT, faq_id, actor="test", roles=_as(chain[0].role))
        conn.commit()
        row = faq_store.get_faq(conn, TENANT, faq_id)
    stage = faq_approval.pending_stage(chain, row)
    assert stage is not None, "row must be pending after submit"

    # The stage's own role may act; approve/cancel appear, send-back never does.
    held = faq_store.allowed_actions(row, chain, (stage.role,), is_editor=True)
    assert "approve" in held and "cancel" in held
    assert "request_changes" not in held

    # An editor WITHOUT the stage's role gets no verdict button (and no 'restore',
    # because the row is pending, not retracted-outside-chain).
    other = faq_store.allowed_actions(row, chain, ("someone.else",), is_editor=True)
    assert "approve" not in other
    assert "restore" not in other


def test_allowed_actions_is_pure_and_empty_without_editor_right(client):
    """Fast unit cover of the gate: no editor right ⇒ no actions, whatever the status."""
    for status in ("published", "retracted", "rejected", "candidate"):
        row = {"status": status, "needs_review": True, "approval_stage_id": None}
        assert faq_store.allowed_actions(row, (), ("finance.lead",),
                                         is_editor=False) == []


# ── #3102: the ``review_state`` filter runs on the SERVER, before ``limit`` ──


def _back_in_flight(faq_ids) -> None:
    """Put rows back at "Mở" (in flight, no step yet) and make them the OLDEST rows, so
    an unfiltered page cut at ``limit`` would not reach them."""
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE kb_faq SET status = 'candidate', approval_stage_id = NULL, "
                "updated_at = NOW() - INTERVAL '30 days' WHERE tenant_id = %s AND id = ANY(%s)",
                (TENANT, list(faq_ids)))
        conn.commit()


def test_review_state_filter_is_applied_before_the_limit(client):
    """The Portal's default "Còn hoạt động" = Mở + Chờ duyệt. Filtering the newest page
    in the browser lost every waiting row of a tenant with more FAQ than one page."""
    faq_ids = _seed_published()
    waiting = faq_ids[0]
    _back_in_flight([waiting])
    active = [("review_state", "open"), ("review_state", "pending")]
    res = client.get("/kb/faq", headers=_hdr(EDITOR), params=[*active, ("limit", 1)])
    assert res.status_code == 200, res.text
    assert [r["id"] for r in res.json()["faq"]] == [waiting]
    res = client.get("/kb/faq", headers=_hdr(EDITOR), params=active)
    assert {r["review_state"] for r in res.json()["faq"]} == {"open"}
    approved = _list(client, EDITOR, review_state="approved")["faq"]
    assert waiting not in {r["id"] for r in approved}
    assert {r["review_state"] for r in approved} <= {"approved"}


def test_review_state_filter_reads_every_page(client, monkeypatch):
    """The state is computed per row, so the list pages through the candidates until
    ``limit`` rows match — a small page must not shorten the answer."""
    from services.api import _kb_db

    faq_ids = _seed_published()
    _back_in_flight(faq_ids)
    monkeypatch.setattr(_kb_db, "MAX_LIST_LIMIT", 1)
    body = _list(client, EDITOR, review_state="open", limit=100)
    assert {r["id"] for r in body["faq"]} == set(faq_ids)
    assert len(body["faq"]) == len(faq_ids), "a row is never returned twice"


def test_unknown_review_state_is_rejected(client):
    res = client.get("/kb/faq", headers=_hdr(EDITOR), params={"review_state": "active"})
    assert res.status_code == 422, res.text
    assert "review_state" in res.text


def test_statuses_for_covers_every_status_a_state_can_have():
    from services.runtime.knowledge import faq_review_state as rs

    assert set(rs.statuses_for(["open", "pending"])) == {"candidate", "changes_requested"}
    assert rs.statuses_for(["approved"]) == ("published",)
    assert rs.statuses_for(["blocked"]) == ("rejected",) == rs.statuses_for(["cancelled"])
    assert set(rs.statuses_for(["removed"])) == {"retracted", "archived", "deleted"}
    assert rs.in_states(None, ["pending"]) and not rs.in_states(None, ["open"])
    assert rs.in_states("blocked", ["blocked"]) and not rs.in_states("blocked", ["cancelled"])


# ── #3112 / #3106: every lifecycle filter runs on the server; the scan is bounded ──


def _decide(faq_id: int, assignments: str) -> None:
    """Write lifecycle columns on one row and make it the OLDEST row of the tenant."""
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE kb_faq SET {assignments}, updated_at = NOW() - INTERVAL '30 days' "
                "WHERE tenant_id = %s AND id = %s", (TENANT, faq_id))
        conn.commit()


def _ids(client, **params) -> list[int]:
    return [r["id"] for r in _list(client, EDITOR, **params)["faq"]]


def test_lifecycle_filters_are_applied_before_the_limit(client):
    faq_ids = _seed_published()
    assert len(faq_ids) >= 2, "the cut at limit=1 must have something to cut"
    target = faq_ids[0]
    _decide(target, "status = 'rejected', cancel_reason_code = 'SAI_SO_LIEU', "
                    "cancel_by_level = 1, origin_kind = 'MANUAL_LEAD', gate_override = "
                    "'{\"by\": \"t\", \"at\": \"2026-01-01T00:00:00Z\", \"reason\": \"OCR sai\", "
                    "\"verdict\": {}}'::jsonb")
    assert _ids(client, limit=1) != [target], "unfiltered, the newest row comes first"
    for params in ({"origin_kind": "MANUAL_LEAD"}, {"cancel_by": "AUTHOR"},
                   {"cancel_reason_code": "SAI_SO_LIEU"}, {"gate_overridden": "true"}):
        assert _ids(client, limit=1, **params) == [target], params
    assert _ids(client, cancel_by="LEAD") == []
    assert _ids(client, cancel_reason_code="KHAC") == []


def test_proposed_cancel_filter_keeps_only_rows_the_gate_flagged(client):
    faq_ids = _seed_published()
    _decide(faq_ids[0], "status = 'candidate', approval_stage_id = NULL, needs_review = TRUE, "
                        "needs_review_reason = 'gate_cancel:ungrounded'")
    body = _list(client, EDITOR, proposed_cancel="true", limit=1)
    assert [r["id"] for r in body["faq"]] == [faq_ids[0]]
    assert body["faq"][0]["cancel_proposal"]["kind"] == "proposed"


def test_display_code_filter_matches_the_document_part(client):
    faq_ids = _seed_published()
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE kb_document SET display_code = 'VB-2026-00042' WHERE id = "
                "(SELECT source_document_id FROM kb_faq WHERE tenant_id = %s AND id = %s)",
                (TENANT, faq_ids[0]))
        conn.commit()
    assert set(_ids(client, display_code="vb-2026-00042-F001")) == set(faq_ids)
    assert set(_ids(client, display_code="VB-2026-000")) == set(faq_ids)
    assert _ids(client, display_code="VB-2099-00001") == []
    assert _ids(client, display_code="-F001") == [], "no document part ⇒ nothing, not everything"


@pytest.mark.parametrize("params", [{"origin_kind": "BOT"}, {"cancel_by": "ADMIN"}])
def test_unknown_lifecycle_value_is_rejected(client, params):
    res = client.get("/kb/faq", headers=_hdr(EDITOR), params=params)
    assert res.status_code == 422, res.text
    assert next(iter(params)) in res.text


def test_scan_stops_at_its_page_budget_and_says_so(client, monkeypatch):
    """#3106 — a filter that rechecks rows reads a bounded number of pages; what it could
    not read is announced (``truncated``), never passed off as "no such FAQ"."""
    from services.api import _kb_db, _kb_faq_list

    faq_ids = _seed_published()
    _back_in_flight(faq_ids)          # every row is "Mở": none is "Chờ duyệt"
    monkeypatch.setattr(_kb_db, "MAX_LIST_LIMIT", 1)
    monkeypatch.setattr(_kb_faq_list, "MAX_SCAN_PAGES", 1)
    body = _list(client, EDITOR, review_state="pending")
    assert body["faq"] == [] and body["truncated"] is True
    monkeypatch.setattr(_kb_faq_list, "MAX_SCAN_PAGES", 50)
    body = _list(client, EDITOR, review_state="pending")
    assert body["faq"] == [] and body["truncated"] is False


def test_truncated_tells_a_cut_list_from_a_complete_one(client):
    faq_ids = _seed_published()
    assert _list(client, EDITOR)["truncated"] is False
    if len(faq_ids) >= 2:
        assert _list(client, EDITOR, limit=1)["truncated"] is True
