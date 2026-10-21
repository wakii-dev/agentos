"""TD-0374: an UNAPPROVED OCR version must never retire the live one.

Spec ``docs/specs/kb-ocr-scanned-pdf.html`` R-7/R-8. Measured hole (stage 2): the
ingestor called ``doc_ingest.supersede_previous`` BEFORE ``mark_ready``, and both
supersede writers only guarded the status of the document being *retired*, never the
status of the document doing the retiring. A scanned PDF therefore retired the live
``ready`` version while parking itself on ``ocr_review`` — leaving the ``doc_code``
with ZERO live rows, so chat lost the policy until a human happened to approve.

The invariant this file pins, at three independent layers:

1. **writer (SQL)** — ``supersede_previous`` / ``apply_date_supersede`` retire a
   peer only while the NEW document is itself ``ready``. The guard is an ``EXISTS``
   predicate in the statement, not a check at the call site, so a FUTURE caller
   cannot reintroduce the hole by calling in the wrong order (groups 5 + 7).
2. **ingest order** — ``mark_ready`` now runs BEFORE ``supersede_previous`` so the
   ordinary text-layer path still retires its predecessor under that guard
   (group 1 — the regression this reordering exists to prevent).
3. **review gate** — the retire is DEFERRED to the moment a human releases the text
   (``resolve_ocr_review(decision="ready")``), using the grounds stored on the
   document; ``archived`` retires nothing (groups 3 + 4 + 6).

TD-0375 (groups 8–12) closes the half of that gate which was still missing: the guard
makes the DATE ground skip (``not_live``) for text awaiting review, and the ingest
activity runs that pass exactly once — so a scan whose ONLY ground is the in-document
date came out of approval leaving **two ``ready`` rows for one ``doc_code``**, the
stale version answering beside the approved one. The approval now runs the same
order-then-retract chain as the activity through one shared helper
(``supersede_cascade``): groups 8–11 pin the review side, group 12 pins that the
ordinary ingest path — measured on the REAL activity step — did not change.

Runs on real PostgreSQL (autouse per-test clone of the migrated template, mock
embeddings) so the retrieval assertions execute the SAME predicate the chat cascade
uses — ``hybrid._FILTERS``: ``d.status = 'ready'`` — via ``KnowledgeRetriever.search``
rather than hand-written SQL.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.knowledge import (
    doc_ingest, faq_store, source_store, supersede, supersede_cascade)
from services.runtime.knowledge.doc_dates import extract_doc_date
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.runtime.knowledge.retrieve import KnowledgeRetriever

#: finance.lead → authoring group ⇒ holds kb.admin.
ADMIN = "finance.lead"
TENANT = "fptshop"
COLL = "policy"
CODE = "QĐ-2026-366"

#: Two versions of the SAME document. The content differs (identical content would
#: be short-circuited by ``find_duplicate``) but both carry the phrase the retrieval
#: assertions query for, so "which version answers" is decided by status alone.
V1 = """Quy định QĐ-2026-366 về thời gian thử việc.

Điều 1. Thử việc
Thời gian thử việc không quá 60 ngày đối với vị trí quản lý.
"""
V2 = """Quy định QĐ-2026-366 về thời gian thử việc (bản chụp).

Điều 1. Thử việc
Thời gian thử việc không quá 30 ngày đối với vị trí quản lý.
"""

#: Dated pair for the date-based ground (ADR-0054 / R-27): same ``doc_code``, same
#: scope, V2_DATED strictly NEWER, so an unguarded date pass retires V1_DATED.
V1_DATED = """Quyết định số QĐ-2026-366 về chế độ nghỉ phép.

Điều 1. Hiệu lực
Quyết định này có hiệu lực thi hành kể từ ngày 01 tháng 01 năm 2026.

Điều 2. Nội dung
Nhân viên được nghỉ 12 ngày phép mỗi năm.
"""
V2_DATED = """Quyết định số QĐ-2026-366 về chế độ nghỉ phép (bản chụp).

Điều 1. Hiệu lực
Quyết định này có hiệu lực thi hành kể từ ngày 01 tháng 06 năm 2026.

Điều 2. Nội dung
Nhân viên được nghỉ 15 ngày phép mỗi năm.
"""


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _scope(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, NULL, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (TENANT, "FPTShop"))
        return int(cur.fetchone()["id"])


def _ingest(conn, markdown: str, **kw) -> dict:
    """Ingest through the REAL ingestor (never a hand-forged row): the ordering of
    ``mark_ready`` vs ``supersede_previous`` is exactly what is under test.
    ``doc_code`` defaults to the code every version here shares (that is what makes
    them versions of each other); overriding it places a document OUTSIDE the date
    comparison, so a retire can only be credited to the explicit ground."""
    result = KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name=COLL, markdown=markdown, title="Thời gian thử việc",
        doc_code=kw.pop("doc_code", CODE), scope_ids=[_scope(conn)],
        audience=[{"kind": "all"}], **kw)
    conn.commit()
    return result


def _status(conn, document_id: int) -> str:
    with conn.cursor() as cur:
        cur.execute("SELECT status FROM kb_document WHERE id = %s", (document_id,))
        return str(cur.fetchone()["status"])


def _live_rows(conn, doc_code: str = CODE) -> list[int]:
    """Every ``ready`` document for this ``doc_code`` in this tenant. The headline
    invariant: a version change leaves EXACTLY ONE live row — never zero (the
    TD-0374 hole) and never two (a stale policy answering beside the new one)."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT d.id FROM kb_document d JOIN kb_collection c ON c.id = d.collection_id "
            "WHERE c.tenant_id = %s AND d.doc_code = %s AND d.status = 'ready' "
            "ORDER BY d.id", (TENANT, doc_code))
        return [int(r["id"]) for r in cur.fetchall()]


def _retrieved_doc_ids(conn, query: str = "thời gian thử việc") -> set[int]:
    """Document ids the canonical retrieval path returns for an employee —
    ``KnowledgeRetriever.search`` → ``hybrid.hybrid_search``, i.e. the exact SQL the
    chat cascade grounds on."""
    hits = KnowledgeRetriever(conn, TENANT).search(
        query, groups=["finance.tax_lead"], roles=["finance.tax_lead"])
    return {int(h["document_id"]) for h in hits}


def _gate_rows(conn, document_id: int) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT decision, reason_code, detail, actor FROM kb_gate_log "
            "WHERE tenant_id = %s AND document_id = %s ORDER BY id",
            (TENANT, document_id))
        return [dict(r) for r in cur.fetchall()]


def _two_versions(conn, *, provenance: str | None = "ocr") -> tuple[int, int]:
    """Live V1, then V2 of the same document. ``provenance="ocr"`` makes V2 the
    scanned-PDF case (lands on ``ocr_review``); ``None`` is the text-layer case."""
    v1 = _ingest(conn, V1)
    assert v1["status"] == "ready"
    v2 = _ingest(conn, V2, supersedes_id=int(v1["document_id"]), provenance=provenance)
    return int(v1["document_id"]), int(v2["document_id"])


def _dated(conn, markdown: str, **kw) -> int:
    """Ingest + the real extract → store → date-supersede chain, mirroring
    ``activities.kb_ingest._apply_dates_and_supersede`` (production order)."""
    result = _ingest(conn, markdown, **kw)
    document_id = int(result["document_id"])
    with conn.cursor() as cur:
        cur.execute("SELECT content FROM kb_document WHERE id = %s", (document_id,))
        content = str(cur.fetchone()["content"])
    found = extract_doc_date(content)
    assert found is not None, "fixture must carry an extractable effective date"
    supersede.store_doc_date(conn, document_id, found)
    result["date_supersede"] = supersede.apply_date_supersede(conn, TENANT, document_id)
    conn.commit()
    return document_id


def _grounds(conn, document_id: int) -> tuple:
    """The EXPLICIT retire grounds stored on the row. All three ``None`` ⇒ only the
    in-document date can order this version (the TD-0375 case) — asserted in the
    tests so a retire can never be credited to the wrong ground."""
    with conn.cursor() as cur:
        cur.execute("SELECT supersedes_id, source_id, external_id FROM kb_document "
                    "WHERE id = %s", (int(document_id),))
        row = cur.fetchone()
    return (row["supersedes_id"], row["source_id"], row["external_id"])


def _faq(conn, document_id: int, *, question: str = "Nghỉ phép mấy ngày?") -> int:
    """A PUBLISHED FAQ derived from ``document_id`` (same call as
    ``test_kb_faq_lifecycle``) — the T1 row that must stop being served the moment
    its source document leaves service."""
    faq_id = faq_store.insert_faq(
        conn, TENANT, question=question, answer="Nhân viên được nghỉ 12 ngày phép.",
        answer_spans=["Nhân viên được nghỉ 12 ngày phép."], document_id=int(document_id),
        section_path="Điều 2", status="published", published_by="gate:v1",
        embedding=[0.0] * 768)
    conn.commit()
    return int(faq_id)


def _faq_status(conn, faq_id: int) -> str:
    return str(faq_store.get_faq(conn, TENANT, int(faq_id))["status"])


def _open_conflicts(conn, left_id: int, right_id: int) -> int:
    """Open ``kb_conflict`` rows covering this pair — the resolvable outcome when two
    versions cannot be ordered (ADR-0054)."""
    a, b = sorted((int(left_id), int(right_id)))
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) AS n FROM kb_conflict WHERE tenant_id = %s "
            "AND subject_a = %s AND subject_b = %s AND status = 'open'",
            (TENANT, f"document:{a}", f"document:{b}"))
        return int(cur.fetchone()["n"])


def _activity_dates(conn, document_id: int) -> dict:
    """Run the REAL ingest-activity step against this test connection by injecting
    the unit of work the activity reads out of its ctx — so "the ordinary ingest path
    still behaves" is measured on production code, never on a copy of it."""
    from services.runtime.activities._db_uow import ActivityUnitOfWork
    from services.runtime.activities.kb_ingest import _apply_dates_and_supersede

    return _apply_dates_and_supersede(
        {"activity_uow": ActivityUnitOfWork(connection=conn)}, None, TENANT,
        int(document_id))


# ═════════ group 1 — the ordinary text-layer path still retires (no regression) ═════════


def test_plain_reingest_still_retires_the_previous_version():
    """Red when the ``mark_ready``-before-``supersede_previous`` reordering in
    ``ingest.ingest_document`` is reverted: with the writer guard in place the new
    document would still be ``processing`` at supersede time, so a perfectly normal
    version bump would stop retiring its predecessor."""
    with kb_connection() as conn:
        v1, v2 = _two_versions(conn, provenance=None)
        assert _status(conn, v2) == "ready"
        assert _status(conn, v1) == "superseded"
        assert _live_rows(conn) == [v2]
        assert _retrieved_doc_ids(conn) & {v1, v2} == {v2}


def test_plain_reingest_reports_the_retired_id_to_its_caller():
    """The ingest result still carries ``superseded_ids`` (the job row and the admin
    screen report it) — reordering must not silence the return value."""
    with kb_connection() as conn:
        v1 = _ingest(conn, V1)
        v2 = _ingest(conn, V2, supersedes_id=int(v1["document_id"]))
        assert v2["superseded_ids"] == [int(v1["document_id"])]


def test_source_record_reingest_still_retires_the_previous_version():
    """The SECOND explicit ground (same ``source_id`` + ``external_id`` re-synced)
    runs under the same guard — a connector re-sync must keep working."""
    with kb_connection() as conn:
        src = source_store.create_source(
            conn, TENANT, name="td0366-src", kind="connector", config={})
        source_id, external_id = int(src["id"]), "doc-366"
        v1 = _ingest(conn, V1, source_id=source_id, external_id=external_id)
        v2 = _ingest(conn, V2, source_id=source_id, external_id=external_id)
        assert v2["superseded_ids"] == [int(v1["document_id"])]
        assert _status(conn, int(v1["document_id"])) == "superseded"
        assert _live_rows(conn) == [int(v2["document_id"])]


# ═════════ group 2 — an unapproved OCR version retires NOTHING (the TD-0374 hole) ═════════


def test_unapproved_ocr_version_does_not_retire_the_live_one():
    """TD-0374 headline. Measured before the fix: ``v1`` was ``superseded`` while
    ``v2`` sat on ``ocr_review`` ⇒ ``_live_rows() == []`` ⇒ chat had no ground."""
    with kb_connection() as conn:
        v1, v2 = _two_versions(conn)
        assert _status(conn, v2) == "ocr_review"
        assert _status(conn, v1) == "ready"
        assert _live_rows(conn) == [v1]


def test_unapproved_ocr_version_reports_no_retire_to_its_caller():
    with kb_connection() as conn:
        v1 = _ingest(conn, V1)
        v2 = _ingest(conn, V2, supersedes_id=int(v1["document_id"]), provenance="ocr")
        assert v2["status"] == "ocr_review"
        assert v2["superseded_ids"] == []


def test_the_live_version_still_answers_while_ocr_text_waits():
    """The point of the whole guard: retrieval keeps returning the OLD version's
    chunks (through the real ``KnowledgeRetriever``), and never the unapproved text."""
    with kb_connection() as conn:
        v1, v2 = _two_versions(conn)
        retrieved = _retrieved_doc_ids(conn)
        assert v1 in retrieved
        assert v2 not in retrieved


# ═════════ group 3 — approving releases the text AND retires the predecessor ═════════


def test_approval_retires_the_previous_version_leaving_exactly_one_live_row(client):
    """R-8 + TD-0374: the retire is deferred to the human decision, and lands on the
    grounds STORED on the document (``supersedes_id``), not on anything the API
    caller supplies."""
    with kb_connection() as conn:
        v1, v2 = _two_versions(conn)
        assert _live_rows(conn) == [v1]

    resp = client.post(f"/kb/documents/{v2}/ocr-review",
                       json={"decision": "ready", "note": "đã đối chiếu 2 trang"},
                       headers=_hdr(ADMIN))
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["document"]["status"] == "ready"
    assert payload["superseded_ids"] == [v1]

    with kb_connection() as conn:
        assert _status(conn, v1) == "superseded"
        assert _status(conn, v2) == "ready"
        assert _live_rows(conn) == [v2]          # exactly one live row per doc_code
        retrieved = _retrieved_doc_ids(conn)
        assert v2 in retrieved
        assert v1 not in retrieved


def test_approval_without_grounds_retires_nothing(client):
    """No ``supersedes_id``, no source record ⇒ nothing to retire. The deferred call
    must not invent a victim (e.g. "the other document with the same doc_code")."""
    with kb_connection() as conn:
        v1 = int(_ingest(conn, V1)["document_id"])
        v2 = int(_ingest(conn, V2, provenance="ocr")["document_id"])

    resp = client.post(f"/kb/documents/{v2}/ocr-review",
                       json={"decision": "ready"}, headers=_hdr(ADMIN))
    assert resp.status_code == 200, resp.text
    assert resp.json()["superseded_ids"] == []
    with kb_connection() as conn:
        assert _status(conn, v1) == "ready"


def test_approval_retires_the_source_record_predecessor(client):
    """The deferred retire honours the OTHER stored ground too (``source_id`` +
    ``external_id``), so a connector-synced scan behaves like an uploaded one."""
    with kb_connection() as conn:
        src = source_store.create_source(
            conn, TENANT, name="td0366-src2", kind="connector", config={})
        source_id, external_id = int(src["id"]), "doc-366-b"
        v1 = int(_ingest(conn, V1, source_id=source_id,
                         external_id=external_id)["document_id"])
        v2 = int(_ingest(conn, V2, source_id=source_id, external_id=external_id,
                         provenance="ocr")["document_id"])
        assert _status(conn, v1) == "ready"

    resp = client.post(f"/kb/documents/{v2}/ocr-review",
                       json={"decision": "ready"}, headers=_hdr(ADMIN))
    assert resp.status_code == 200, resp.text
    assert resp.json()["superseded_ids"] == [v1]
    with kb_connection() as conn:
        assert _live_rows(conn) == [v2]


# ═════════ group 4 — rejecting retires nothing ═════════


def test_rejection_keeps_the_previous_version_live_and_retires_nothing(client):
    with kb_connection() as conn:
        v1, v2 = _two_versions(conn)

    resp = client.post(f"/kb/documents/{v2}/ocr-review",
                       json={"decision": "archived", "note": "OCR sai nhiều"},
                       headers=_hdr(ADMIN))
    assert resp.status_code == 200, resp.text
    assert resp.json()["superseded_ids"] == []
    assert resp.json()["document"]["status"] == "archived"

    with kb_connection() as conn:
        assert _status(conn, v1) == "ready"
        assert _status(conn, v2) == "archived"
        assert _live_rows(conn) == [v1]
        assert v1 in _retrieved_doc_ids(conn)


# ═════════ group 5 — the writer guard itself (defence in depth, SQL-level) ═════════


@pytest.mark.parametrize("actor_status", ["ocr_review", "processing", "archived", "failed"])
def test_supersede_previous_refuses_while_the_new_document_is_not_live(actor_status):
    """Called DIRECTLY, in the wrong order, by a hypothetical future caller: the
    guard lives in the ``UPDATE``'s ``EXISTS`` clause, so it holds regardless of who
    calls it or when. The fixture drives the actor through every non-live status the
    ``kb_document_status_chk`` vocabulary allows."""
    with kb_connection() as conn:
        v1 = int(_ingest(conn, V1)["document_id"])
        v2 = int(_ingest(conn, V2)["document_id"])     # ready, then forced non-live
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_document SET status = %s WHERE id = %s",
                        (actor_status, v2))
        conn.commit()
        assert doc_ingest.supersede_previous(
            conn, TENANT, new_document_id=v2, supersedes_id=v1,
            source_id=None, external_id=None) == []
        conn.commit()
        assert _status(conn, v1) == "ready"            # DB untouched
        assert _status(conn, v2) == actor_status


def test_supersede_previous_refuses_the_source_ground_while_not_live():
    """Both grounds are guarded, not just the explicit ``supersedes_id`` one."""
    with kb_connection() as conn:
        src = source_store.create_source(
            conn, TENANT, name="td0366-src3", kind="connector", config={})
        source_id, external_id = int(src["id"]), "doc-366-c"
        v1 = int(_ingest(conn, V1, source_id=source_id,
                         external_id=external_id)["document_id"])
        v2 = int(_ingest(conn, V2, source_id=source_id, external_id=external_id,
                         provenance="ocr")["document_id"])
        assert _status(conn, v2) == "ocr_review"
        assert doc_ingest.supersede_previous(
            conn, TENANT, new_document_id=v2, supersedes_id=None,
            source_id=source_id, external_id=external_id) == []
        conn.commit()
        assert _status(conn, v1) == "ready"


def test_supersede_previous_still_retires_for_a_live_actor():
    """The guard is a status predicate, not a kill switch: the same direct call from
    a ``ready`` actor still retires (red if the EXISTS clause is over-tightened)."""
    with kb_connection() as conn:
        v1 = int(_ingest(conn, V1)["document_id"])
        v2 = int(_ingest(conn, V2)["document_id"])
        assert _status(conn, v2) == "ready"
        assert doc_ingest.supersede_previous(
            conn, TENANT, new_document_id=v2, supersedes_id=v1,
            source_id=None, external_id=None) == [v1]
        conn.commit()
        assert _status(conn, v1) == "superseded"


def test_cross_tenant_document_can_never_be_retired():
    """Tenant scoping survives the new clause (the actor is matched inside the SAME
    tenant, so a cross-tenant id is neither a valid actor nor a valid victim)."""
    with kb_connection() as conn:
        v2 = int(_ingest(conn, V2)["document_id"])
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_collection (tenant_id, name) VALUES ('long_chau', %s) "
                "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name "
                "RETURNING id", (COLL,))
            other_coll = int(cur.fetchone()["id"])
            cur.execute(
                "INSERT INTO kb_document (collection_id, content, status) "
                "VALUES (%s, 'x', 'ready') RETURNING id", (other_coll,))
            other_doc = int(cur.fetchone()["id"])
        conn.commit()
        assert doc_ingest.supersede_previous(
            conn, TENANT, new_document_id=v2, supersedes_id=other_doc,
            source_id=None, external_id=None) == []
        conn.commit()
        assert _status(conn, other_doc) == "ready"


# ═════════ group 6 — the decision and the retired ids are journalled ═════════


def test_gate_log_records_the_decision_and_the_retired_ids(client):
    """``kb_gate_log`` IS the oversight surface (no approval queue), so the ids this
    approval retired must be readable there, not only in the HTTP response."""
    with kb_connection() as conn:
        v1, v2 = _two_versions(conn)

    resp = client.post(f"/kb/documents/{v2}/ocr-review",
                       json={"decision": "ready", "note": "đã đối chiếu"},
                       headers=_hdr(ADMIN))
    assert resp.status_code == 200, resp.text

    with kb_connection() as conn:
        rows = _gate_rows(conn, v2)
        assert len(rows) == 1
        assert rows[0]["decision"] == "published"
        assert rows[0]["reason_code"] == "ocr_review_approved"
        assert rows[0]["actor"] == ADMIN
        assert "đã đối chiếu" in rows[0]["detail"]
        assert f"#{v1}" in rows[0]["detail"]           # the retired id is on the record


def test_gate_log_keeps_the_note_when_nothing_was_retired(client):
    with kb_connection() as conn:
        v2 = int(_ingest(conn, V2, provenance="ocr")["document_id"])
    resp = client.post(f"/kb/documents/{v2}/ocr-review",
                       json={"decision": "archived", "note": "mờ quá"},
                       headers=_hdr(ADMIN))
    assert resp.status_code == 200, resp.text
    with kb_connection() as conn:
        assert _gate_rows(conn, v2)[0]["detail"] == "mờ quá"


# ═════════ group 7 — the date-based ground has the SAME hole, and the same guard ═════════


def test_unapproved_ocr_version_does_not_date_supersede_the_live_one():
    """``apply_date_supersede`` (ADR-0054 / R-27) was the second door into the same
    hole: ``_PEER_SQL`` filtered the PEER's status but never the actor's, and the
    activity runs it right after ingest — i.e. while an OCR document still sits on
    ``ocr_review``. Measured before the fix: ``superseded_ids == [v1]`` and ``v1``
    went ``superseded`` with no live row left."""
    with kb_connection() as conn:
        v1 = _dated(conn, V1_DATED)
        assert _status(conn, v1) == "ready"
        v2 = _dated(conn, V2_DATED, provenance="ocr")
        assert _status(conn, v2) == "ocr_review"
        assert _status(conn, v1) == "ready"
        assert _live_rows(conn) == [v1]
        assert v1 in _retrieved_doc_ids(conn, "ngày phép")


def test_date_supersede_reports_why_it_skipped():
    """Not a silent no-op: the skip carries the bounded reason code
    ``REASON_NOT_LIVE`` so the job row / log says WHY nothing was ordered."""
    with kb_connection() as conn:
        _dated(conn, V1_DATED)
        v2 = int(_ingest(conn, V2_DATED, provenance="ocr")["document_id"])
        found = extract_doc_date(V2_DATED)
        supersede.store_doc_date(conn, v2, found)
        conn.commit()
        result = supersede.apply_date_supersede(conn, TENANT, v2)
        assert result["superseded_ids"] == []
        assert result["self_superseded"] is False
        assert result["conflict_ids"] == []
        assert result["skipped"] == [
            {"document_id": v2, "reason": supersede.REASON_NOT_LIVE}]


def test_date_supersede_still_orders_two_live_versions():
    """The guard must not break the ordinary date path: a ``ready`` actor still
    retires its earlier peer (``test_kb_supersede_dates`` covers this in depth; this
    pins it against MY clause)."""
    with kb_connection() as conn:
        v1 = _dated(conn, V1_DATED)
        v2 = _dated(conn, V2_DATED)
        assert _status(conn, v1) == "superseded"
        assert _status(conn, v2) == "ready"
        assert _live_rows(conn) == [v2]


def test_approving_ocr_text_orders_it_by_date_and_a_repeat_pass_is_a_no_op():
    """TD-0375, closed. This test used to pin the FALLBACK: approval ran only the
    explicit grounds, so the date ground stayed unresolved until some later pass
    re-ran it by hand. The approval IS that pass now — so the hand-made call must
    find nothing left to do, which is also the idempotence proof (no state left over,
    a retried ingest-side pass cannot retire a second row). Red when the cascade call
    in ``resolve_ocr_review`` is reverted: the first assertion drops to ``[]`` and
    the hand-made pass goes back to returning ``[v1]``."""
    with kb_connection() as conn:
        v1 = _dated(conn, V1_DATED)
        v2 = _dated(conn, V2_DATED, provenance="ocr")
        assert _live_rows(conn) == [v1]
        out = doc_ingest.resolve_ocr_review(conn, TENANT, v2, decision="ready")
        conn.commit()
        assert out["superseded_ids"] == [v1]
        assert _live_rows(conn) == [v2]
        assert supersede.apply_date_supersede(conn, TENANT, v2)["superseded_ids"] == []
        conn.commit()
        assert _live_rows(conn) == [v2]


# ═════════ group 8 — TD-0375: the DATE ground is run at approval too ═════════


def test_approval_date_supersedes_the_live_version_with_no_explicit_ground(client):
    """TD-0375 headline, through the real HTTP gate. The scan carries NO explicit
    ground (asserted), so only the in-document date can order it. Measured before the
    fix: approval retired nothing and the ``doc_code`` was left with TWO ``ready``
    rows, the stale version answering beside the new one."""
    with kb_connection() as conn:
        v1 = _dated(conn, V1_DATED)
        v2 = _dated(conn, V2_DATED, provenance="ocr")
        assert _status(conn, v2) == "ocr_review"
        assert _grounds(conn, v2) == (None, None, None)   # date is the ONLY ground
        assert _live_rows(conn) == [v1]

    resp = client.post(f"/kb/documents/{v2}/ocr-review",
                       json={"decision": "ready", "note": "đã đối chiếu ngày hiệu lực"},
                       headers=_hdr(ADMIN))
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["superseded_ids"] == [v1]
    assert payload["self_superseded"] is False
    assert payload["document"]["status"] == "ready"

    with kb_connection() as conn:
        assert _status(conn, v1) == "superseded"
        assert _live_rows(conn) == [v2]          # EXACTLY ONE live row per doc_code
        retrieved = _retrieved_doc_ids(conn, "ngày phép")
        assert v2 in retrieved
        assert v1 not in retrieved


def test_approval_merges_the_explicit_and_the_date_ground(client):
    """Both kinds of ground in one approval: ``supersedes_id`` points at a THIRD
    version while the date pass retires the live peer. ``superseded_ids`` is the
    merged, deduped set — a consumer must not have to call two endpoints to learn
    what stopped answering."""
    with kb_connection() as conn:
        old = int(_ingest(conn, V1, doc_code="QĐ-2026-367-x")["document_id"])
        v1 = _dated(conn, V1_DATED)
        v2 = _dated(conn, V2_DATED, provenance="ocr", supersedes_id=old)
        assert _live_rows(conn) == [v1]

    resp = client.post(f"/kb/documents/{v2}/ocr-review",
                       json={"decision": "ready"}, headers=_hdr(ADMIN))
    assert resp.status_code == 200, resp.text
    assert resp.json()["superseded_ids"] == sorted([old, v1])
    with kb_connection() as conn:
        assert _status(conn, old) == "superseded"
        assert _status(conn, v1) == "superseded"
        assert _live_rows(conn) == [v2]


def test_an_unorderable_pair_files_a_conflict_instead_of_guessing(client):
    """The ONE documented exception to "exactly one live row" (ADR-0054 property 2):
    with no extractable date on the incoming side the versions cannot be ordered, so
    BOTH stay ``ready`` and a ``kb_conflict`` is filed — the conflict gate then
    refuses to answer from either. Degrade-to-resolvable, not silent-wrong; pinned so
    a future "always leave one row" shortcut cannot quietly start guessing."""
    with kb_connection() as conn:
        v1 = _dated(conn, V1_DATED)
        v2 = int(_ingest(conn, V2, provenance="ocr")["document_id"])   # no date in V2
        assert _grounds(conn, v2) == (None, None, None)

    resp = client.post(f"/kb/documents/{v2}/ocr-review",
                       json={"decision": "ready"}, headers=_hdr(ADMIN))
    assert resp.status_code == 200, resp.text
    assert resp.json()["superseded_ids"] == []
    with kb_connection() as conn:
        assert sorted(_live_rows(conn)) == sorted([v1, v2])
        assert _open_conflicts(conn, v1, v2) == 1


# ═════════ group 9 — what leaves service takes its derived FAQ with it ═════════


def test_approval_retracts_the_faq_of_the_date_superseded_peer_only(client):
    """Gate condition 5: nothing derived from a document that is not live may be
    served. Retire and retraction are ONE unit (``apply_date_supersede_cascade``) —
    red when the retract loop is dropped, because a published FAQ would keep
    answering from a retired version through T1 after retrieval moved on. Scoped to
    what actually left service: the survivor's own FAQ stays published."""
    with kb_connection() as conn:
        v1 = _dated(conn, V1_DATED)
        faq_id = _faq(conn, v1)
        assert _faq_status(conn, faq_id) == "published"
        v2 = _dated(conn, V2_DATED, provenance="ocr")
        survivor_faq = _faq(conn, v2, question="Bản mới cho nghỉ mấy ngày?")

    resp = client.post(f"/kb/documents/{v2}/ocr-review",
                       json={"decision": "ready"}, headers=_hdr(ADMIN))
    assert resp.status_code == 200, resp.text

    with kb_connection() as conn:
        assert _status(conn, v1) == "superseded"
        assert _faq_status(conn, faq_id) == "retracted"
        assert (faq_store.get_faq(conn, TENANT, faq_id)["retract_reason"]
                == supersede_cascade.RETRACT_REASON)
        assert _faq_status(conn, survivor_faq) == "published"
        assert _live_rows(conn) == [v2]


# ═════════ group 10 — the approved version is itself the OLDER one ═════════


def test_approving_an_older_scan_retires_it_on_arrival(client):
    """Upload order is irrelevant (ADR-0054 property 1): a scan of the JANUARY
    version approved while the JUNE one is live is retired on arrival, the live
    version untouched, and the response says so (``self_superseded``) instead of
    reporting a ``ready`` the DB does not hold."""
    with kb_connection() as conn:
        new_live = _dated(conn, V2_DATED)
        old_scan = _dated(conn, V1_DATED, provenance="ocr")
        old_faq = _faq(conn, old_scan, question="Bản cũ cho nghỉ mấy ngày?")
        assert _live_rows(conn) == [new_live]

    resp = client.post(f"/kb/documents/{old_scan}/ocr-review",
                       json={"decision": "ready"}, headers=_hdr(ADMIN))
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["self_superseded"] is True
    assert payload["superseded_ids"] == []
    assert payload["document"]["status"] == "superseded"

    with kb_connection() as conn:
        assert _status(conn, old_scan) == "superseded"
        assert _status(conn, new_live) == "ready"
        assert _live_rows(conn) == [new_live]        # still exactly one live row
        # Its own derived rows go too: the self-retire branch of the cascade.
        assert _faq_status(conn, old_faq) == "retracted"
        assert old_scan not in _retrieved_doc_ids(conn, "ngày phép")


def test_the_writer_reports_the_status_the_row_actually_holds():
    """``resolve_ocr_review`` flips to ``ready`` and the date pass may immediately
    retire the row. Red when the status re-read is dropped: the writer returns a
    stale ``ready`` and the caller tells the admin their text is live when the newer
    version is."""
    with kb_connection() as conn:
        _dated(conn, V2_DATED)
        old_scan = _dated(conn, V1_DATED, provenance="ocr")
        out = doc_ingest.resolve_ocr_review(conn, TENANT, old_scan, decision="ready")
        conn.commit()
        assert out["self_superseded"] is True
        assert out["status"] == "superseded" == _status(conn, old_scan)


# ═════════ group 11 — rejecting runs no ground at all ═════════


def test_rejecting_a_scan_retires_nothing_and_retracts_nothing(client):
    """``archived`` must not touch the date ground either: rejected text replaces
    nothing, so the live version keeps answering and its FAQ stays published."""
    with kb_connection() as conn:
        v1 = _dated(conn, V1_DATED)
        faq_id = _faq(conn, v1)
        v2 = _dated(conn, V2_DATED, provenance="ocr")

    resp = client.post(f"/kb/documents/{v2}/ocr-review",
                       json={"decision": "archived", "note": "ảnh mờ, số sai"},
                       headers=_hdr(ADMIN))
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["superseded_ids"] == []
    assert payload["self_superseded"] is False
    assert payload["document"]["status"] == "archived"

    with kb_connection() as conn:
        assert _status(conn, v1) == "ready"
        assert _status(conn, v2) == "archived"
        assert _live_rows(conn) == [v1]
        assert _faq_status(conn, faq_id) == "published"
        assert _open_conflicts(conn, v1, v2) == 0


# ═════════ group 12 — the ordinary ingest path is unchanged (one shared chain) ═════════


def test_ingest_activity_still_orders_by_date_and_retracts_the_peer_faq():
    """The activity now calls the SAME helper as the review gate (DRY, §6.4) instead
    of its own copy of the loop. This runs the REAL activity step — extract → store →
    order → retract — and pins its contract: reported keys, the retire, and the
    retraction of the retired peer's derived FAQ."""
    with kb_connection() as conn:
        v1 = _dated(conn, V1_DATED)
        faq_id = _faq(conn, v1)
        v2 = int(_ingest(conn, V2_DATED)["document_id"])     # text layer ⇒ ready
        out = _activity_dates(conn, v2)
        assert out["doc_date"] == "2026-06-01"
        assert out["doc_date_kind"] == "effective"
        assert out["superseded_ids"] == [v1]
        assert out["self_superseded"] is False
        assert out["conflict_ids"] == []
        assert _status(conn, v1) == "superseded"
        assert _live_rows(conn) == [v2]
        assert _faq_status(conn, faq_id) == "retracted"


def test_ingest_activity_still_self_retires_an_older_upload_and_its_faq():
    """The other branch of the activity's chain (``self_superseded``): ingesting the
    older version last retires it on arrival and pulls its own derived FAQ."""
    with kb_connection() as conn:
        new_live = _dated(conn, V2_DATED)
        older = int(_ingest(conn, V1_DATED)["document_id"])
        faq_id = _faq(conn, older, question="Bản cũ nghỉ mấy ngày?")
        out = _activity_dates(conn, older)
        assert out["self_superseded"] is True
        assert out["superseded_ids"] == []
        assert _status(conn, older) == "superseded"
        assert _live_rows(conn) == [new_live]
        assert _faq_status(conn, faq_id) == "retracted"


def test_ingest_activity_still_files_a_conflict_for_an_unorderable_pair():
    """And the third branch: no date on one side ⇒ no retire, a ``kb_conflict`` row,
    both versions left alone."""
    with kb_connection() as conn:
        v1 = _dated(conn, V1_DATED)
        undated = int(_ingest(conn, V2)["document_id"])       # V2 carries no date
        out = _activity_dates(conn, undated)
        assert out["superseded_ids"] == []
        assert out["self_superseded"] is False
        assert len(out["conflict_ids"]) == 1
        assert _open_conflicts(conn, v1, undated) == 1
        assert sorted(_live_rows(conn)) == sorted([v1, undated])
