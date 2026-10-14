"""Trial-verdict normalization for the team-session persistence owner.

Extracted verbatim from ``teams_session_store`` (MR394 Stage 14 / Package 3A.1 —
behaviour-preserving split, no new semantics). This module is the ONE place where
persisted trial state is normalized before it reaches a backend, so every current
and future write door shares a single rule set.

Ownership boundary (why this file exists on its own):

  * ``teams_session_store`` owns the ``team_sessions.data`` JSONB row — connect,
    read, merge-write, list, delete.
  * this module owns the *shape rules* of the trial slice of that blob.

Both write doors that reach PostgreSQL call :func:`apply_trial_verdict_invariant` from
their ``update`` method — the production owner and the pure test double in
``services/tests/_teams_session_double.py`` — so the rule cannot be bypassed by adding
a route. (Package 3B: production has ONE backend, PostgreSQL; the in-memory store is a
test double, never a deployable backend.)
"""
from __future__ import annotations

from typing import Any


def apply_trial_verdict_invariant(kwargs: dict[str, Any]) -> None:
    """Trial-verdict invariant (TD-0030 — enforced at the persistence boundary).

    ``trial_status`` (per-mode publish gate — R-11/R-13) and ``trial_results``
    (per-agent FE resume banner — B1) are TWO HALVES of one runtime trial. They
    MUST share a lifecycle: either both hold a real verdict (a trial ran) or
    both are empty (no verdict yet / prior verdict invalidated). Any state where
    one is empty while the other holds stale data lets the FE render a red
    banner citing a column the user has already fixed — the exact bug that
    opened TD-0030.

    This helper enforces the rule at the ONE authoritative point (store.update),
    so no route can drift the halves by forgetting one. The rule is SYMMETRIC —
    a caller that clears ONE half without specifying the other triggers an auto-
    clear of the sibling half, in either direction:

      * Rule A — ``trial_status`` reset to empty (``{}``/``None``) alone →
        auto-clear ``trial_results=[]``. This covers spec-edit / graph-op / undo
        / propose flows (Chiều A — user chạm team/spec).
      * Rule B — ``trial_results`` reset to empty (``[]``/``None``) alone →
        auto-clear ``trial_status={}``. This covers the re-analyze reset flow
        (Chiều B — user chạm BRD gốc; ``routes_teams.py`` /from-requirement with
        an existing ``reanalyze_session_id``).

    An explicit value for BOTH keys is always respected: the save-trial path
    writes real per-agent data + a per-mode verdict at once (see
    ``routes_teams_trial.trial_run``) — neither half is clobbered.

    Mutates ``kwargs`` in place. Pure logic, no I/O; never raises. Applied by
    the PostgreSQL owner and by the pure test double, so the behaviour is uniform.
    """
    status_in = "trial_status" in kwargs
    results_in = "trial_results" in kwargs
    if status_in == results_in:
        # Both set (explicit save-trial) → respect caller intent.
        # Neither set (unrelated update) → nothing to enforce.
        return
    if status_in and kwargs["trial_status"] in ({}, None):
        kwargs["trial_results"] = []
    elif results_in and kwargs["trial_results"] in ([], None):
        kwargs["trial_status"] = {}


__all__ = ["apply_trial_verdict_invariant"]
