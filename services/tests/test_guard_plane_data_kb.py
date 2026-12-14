"""compose scans each retrieved hit with its stamp, keeps chunk ids, and names the tag once."""

from __future__ import annotations

from services.runtime.knowledge import _hybrid_fuse as fuse
from services.runtime.knowledge import _hybrid_sql as sql


def test_retrieval_hit_carries_chunk_metadata():
    metadata = {"guard_scan": {"action": "allow", "category": "none"}}
    row = {
        "chunk_id": 7,
        "document_id": 3,
        "text": "Nghỉ 12 ngày",
        "section_path": "Mục 2",
        "page_from": 1,
        "doc_code": "HR-01",
        "title": "Nghỉ phép",
        "tenant_id": "t1",
        "effective_from": None,
        "effective_to": None,
        "metadata": metadata,
    }
    hit = fuse._row_to_hit(row)
    assert hit["metadata"] == metadata
    assert "c.metadata" in sql._SELECT_COLS
