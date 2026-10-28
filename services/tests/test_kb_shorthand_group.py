"""T-5 / R-23 — synonyms as an UNDIRECTED GROUP (ADR-0072).

Runs on the per-test PostgreSQL clone (the dictionary rows and the ``group_id``
build are real). The clone is the migrated template, which does NOT yet register
``kb_shorthand_group`` in ``migrations/__init__`` (the orchestrator wires it), so
every test here APPLIES the migration module directly — exactly the shape the task
prescribes, and the same pattern ``test_kb_quality_wave2_schema`` uses.

Red-when-removed map (each class fails if its half of R-23 is reverted):

* ``TestMigration`` — the column + per-tenant connected components. Revert the
  union-find build and ``…groups_transitively`` / ``…per_tenant`` go red; make the
  build non-idempotent and ``…apply_twice_changes_nothing`` fails.
* ``TestClosure``   — ``expand_query`` widens to the WHOLE group, not one neighbour
  (the transitivity R-23 exists to fix). Fold expansion back to a single directed
  lookup and ``…reaches_a_transitive_member`` fails.
* ``TestKindAndOverride`` — AD-1 (a one-directional ``abbreviation`` row never joins
  a synonym cluster) and AD-5 (a tenant override stays term↔meaning, never leaking
  across the group).
* ``TestSuggestedSets`` — v2: a suggestion is one SET (one row per term), a pair
  touching a pending set is not merged, and the build keeps the store's labels.
"""
from __future__ import annotations

import pytest

from services.api._kb_db import kb_connection
from services.runtime.ai import kb_query_norm, kb_shorthand_store as store
from services.runtime.migrations import kb_shorthand_group as migration

TENANT = "fptshop"
OTHER = "long_chau"


@pytest.fixture(autouse=True)
def _migrated_and_fresh_cache():
    """Apply the R-23 migration to this per-test clone, clear the seeded dictionary
    (so a test sees only its own edges), then drop the dictionary cache."""
    kb_query_norm.invalidate_cache()
    with kb_connection() as conn:
        migration.apply_postgres(conn)
        with conn.cursor() as cur:
            cur.execute("DELETE FROM kb_shorthand")
        conn.commit()
    yield
    kb_query_norm.invalidate_cache()


def _insert(edges, *, tenant=TENANT, kind=store.KIND_SYNONYM, status="active"):
    """Insert ``(term, expansion)`` rows; a NULL tenant is the shared dictionary.
    Additive — the per-test fixture clears the table once, so several calls compose."""
    with kb_connection() as conn:
        with conn.cursor() as cur:
            for term, expansion in edges:
                cur.execute(
                    "INSERT INTO kb_shorthand (tenant_id, term, expansion, kind, "
                    "status, source) VALUES (%s, %s, %s, %s, %s, 'seed') "
                    "ON CONFLICT (coalesce(tenant_id,''), term) DO UPDATE SET "
                    "expansion = EXCLUDED.expansion, kind = EXCLUDED.kind, "
                    "status = EXCLUDED.status",
                    (tenant, term, expansion, kind, status))
        conn.commit()


def _groups(where="", params=()):
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT tenant_id, term, kind, group_id FROM kb_shorthand "
                    f"{where} ORDER BY term", params)
        return [dict(r) for r in cur.fetchall()]


def _run_migration():
    kb_query_norm.invalidate_cache()
    with kb_connection() as conn:
        migration.apply_postgres(conn)


# ── the column + per-tenant connected components ─────────────────────────────


class TestMigration:
    def test_the_column_exists_after_apply(self):
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT EXISTS (SELECT 1 FROM information_schema.columns "
                        "WHERE table_name='kb_shorthand' AND column_name='group_id') e")
            assert bool(cur.fetchone()["e"])

    def test_groups_transitively(self):
        """A↔B and B↔C are ONE group {A,B,C} — the transitivity directed pairs never
        had. Every term is a row (what ``_rows_for`` now writes)."""
        _insert([("aa", "bb"), ("bb", "cc"), ("cc", "aa")])
        _run_migration()
        g = {r["term"]: r["group_id"] for r in _groups("WHERE tenant_id = %s", (TENANT,))}
        assert g["aa"] == g["bb"] == g["cc"]
        assert g["aa"] is not None

    def test_two_unconnected_clusters_get_distinct_groups(self):
        _insert([("aa", "bb"), ("bb", "aa"), ("xx", "yy"), ("yy", "xx")])
        _run_migration()
        g = {r["term"]: r["group_id"] for r in _groups("WHERE tenant_id = %s", (TENANT,))}
        assert g["aa"] == g["bb"] and g["xx"] == g["yy"]
        assert g["aa"] != g["xx"], "unconnected clusters must not share a group"

    def test_components_are_per_tenant(self):
        """An edge in one tenant never joins another tenant's cluster (ADR-0072 §3)."""
        _insert([("aa", "bb"), ("bb", "aa")], tenant=TENANT)
        _insert([("aa", "bb"), ("bb", "aa")], tenant=OTHER)
        _run_migration()
        mine = {r["group_id"] for r in _groups("WHERE tenant_id = %s", (TENANT,))}
        theirs = {r["group_id"] for r in _groups("WHERE tenant_id = %s", (OTHER,))}
        assert mine and theirs and not (mine & theirs)

    def test_apply_twice_changes_nothing(self):
        """§5.3 idempotent — the build runs on every ``Store()``."""
        _insert([("aa", "bb"), ("bb", "cc"), ("cc", "aa")])
        _run_migration()
        before = _groups("WHERE tenant_id = %s", (TENANT,))
        with kb_connection() as conn:
            assert migration.schema_complete(conn) is True
            migration.apply_postgres(conn)
        after = _groups("WHERE tenant_id = %s", (TENANT,))
        assert before == after
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) n FROM kb_shorthand WHERE tenant_id=%s", (TENANT,))
            assert int(cur.fetchone()["n"]) == 3


# ── query expansion is the group CLOSURE ─────────────────────────────────────


class TestClosure:
    def test_expand_reaches_a_transitive_member(self):
        """A query on ``aa`` must search ``cc`` even though only ``aa↔bb`` and
        ``bb↔cc`` were stored — the whole point of R-23."""
        _insert([("aa", "bb"), ("bb", "cc"), ("cc", "aa")])
        _run_migration()
        out = kb_query_norm.expand_query("tra cứu aa ở đâu", tenant_id=TENANT)
        assert "bb" in out and "cc" in out

    def test_expand_is_symmetric(self):
        _insert([("aa", "bb"), ("bb", "aa")])
        _run_migration()
        assert "bb" in kb_query_norm.expand_query("aa", tenant_id=TENANT)
        assert "aa" in kb_query_norm.expand_query("bb", tenant_id=TENANT)

    def test_expand_works_before_the_label_is_materialised(self):
        """``group_id`` is a review/stored artefact; expansion is correct from the raw
        edges the instant a synonym is active, even if the migration has not relabelled
        yet (degrade-to-resolvable: a rollout gap never loses recall)."""
        _insert([("aa", "bb"), ("bb", "cc"), ("cc", "aa")])
        # deliberately NO _run_migration() here; group_id may be NULL
        kb_query_norm.invalidate_cache()
        out = kb_query_norm.expand_query("aa", tenant_id=TENANT)
        assert "bb" in out and "cc" in out

    def test_expand_is_capped(self):
        edges = [(f"t{i}", f"t{i+1}") for i in range(8)] + [("t8", "t0")]
        _insert(edges)
        _run_migration()
        out = kb_query_norm.expand_query("t0", tenant_id=TENANT)
        added = out.split("t0", 1)[1].split()
        assert len(added) <= kb_query_norm.MAX_SYNONYM_TERMS

    def test_synonym_groups_view_lists_the_cluster(self):
        _insert([("aa", "bb"), ("bb", "cc"), ("cc", "aa")])
        _run_migration()
        g = kb_query_norm.synonym_groups(TENANT)
        assert set(g["aa"]) == {"bb", "cc"}


# ── kind boundary (AD-1) + tenant override (AD-5) ────────────────────────────


class TestKindAndOverride:
    def test_an_abbreviation_row_never_gets_a_group(self):
        """AD-1: a one-directional ``abbreviation`` is not part of an undirected
        synonym cluster, so the build leaves its ``group_id`` NULL."""
        _insert([("aa", "bb")], kind=store.KIND_SYNONYM)
        _insert([("dc", "được")], kind=store.KIND_ABBREVIATION)
        _run_migration()
        rows = {r["term"]: r for r in _groups("WHERE tenant_id = %s", (TENANT,))}
        assert rows["dc"]["group_id"] is None
        assert rows["aa"]["group_id"] is not None

    def test_a_tenant_override_does_not_leak_across_the_group(self):
        """AD-5: an override is term↔meaning (abbreviation REPLACE), never a
        synonym edge, so it cannot join or shift a synonym cluster."""
        _insert([("aa", "bb"), ("bb", "aa")], tenant=None)          # shared synonym group
        _insert([("aa", "khác")], tenant=TENANT, kind=store.KIND_ABBREVIATION)
        _run_migration()
        shared = {r["term"]: r for r in _groups("WHERE tenant_id IS NULL")}
        override = {r["term"]: r for r in _groups("WHERE tenant_id = %s", (TENANT,))}
        assert shared["aa"]["group_id"] == shared["bb"]["group_id"]
        assert override["aa"]["group_id"] is None, "override is not a synonym node"


# ── v2 (ADR-0098): suggestions write SETS; the build agrees with their labels ─


def _suggest(*pairs):
    from services.runtime.ai import kb_synonym_sets as sets

    with kb_connection() as conn:
        with conn.cursor() as cur:
            out = [sets.suggest_set(cur, TENANT, list(p), actor="ai", source="mined")
                   for p in pairs]
        conn.commit()
    return out


class TestSuggestedSets:
    def test_a_pair_is_one_proposed_set_one_row_per_term(self):
        result = _suggest(("xx", "yy"))[0]
        rows = _groups("WHERE tenant_id = %s", (TENANT,))
        assert result["action"] == "created"
        assert sorted(r["term"] for r in rows) == ["xx", "yy"]
        assert {r["group_id"] for r in rows} == {result["group_id"]}

    def test_a_pair_touching_a_pending_set_never_merges(self):
        """ADR-0098 §3: {xx,yy} then {yy,zz} — no transitive merge of a proposal."""
        first, second = _suggest(("xx", "yy"), ("yy", "zz"))
        assert second == {"action": "skipped", "reason": "already_in_dictionary",
                          "terms": ["yy", "zz"], "group_id": first["group_id"]}
        assert "zz" not in {r["term"] for r in _groups()}

    def test_the_migration_keeps_the_labels_the_store_wrote(self):
        _suggest(("xx", "yy"), ("aa", "bb"))
        before = {r["term"]: r["group_id"] for r in _groups()}
        _run_migration()
        assert {r["term"]: r["group_id"] for r in _groups()} == before
