"""Chunk metadata rides the hits chat reads, and never leaves through the tool."""

from __future__ import annotations

import pytest

T1 = "fptshop"
COLL = "policy"
METADATA = {"nguồn": "qa"}

DOC = """Quyết định số QĐ-2026-015 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên được nghỉ 12 ngày phép mỗi năm.
"""


def _scope(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, NULL, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (T1, f"{T1}·all"),
        )
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, *, metadata: dict | None = None) -> dict:
    from services.runtime.knowledge.ingest import KnowledgeIngestor

    return KnowledgeIngestor(conn, T1).ingest_document(
        collection_name=COLL, markdown=DOC, title="Quy định nghỉ phép",
        scope_ids=[_scope(conn)], audience=[{"kind": "all"}], metadata=metadata,
    )


# ── F3: the tool surface drops metadata; the direct Python call keeps it ─────

def test_tool_hits_carry_no_metadata(pg_conn):
    from services.runtime.tools.builtin_tools import register_builtin_tools
    from services.runtime.tools.registry import ToolRegistry
    from services.runtime.knowledge.search_tool import KbPrincipal

    _ingest(pg_conn, metadata=METADATA)
    reg = ToolRegistry()
    register_builtin_tools(reg)
    desc = reg.lookup("knowledge.search")
    assert desc is not None and desc.handler is not None
    hits = desc.handler(
        principal=KbPrincipal(tenant_id=T1), conn=pg_conn, query="nghỉ phép hằng năm")
    assert hits, "no hits — the drop would pass vacuously"
    assert all("metadata" not in hit for hit in hits)


def test_direct_search_call_still_carries_metadata(pg_conn):
    """Chat reads hits through kb_answer_stages.retrieve → this same call, so the
    stamp must survive HERE even once the tool surface stops publishing it."""
    from services.runtime.knowledge.search_tool import KbPrincipal, knowledge_search

    _ingest(pg_conn, metadata=METADATA)
    hits = knowledge_search(
        principal=KbPrincipal(tenant_id=T1), conn=pg_conn, query="nghỉ phép hằng năm")
    assert hits, "no hits — the carry would pass vacuously"
    assert all(hit.get("metadata") == METADATA for hit in hits)


# ── F4: pinned and closure hits carry the chunk metadata ─────────────────────

_PINNED_ROW = {
    "chunk_id": 7, "document_id": 3, "text": "Nghỉ 12 ngày", "section_path": "Điều 5",
    "section_id": 11, "page_from": 1, "doc_code": "QĐ-2026-015", "title": "Quy định nghỉ phép",
    "tenant_id": T1, "effective_from": None, "effective_to": None,
    "scope_ids": [1], "metadata": METADATA,
}


class _OneRowConn:
    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> bool:
        return False

    def execute(self, sql, params=None) -> None:
        pass

    def fetchall(self):
        return [dict(_PINNED_ROW)]


@pytest.mark.parametrize("provenance", [{"faq_pinned": 9}, {"section_sibling": 5}])
def test_pinned_and_closure_hits_carry_metadata(monkeypatch, provenance):
    from services.runtime.ai import kb_faq_evidence
    from services.runtime.knowledge import tenant_scope

    monkeypatch.setattr(tenant_scope, "visible_tenants",
                        lambda conn, tenant_id: [tenant_id])
    [hit] = kb_faq_evidence.section_hits(
        _OneRowConn(), T1, section_id=11, document_id=3, limit=1, score=0.5,
        provenance=provenance)
    assert hit["metadata"] == METADATA


def test_pinned_sql_selects_chunk_metadata():
    from services.runtime.ai import kb_faq_evidence

    assert "ch.metadata" in kb_faq_evidence._PINNED_SQL
