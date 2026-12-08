"""#2749 (HR feedback 4.6): the grounding gate of a hand-written FAQ answer.

* An FAQ linked to an ``Điều`` whose text sits in its ``Khoản`` is checked against the
  article WITH its clauses: ``split_sections`` cuts every clause into its own section,
  so the ``Điều`` section alone is one heading line and every number was refused.
  The gate stays the article, not the document: a figure of another ``Điều`` (or of a
  sibling clause, for an FAQ linked to one clause) is still refused.
* The "source changed" tripwire (R-28) watches the same text: a changed clause flags a
  hand-written FAQ linked to its article, and an unchanged source flags nothing.
* The final stage may override the gate with a reason on an FAQ still waiting in the
  chain (Mở / Chờ duyệt): the server offers ``override_gate`` there, so the edit
  endpoint must accept it (D-14) instead of answering the same 422 again. A later direct
  release from Mở is a separate decision and runs the gate again.

Runs on the per-test PostgreSQL clone through the real HTTP surface.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.runtime.knowledge import faq_publish, section_tree
from services.runtime.knowledge.approval_chain import Stage
from services.runtime.knowledge.faq_actions import allowed_actions
from services.runtime.knowledge.structure import split_sections

from ._kb_identity import fake_idp  # noqa: F401 - autouse fixture
from .test_kb_faq_approval import TENANT, _chain, _ingest, _journal, seeded  # noqa: F401
from .test_kb_faq_governance import AUTHOR, BAD, LEAD, _approve, _client, _error, _patch, _row

ARTICLE_DOC = """Quyết định QĐ-2026-073 về chế độ hỗ trợ sinh con.
Điều 4. Mức hỗ trợ sinh con
1. Nhân viên nữ được hỗ trợ 24 ngày lương khi sinh con.
2. Nhân viên nam được hỗ trợ 20 ngày lương khi vợ sinh con.
Điều 5. Thủ tục
Hồ sơ nộp trong 30 ngày kể từ ngày sinh.
"""
QUESTION = "Mức hỗ trợ sinh con là bao nhiêu ngày lương?"
BOTH_CLAUSES = "Nhân viên nữ được hỗ trợ 24 ngày lương, nhân viên nam được hỗ trợ 20 ngày lương."


def _sections(document_id: int) -> dict[str, int]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, section_path FROM kb_section WHERE tenant_id = %s AND document_id = %s",
            (TENANT, document_id),
        )
        return {str(r["section_path"]): int(r["id"]) for r in cur.fetchall()}


def _add(client: TestClient, document_id: int, section_id: int, answer: str):
    return client.post(
        "/kb/faq",
        json={
            "question": QUESTION,
            "answer": answer,
            "source_document_id": document_id,
            "section_id": section_id,
        },
    )


def _listed(client: TestClient, document_id: int, faq_id: int) -> dict:
    res = client.get("/kb/faq", params={"document_id": document_id})
    assert res.status_code == 200, res.text
    return next(r for r in res.json()["faq"] if r["id"] == faq_id)


def _reconcile(document_id: int) -> None:
    """The re-derive run's first step (``_reconcile_existing``), with no new proposals."""
    with kb_connection() as conn:
        faq_publish.publish_derived(conn, TENANT, document_id, None, actor="test")
        conn.commit()


def _change_clause(document_id: int, old: str, new: str) -> None:
    """Re-ingest in place: the document text AND the clause's stored hash move together
    (``kb_section`` keeps its id), the ``Điều`` heading line stays the same."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT content FROM kb_document WHERE id = %s", (document_id,))
        content = str(cur.fetchone()["content"]).replace(old, new)
        cur.execute("UPDATE kb_document SET content = %s WHERE id = %s", (content, document_id))
        for section in split_sections(content):
            cur.execute(
                "UPDATE kb_section SET content_hash = %s WHERE document_id = %s AND ord = %s",
                (section.content_hash, document_id, section.ord),
            )
        conn.commit()


def test_an_article_is_checked_with_its_clauses_and_no_wider():
    document_id = _ingest(ARTICLE_DOC, doc_code="QĐ-2026-073")
    sections = _sections(document_id)
    assert {"Điều 4", "Điều 4 › Khoản 1", "Điều 4 › Khoản 2", "Điều 5"} <= set(sections)

    added = _add(_client(AUTHOR), document_id, sections["Điều 4"], BOTH_CLAUSES)
    assert added.status_code == 200, added.text
    faq_id = added.json()["id"]
    detail = _client(LEAD).get(f"/kb/faq/{faq_id}").json()
    assert detail["source_section_path"] == "Điều 4"
    assert "24 ngày" in detail["source_section_text"]
    assert "20 ngày" in detail["source_section_text"]
    assert "30 ngày" not in detail["source_section_text"], "Điều 5 is not part of Điều 4"

    lead = _client(LEAD)
    edited = _patch(lead, faq_id, {"answer": BOTH_CLAUSES + " Áp dụng từ ngày sinh."})
    assert edited.status_code == 200, edited.text
    other_article = _patch(
        lead, faq_id, {"answer": "Nhân viên nữ được hỗ trợ 24 ngày lương, hồ sơ nộp trong 30 ngày."}
    )
    assert other_article.status_code == 422, other_article.text
    assert _error(other_article) == "GATE_BLOCKED"
    assert "30" in other_article.json()["detail"]["mismatch"]

    sibling = _add(
        _client(AUTHOR),
        document_id,
        sections["Điều 4 › Khoản 1"],
        "Nhân viên nam được hỗ trợ 20 ngày lương.",
    )
    assert sibling.status_code == 422 and _error(sibling) == "GATE_BLOCKED", sibling.text


def test_a_changed_clause_flags_a_hand_written_faq_linked_to_its_article():
    document_id = _ingest(ARTICLE_DOC, doc_code="QĐ-2026-073")
    added = _add(_client(AUTHOR), document_id, _sections(document_id)["Điều 4"], BOTH_CLAUSES)
    assert added.status_code == 200, added.text
    faq_id = added.json()["id"]

    _reconcile(document_id)
    assert _row(faq_id)["needs_review"] is False, "an unchanged source flags nothing"

    _change_clause(document_id, "24 ngày lương", "26 ngày lương")
    _reconcile(document_id)
    row = _row(faq_id)
    assert row["needs_review"] is True, "the answer's 24 now contradicts Khoản 1"
    assert row["needs_review_reason"] == "source_changed"

    fixed = _patch(_client(LEAD), faq_id, {"answer": BOTH_CLAUSES.replace("24", "26")})
    assert fixed.status_code == 200, fixed.text
    _reconcile(document_id)
    assert _row(faq_id)["needs_review"] is False, "the edit stored the CURRENT run's hash"


def test_a_row_counts_as_unchanged_on_its_own_hash_or_its_run_hash():
    """Generated rows and rows saved before #2749 store the section's OWN hash; they must
    not all be flagged when this ships. A leaf's run hash IS its own hash."""
    sections = {
        0: {"id": 10, "section_path": "Điều 4", "content_hash": "h4", "text": "Điều 4."},
        1: {"id": 11, "section_path": "Điều 4 › Khoản 1", "content_hash": "k1", "text": "1."},
        2: {"id": 12, "section_path": "Điều 5", "content_hash": "h5", "text": "Điều 5."},
    }
    article = section_tree.nested_run(sections, 10)
    assert [s["id"] for s in article or []] == [10, 11]
    assert section_tree.current_hashes(sections, 10) == ("h4", section_tree.run_hash(article))
    assert section_tree.current_hashes(sections, 12) == ("h5",)
    assert section_tree.current_hashes(sections, 99) == (), "a vanished section is a change"
    sections[0]["content_hash"] = None
    assert section_tree.current_hashes(sections, 10) == (), "no own hash: as before, a change"


def test_the_final_stage_overrides_the_gate_on_an_faq_still_in_the_chain():
    document_id = _ingest(ARTICLE_DOC, doc_code="QĐ-2026-073")
    added = _add(
        _client(AUTHOR),
        document_id,
        _sections(document_id)["Điều 5"],
        "Hồ sơ nộp trong 30 ngày kể từ ngày sinh.",
    )
    assert added.status_code == 200, added.text
    faq_id = added.json()["id"]
    waiting = _row(faq_id)
    assert waiting["status"] == "candidate"
    lead = _client(LEAD, user="lan")
    assert "override_gate" in _listed(lead, document_id, faq_id)["allowed_actions"]

    wrong = "Hồ sơ nộp trong 45 ngày kể từ ngày sinh."
    blocked = _patch(lead, faq_id, {"answer": wrong})
    assert blocked.status_code == 422 and _error(blocked) == "GATE_BLOCKED"
    ok = _patch(
        lead,
        faq_id,
        {
            "answer": wrong,
            "override_gate": True,
            "override_reason": "Văn bản gốc ghi 45 ngày, OCR đọc sai",
        },
    )
    assert ok.status_code == 200, ok.text
    row = _row(faq_id)
    assert row["answer"] == wrong
    assert (row["status"], row["approval_stage_id"]) == (
        "candidate",
        waiting["approval_stage_id"],
    ), "the FAQ keeps waiting in the chain"
    override = row["gate_override"]
    assert override["by"] == "lan" and override["reason"].startswith("Văn bản gốc ghi 45")
    assert "45" in override["verdict"]["detail"]
    assert [e["decision"] for e in _journal(faq_id)][-1] == "overridden"

    released = _approve(_client(LEAD, user="minh"), faq_id)
    assert released.status_code == 200, released.text
    assert _row(faq_id)["status"] == "published"
    assert _row(faq_id)["gate_override"]["by"] == "lan"


def test_an_override_at_mo_is_asked_again_by_a_direct_release(seeded):  # noqa: F811
    faq_id = seeded["faq_ids"][0]
    first_stage = _chain()[0].id
    assert _row(faq_id)["approval_stage_id"] == first_stage
    ok = _patch(
        _client(LEAD, user="lan"),
        faq_id,
        {"answer": BAD, "override_gate": True, "override_reason": "Bản giấy ghi 99 ngày"},
    )
    assert ok.status_code == 200, ok.text
    assert (_row(faq_id)["status"], _row(faq_id)["approval_stage_id"]) == (
        "candidate",
        first_stage,
    )

    other_lead = _client(LEAD, user="minh")
    again = _approve(other_lead, faq_id)
    assert again.status_code == 422 and _error(again) == "GATE_BLOCKED", again.text
    released = _approve(
        other_lead, faq_id, override_gate=True, override_reason="Đã đối chiếu bản giấy"
    )
    assert released.status_code == 200, released.text
    row = _row(faq_id)
    assert row["status"] == "published"
    assert (row["gate_override"]["by"], row["gate_override"]["reason"]) == (
        "minh",
        "Đã đối chiếu bản giấy",
    )


def test_the_override_button_follows_the_final_stage_edit_not_only_its_approve():
    """A per-document stage (or four-eyes) hides "approve" on one row; the final stage
    may still edit it, so ``override_gate`` must stay offered for that edit."""
    level_1 = Stage(1, "lvl1", "Cấp 1", "kb.author", "per_question", True, 1)
    level_2 = Stage(2, "lvl2", "Cấp 2", "kb.lead", "per_document", True, 2)
    row = {"id": 9, "status": "candidate", "approval_stage_id": 2}
    chain = (level_1, level_2)

    def no_duties(_pending, _target):
        return False

    assert allowed_actions(row, chain, ("kb.lead",), is_editor=True, duties=no_duties) == [
        "edit",
        "override_gate",
        "cancel",
    ]
    read_only = (level_1, Stage(2, "lvl2", "Cấp 2", "kb.lead", "per_document", False, 2))
    assert allowed_actions(row, read_only, ("kb.lead",), is_editor=True) == ["cancel"]


def _stored_hash(faq_id: int) -> str | None:
    return _row(faq_id)["source_content_hash"]


def _set_stored_hash(faq_id: int, value: str | None) -> None:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE kb_faq SET source_content_hash = %s WHERE id = %s", (value, faq_id))
        conn.commit()


def test_a_hand_written_row_on_its_headings_own_hash_is_flagged_not_kept():
    """A hand-written row saved before #2749 stores the ``Điều`` heading's OWN hash: it
    cannot tell whether the clauses under it changed since, so the next reconcile flags
    it once (R-28) instead of reading it as unchanged; storing the run hash settles it."""
    document_id = _ingest(ARTICLE_DOC, doc_code="QĐ-2026-073")
    sections = _sections(document_id)
    added = _add(_client(AUTHOR), document_id, sections["Điều 4"], BOTH_CLAUSES)
    assert added.status_code == 200, added.text
    faq_id = added.json()["id"]
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT content_hash FROM kb_section WHERE id = %s", (sections["Điều 4"],))
        own = str(cur.fetchone()["content_hash"])
    assert _stored_hash(faq_id) != own, "a row saved now stores the run hash"
    _set_stored_hash(faq_id, own)

    _change_clause(document_id, "24 ngày lương", "26 ngày lương")
    _reconcile(document_id)
    row = _row(faq_id)
    assert row["needs_review"] is True, "Khoản 1 moved under an own-hash row"
    assert row["needs_review_reason"] == "source_changed"

    fixed = _patch(_client(LEAD), faq_id, {"answer": BOTH_CLAUSES.replace("24", "26")})
    assert fixed.status_code == 200, fixed.text
    _reconcile(document_id)
    assert _row(faq_id)["needs_review"] is False


def test_own_hash_counts_only_for_generated_rows_and_the_run_is_the_whole_subtree():
    sections = {
        0: {"id": 1, "section_path": "Chương II", "content_hash": "c2", "text": "Chương II."},
        1: {"id": 2, "section_path": "Chương II › Điều 4", "content_hash": "d4", "text": "4."},
        2: {"id": 3, "section_path": "Chương II › Điều 4 › Khoản 1", "content_hash": "k1",
            "text": "1."},
        3: {"id": 4, "section_path": "Chương III", "content_hash": "c3", "text": "Chương III."},
    }
    chapter = section_tree.nested_run(sections, 1)
    assert [s["id"] for s in chapter or []] == [1, 2, 3], "every depth, not the next chapter"
    run = section_tree.run_hash(chapter or [])
    assert section_tree.current_hashes(sections, 1, own_hash_ok=False) == (run,)
    assert section_tree.current_hashes(sections, 4, own_hash_ok=False) == ("c3",), "a leaf"
