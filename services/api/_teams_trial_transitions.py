"""The four named trial transitions — MR394 Stage 18 / Package 3B.

Each function is ONE PostgreSQL transaction that takes the row lock through
``TeamsSessionStore.locked_session`` (see ``_teams_session_locked``), interprets
the authority with :func:`teams_trial_state.read_trial_authority` (fail-loud on a
malformed row) and writes through the locked cursor. The pure shape rules live in
``teams_trial_state``; nothing here normalises a contradictory write.

  ========================  ==========================================================
  transition                effect
  ========================  ==========================================================
  :func:`begin_trial`       generation += 1, claim a unique ``active_trial_run_id``,
                            return both as the token a completion must present
  :func:`invalidate_trial`  the ``no_verdict`` state: generation += 1, clear the
                            active run, both verdict halves, plus any caller patch
  :func:`record_not_ready`  the ``not_ready`` state: generation += 1, clear the active
                            run, replace ``trial_status`` with ``{"latest": …}`` (so
                            every prior per-mode green is gone) and empty the rows —
                            one statement, one transaction, no disagreeing window
  :func:`complete_trial`    the ``executed`` state, written by COMPARE-AND-SET on
                            tenant + session + expected generation + expected active
                            run id; rowcount 0 raises :class:`StaleTrialError`
  ========================  ==========================================================

Latest-start-wins falls out of the lock: two concurrent starts serialise, the
second observes the first's committed generation and takes ``N+2``, so the first
run's token no longer matches and its completion is refused. The refused
completion writes NOTHING — the CAS is the only statement it would have issued,
and the raise rolls its transaction back.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable

from .teams_trial_state import (
    StaleTrialError,
    TrialStartToken,
    executed_payload,
    new_trial_run_id,
    no_verdict_payload,
    not_ready_payload,
    read_trial_authority,
    start_payload,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .teams_session_store import TeamsSessionStore


def begin_trial(store: TeamsSessionStore, session_id: str, tenant_id: str) -> TrialStartToken:
    """Open a trial revision. Missing/cross-tenant row → ``KeyError``."""
    with store.locked_session(session_id, tenant_id) as locked:
        authority = read_trial_authority(locked.data)
        token = TrialStartToken(authority.generation + 1, new_trial_run_id())
        locked.merge(start_payload(token.generation, token.run_id))
        return token


def invalidate_trial(
    store: TeamsSessionStore,
    session_id: str,
    tenant_id: str | None,
    patch: dict[str, Any] | None = None,
) -> int:
    """Move to ``no_verdict`` → the new generation.

    ``patch`` is the caller's own non-trial payload (a new graph, new specs, a
    reset phase …) merged in the SAME statement, so a wizard reset and its verdict
    invalidation can never half-apply. Trial keys inside ``patch`` are overridden
    by the transition's own values — the transition owns them.
    """
    with store.locked_session(session_id, tenant_id) as locked:
        authority = read_trial_authority(locked.data)
        generation = authority.generation + 1
        payload = dict(patch or {})
        payload.update(no_verdict_payload(generation))
        locked.merge(payload)
        return generation


def mutate_with_trial_invalidation(
    store: TeamsSessionStore,
    session_id: str,
    tenant_id: str,
    mutation: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """Build a non-trial patch from the locked row and invalidate atomically.

    A source sample writer must read the latest manifest while holding the row lock:
    two concurrent uploads must not overwrite each other's source entries. The
    mutation may not write trial authority; this transition owns that state.
    """
    from .teams_trial_state import assert_no_lifecycle_keys

    with store.locked_session(session_id, tenant_id) as locked:
        authority = read_trial_authority(locked.data)
        patch = mutation(locked.data)
        assert_no_lifecycle_keys(patch)
        patch = {
            **patch, **no_verdict_payload(authority.generation + 1),
            "intake_dry_run_gate": None,
        }
        locked.merge(patch)
        return patch


def record_not_ready(
    store: TeamsSessionStore,
    session_id: str,
    tenant_id: str,
    *,
    latest: dict[str, Any],
) -> int:
    """Move to ``not_ready`` → the new generation.

    Atomic by construction: the rows and every per-mode real-pass authority are
    dropped by the same ``UPDATE`` that records the refusal, so no reader can
    observe empty rows beside a stale green (or the reverse).
    """
    with store.locked_session(session_id, tenant_id) as locked:
        authority = read_trial_authority(locked.data)
        generation = authority.generation + 1
        locked.merge(not_ready_payload(generation, latest))
        return generation


def complete_trial(
    store: TeamsSessionStore,
    session_id: str,
    tenant_id: str,
    *,
    generation: int,
    run_id: str,
    summary: dict[str, Any],
    mode_key: str,
    results: list[dict[str, Any]],
) -> None:
    """Move to ``executed`` under compare-and-set, or raise :class:`StaleTrialError`.

    The per-mode map is merged onto the status read UNDER THE LOCK, not onto a
    snapshot taken when the request began, so a sibling mode written meanwhile is
    not lost (the shallow-merge lost-update Stage 14 characterised). The generation
    is NOT moved: the rows belong to the revision the CAS matched.
    """
    # Senior review [P1]: BOTH halves of the token are mandatory, and each is type-checked
    # before it is compared. A bare ``generation < 1`` raised ``TypeError`` on ``None`` and
    # let ``True`` through (``isinstance(True, int)``), where ``true::bigint`` would fail
    # inside the predicate instead of failing the presentation.
    if isinstance(generation, bool) or not isinstance(generation, int) or generation < 1:
        raise StaleTrialError(
            f"a completion must present a generation from begin_trial, got {generation!r}"
        )
    # A ``None`` run id used to reach ``LockedSession.merge`` as "no expectation", which
    # silently DROPPED the run-id predicate and let the verdict land on the generation
    # alone — half a compare-and-set. Refused in the same class as a missing generation:
    # the caller did not present a start token, so the verdict is not written.
    if not isinstance(run_id, str) or not run_id.strip():
        raise StaleTrialError(
            f"a completion must present the run id from begin_trial, got {run_id!r}"
        )
    with store.locked_session(session_id, tenant_id) as locked:
        # Fail loud BEFORE the CAS if the row itself is uninterpretable: a corrupt
        # authority must not be reported as a mere race.
        read_trial_authority(locked.data)
        payload = executed_payload(
            locked.data.get("trial_status"),
            summary=summary,
            mode_key=mode_key,
            results=results,
        )
        affected = locked.merge(payload, expect_generation=generation, expect_run_id=run_id)
        if affected == 0:
            raise StaleTrialError(
                f"trial generation {generation} / run {run_id} is no longer the active "
                f"authority for session {session_id}; verdict discarded"
            )


__all__ = [
    "begin_trial", "complete_trial", "invalidate_trial", "record_not_ready",
    "mutate_with_trial_invalidation",
]
