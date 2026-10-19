"""ETL: a self-reference that points FORWARD in the stream (real v2 data: a document
that supersedes a higher id) is parked and written after the entity, not rejected."""
from __future__ import annotations

from types import SimpleNamespace

from services.runtime.etl_v2 import engine


class _Conn:
    def __init__(self, present=()):
        self.present, self.updates = set(present), []

    def execute(self, sql, params):
        if sql.startswith("SELECT"):
            return [(v,) for v in params[0] if v in self.present]
        self.updates.append(params)
        return None


SPEC = SimpleNamespace(dst_table="kb_document", key=("id",))
REFS = {"supersedes_id": ("kb_document", "id"), "collection_id": ("kb_collection", "id")}


def test_forward_reference_is_deferred_then_applied():
    rows = [{"id": 5, "supersedes_id": 9, "collection_id": 1}, {"id": 9, "supersedes_id": None, "collection_id": 1}]
    seen, deferred, conn = set(), [], _Conn()
    engine._defer_forward_self_refs(SPEC, conn, REFS, rows, seen, deferred)
    assert rows[0]["supersedes_id"] is None          # written NULL first, FK cannot fire
    assert deferred == [({"id": 5}, "supersedes_id", 9)]
    engine._apply_deferred(SPEC, conn, deferred)
    assert conn.updates == [(9, 5)]


def test_backward_or_already_present_reference_is_written_directly():
    rows = [{"id": 9, "supersedes_id": 5, "collection_id": 1}]
    seen, deferred = {5}, []
    engine._defer_forward_self_refs(SPEC, _Conn(), REFS, rows, seen, deferred)
    assert rows[0]["supersedes_id"] == 5 and deferred == []
    rows = [{"id": 9, "supersedes_id": 7, "collection_id": 1}]
    engine._defer_forward_self_refs(SPEC, _Conn(present={7}), REFS, rows, set(), deferred)
    assert rows[0]["supersedes_id"] == 7 and deferred == []
