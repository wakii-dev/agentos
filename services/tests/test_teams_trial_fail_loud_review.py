"""Package 3B — fail-loud matrix ADDENDUM found by the Stage-18 senior review.

MR394 Stage 18. Companion to ``test_teams_trial_state_machine.py``, which owns the
three named states, their transitions and the original fail-loud matrix. These cases
live in their own file only because that one reached the 500-line source budget; they
are the same lane and use the same real-PostgreSQL helpers.

Each case pins a shape that reached PRODUCTION CODE through the typed matrix before the
review patched it:

  * a completion presenting no run id silently DROPPED the ``active_trial_run_id`` half
    of the compare-and-set and WROTE the verdict on the generation alone ([P1]);
  * ``LockedSession.merge`` accepted half a CAS predicate at the door ([P1]);
  * a corrupt persisted ``trial_status`` surfaced as a bare ``ValueError`` ([P2]);
  * a contradictory pair whose ``trial_results`` is not sized raised ``TypeError`` from
    the refusal message's own ``len()`` ([P2]);
  * a verdict clear beside a blob key literally named ``tenant_id`` / ``session_id``
    collided with the transition signature and raised ``TypeError`` instead of writing
    ([P2]).

Everything here asserts BOTH halves of the contract: a distinct typed error AND a row
that did not move.
"""
from __future__ import annotations

import pytest

from services.api.teams_trial_state import (
    ContradictoryTrialWriteError,
    MalformedTrialStateError,
    StaleTrialError,
)
from services.tests._teams_store_seam_helpers import OWNER, TENANT, store as _store
from services.tests.test_teams_trial_state_machine import GREEN_MODE_B, STALE_ROWS, _inject


class TestFailLoudReviewAddendum:

    @pytest.mark.parametrize("run_id", [None, "", "   "])
    def test_a_completion_without_a_run_id_is_stale_and_writes_nothing(self, run_id):
        """Senior review [P1]: BOTH halves of the token are mandatory.

        A ``None`` run id used to reach the compare-and-set as "no expectation", which
        DROPPED the ``active_trial_run_id`` predicate and let the verdict land on the
        generation alone — half a CAS, and a real write. It is now refused in the same
        class as a missing generation, and the row is untouched.
        """
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        token = store.begin_trial(sid, TENANT)
        with pytest.raises(StaleTrialError):
            store.complete_trial(sid, TENANT, generation=token.generation, run_id=run_id,
                                 summary=GREEN_MODE_B, mode_key="mode_b",
                                 results=STALE_ROWS)
        blob = store.get(sid)
        assert "trial_status" not in blob
        assert "trial_results" not in blob
        assert blob["active_trial_run_id"] == token.run_id

    def test_a_half_specified_compare_and_set_is_refused(self):
        """Senior review [P1], at the door itself: the CAS is all-or-nothing, so no future
        caller can degrade it to "generation only" (or "run id only") by omitting one."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        token = store.begin_trial(sid, TENANT)
        with store.locked_session(sid, TENANT) as locked:
            for kwargs in ({"expect_generation": token.generation},
                           {"expect_run_id": token.run_id}):
                with pytest.raises(ContradictoryTrialWriteError):
                    locked.merge({"phase": "must-not-land"}, **kwargs)
        assert store.get(sid)["phase"] == "recruit"

    def test_a_corrupt_persisted_verdict_fails_loud_typed_and_writes_nothing(self):
        """Senior review [P2]: a non-object ``trial_status`` on the row is MALFORMED
        persisted state. It used to surface as a bare ``ValueError`` from ``dict()`` —
        the one shape in the matrix that failed loud but UNTYPED, so a caller could not
        tell a corrupt row from a bad request."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        token = store.begin_trial(sid, TENANT)
        _inject(sid, {"trial_status": "corrupt-not-an-object"})
        with pytest.raises(MalformedTrialStateError):
            store.complete_trial(sid, TENANT, generation=token.generation,
                                 run_id=token.run_id, summary=GREEN_MODE_B,
                                 mode_key="mode_b", results=STALE_ROWS)
        assert store.get(sid)["trial_status"] == "corrupt-not-an-object"
        assert "trial_results" not in store.get(sid)

    @pytest.mark.parametrize("rows", [5, True, "rows", {"a": 1}])
    def test_the_contradictory_pair_is_typed_whatever_the_rows_are(self, rows):
        """Senior review [P2]: the refusal must not depend on the shape of the thing being
        refused. A non-sized ``trial_results`` used to raise ``TypeError`` from the error
        message's own ``len()`` call, replacing the typed refusal with an opaque one."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        with pytest.raises(ContradictoryTrialWriteError):
            store.update(sid, trial_status={}, trial_results=rows)
        assert "trial_results" not in store.get(sid)

    def test_a_verdict_clear_beside_a_blob_key_named_tenant_id_still_writes(self):
        """Senior review [P2]: the blob itself carries ``tenant_id``/``session_id`` keys, so
        a caller re-asserting one while clearing the verdict must not collide with the
        transition signature (it used to raise ``TypeError`` instead of writing)."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        store.update(sid, trial_status={}, tenant_id=TENANT, session_id=sid)
        blob = store.get(sid)
        assert blob["trial_status"] == {}
        assert blob["trial_results"] == []
        assert blob["trial_generation"] == 1
        assert blob["tenant_id"] == TENANT and blob["session_id"] == sid
