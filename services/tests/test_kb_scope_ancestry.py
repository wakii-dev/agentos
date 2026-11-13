"""TD-0263 option A (B 2026-10-28): a KNOWN scope retrieves ``{chosen} ∪ {ancestors}``.

Ancestors = the scope's own tree chain (BU → its tenant's whole-company row, R-3 /
``kb_scope.parent_id``) plus the visible FRT-wide row(s) (``tenant_id IS NULL``, no
business unit), which apply to every employee but are tree roots. NOT precedence: no
scope is elected by depth, a sibling unit or another tenant is never added.

1. Tenant × BU matrix (synthetic catalogue, pure): for every asker scope, exactly
   which document scopes enter the pool.
2. The cascade on real PostgreSQL: an employee who chose their unit gets the FRT-wide
   document (RED when the FRT-wide extension is reverted: ``no_evidence`` abstain).
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_answer
from services.runtime.ai import kb_scope as ks
from services.runtime.ai import kb_topic_closure as closure
from services.tests.test_kb_answer_cascade import (  # noqa: F401 - autouse fixtures
    ScriptedLLM, _chunk_with, _conversation, _done, _ingest, _no_ambient_mock,
    _no_rewrite, _scope, _turn,
)

# ── 1. tenant × BU matrix ─────────────────────────────────────────────────────

FRT = ks.ScopeRow(1, None, None, "FRT · Toàn tập đoàn")
FS_ALL = ks.ScopeRow(10, "fptshop", None, "FPTShop")
FS_A = ks.ScopeRow(11, "fptshop", "alpha", "FPTShop · Khối Alpha", parent_id=10)
FS_B = ks.ScopeRow(12, "fptshop", "beta", "FPTShop · Khối Beta", parent_id=10)
#: What ``list_visible_scopes(conn, "fptshop")`` returns: own tenant + FRT-wide.
FS_VISIBLE = [FRT, FS_ALL, FS_A, FS_B]
LC_ALL = ks.ScopeRow(20, "long_chau", None, "Long Châu")
LC_D = ks.ScopeRow(21, "long_chau", "delta", "Long Châu · Khối Delta", parent_id=20)
LC_VISIBLE = [FRT, LC_ALL, LC_D]


def _pool(own: ks.ScopeRow, visible) -> list[int] | None:
    return closure.retrieval_scope_ids(None, ks.RequestedScope(scope=own), visible=visible)


@pytest.mark.parametrize(("own", "visible", "expected"), [
    (FS_A, FS_VISIBLE, [FS_A.id, FS_ALL.id, FRT.id]),     # BU → tenant → FRT
    (FS_B, FS_VISIBLE, [FS_B.id, FS_ALL.id, FRT.id]),
    (FS_ALL, FS_VISIBLE, [FS_ALL.id, FRT.id]),            # whole tenant → FRT
    (FRT, FS_VISIBLE, [FRT.id]),                          # FRT chosen: nothing above
    (LC_D, LC_VISIBLE, [LC_D.id, LC_ALL.id, FRT.id]),
])
def test_a_known_scope_retrieves_itself_and_its_ancestors_only(own, visible, expected):
    pool = _pool(own, visible)
    assert pool == expected
    siblings = {s.id for s in visible if s.id not in expected}
    assert not siblings & set(pool)      # a sibling unit never enters the pool


def test_an_open_scope_keeps_no_filter():
    assert closure.retrieval_scope_ids(None, ks.RequestedScope(), visible=FS_VISIBLE) is None


def test_an_invisible_parent_ends_the_chain_but_frt_wide_still_applies():
    """The tree walk stops at a parent the asker cannot see; FRT-wide rows are in the
    visible catalogue by construction (``_VISIBLE_SQL``), so they still apply."""
    orphan = ks.ScopeRow(13, "fptshop", "gamma", "FPTShop · Khối Gamma", parent_id=99)
    assert _pool(orphan, [FRT, orphan]) == [orphan.id, FRT.id]


def test_no_catalogue_keeps_the_single_scope_filter():
    assert _pool(FS_A, []) == [FS_A.id]


def test_frt_wide_rows_are_the_null_tenant_whole_company_rows_only():
    assert closure.frt_wide_scope_ids([FRT, FS_ALL, FS_A]) == [FRT.id]


# ── 2. the cascade on real PostgreSQL ────────────────────────────────────────

TENANT = "long_chau"
GROUP_DOC = """Quy định QĐ-2026-901 phụ cấp toàn tập đoàn.

Điều 3. Phụ cấp gửi xe
Nhân viên được phụ cấp gửi xe 150.000 đồng mỗi tháng.
"""


def test_a_unit_employee_gets_the_frt_wide_document(pg_conn, monkeypatch):
    frt = _scope(pg_conn, None, None, label="FRT · Toàn tập đoàn")
    whole = _scope(pg_conn, TENANT, None, label="Long Châu")
    unit = _scope(pg_conn, TENANT, "vaccine", label="Long Châu · Vaccine",
                  aliases=["vaccine"])
    with pg_conn.cursor() as cur:  # the production 2-level tree edge (kb_entity_layer)
        cur.execute("UPDATE kb_scope SET parent_id = %s WHERE id = %s", (whole, unit))
    pg_conn.commit()
    doc = _ingest(pg_conn, TENANT, GROUP_DOC, title="Phụ cấp tập đoàn", scope_ids=[frt])
    chunk = _chunk_with(pg_conn, doc["document_id"], "150.000")
    ScriptedLLM([f"Phụ cấp gửi xe là 150.000 đồng mỗi tháng [c:{chunk}]."]).install(
        monkeypatch)

    data = _done(_turn(pg_conn, "phụ cấp gửi xe mỗi tháng bao nhiêu",
                       conversation_id=_conversation(pg_conn), scope_id=unit))
    assert data["verdict"] == kb_answer.VERDICT_ANSWERED, data
    assert data["scope"]["id"] == unit          # answered AT the chosen unit (no election)
    assert {c["document_id"] for c in data["citations"]} == {doc["document_id"]}
