"""FRT (HO) parent knowledge base — the RETRIEVAL half (kb-v2-port T-6, R-4/R-19).

Ported from v2 ``test_kb_frt_parent.py`` (ADR-0067 / spec ``kb-frt-parent-tenant``):
the tests of :mod:`knowledge.tenant_scope` and of every read it widens that T-6 owns —
hybrid retrieval (both legs, the lexical-support probe, the applicability join), the
answer-cache ACL re-check (the second reader of the shared ``kb_acl_predicates``
fragment) and the visible ``kb_scope`` list — plus D-2 precedence before the cut.
The fact-store / supersede / ingest-conflict half of that v2 file belongs to the
modules T-12 ports (``fact_store``, ``supersede``, ``supersede_cascade``).

A user of FPTShop reads ``fptshop + frt``; Long Châu reads ``long_chau + frt``; the
two subsidiaries never see each other; ``frt`` reads only itself. PG fidelity lane
(``pg_conn``) with the mock embedding backend, so the cases are carried by the
lexical leg (and, where "vector rank 1" matters, by pinning the query vector).

Each test is RED when its guard is removed: widen a read without the tenant predicate
⇒ the isolation tests see a sibling; revert a read predicate to ``= %(tenant)s`` ⇒ its
"child sees parent" test loses the row; move the D-2 drop after the ``top_n`` cut ⇒
``…before_the_top_n_cut`` fails; hardcode the parent ⇒ ``…data_not_code`` fails.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import answer_cache_acl, kb_scope
from services.runtime.knowledge import tenant_scope
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.runtime.knowledge.retrieve import KnowledgeRetriever

CHILD = "fptshop"
SIBLING = "long_chau"
PARENT = "frt"
COLL = "policy"

#: Query + bodies share ≥ half their lexemes, so the lexical leg returns them under
#: ``MIN_SHOULD_MATCH`` without depending on the (noise) embedding backend.
QUERY = "phụ cấp xăng xe"
BODY = "Phụ cấp xăng xe hàng tháng được chi trả cùng kỳ lương."


# ── fixtures ────────────────────────────────────────────────────────────────


def _scope(conn, tenant: str, label: str) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id", (tenant, None, label))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, tenant: str, body: str, *, title: str, doc_code: str | None = None) -> int:
    result = KnowledgeIngestor(conn, tenant).ingest_document(
        collection_name=COLL, markdown=f"# {title}\n\n{body}\n", title=title,
        doc_code=doc_code, scope_ids=[_scope(conn, tenant, f"{tenant}·all")],
        audience=[{"kind": "all"}],
    )
    conn.commit()
    return int(result["document_id"])


def _chunks_of(conn, document_id: int) -> list[int]:
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM kb_chunk WHERE document_id = %s ORDER BY id",
                    (document_id,))
        return [int(r["id"]) for r in cur.fetchall()]


def _search(conn, tenant: str, query: str = QUERY, **kwargs) -> list[dict]:
    return KnowledgeRetriever(conn, tenant).search(query, groups=[], roles=[], **kwargs)


def _hit_chunks(hits: list[dict]) -> list[int]:
    return [h["chunk_id"] for h in hits]


# ── R-1 / R-2: the relationship is DATA ─────────────────────────────────────


def test_seeded_parent_is_frt_for_both_subsidiaries(pg_conn):
    assert tenant_scope.visible_tenants(pg_conn, CHILD) == [CHILD, PARENT]
    assert tenant_scope.visible_tenants(pg_conn, SIBLING) == [SIBLING, PARENT]
    # One-way: the holding company does NOT read its subsidiaries.
    assert tenant_scope.visible_tenants(pg_conn, PARENT) == [PARENT]
    assert tenant_scope.child_tenants(pg_conn, PARENT) == [CHILD, SIBLING]


def test_parent_is_data_not_code(pg_conn):
    """Clearing the ROW must remove the parent — a hardcoded map would not notice.

    This is the R-1/R-2 proof: the only thing that changed is one column value, and
    the behaviour of a read path follows it in both directions.
    """
    parent_doc = _ingest(pg_conn, PARENT, BODY, title="Phụ cấp xăng xe (HO)")
    parent_chunk = _chunks_of(pg_conn, parent_doc)[0]
    assert parent_chunk in _hit_chunks(_search(pg_conn, CHILD))

    with pg_conn.cursor() as cur:
        cur.execute("UPDATE tenants SET parent_slug = NULL WHERE slug = %s", (CHILD,))
    pg_conn.commit()
    assert tenant_scope.visible_tenants(pg_conn, CHILD) == [CHILD]
    assert parent_chunk not in _hit_chunks(_search(pg_conn, CHILD))

    with pg_conn.cursor() as cur:
        cur.execute("UPDATE tenants SET parent_slug = %s WHERE slug = %s", (PARENT, CHILD))
    pg_conn.commit()
    assert parent_chunk in _hit_chunks(_search(pg_conn, CHILD))


def test_migration_is_idempotent_and_keeps_an_admin_reparent(pg_conn):
    from services.runtime.migrations import tenants as tenants_migration

    with pg_conn.cursor() as cur:  # an admin deliberately re-parents a tenant
        cur.execute("UPDATE tenants SET parent_slug = %s WHERE slug = %s", (SIBLING, CHILD))
    pg_conn.commit()
    for _ in range(2):  # §5.3: applying twice must not error and must not clobber
        tenants_migration.apply_postgres(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT slug, parent_slug FROM tenants ORDER BY slug")
        parents = {r["slug"]: r["parent_slug"] for r in cur.fetchall()}
    assert parents[CHILD] == SIBLING, "the seed must not overwrite an admin's choice"
    assert parents[SIBLING] == PARENT and parents[PARENT] is None


# ── R-8: every failure mode narrows ─────────────────────────────────────────


def test_empty_tenant_raises(pg_conn):
    with pytest.raises(ValueError):
        tenant_scope.visible_tenants(pg_conn, "")
    with pytest.raises(ValueError):
        tenant_scope.child_tenants(pg_conn, "")


def test_unknown_tenant_degrades_to_itself(pg_conn):
    assert tenant_scope.visible_tenants(pg_conn, "no_such_tenant") == ["no_such_tenant"]


def test_inactive_parent_is_dropped(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE tenants SET status = 'inactive' WHERE slug = %s", (PARENT,))
    pg_conn.commit()
    assert tenant_scope.visible_tenants(pg_conn, CHILD) == [CHILD]


def test_a_misconfigured_parent_cycle_terminates_without_duplicates(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE tenants SET parent_slug = %s WHERE slug = %s", (CHILD, PARENT))
    pg_conn.commit()
    visible = tenant_scope.visible_tenants(pg_conn, CHILD)
    assert visible == [CHILD, PARENT]
    assert len(visible) == len(set(visible))


def test_a_missing_parent_column_degrades_instead_of_breaking_the_read(pg_conn):
    """A cluster mid-migration must answer from its own tenant, not fail the turn.

    Also pins the SAVEPOINT: the caller's transaction stays usable afterwards.
    """
    with pg_conn.cursor() as cur:
        cur.execute("ALTER TABLE tenants DROP COLUMN parent_slug CASCADE")
    assert tenant_scope.visible_tenants(pg_conn, CHILD) == [CHILD]
    with pg_conn.cursor() as cur:  # transaction not aborted
        cur.execute("SELECT 1 AS ok")
        assert cur.fetchone()["ok"] == 1
    pg_conn.rollback()


# ── R-3 / R-5: reads widen to the parent, never sideways ────────────────────


def test_child_sees_parent_chunks_and_never_the_siblings(pg_conn):
    own = _chunks_of(pg_conn, _ingest(pg_conn, CHILD, BODY, title="Phụ cấp (FS)"))[0]
    parent = _chunks_of(pg_conn, _ingest(pg_conn, PARENT, BODY, title="Phụ cấp (HO)"))[0]
    sibling = _chunks_of(pg_conn, _ingest(pg_conn, SIBLING, BODY, title="Phụ cấp (LC)"))[0]

    child_hits = _hit_chunks(_search(pg_conn, CHILD, top_n=10))
    assert own in child_hits and parent in child_hits
    assert sibling not in child_hits

    sibling_hits = _hit_chunks(_search(pg_conn, SIBLING, top_n=10))
    assert sibling in sibling_hits and parent in sibling_hits
    assert own not in sibling_hits

    parent_hits = _hit_chunks(_search(pg_conn, PARENT, top_n=10))
    assert parent_hits == [parent], "the holding company reads only its own KB"


def test_a_parent_hit_carries_its_own_applicability_scope(pg_conn):
    """``_SCOPE_SQL`` must widen too: a parent document's ``kb_applicability`` rows
    live under the PARENT's tenant, and an unlabelled candidate is read downstream
    as "no visible scope" ⇒ ``no_evidence``."""
    parent_doc = _ingest(pg_conn, PARENT, BODY, title="Phụ cấp (HO)")
    parent_chunk = _chunks_of(pg_conn, parent_doc)[0]
    parent_scope = _scope(pg_conn, PARENT, f"{PARENT}·all")
    hit = next(h for h in _search(pg_conn, CHILD, top_n=10)
               if h["chunk_id"] == parent_chunk)
    assert hit["scope_ids"] == [parent_scope]
    assert hit["tenant_id"] == PARENT


def test_child_sees_parent_scope_options_and_never_the_siblings(pg_conn):
    own = _scope(pg_conn, CHILD, "FS·all")
    parent = _scope(pg_conn, PARENT, "HO·all")
    sibling = _scope(pg_conn, SIBLING, "LC·all")
    visible = {s.id for s in kb_scope.list_visible_scopes(pg_conn, CHILD)}
    assert {own, parent} <= visible
    assert sibling not in visible
    assert own not in {s.id for s in kb_scope.list_visible_scopes(pg_conn, SIBLING)}
    assert {s.id for s in kb_scope.list_visible_scopes(pg_conn, PARENT)} & {own, sibling} == set()


def test_cache_acl_accepts_a_parent_chunk_and_rejects_a_sibling_one(pg_conn):
    own = _chunks_of(pg_conn, _ingest(pg_conn, CHILD, BODY, title="Phụ cấp (FS)"))[0]
    parent = _chunks_of(pg_conn, _ingest(pg_conn, PARENT, BODY, title="Phụ cấp (HO)"))[0]
    sibling = _chunks_of(pg_conn, _ingest(pg_conn, SIBLING, BODY, title="Phụ cấp (LC)"))[0]

    visible = answer_cache_acl.acl_visible_chunk_ids(
        pg_conn, tenant_id=CHILD, chunk_ids=[own, parent, sibling],
        groups=[], roles=[], scope_id=None)
    assert visible == {own, parent}, "a cached answer may cite the parent, never a sibling"

    assert answer_cache_acl.acl_visible_chunk_ids(
        pg_conn, tenant_id=PARENT, chunk_ids=[own, parent, sibling],
        groups=[], roles=[], scope_id=None) == {parent}


def test_the_lexical_support_probe_cannot_reach_a_sibling(pg_conn):
    """The probe splices hybrid's ``filters`` verbatim, so it inherits the tenant
    set — it must confirm support for a parent chunk and never for a sibling's."""
    parent = _chunks_of(pg_conn, _ingest(pg_conn, PARENT, BODY, title="Phụ cấp (HO)"))[0]
    sibling = _chunks_of(pg_conn, _ingest(pg_conn, SIBLING, BODY, title="Phụ cấp (LC)"))[0]
    supported = {h["chunk_id"] for h in _search(pg_conn, CHILD, top_n=10)
                 if h.get("fts_rank") is not None}
    assert parent in supported
    assert sibling not in supported


# ── R-6: D-2 precedence at read time ───────────────────────────────────────


def test_the_childs_own_version_wins_the_same_doc_code(pg_conn):
    own_doc = _ingest(pg_conn, CHILD, BODY, title="Phụ cấp (FS)", doc_code="QĐ-2026-015")
    parent_doc = _ingest(pg_conn, PARENT, BODY, title="Phụ cấp (HO)", doc_code="QĐ-2026-015")
    own, parent = _chunks_of(pg_conn, own_doc)[0], _chunks_of(pg_conn, parent_doc)[0]

    hits = _hit_chunks(_search(pg_conn, CHILD, top_n=10))
    assert own in hits
    assert parent not in hits, "the subsidiary's own version of a doc_code wins (D-2)"
    # The parent's copy is still live and still answers for a tenant that has no
    # version of its own.
    assert parent in _hit_chunks(_search(pg_conn, SIBLING, top_n=10))


def test_a_different_doc_code_is_never_suppressed(pg_conn):
    own = _chunks_of(pg_conn, _ingest(pg_conn, CHILD, BODY, title="Phụ cấp (FS)",
                                      doc_code="QĐ-2026-015"))[0]
    parent = _chunks_of(pg_conn, _ingest(pg_conn, PARENT, BODY, title="Phụ cấp (HO)",
                                         doc_code="QĐ-2026-099"))[0]
    hits = _hit_chunks(_search(pg_conn, CHILD, top_n=10))
    assert {own, parent} <= set(hits)


def test_a_missing_doc_code_is_never_suppressed(pg_conn):
    """"Same topic" is never inferred: with no ``doc_code`` there is no identity
    key, and guessing one would delete correct evidence from the turn."""
    own = _chunks_of(pg_conn, _ingest(pg_conn, CHILD, BODY, title="Phụ cấp (FS)"))[0]
    parent = _chunks_of(pg_conn, _ingest(pg_conn, PARENT, BODY, title="Phụ cấp (HO)"))[0]
    hits = _hit_chunks(_search(pg_conn, CHILD, top_n=10))
    assert {own, parent} <= set(hits)


def test_the_parent_is_dropped_before_the_top_n_cut(pg_conn):
    """A parent passage must not occupy a slot the surviving child passage needed.

    The parent's body repeats every query term, so its ``ts_rank_cd`` cover density
    puts it first in the lexical leg, and the query vector is pinned to the parent's
    own embedding so it is vector rank 1 too. With ``top_n=1``, dropping AFTER the
    cut would return the parent (or nothing); dropping before it returns the child.
    """
    dense = ("Phụ cấp xăng xe: phụ cấp xăng xe theo tháng, phụ cấp xăng xe theo "
             "quý, phụ cấp xăng xe theo năm.")
    own_doc = _ingest(pg_conn, CHILD, BODY, title="Phụ cấp (FS)", doc_code="QĐ-2026-015")
    parent_doc = _ingest(pg_conn, PARENT, dense, title="Phụ cấp (HO)", doc_code="QĐ-2026-015")
    own, parent = _chunks_of(pg_conn, own_doc)[0], _chunks_of(pg_conn, parent_doc)[0]

    with pg_conn.cursor() as cur:
        cur.execute("SELECT embedding FROM kb_chunk WHERE id = %s", (parent,))
        raw = cur.fetchone()["embedding"]
    vector = ([float(x) for x in raw.strip("[]").split(",")]
              if isinstance(raw, str) else list(raw))

    import services.runtime.knowledge.retrieve as retrieve_mod

    original = retrieve_mod._embed_text
    retrieve_mod._embed_text = lambda *a, **k: vector
    try:
        hits = _hit_chunks(_search(pg_conn, CHILD, top_n=1))
    finally:
        retrieve_mod._embed_text = original
    assert hits == [own], f"expected the child's chunk to keep the only slot, got {hits}"
    assert parent not in hits
