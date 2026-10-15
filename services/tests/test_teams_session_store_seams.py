"""Row-lock and compare-and-set door pins for the team-session persistence owner.

Written at MR394 Stage 14 / Package 3A.1 as CHARACTERIZATION ONLY, then UPDATED at
Stage 18 / Package 3B where the pinned behaviour deliberately changed. Every assertion
that moved is marked ``changed_by_3b`` with the reason, so a reader sees the semantic
diff instead of finding a pin quietly deleted.

What it pins: the plain read door still takes NO lock (≈20 read call sites must not
serialise); the TRANSITION door ``locked_session`` takes ``SELECT … FOR UPDATE`` scoped
by tenant + session and rolls back on a raise; the completion write is a compare-and-set
whose zero rowcount means STALE; and the pre-existing conditional writes still behave.

Companion files: ``test_teams_session_store_dsn_guard.py`` (DSN guard + SQL inventory),
``test_teams_session_store_pg_compat.py`` (compatibility matrix),
``test_teams_trial_state_machine.py`` and ``test_teams_trial_concurrency_pg.py``
(the 3B transitions and their concurrency). Shared helpers come from
``_teams_store_seam_helpers`` under their original private names.
"""
from __future__ import annotations

import inspect
from datetime import datetime
from uuid import uuid4

import pytest

from services.api.teams_session_store import TeamsSessionStore
from services.tests._teams_session_double import InMemoryTeamsSessionStore
from services.tests._teams_store_seam_helpers import (
    OWNER,
    TENANT,
    code_of as _code_of,
    store as _store,
)

# ── 2. row-lock / CAS insertion points ──────────────────────────────────────

class TestReadDoorHasNoRowLock:
    def test_plain_get_sql_has_no_for_update(self):
        """UNCHANGED by 3B, and deliberately so: ``get`` serves ≈20 read call sites
        (draft detail, propose, activate, chat) which must not take row locks. The
        lock belongs to the TRANSITION door, not to every read."""
        code = _code_of(TeamsSessionStore.get)
        assert "FOR UPDATE" not in code.upper()
        assert "WHERE id = %s" in code

    def test_get_is_not_tenant_scoped(self):
        """The plain read door has no tenant predicate; the tenant gate lives at the
        route (``require_session``). 3B's LOCK is tenant+session — see below."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        assert store.get(sid)["tenant_id"] == TENANT
        assert inspect.signature(TeamsSessionStore.get).parameters.keys() == {
            "self", "session_id",
        }

    def test_get_scoped_reads_only_within_the_tenant(self):
        """TD-0085: the tenant-scoped read door returns the blob for the owning tenant and
        ``None`` for any other tenant (a cross-tenant id is indistinguishable from missing)
        — this is what lets a non-route caller (recording session-label lookup) read the
        draft through the OWNER instead of issuing its own raw ``team_sessions`` SELECT."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="draft-name")
        assert store.get_scoped(sid, TENANT)["name"] == "draft-name"
        assert store.get_scoped(sid, "long_chau") is None
        assert store.get_scoped(f"ts_{uuid4().hex[:12]}", TENANT) is None
        # The scoped read carries the tenant predicate in its SQL (defense in depth,
        # not merely a Python-side filter on an unscoped SELECT).
        code = _code_of(TeamsSessionStore.get_scoped)
        assert "WHERE id = %s AND tenant_id = %s" in code
        assert "FOR UPDATE" not in code.upper()


class TestTransitionDoorTakesTheRowLock:
    """changed_by_3b — new door. Stage 14 recorded the blocker (TD-0086): ``_conn()``
    opens a connection per call, so ``get`` + ``update`` could never share a lock. The
    transaction-scoped API added here is what makes the compare-and-set expressible."""

    def test_locked_session_sql_is_for_update_by_tenant_and_session(self):
        # ``_code_of`` round-trips through ``ast.unparse``, which normalises string
        # quoting — assert on the SQL fragments, not on the quote style.
        code = _code_of(TeamsSessionStore.locked_session)
        assert "SELECT data FROM team_sessions WHERE id = %s" in code
        assert "AND tenant_id = %s" in code
        assert code.count("FOR UPDATE") == 1, (
            "the transition door must take the row lock, exactly once (no duplicated "
            "statement literal to drift)"
        )
        assert "SKIP LOCKED" not in code, (
            "a competing start must WAIT for the winner, not skip the locked row"
        )

    def test_locked_session_yields_the_row_and_a_live_cursor(self):
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        with store.locked_session(sid, TENANT) as locked:
            assert locked.data["session_id"] == sid
            assert locked.tenant_id == TENANT
            assert locked.merge({"phase": "trial"}) == 1
        assert store.get(sid)["phase"] == "trial"

    def test_locked_session_rolls_back_when_the_body_raises(self):
        """One transaction: a fail-loud transition cannot leave a partial write."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")

        class _Boom(RuntimeError):
            pass

        with pytest.raises(_Boom):
            with store.locked_session(sid, TENANT) as locked:
                locked.merge({"phase": "never-committed"})
                raise _Boom
        assert store.get(sid)["phase"] == "recruit"

    def test_locked_session_is_tenant_scoped(self):
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        with pytest.raises(KeyError):
            with store.locked_session(sid, "long_chau"):
                pass

    def test_locked_session_raises_for_a_missing_row(self):
        store = _store()
        with pytest.raises(KeyError):
            with store.locked_session(f"ts_{uuid4().hex[:12]}", TENANT):
                pass

    def test_the_locked_write_predicate_is_tenant_scoped_independently(self):
        """Defence in depth, pinned on its own.

        In the happy path the locking ``SELECT`` already filters by tenant, so the
        tenant predicate on the WRITE is redundant — which means dropping it would not
        break any transition test. It matters because ``update(expect_tenant=…)`` and a
        tenantless lock reach the same handle, so pin it directly: with the handle's
        scope pointed at another tenant the write must affect ZERO rows instead of
        silently landing.
        """
        from services.api._teams_session_locked import LockedSession

        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        with store.locked_session(sid) as locked:  # no tenant → lock on id alone
            assert isinstance(locked, LockedSession)
            assert locked.tenant_id is None
            assert locked.merge({"phase": "committed"}) == 1
            locked.tenant_id = "long_chau"
            assert locked.merge({"phase": "must-not-land"}) == 0
        assert store.get(sid)["phase"] == "committed"


class TestWriteDoorCompareAndSet:
    def test_generic_update_sql_is_still_a_shallow_merge(self):
        """changed_by_3b — was ``test_update_sql_is_an_unconditional_merge_on_id``,
        which asserted the door could contain neither ``tenant_id`` nor ``FOR UPDATE``
        nor the lifecycle keys. All four now legitimately appear: the merge itself is
        unchanged, but the door gained the optional tenant predicate (TD-0083), refuses
        the authority keys, and routes a verdict-CLEARING patch through the locked
        no-verdict transition."""
        code = _code_of(TeamsSessionStore.update)
        assert "data = data || %s::jsonb" in code
        assert "WHERE id = %s" in code
        assert "AND tenant_id = %s" in code
        assert "assert_no_lifecycle_keys(kwargs)" in code
        assert "self.invalidate_trial(session_id, expect_tenant, **kwargs)" in code

    def test_completion_cas_predicate_is_tenant_session_generation_and_run(self):
        """The exact compare-and-set. Compared AS JSONB, so a corrupt stored generation
        can only fail to match — it can never raise a cast error from the predicate."""
        from services.api._teams_session_locked import LockedSession

        code = _code_of(LockedSession.merge)
        assert "AND tenant_id = %s" in code
        assert "AND data->'trial_generation' = to_jsonb(%s::bigint)" in code
        assert "AND data->>'active_trial_run_id' = %s" in code
        assert "self._cursor.rowcount" in code

    def test_generic_update_still_accepts_a_tenantless_caller(self):
        """Back-compat: ≈35 non-trial call sites pass no tenant and keep working."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        store.update(sid, phase="trial")
        assert store.get(sid)["phase"] == "trial"

    def test_generic_update_honours_the_tenant_predicate_when_given(self):
        """changed_by_3b — was ``test_update_has_no_tenant_predicate_at_runtime``. The
        door now HAS one for callers that know their tenant, so a cross-tenant write is
        refused instead of merged."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        with pytest.raises(KeyError):
            store.update(sid, expect_tenant="long_chau", phase="trial")
        assert store.get(sid)["phase"] == "recruit"
        store.update(sid, expect_tenant=TENANT, phase="trial")
        assert store.get(sid)["phase"] == "trial"

    def test_update_rowcount_zero_means_missing_row_only(self):
        store = _store()
        with pytest.raises(KeyError):
            store.update(f"ts_{uuid4().hex[:12]}", phase="trial")

    def test_merge_is_top_level_shallow_not_deep(self):
        """Unchanged property of the generic door — a nested value is REPLACED
        wholesale. It is exactly why the trial lane must read-modify-write under the
        lock instead of patching ``trial_status`` partially."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        store.update(sid, trial_status={
            "mode_a": {"real_pass": False}, "mode_b": {"real_pass": True},
            "latest": {"real_pass": True},
        }, trial_results=[{"skill_id": "a"}])
        store.update(sid, trial_status={"latest": {"real_pass": False}})
        blob = store.get(sid)
        assert blob["trial_status"] == {"latest": {"real_pass": False}}
        assert "mode_a" not in blob["trial_status"]
        assert "mode_b" not in blob["trial_status"]

    def test_generic_concurrent_read_modify_write_still_last_write_wins(self):
        """changed_by_3b in scope, not in outcome — was
        ``test_concurrent_read_modify_write_loses_the_first_writer``. The GENERIC door
        is still last-write-wins (it has no expected-state predicate), which is why the
        trial lane no longer uses it: ``complete_trial`` merges under the row lock and
        compares-and-sets. The trial-lane fix is proved in
        ``test_teams_trial_state_machine.py``; this pins that the generic door was NOT
        silently given conflict handling it cannot express."""
        store_a = _store()
        store_b = _store()
        sid = store_a.create_session(TENANT, owner=OWNER, name="n")
        store_a.update(sid, trial_status={"latest": {"run": "base"}},
                       trial_results=[{"skill_id": "base"}])

        seen_by_a = dict(store_a.get(sid)["trial_status"])
        seen_by_b = dict(store_b.get(sid)["trial_status"])
        assert seen_by_a == seen_by_b, "both writers start from the same snapshot"

        seen_by_a["mode_a"] = {"run": "A"}
        seen_by_b["mode_b"] = {"run": "B"}
        store_a.update(sid, trial_status=seen_by_a,
                       trial_results=[{"skill_id": "A"}])
        store_b.update(sid, trial_status=seen_by_b,
                       trial_results=[{"skill_id": "B"}])

        final = store_a.get(sid)["trial_status"]
        assert "mode_b" in final, "the last writer wins on the generic door"
        assert "mode_a" not in final

    def test_updated_at_advances_on_every_write(self):
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        rows, _ = store.list_all()
        before = next(r for r in rows if r["session_id"] == sid)["updated_at"]
        store.update(sid, phase="propose")
        rows, _ = store.list_all()
        after = next(r for r in rows if r["session_id"] == sid)["updated_at"]
        # Strict: ``>=`` would also hold if the write door never moved the column
        # (the INSERT default and the UPDATE's NOW() run in different transactions).
        assert datetime.fromisoformat(after) > datetime.fromisoformat(before), (
            f"updated_at did not advance ({before} → {after})"
        )


class TestExistingConditionalWrites:
    """The only CAS-shaped operations that exist today — the pattern 3B extends."""

    def test_deactivate_returns_false_on_predicate_miss_without_raising(self):
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        assert store.deactivate_if_exists(sid, "long_chau") is False
        assert store.deactivate_if_exists(f"ts_{uuid4().hex[:12]}", TENANT) is False
        assert store.deactivate_if_exists(sid, TENANT) is True

    def test_guarded_delete_requires_the_deactivated_status(self):
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        assert store.delete_if_deactivated(sid, TENANT) is False
        store.update(sid, status="deactivated")
        assert store.delete_if_deactivated(sid, "long_chau") is False
        assert store.delete_if_deactivated(sid, TENANT) is True
        assert store.get(sid) is None

    def test_both_backends_share_one_verdict_normalization_call(self):
        """The TD-0030 rule cannot diverge per backend: both ``update`` methods call the
        same extracted helper. 3B's named transitions attach to the same single rule
        module (``teams_trial_state``)."""
        for method in (TeamsSessionStore.update, InMemoryTeamsSessionStore.update):
            assert "_apply_trial_verdict_invariant(kwargs)" in _code_of(method)

    def test_both_backends_normalize_a_real_verdict_identically(self):
        """Behavioural half of the claim above, for the cases where the double and the
        PostgreSQL owner are still DEFINED to agree.

        changed_by_3b: the previous version also compared the ``None`` clear-forms
        (``trial_status=None`` / ``trial_results=None``). The PostgreSQL owner now routes
        every verdict-clearing patch through the named no-verdict transition, which
        writes the CANONICAL empty state (``{}`` / ``[]``) instead of storing a JSON
        null — a null is neither "absent" nor "present empty", exactly the ambiguity 3B
        removes. The double is a non-persistence test double and does not implement the
        transitions, so it keeps the null. The canonicalisation is pinned on its own in
        ``test_teams_trial_state_machine.py``; the empty-form and both-explicit cases
        below still must agree.
        """
        cases = (
            # (patch, expected keys after the write)
            ({"trial_status": {}}, {"trial_status": {}, "trial_results": []}),
            ({"trial_results": []}, {"trial_status": {}, "trial_results": []}),
            # both halves explicit with a real verdict → caller intent wins
            ({"trial_status": {"latest": {"real_pass": True}},
              "trial_results": [{"skill_id": "a"}]},
             {"trial_status": {"latest": {"real_pass": True}},
              "trial_results": [{"skill_id": "a"}]}),
        )
        pg = _store()
        memory = InMemoryTeamsSessionStore()
        for patch, expected in cases:
            pg_sid = pg.create_session(TENANT, owner=OWNER, name="n")
            mem_sid = memory.create_session(TENANT, owner=OWNER, name="n")
            pg.update(pg_sid, **dict(patch))
            memory.update(mem_sid, **dict(patch))
            pg_blob, mem_blob = pg.get(pg_sid), memory.get(mem_sid)
            for key, value in expected.items():
                assert pg_blob[key] == value, f"PG backend, patch={patch}, key={key}"
                assert mem_blob[key] == value, f"memory backend, patch={patch}, key={key}"
                assert pg_blob[key] == mem_blob[key], (
                    f"backends diverged on {key} for patch={patch}"
                )


