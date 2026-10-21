"""kb-v2-port AD-S2-1: seeded FAQ reach T1 only through the R-12 approval chain.

The pack seeder must not write ``published`` itself. It walks every active stage
through ``faq_approval`` as a journalled ``seed:`` approver. These tests are red when:
- the seeder sets the status directly (no per-stage journal, and a ``published``
  write that does not come from the approval engine);
- the seed approver is not marked as ``seed:``;
- a stage the seed may not pass is silently skipped.
"""
from __future__ import annotations

import inspect

import pytest

from services.runtime.knowledge import (
    approval_seed, faq_approval, faq_store, kb_pack,
)
from services.runtime.knowledge.approval_chain import (
    ChainRoleError, category_of_document, resolve_chain,
)

TENANT = "fptshop"
SEED_ACTOR = "seed:seed_kb_pack"


@pytest.fixture(scope="module")
def pack() -> kb_pack.KbPack:
    return kb_pack.load_pack(kb_pack.PACK_DIR / "hr-leave-2026.json")


def _faq_rows(conn, document_id: int) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT id, status FROM kb_faq WHERE tenant_id = %s "
                    "AND source_document_id = %s ORDER BY id", (TENANT, document_id))
        return [dict(r) for r in cur.fetchall()]


def _journal(conn, faq_id: int) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT decision, actor, actor_role, approval_stage_id FROM kb_gate_log "
                    "WHERE tenant_id = %s AND subject_kind = 'faq' AND subject_id = %s "
                    "ORDER BY id", (TENANT, faq_id))
        return [dict(r) for r in cur.fetchall()]


def test_every_seeded_faq_walks_every_stage_as_a_journalled_seed_approver(pg_conn, pack):
    report = kb_pack.seed_kb_pack(pg_conn, pack, tenant_id=TENANT)
    document_id = report["documents"][0]["document_id"]
    chain = resolve_chain(pg_conn, TENANT, category_id=category_of_document(
        pg_conn, document_id)).require()
    assert chain, "the shared seed chain must govern the demo tenant"

    rows = _faq_rows(pg_conn, document_id)
    assert rows and all(r["status"] == faq_store.STATUS_PUBLISHED for r in rows)
    for row in rows:
        seeded = [e for e in _journal(pg_conn, row["id"]) if e["actor"] == SEED_ACTOR]
        assert [e["approval_stage_id"] for e in seeded] == [s.id for s in chain]
        assert [e["actor_role"] for e in seeded] == [s.role for s in chain]
        assert seeded[-1]["decision"] == "published"


def test_published_is_written_only_by_the_approval_engine(pg_conn, pack, monkeypatch):
    """Red if the seeder (or anything but ``faq_approval``) writes ``published``."""
    writers: list[str] = []
    original = faq_store.update_faq

    def spy(conn, tenant_id, faq_id, **fields):
        if fields.get("status") == faq_store.STATUS_PUBLISHED:
            caller = inspect.stack()[1].frame.f_globals.get("__name__", "")
            writers.append(caller)
        return original(conn, tenant_id, faq_id, **fields)

    monkeypatch.setattr(faq_store, "update_faq", spy)
    calls: list[str] = []
    for name in ("approve", "approve_document"):
        real = getattr(faq_approval, name)
        monkeypatch.setattr(faq_approval, name,
                            lambda *a, _r=real, _n=name, **k: (calls.append(_n), _r(*a, **k))[1])

    report = kb_pack.seed_kb_pack(pg_conn, pack, tenant_id=TENANT)
    assert report["documents"][0]["published_faq"] >= 1
    assert calls, "the release must go through faq_approval"
    assert writers and set(writers) == {faq_approval.__name__}, writers


def test_the_seed_approver_spelling_is_marked():
    assert approval_seed.seed_actor("seed_kb_pack") == SEED_ACTOR
    assert approval_seed.seed_actor(SEED_ACTOR) == SEED_ACTOR


def test_a_stage_the_seed_may_not_pass_fails_loud_and_leaves_candidates(pg_conn, pack):
    """SoD ``no_prev_actor`` on the chain: one seed actor cannot pass two steps. The
    seeder raises and never weakens the configuration; the FAQ stay ``candidate``."""
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_approval_stage SET sod_mode = 'no_prev_actor' "
                    "WHERE status = 'active'")
    pg_conn.commit()

    with pytest.raises(ChainRoleError):
        kb_pack.seed_kb_pack(pg_conn, pack, tenant_id=TENANT)
    pg_conn.rollback()

    with pg_conn.cursor() as cur:
        cur.execute("SELECT status FROM kb_faq WHERE tenant_id = %s", (TENANT,))
        statuses = {r["status"] for r in cur.fetchall()}
    assert statuses == {faq_store.STATUS_CANDIDATE}
