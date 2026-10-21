"""WAVE-4 Stage-5 fix-1 — red-when-reverted proof for the two feedback-lane fixes.

The ``feedback_regression`` gate regressed to ``case_pass_rate 0.625`` (R-3 / R-9
flipped ``answered → abstained``; R-14 still red). The bisection showed BOTH
regressions are a harness Context-layer gap, not a product change:

* **Group 1 — scope-tree seeding (R-3 ``ancestor_scope_reaches_tenant_wide`` and
  R-9 ``rewrite_is_additive_on_new_attribute``).** Production links
  ``kb_scope.parent_id`` through ``migrations.kb_entity_layer`` (TD-0476), which
  runs ONCE — before the eval harness inserts its scope catalogue — so every lane
  DB kept ``parent_id`` NULL and ``kb_topic_closure.retrieval_scope_ids`` could
  never widen to the tenant-wide document. ``kb_feedback_lane.run_lane`` now
  re-runs the SAME statement (``kb_entity_layer.backfill_scope_tree``) after
  ``seed`` so the lane is graded against the 2-level tree production has.
* **Group 2 — conflict-refusal contact (R-14 / TD-0560
  ``refusal_contact_comes_from_the_consulted_scope``).** On an open-conflict
  refusal, ``kb_answer`` resolved the contact with NO citation basis, so it fell
  to the tenant default and omitted the consulted scope's owner. It now resolves
  from the documents IN CONFLICT (``conflict_gate.blocking_conflicts`` →
  ``document_ids``) — the explicit basis the refusal names, never the un-cited
  pool.

Each test runs the REAL feedback case through the lane's own loader + ``run_case``
on the per-test PostgreSQL clone, then reverts the fix (``monkeypatch`` /
seeding without the backfill) and asserts the case goes red. Reverting is what
makes these genuine regression-locks rather than restatements of the fix.
"""
from __future__ import annotations

import os
from typing import Any

from services.runtime.ai import kb_contact
from services.runtime.ai.eval import kb_feedback_lane as lane
from services.runtime.ai.eval.kb_golden_synth import run_case
from services.runtime.ai.eval.kb_golden_synth_guard import (
    AllowGuard,
    OfflineComplete,
)
from services.runtime.ai.eval.kb_golden_synth_pack import DeterministicComposer

# The lane is deterministic + offline but still wires a figure-table planner that
# reads this flag; mock keeps retrieval on the lexical/hash leg, exactly as the
# gate runs it.
os.environ.setdefault("AGENTOS_EMBEDDING_BACKEND", "mock")


def _case(case_id: str):
    """The one active corpus case with ``case_id`` (CaseSpec) + its pack."""
    doc = lane.load_corpus()
    pack, _raw = lane.as_pack(doc)
    spec = next((c for c in pack.cases if c.id == case_id), None)
    assert spec is not None, f"{case_id} must be an active feedback case"
    return pack, spec


def _seed_with_tree(conn: Any, pack) -> Any:
    """Seed the pack the way ``run_lane`` does: ``seed`` then the production
    ``backfill_scope_tree`` so the scope ancestry matches production."""
    seeded = lane.seed(conn, pack)
    lane.backfill_scope_tree(conn)
    conn.commit()
    return seeded


def _run(conn: Any, spec, seeded) -> list[dict[str, Any]]:
    with AllowGuard(), OfflineComplete(), DeterministicComposer() as composer:
        return list(run_case(conn, spec, seeded=seeded, composer=composer))


def _ok(turns: list[dict[str, Any]]) -> bool:
    return bool(turns) and all(t["ok"] for t in turns)


def _unlink_scope_tree(conn: Any) -> int:
    """Revert the harness fix in place: drop every ``parent_id`` link, leaving the
    exact pre-backfill state (scopes present, tree absent) without re-seeding the
    already-committed documents."""
    with conn.cursor() as cur:
        cur.execute("UPDATE kb_scope SET parent_id = NULL WHERE parent_id IS NOT NULL")
        linked = cur.rowcount
    conn.commit()
    return linked


# ── Group 1: the ancestor scope tree the harness must seed ───────────────────


def test_r3_ancestor_case_answers_only_when_the_scope_tree_is_seeded(pg_conn):
    """R-3 ``ancestor_scope_reaches_tenant_wide``: an ALPHA-unit employee asking a
    tenant-wide figure is answered — because ``backfill_scope_tree`` linked
    ``fs_alpha → fs_all`` so ``retrieval_scope_ids`` widens to the tenant-wide
    document. **Red when reverted**: drop the ``parent_id`` links (the pre-backfill
    state) and the only reachable scope is the unit's own, the tenant-wide
    document is invisible and the turn abstains with a content gap."""
    pack, spec = _case("ancestor_scope_reaches_tenant_wide")
    seeded = _seed_with_tree(pg_conn, pack)

    with_tree = _run(pg_conn, spec, seeded)
    assert _ok(with_tree), with_tree

    assert _unlink_scope_tree(pg_conn) >= 1, "the backfill must have linked a scope"
    reverted = _run(pg_conn, spec, seeded)
    assert not _ok(reverted), (
        "without the scope-tree backfill the tenant-wide document is unreachable; "
        "the R-3 case must go red")


def test_r9_additive_followup_answers_only_when_the_scope_tree_is_seeded(pg_conn):
    """R-9 ``rewrite_is_additive_on_new_attribute``: the follow-up ``còn phụ cấp
    điện thoại thì sao`` must answer the tenant-wide allowance (300.000), not the
    prior leave figure. Same seeding dependency as R-3 — the additive attribute
    lives in the tenant-wide document, reachable only through the ancestor
    chain. **Red when reverted**: unlink the tree ⇒ the follow-up abstains."""
    pack, spec = _case("rewrite_is_additive_on_new_attribute")
    seeded = _seed_with_tree(pg_conn, pack)

    with_tree = _run(pg_conn, spec, seeded)
    assert _ok(with_tree), with_tree

    assert _unlink_scope_tree(pg_conn) >= 1, "the backfill must have linked a scope"
    reverted = _run(pg_conn, spec, seeded)
    assert not _ok(reverted), (
        "without the scope-tree backfill the additive follow-up cannot reach the "
        "tenant-wide document; the R-9 case must go red")


# ── Group 2: the conflict refusal names the consulted scope's contact ────────


def test_r14_conflict_refusal_prints_the_conflicting_documents_contact(
        pg_conn, monkeypatch):
    """R-14 ``refusal_contact_comes_from_the_consulted_scope``: an open conflict
    between the two Gamma lunch-allowance documents refuses AND prints their owner
    (``hanh-chinh-gamma@example.invalid``), never the tenant default and never a
    figure from the conflicting pair. **Red when reverted**: force the conflict
    path to resolve the contact with NO citation basis (the pre-fix behaviour) and
    the consulted-scope owner is dropped — the case goes red on ``must_contain``.
    """
    pack, spec = _case("refusal_contact_comes_from_the_consulted_scope")
    seeded = _seed_with_tree(pg_conn, pack)

    fixed = _run(pg_conn, spec, seeded)
    assert _ok(fixed), fixed

    # Reverted product: resolve_contact called WITHOUT the conflicting documents as
    # the basis — exactly the pre-fix call ``resolve_contact(conn, tenant)``.
    real_resolve = kb_contact.resolve_contact

    def _no_basis(conn, tenant, *args, **kwargs):
        return real_resolve(conn, tenant)  # drop any citations the fix passes

    monkeypatch.setattr(kb_contact, "resolve_contact", _no_basis)
    reverted = _run(pg_conn, spec, seeded)
    assert not _ok(reverted), (
        "with the conflict contact resolved from no basis, the consulted scope's "
        "owner is dropped; the R-14 case must go red")


# ── Group 3 — embedding backend pinned to the baselines' (S4, 2026-10-22) ──
# The S4 run left AGENTOS_EMBEDDING_BACKEND at its ``local`` default; the real
# vector leg admitted an in-scope document of an open kb_conflict, the conflict
# gate refused, and two cases "regressed" against mock-made baselines. The lane
# now refuses to run in an environment its baselines were not graded in.


class _UnusableConn:
    """A connection that fails the test if the lane touches the DB at all."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"lane touched the DB ({name}) before its env check")


def test_lane_refuses_a_non_baseline_embedding_backend(monkeypatch):
    import pytest

    monkeypatch.setenv("AGENTOS_EMBEDDING_BACKEND", "local")
    with pytest.raises(lane.LaneEnvironmentError, match="AGENTOS_EMBEDDING_BACKEND=mock"):
        lane.run_lane(_UnusableConn())


def test_lane_env_check_passes_under_mock_and_is_reported(monkeypatch):
    monkeypatch.setenv("AGENTOS_EMBEDDING_BACKEND", "mock")
    assert lane.require_baseline_embedding() == lane.REQUIRED_EMBEDDING_BACKEND
