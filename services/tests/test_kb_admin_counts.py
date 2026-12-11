"""``GET /kb/worklist/counts`` — ONE keyed-by-tab-id badge map (R-27 (a), T-10).

Runs against the per-test PostgreSQL clone (the autouse PG isolation fixture rebinds
``app._store``), so every count below is a real ``count(*)`` on the migrated schema,
not a Python stub.

What R-27 (a) requires and this proves:

* ONE request returns ``{"counts": {tab_id: n}}`` for the whole tab strip — the FE
  renders ``counts[t.id]`` with no tab-name ``if``. So the KEYS here are the FE's own
  ``TABS`` ids (``faq`` / ``unanswered`` / ``feedback`` / ``documents`` / the new
  ``quarantine`` tab), and a tab with no signal is ABSENT (the FE shows no badge),
  never a wrong number;
* each badge counts the right "needs a human" signal and nothing else (a 👍 is not a
  feedback worklist item; a published FAQ is not pending);
* every count is tenant-scoped — one chain's admin never sees another chain's
  backlog;
* ``kb.admin`` only; a reader is refused.

Red-when-removed: drop the ``feedback = -1`` filter and the 👍 leaks into the badge;
drop the tenant predicate and the other chain's rows leak in; hardcode a tab-name
branch instead of the DATA registry and adding the ``quarantine`` key would need a
handler edit (caught by ``test_quarantine_tab_is_counted``).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api import routes_kb_worklist
from services.api._kb_db import kb_connection
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.knowledge import table_verify

#: finance.lead → authoring group ⇒ kb.admin (sees the worklist).
ADMIN = "finance.lead"
#: finance.approver → kb.read only ⇒ 403 on the admin surface.
READER = "finance.approver"
#: builder.longchau → kb.admin in the OTHER chain (isolation probe).
OTHER_ADMIN = "builder.longchau"
TENANT = "fptshop"
OTHER_TENANT = "long_chau"


@pytest.fixture(autouse=True)
def _mount_worklist_router():
    """Register the worklist sub-router on the shared app if the orchestrator's
    ``include_router`` line is not in yet, idempotently — so this file passes
    per-file (stage-2 exit gate) and keeps testing the REAL wiring afterwards."""
    paths = {getattr(r, "path", None) for r in app.router.routes}
    if "/kb/worklist/counts" not in paths:
        app.include_router(routes_kb_worklist.router)


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


# ── seed helpers (write through real store doors / raw INSERT, then commit) ───


def _seed_unanswered(tenant: str, question: str, *, resolved: bool = False) -> None:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_unanswered (tenant_id, question_redacted, reason) "
            "VALUES (%s, %s, %s)",
            (tenant, question, "no_answer"))
        if resolved:
            cur.execute(
                "UPDATE kb_unanswered SET resolved_at = NOW() "
                "WHERE tenant_id = %s AND question_redacted = %s",
                (tenant, question))
        conn.commit()


def _seed_feedback(tenant: str, *, value: int) -> None:
    """One rated assistant turn through the real store, then the vote."""
    from services.runtime.ai import kb_answer_store as store
    from services.runtime.ai import kb_feedback_store as feedback_store

    with kb_connection() as conn:
        conversation_id = store.create_conversation(conn, tenant, "someone",
                                                     title="q")
        store.insert_message(conn, tenant, conversation_id, role="user", content="q")
        message_id = store.insert_message(
            conn, tenant, conversation_id, role="assistant", content="a",
            verdict="answered", tier="T2_rag")
        feedback_store.set_feedback(conn, tenant, message_id, value=value)


def _seed_quarantined_table(tenant: str, table_key: str) -> int:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_table (tenant_id, table_key, title, source_hash, status, "
            "quarantine_reason) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (tenant, table_key, "Mức", "h", table_verify.STATUS_QUARANTINED,
             table_verify.REASON_DUPLICATE_RUN))
        table_id = int(cur.fetchone()["id"])
        conn.commit()
        return table_id


def _seed_published_table(tenant: str, table_key: str) -> None:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_table (tenant_id, table_key, title, source_hash, status) "
            "VALUES (%s, %s, %s, %s, %s)",
            (tenant, table_key, "Mức", "h", table_verify.STATUS_PUBLISHED))
        conn.commit()


# ── tests ─────────────────────────────────────────────────────────────────────


def test_requires_kb_admin(client):
    r = client.get("/kb/worklist/counts", headers=_hdr(READER))
    assert r.status_code == 403


def test_empty_worklist_returns_zero_counts_not_missing_keys(client):
    """A tab with a signal but no backlog reports 0 explicitly (so the FE can tell
    'nothing to do' from 'tab has no worklist')."""
    r = client.get("/kb/worklist/counts", headers=_hdr(ADMIN))
    assert r.status_code == 200
    counts = r.json()["counts"]
    # Every tab in the DATA registry is present, each a real integer.
    assert set(counts) == {"faq", "unanswered", "feedback", "documents", "quarantine"}
    assert all(isinstance(v, int) for v in counts.values())
    assert counts["unanswered"] == 0 and counts["feedback"] == 0


def test_unanswered_counts_only_open_backlog(client):
    _seed_unanswered(TENANT, "câu 1", resolved=False)
    _seed_unanswered(TENANT, "câu 2", resolved=False)
    _seed_unanswered(TENANT, "đã xử", resolved=True)
    counts = client.get("/kb/worklist/counts", headers=_hdr(ADMIN)).json()["counts"]
    assert counts["unanswered"] == 2


def test_feedback_counts_only_thumbs_down(client):
    _seed_feedback(TENANT, value=-1)
    _seed_feedback(TENANT, value=-1)
    _seed_feedback(TENANT, value=1)  # 👍 is not a worklist item
    counts = client.get("/kb/worklist/counts", headers=_hdr(ADMIN)).json()["counts"]
    assert counts["feedback"] == 2


def test_quarantine_tab_is_counted(client):
    """The new tab's badge comes out of the same keyed map — no FE/BE tab-name if."""
    _seed_quarantined_table(TENANT, "tbl_rate_a")
    _seed_quarantined_table(TENANT, "tbl_rate_b")
    _seed_published_table(TENANT, "tbl_rate_live")  # not a worklist item
    counts = client.get("/kb/worklist/counts", headers=_hdr(ADMIN)).json()["counts"]
    assert counts["quarantine"] == 2


def _park_at_ocr(document_id: int, *, lifecycle: str | None) -> None:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE kb_document SET status = 'ocr_review', lifecycle_status = %s "
                    "WHERE id = %s", (lifecycle, document_id))
        conn.commit()


def test_documents_badge_counts_what_the_ocr_filter_lists(client):
    """#3123: the badge is the "Chờ duyệt OCR" filter of the list it sits on. A
    pre-lifecycle document parked on the processing status alone has no OCR action
    for anyone — it is neither listed by that filter nor counted."""
    from services.tests import _kb_doc_fixtures as fx

    managed = fx.doc(tenant=TENANT, title="Bản quét chờ duyệt", doc_code="QĐ-OCR-1")
    legacy = fx.doc(tenant=TENANT, title="Bản quét trước vòng đời", doc_code="QĐ-OCR-2",
                    body=fx.BODY + " (bản cũ)")
    _park_at_ocr(managed, lifecycle="ocr_review")
    _park_at_ocr(legacy, lifecycle=None)

    counts = client.get("/kb/worklist/counts", headers=_hdr(ADMIN)).json()["counts"]
    listed = client.get("/kb/documents", params={"lifecycle_status": "ocr_review"},
                        headers=_hdr(ADMIN)).json()
    assert [d["id"] for d in listed["documents"]] == [managed]
    assert counts["documents"] == listed["total"] == 1


def test_counts_are_tenant_scoped(client):
    _seed_unanswered(TENANT, "của fptshop", resolved=False)
    _seed_unanswered(OTHER_TENANT, "của long chau", resolved=False)
    mine = client.get("/kb/worklist/counts", headers=_hdr(ADMIN)).json()["counts"]
    theirs = client.get("/kb/worklist/counts",
                        headers=_hdr(OTHER_ADMIN)).json()["counts"]
    assert mine["unanswered"] == 1
    assert theirs["unanswered"] == 1  # each sees only its own backlog


def test_one_broken_counter_does_not_blank_the_whole_strip(client, monkeypatch):
    """Degrade-to-resolvable (§0.4): a counter that raises is omitted, the rest still
    answer — a single broken signal must not blank every badge."""
    import services.api._kb_worklist_db as wl

    def _boom(conn, tenant_id):
        raise RuntimeError("counter exploded")

    monkeypatch.setitem(wl._TAB_SIGNALS, "faq", _boom)
    r = client.get("/kb/worklist/counts", headers=_hdr(ADMIN))
    assert r.status_code == 200
    counts = r.json()["counts"]
    assert "faq" not in counts            # the broken one is omitted
    assert "unanswered" in counts         # the rest still report
