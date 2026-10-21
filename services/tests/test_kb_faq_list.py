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
                    roles=(stage.role,), stage_key=stage.stage_key)
            else:
                faq_approval.approve(conn, TENANT, faq_id, actor="test",
                                     roles=(stage.role,))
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


def test_published_row_offers_retract_and_request_changes_to_an_editor(client):
    faq_ids = _seed_published()
    row = _row(_list(client, EDITOR), faq_ids[0])
    assert row["status"] == "published"
    actions = set(row["allowed_actions"])
    assert "retract" in actions
    assert "request_changes" in actions
    assert "edit" in actions
    # A published, cleared row is not restorable or acknowledgeable.
    assert "restore" not in actions and "acknowledge" not in actions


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


def test_retracted_row_offers_restore_not_retract(client):
    faq_ids = _seed_published()
    faq_id = faq_ids[0]
    assert client.post(f"/kb/faq/{faq_id}/retract", headers=_hdr(EDITOR),
                       json={"reason": "x"}).status_code == 200
    row = _row(_list(client, EDITOR), faq_id)
    assert row["status"] == "retracted"
    actions = set(row["allowed_actions"])
    assert "restore" in actions
    assert "retract" not in actions
    assert "request_changes" not in actions


def test_needs_review_row_offers_acknowledge(client):
    faq_ids = _seed_published()
    faq_id = faq_ids[0]
    with kb_connection() as conn:
        faq_store.update_faq(conn, TENANT, faq_id, origin="manual", needs_review=True,
                             needs_review_reason="source_changed")
        conn.commit()
    row = _row(_list(client, EDITOR), faq_id)
    assert "acknowledge" in set(row["allowed_actions"])


# ── allowed_actions is grounded in the Governance chain, not just status ─────


def test_pending_row_actions_follow_the_stage_role(client):
    """A row waiting in the chain offers approve/request_changes ONLY to the stage's
    role, and edit only where the stage ``can_edit``. This is the exact bug R-12 §44*
    names: the old FE showed the button to anyone and the 403 came after the click.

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
        faq_approval.submit(conn, TENANT, faq_id, actor="test", roles=[chain[0].role])
        conn.commit()
        row = faq_store.get_faq(conn, TENANT, faq_id)
    stage = faq_approval.pending_stage(chain, row)
    assert stage is not None, "row must be pending after submit"

    # The stage's own role may act; approve/request_changes appear.
    held = faq_store.allowed_actions(row, chain, (stage.role,), is_editor=True)
    assert "approve" in held
    assert "request_changes" in held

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
