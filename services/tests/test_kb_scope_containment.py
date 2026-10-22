"""R-4 (spec ``kb-golden-90``) — a parent applicability scope CONTAINS its children.

ADR-0068 amends ADR-0054 §2 for NESTED scopes only: whole-tenant content is valid
inside every unit of that tenant, so when the retrieval candidates sit on ONE
ancestor chain the turn answers AT the ancestor instead of asking "which unit are
you?". Measured cause (``docs/_handoff/kb-golden-90-diagnosis.md`` §3.3): 43 CI
golden turns stopped at ``S_scope`` with options ``(5 Long Châu · Toàn công ty,
6 Long Châu · Tiêm chủng)`` — one stray TTTC chunk vetoed an answer that applies
to the whole tenant.

The scope trees used here are the REAL CI shapes (read-only probe 2026-10-17):
``long_chau`` 5 → 6 ``tiem_chung``, ``fptshop`` 1 → {2 ``ict``, 3 ``dien_may``}.

Three configurations the requirement names, plus the guards that keep the old
protocol intact:

* parent + child ⇒ resolved at the parent, pool cut to the parent's documents;
* two peer units ⇒ still ``needs_scope`` (electing one would be a guess);
* the asker's own account maps into the child ⇒ the CHILD wins (phase 1).

Red when reverted:

* drop the containment branch in ``resolve_from_candidates`` ⇒ the parent/child
  and whole-company tests fail (``needs_scope`` again);
* drop ``parent_id`` from ``ScopeRow`` / ``_VISIBLE_SQL`` ⇒ the PG boundary test
  and every containment test lose their proof;
* drop the ``restrict_to_containing_scope`` call-side cut ⇒ the pool test keeps
  the child-only document;
* revert ``account_scope``'s nested branch ⇒ the "asker inside the child" test
  falls back to no basis;
* remove the "exactly one match" fail-safe in the tree predicates ⇒ the corrupted
  loop test resolves instead of asking back.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_scope as ks
from services.runtime.ai import kb_scope_tree as tree

TENANT = "long_chau"

# ── the CI scope shapes (parent_id is the catalogue's own edge) ───────────────

LC_ALL = ks.ScopeRow(5, TENANT, None, "Long Châu · Toàn công ty",
                     ("Long Châu",), ("LC-ALL",))
TTTC = ks.ScopeRow(6, TENANT, "tiem_chung", "Long Châu · Tiêm chủng (TTTC)",
                   ("TTTC",), ("LC-TTTC",), 5)
PHARMACY = ks.ScopeRow(7, TENANT, "nha_thuoc", "Long Châu · Nhà thuốc",
                       ("nhà thuốc",), ("LC-NT",), 5)
VISIBLE = [LC_ALL, TTTC, PHARMACY]

FS_ALL = ks.ScopeRow(1, "fptshop", None, "FPTShop · Toàn công ty", ("FPTShop",))
FS_ICT = ks.ScopeRow(2, "fptshop", "ict", "FPTShop · ICT", ("ict",), (), 1)
FS_DM = ks.ScopeRow(3, "fptshop", "dien_may", "FPTShop · Điện máy",
                    ("dien_may",), (), 1)
FS_VISIBLE = [FS_ALL, FS_ICT, FS_DM]

#: A question that names no unit, so phase 1 leaves the scope OPEN and the
#: candidate grouping is what decides.
OPEN_QUESTION = "nghỉ phép mấy ngày?"


def _hit(document_id: int, scope_ids: list[int]) -> dict:
    return {"document_id": document_id, "scope_ids": scope_ids,
            "chunk_id": document_id, "score": 0.02}


def _grouped(hits: list[dict], *, visible=VISIBLE) -> ks.ScopeResolution:
    return ks.resolve_from_candidates(
        hits, requested=ks.RequestedScope(), visible=visible)


# ── configuration 1: parent + child ──────────────────────────────────────────


def test_parent_scope_answers_for_its_child_instead_of_asking_back():
    """The 43 CI turns: candidates in 5 and 6, 5 ⊃ 6 ⇒ answer as Toàn công ty."""
    resolution = _grouped([_hit(100, [LC_ALL.id]), _hit(101, [TTTC.id])])
    assert resolution.status == ks.STATUS_RESOLVED
    assert resolution.scope is LC_ALL
    assert resolution.basis == ks.BASIS_CONTAINING_SCOPE
    # Only the label the answer is given at — the FE renders scope_options as a
    # CHOICE, and there is nothing to choose here.
    assert [s.id for s in resolution.options] == [LC_ALL.id]
    assert resolution.scope_ids == [LC_ALL.id]


def test_the_whole_company_scope_answers_for_several_units_at_once():
    """fptshop 1 ⊃ {2, 3}: a stray ICT and a stray Điện máy chunk together must not
    veto a company-wide answer either."""
    resolution = _grouped(
        [_hit(200, [FS_ALL.id]), _hit(201, [FS_ICT.id]), _hit(202, [FS_DM.id])],
        visible=FS_VISIBLE)
    assert resolution.status == ks.STATUS_RESOLVED
    assert resolution.scope is FS_ALL
    assert resolution.basis == ks.BASIS_CONTAINING_SCOPE


def test_the_answer_pool_is_cut_to_the_ancestors_own_documents():
    """ADR-0068 rule 2 — the reason containment is safe: a document labelled ONLY
    with the child scope does not hold at the parent label, so it must leave the
    pool before the composer, the citations and the cache see it."""
    hits = [_hit(100, [LC_ALL.id]), _hit(101, [TTTC.id]),
            _hit(102, [TTTC.id, LC_ALL.id])]
    resolution = _grouped(hits)
    kept = ks.restrict_to_containing_scope(hits, resolution)
    assert [h["document_id"] for h in kept] == [100, 102]
    assert hits == [_hit(100, [LC_ALL.id]), _hit(101, [TTTC.id]),
                    _hit(102, [TTTC.id, LC_ALL.id])], "the caller's list is not mutated"


def test_the_pool_cut_is_a_no_op_for_every_other_outcome():
    hits = [_hit(100, [LC_ALL.id]), _hit(101, [TTTC.id])]
    single = _grouped([_hit(100, [TTTC.id])])
    assert single.basis == ks.BASIS_SINGLE_CANDIDATE
    assert ks.restrict_to_containing_scope(hits, single) == hits

    requested = ks.RequestedScope(scope=TTTC, basis=ks.BASIS_ACCOUNT)
    on_request = ks.resolve_from_candidates(hits, requested=requested, visible=VISIBLE)
    assert on_request.basis == ks.BASIS_ACCOUNT
    assert ks.restrict_to_containing_scope(hits, on_request) == hits


# ── configuration 2: peer units still ask back ───────────────────────────────


def test_two_sibling_units_still_ask_back():
    """ADR-0054 §2 unchanged: 6 and 7 are peers, so nobody may elect one."""
    resolution = _grouped([_hit(100, [TTTC.id]), _hit(101, [PHARMACY.id])])
    assert resolution.status == ks.STATUS_NEEDS_SCOPE
    assert [s.id for s in resolution.options] == [TTTC.id, PHARMACY.id]


def test_scopes_with_no_parent_link_are_peers_and_still_ask_back():
    """Containment is DATA (``kb_scope.parent_id``), never inferred from the label:
    the same two rows without the edge are an unknown relationship ⇒ ask."""
    flat = [ks.ScopeRow(5, TENANT, None, "Long Châu · Toàn công ty"),
            ks.ScopeRow(6, TENANT, "tiem_chung", "Long Châu · TTTC")]
    resolution = _grouped([_hit(100, [5]), _hit(101, [6])], visible=flat)
    assert resolution.status == ks.STATUS_NEEDS_SCOPE


def test_a_child_pair_without_their_parent_in_the_pool_asks_back():
    """The parent must itself be a candidate — its documents are what answers. Two
    units under 5 with no 5 candidate have nothing to answer FROM at that level."""
    resolution = _grouped([_hit(100, [TTTC.id]), _hit(101, [PHARMACY.id])])
    assert resolution.status == ks.STATUS_NEEDS_SCOPE
    assert LC_ALL.id not in resolution.scope_ids


def test_one_document_labelled_parent_and_child_still_surfaces_both_labels():
    """The co-applicable branch keeps precedence: identical document sets cannot
    differ by scope, so BOTH labels are surfaced with ``scope=None`` (unchanged)."""
    resolution = _grouped([_hit(100, [LC_ALL.id, TTTC.id])])
    assert resolution.status == ks.STATUS_RESOLVED
    assert resolution.scope is None
    assert resolution.basis == ks.BASIS_CO_APPLICABLE
    assert [s.id for s in resolution.options] == [LC_ALL.id, TTTC.id]


def test_a_candidate_scope_the_asker_cannot_see_is_still_ignored():
    """Containment may never widen applicability to an invisible row: scope 6 is
    dropped as unlabelled-for-this-asker, leaving one visible scope."""
    resolution = _grouped([_hit(100, [LC_ALL.id]), _hit(101, [TTTC.id])],
                          visible=[LC_ALL])
    assert resolution.status == ks.STATUS_RESOLVED
    assert resolution.scope is LC_ALL
    assert resolution.basis == ks.BASIS_SINGLE_CANDIDATE


# ── configuration 3: the asker belongs to the child ──────────────────────────


def test_an_asker_whose_account_maps_into_the_child_gets_the_child():
    """R-4 / ADR-0068: codes mapping to BOTH 5 and 6 are nested, not ambiguous —
    the employee sits in TTTC, so their own unit's rule is the one that applies."""
    requested = ks.resolve_requested_scope(
        ks.AskerScope(TENANT, ("LC-ALL", "LC-TTTC")), question=OPEN_QUESTION,
        visible=VISIBLE)
    assert requested.scope is TTTC
    assert requested.basis == ks.BASIS_ACCOUNT
    assert ks.account_scope(VISIBLE, ("lc-all", "lc-tttc")) is TTTC


def test_the_childs_own_scope_wins_over_containment_for_its_own_employee():
    requested = ks.resolve_requested_scope(
        ks.AskerScope(TENANT, ("LC-TTTC",)), question=OPEN_QUESTION, visible=VISIBLE)
    resolution = ks.resolve_from_candidates(
        [_hit(100, [LC_ALL.id]), _hit(101, [TTTC.id])],
        requested=requested, visible=VISIBLE)
    assert resolution.scope is TTTC
    assert resolution.basis == ks.BASIS_ACCOUNT


def test_an_account_in_two_peer_units_still_has_no_basis():
    """Unchanged R-26: 6 and 7 are siblings, so the ask-back protocol runs."""
    assert ks.account_scope(VISIBLE, ("LC-TTTC", "LC-NT")) is None
    requested = ks.resolve_requested_scope(
        ks.AskerScope(TENANT, ("LC-TTTC", "LC-NT")), question=OPEN_QUESTION,
        visible=VISIBLE)
    assert requested.scope is None and requested.basis == ""


@pytest.mark.parametrize(("codes", "expected"), [
    (("LC-NT",), PHARMACY.id),
    (("lc-all",), LC_ALL.id),
])
def test_one_mapped_department_is_the_account_scope(codes, expected):
    """R-5 product part, unchanged: a single mapped code is the default scope."""
    scope = ks.account_scope(VISIBLE, codes)
    assert scope is not None and scope.id == expected


# ── tree predicates: the fail-safes ──────────────────────────────────────────


def test_the_chain_stops_at_a_scope_the_asker_cannot_see():
    """A parent nobody may read is no proof of containment."""
    assert tree.ancestor_chain(TTTC.id, {s.id: s for s in VISIBLE}) == (6, 5)
    assert tree.ancestor_chain(TTTC.id, {TTTC.id: TTTC}) == (6,)


def test_a_corrupted_parent_loop_asks_back_instead_of_electing_one():
    loop_a = ks.ScopeRow(90, TENANT, None, "a", (), (), 91)
    loop_b = ks.ScopeRow(91, TENANT, "b", "b", (), (), 90)
    by_id = {90: loop_a, 91: loop_b}
    assert tree.ancestor_chain(90, by_id) == (90, 91)
    assert tree.containing_scope_id([90, 91], by_id) is None
    assert tree.deepest_nested_scope_id([90, 91], by_id) is None


def test_a_single_candidate_scope_is_never_containment():
    by_id = {s.id: s for s in VISIBLE}
    assert tree.containing_scope_id([TTTC.id], by_id) is None
    assert tree.deepest_nested_scope_id([TTTC.id], by_id) is None


def test_unparseable_scope_ids_are_skipped_not_guessed():
    assert tree.hit_scope_ids({"scope_ids": [5, "x", None, "6"]}) == {5, 6}
    assert tree.scope_documents([{"document_id": "7", "scope_ids": [5]},
                                 {"document_id": None, "scope_ids": [6]}]) == {
        5: frozenset({7})}


# ── the real-Postgres boundary: SQL row → ScopeRow → protocol ────────────────


def _pg_scope(conn, *, business_unit: str | None, label: str,
              parent_id: int | None = None, departments: tuple[str, ...] = ()) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label, parent_id, "
            "source_department_codes) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label, parent_id = EXCLUDED.parent_id, "
            "    source_department_codes = EXCLUDED.source_department_codes "
            "RETURNING id",
            (TENANT, business_unit, label, parent_id, list(departments)))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def test_visible_scopes_carry_the_parent_link_and_resolve_at_the_ancestor(pg_conn):
    """Both sides of the boundary ``_VISIBLE_SQL`` ↔ :class:`ks.ScopeRow`: without
    the ``parent_id`` column the protocol cannot prove containment at all, so this
    pins the column, the mapping AND the end-to-end decision on real rows."""
    whole = _pg_scope(pg_conn, business_unit=None, label="Long Châu · Toàn công ty",
                      departments=("LC-ALL",))
    child = _pg_scope(pg_conn, business_unit="tiem_chung",
                      label="Long Châu · Tiêm chủng (TTTC)", parent_id=whole,
                      departments=("LC-TTTC",))
    visible = ks.list_visible_scopes(pg_conn, TENANT)
    rows = {s.id: s for s in visible}
    assert rows[child].parent_id == whole
    assert rows[whole].parent_id is None

    resolution = ks.resolve_from_candidates(
        [_hit(100, [whole]), _hit(101, [child])],
        requested=ks.RequestedScope(), visible=visible)
    assert resolution.status == ks.STATUS_RESOLVED
    assert resolution.basis == ks.BASIS_CONTAINING_SCOPE
    assert resolution.scope is not None and resolution.scope.id == whole


def test_the_department_claim_maps_to_a_default_scope_through_postgres(pg_conn):
    """R-5 end-to-end on the data path: ``departments`` claim →
    ``kb_scope.source_department_codes`` → the asker's default scope, folded so
    "lc-tttc" / "LC-TTTC" both map. Nested codes resolve to the employee's own
    unit; the whole-company code alone resolves to the whole company."""
    whole = _pg_scope(pg_conn, business_unit=None, label="Long Châu · Toàn công ty",
                      departments=("LC-ALL",))
    child = _pg_scope(pg_conn, business_unit="tiem_chung",
                      label="Long Châu · Tiêm chủng (TTTC)", parent_id=whole,
                      departments=("LC-TTTC",))
    visible = ks.list_visible_scopes(pg_conn, TENANT)

    assert ks.scope_ids_for_departments(visible, ["lc-tttc"]) == [child]
    own = ks.resolve_requested_scope(
        ks.AskerScope(TENANT, ("LC-TTTC", "LC-ALL")), question=OPEN_QUESTION,
        visible=visible)
    assert own.basis == ks.BASIS_ACCOUNT
    assert own.scope is not None and own.scope.id == child

    company = ks.resolve_requested_scope(
        ks.AskerScope(TENANT, ("LC-ALL",)), question=OPEN_QUESTION, visible=visible)
    assert company.basis == ks.BASIS_ACCOUNT
    assert company.scope is not None and company.scope.id == whole
