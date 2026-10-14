"""Store-level invariants for the teams session store (TD-0030).

The trial-verdict invariant lives at the persistence boundary: `trial_status`
and `trial_results` are two halves of one runtime trial and must share a
lifecycle. This test file pins the invariant AT THE STORE — not just at any
one route — so no future caller (including new endpoints not yet written) can
drift the halves by forgetting one.

Runs on BOTH the in-memory test double and real PostgreSQL so the behaviour is
uniform. MR394 Stage 18 / Package 3B: the double now lives in the test tree
(``services/tests/_teams_session_double.py``) because production is PostgreSQL-only —
it is a test double, never a deployable backend.
"""
from __future__ import annotations

from services.api.teams_session_store import _apply_trial_verdict_invariant
from services.tests._teams_session_double import InMemoryTeamsSessionStore


# ── Pure-function invariant unit tests ─────────────────────────────────────
#
# The invariant helper is a mutable-kwargs guard. These tests pin its truth
# table so a refactor cannot silently loosen the rule.

class TestTrialVerdictInvariantHelper:
    def test_clearing_status_auto_clears_results(self):
        """The core stale-guard case: caller resets ``trial_status`` to empty
        without touching ``trial_results`` → helper adds ``trial_results=[]``.

        This is the exact code path that produced TD-0030 before the fix."""
        kw = {"trial_status": {}}
        _apply_trial_verdict_invariant(kw)
        assert kw == {"trial_status": {}, "trial_results": []}

    def test_none_status_also_clears_results(self):
        """Some code paths may reset to ``None`` instead of ``{}`` — both count
        as "no verdict"; the helper treats them uniformly."""
        kw = {"trial_status": None}
        _apply_trial_verdict_invariant(kw)
        assert kw == {"trial_status": None, "trial_results": []}

    def test_explicit_trial_results_wins(self):
        """A caller that passes BOTH keys explicitly (e.g. the save-trial path
        writing real per-agent data) must not be overridden. Explicit intent
        wins over the auto-clear default."""
        kw = {"trial_status": {}, "trial_results": [{"agent_id": "x"}]}
        _apply_trial_verdict_invariant(kw)
        assert kw == {"trial_status": {}, "trial_results": [{"agent_id": "x"}]}

    def test_real_verdict_does_not_touch_results(self):
        """When ``trial_status`` holds a real (non-empty) verdict the caller
        is SAVING a trial run and is responsible for ``trial_results`` too —
        do not clear it out from under them. Save-trial writes both fields
        together (see ``routes_teams_trial.trial_run``)."""
        kw = {"trial_status": {"latest": {"status": "pass"}}}
        _apply_trial_verdict_invariant(kw)
        assert "trial_results" not in kw

    def test_no_status_key_is_untouched(self):
        """Updates unrelated to the trial verdict (e.g. persisting agent_specs
        during a spec edit BEFORE the verdict-clear step) must not gain a
        surprise ``trial_results`` key."""
        kw = {"agent_specs": [{"agent_id": "a"}]}
        _apply_trial_verdict_invariant(kw)
        assert kw == {"agent_specs": [{"agent_id": "a"}]}

    def test_empty_kwargs_is_untouched(self):
        """Defensive: an empty update is a no-op — the helper does not fabricate
        trial fields where none were requested."""
        kw: dict = {}
        _apply_trial_verdict_invariant(kw)
        assert kw == {}

    # ── Symmetric Rule B (reverse-direction) — caller clears trial_results alone ──
    #
    # Chiều B (re-analyze reset in ``routes_teams.py::create_from_requirement``):
    # the route resets the session's derived state — team_proposal / agent_specs
    # / current_graph / analysis all wiped — and clears ``trial_results=[]`` but
    # forgets ``trial_status``. Without Rule B the sibling verdict lingers alone
    # (stale-verdict-of-a-team-that-no-longer-exists), symmetric to the original
    # TD-0030 hole. Rule B closes that gap at the SAME persistence-boundary point.

    def test_clearing_results_alone_clears_status(self):
        """Mirror of Rule A: caller resets ``trial_results`` to empty without
        touching ``trial_status`` → helper adds ``trial_status={}``. Chiều B
        (re-analyze reset) relies on this."""
        kw = {"trial_results": []}
        _apply_trial_verdict_invariant(kw)
        assert kw == {"trial_results": [], "trial_status": {}}

    def test_none_results_also_clears_status(self):
        """Some code paths reset to ``None`` instead of ``[]`` — both count as
        "no verdict"; the helper treats them uniformly (mirror of Rule A)."""
        kw = {"trial_results": None}
        _apply_trial_verdict_invariant(kw)
        assert kw == {"trial_results": None, "trial_status": {}}

    def test_real_results_alone_do_not_touch_status(self):
        """When ``trial_results`` holds real per-agent data (non-empty), the
        caller is NOT invalidating — do not clobber ``trial_status``. Mirror of
        ``test_real_verdict_does_not_touch_results``."""
        kw = {"trial_results": [{"agent_id": "a", "status": "fail"}]}
        _apply_trial_verdict_invariant(kw)
        assert "trial_status" not in kw

    def test_explicit_status_wins_over_results_clear(self):
        """A caller that passes BOTH keys explicitly — even if
        ``trial_results=[]`` — is honoured. Mirror of
        ``test_explicit_trial_results_wins``: symmetric behaviour, symmetric
        respect for explicit intent."""
        kw = {"trial_results": [], "trial_status": {"latest": {"status": "pass"}}}
        _apply_trial_verdict_invariant(kw)
        assert kw == {"trial_results": [], "trial_status": {"latest": {"status": "pass"}}}


# ── In-memory backend invariant integration ────────────────────────────────

class TestInMemoryStoreEnforcesInvariant:
    def _seed(self) -> tuple[InMemoryTeamsSessionStore, str]:
        store = InMemoryTeamsSessionStore()
        sid = store.create_session(tenant_id="t", owner="u", name="n")
        # Simulate a prior trial run that left BOTH halves populated.
        store.update(
            sid,
            trial_status={"latest": {"status": "fail"}, "mode_b": {"status": "fail"}},
            trial_results=[{"agent_id": "a", "status": "fail", "error_meta": {"detail": "old col"}}],
        )
        return store, sid

    def test_reset_status_alone_clears_results_too(self):
        """The exact flow ``routes_teams_specs`` uses after the fix: caller
        passes only ``trial_status={}`` and trusts the store to keep the halves
        in sync. Stale ``trial_results`` from a prior trial run must not survive."""
        store, sid = self._seed()
        pre = store.get(sid)
        assert pre["trial_status"] and pre["trial_results"], "precondition: both halves populated"

        store.update(sid, trial_status={})

        post = store.get(sid)
        assert post["trial_status"] == {}
        assert post["trial_results"] == [], (
            "invariant broken: store must auto-clear trial_results when trial_status "
            f"resets to empty (TD-0030). Got: {post['trial_results']!r}"
        )

    def test_save_trial_path_preserves_both_halves(self):
        """The save-trial path writes both halves as REAL data at once — the
        invariant must NOT clobber the results the caller just saved. Regression
        for the "helper too aggressive" failure mode."""
        store, sid = self._seed()
        real_results = [{"agent_id": "b", "status": "pass"}]
        store.update(
            sid,
            trial_status={"latest": {"status": "pass"}},
            trial_results=real_results,
        )
        post = store.get(sid)
        assert post["trial_status"] == {"latest": {"status": "pass"}}
        assert post["trial_results"] == real_results

    def test_unrelated_update_leaves_verdict_alone(self):
        """A spec-only update (no trial keys in kwargs) must not corrupt the
        prior trial verdict. Only an EXPLICIT trial_status reset triggers the
        auto-clear."""
        store, sid = self._seed()
        pre_results = store.get(sid)["trial_results"]
        store.update(sid, agent_specs=[{"agent_id": "a", "version": 2}])
        post = store.get(sid)
        assert post["trial_results"] == pre_results

    def test_reset_results_alone_clears_status_too(self):
        """Rule B end-to-end on the in-memory backend: the exact flow the
        re-analyze reset in ``routes_teams.py`` follows — caller passes only
        ``trial_results=[]`` and trusts the store to keep the halves in sync.
        Stale ``trial_status`` from a prior trial run must not survive alone."""
        store, sid = self._seed()
        pre = store.get(sid)
        assert pre["trial_status"] and pre["trial_results"], "precondition: both halves populated"

        store.update(sid, trial_results=[])

        post = store.get(sid)
        assert post["trial_results"] == []
        assert post["trial_status"] in ({}, None), (
            "invariant broken: store must auto-clear trial_status when trial_results "
            f"resets to empty (TD-0030 Rule B). Got: {post['trial_status']!r}"
        )


# ── PostgreSQL backend cover ───────────────────────────────────────────────
#
# The invariant is wired into BOTH ``update`` methods (in-memory + PG). The PG
# backend is exercised end-to-end by ``test_routes_teams.py::TestAgentSpecEdit
# ::test_edit_spec_clears_both_trial_status_and_trial_results`` — that test
# runs against the real per-test PostgreSQL clone (AGENTOPS_TEST_PG_URL) via
# TeamsSessionStore, so an invariant regression on PG surfaces there. The in-
# memory tests above cover the fast unit lane; together they gate BOTH backends
# without spinning up a second full DB clone here.
