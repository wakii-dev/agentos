"""A document without applicability is skipped by the re-ingest apply (kb-harness-hardening, stage 3).

Measured on kind: `reembed --rechunk --apply` parked a legacy `ready` document with no
`kb_applicability` row on `processing`, then the production activity refused it
(no scope ⇒ never `ready`, ADR-0054 §1) and the whole run aborted — the row stayed
stranded. The plan flags it and the apply loop never touches it.
"""
from __future__ import annotations

from services.runtime.knowledge import kb_reingest
from services.tests.test_kb_doc_quality import TENANT, _seed_document


def test_document_without_scope_is_skipped_by_apply(pg_conn, monkeypatch) -> None:
    from services.runtime.activities import _s3
    from services.tests.test_kb_doc_quality import _workbook

    monkeypatch.setattr(_s3, "download_bytes_from_s3", lambda key: _workbook())
    document_id = _seed_document(pg_conn, "nội dung", status="ready",
                                 object_key=f"kb/{TENANT}/khong-scope.xlsx",
                                 title="khong-scope.xlsx")
    pg_conn.commit()
    row = next(r for r in kb_reingest.select_documents(pg_conn, tenant_id=TENANT,
                                                       formats=("excel",))
               if int(r["id"]) == document_id)

    plan = kb_reingest.plan_for(pg_conn, row)

    assert plan["no_scope"] is True
    report = kb_reingest.reingest(pg_conn, tenant_id=TENANT, formats=("excel",),
                                  dry_run=False, store=object())
    assert report["applied"] == [], "a scope-less document is never re-ingested"
    assert [int(p["document_id"]) for p in report["no_scope"]] == [document_id]
    with pg_conn.cursor() as cur:
        cur.execute("SELECT status FROM kb_document WHERE id = %s", (document_id,))
        assert cur.fetchone()["status"] == "ready", "the row must not be parked"
