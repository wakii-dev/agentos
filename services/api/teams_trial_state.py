"""Trial-verdict lifecycle rules for the team-session persistence owner.

MR394 Stage 18 / Package 3B. PURE logic — no I/O, no SQL, no store import. The
transaction-scoped transitions live in ``_teams_trial_transitions``; the row and
its connection live in ``teams_session_store``.

The state machine
-----------------
``team_sessions.data`` carries two top-level JSONB authority keys (no DDL — the
column is already ``jsonb``):

  * ``trial_generation``  — a monotonically increasing integer revision of the
    trial verdict. ABSENT means generation 0 (a legacy row), never a fabricated
    zero written back; a non-integer value is MALFORMED and fails loud.
  * ``active_trial_run_id`` — the id of the run currently allowed to write a
    verdict, or ``None``/absent when no run is in flight.

Three named states, each reached by exactly one named transition:

  ==============  ===========================================================
  state           persisted shape
  ==============  ===========================================================
  ``no_verdict``  ``trial_status={}``, ``trial_results=[]``, no active run
  ``not_ready``   ``trial_status={"latest": {...not_ready...}}`` ONLY (every
                  prior per-mode real-pass authority dropped),
                  ``trial_results=[]``, no active run
  ``executed``    ``trial_status`` carries the latest + per-mode summary and
                  ``trial_results`` the rows of THAT generation, no active run
  ==============  ===========================================================

``pending`` is the transient shape between :func:`start_payload` and the
completion compare-and-set: generation N with a non-null ``active_trial_run_id``.

Fail-loud matrix (never silently coerced — R-06 / harness "no silent-wrong")
---------------------------------------------------------------------------
  ============================================  =============================
  write                                          raised
  ============================================  =============================
  ``trial_generation`` on the row is not an      :class:`MalformedTrialStateError`
  integer (or is negative / a bool)
  ``active_trial_run_id`` on the row is not a    :class:`MalformedTrialStateError`
  string and not null
  ``trial_status`` on the row is neither an      :class:`MalformedTrialStateError`
  object nor null
  a caller patches a lifecycle key through the   :class:`ContradictoryTrialWriteError`
  generic write door
  a caller writes an EMPTY verdict together      :class:`ContradictoryTrialWriteError`
  with NON-EMPTY rows (the mirror pair — a
  real verdict beside zero rows — is LEGAL)
  a compare-and-set is asked for with only       :class:`ContradictoryTrialWriteError`
  ONE of (generation, run id)
  a completion presents no start token (a        :class:`StaleTrialError`
  generation < 1 or a blank/absent run id)
  a completion whose generation / active run     :class:`StaleTrialError`
  id no longer match (CAS rowcount 0)
  ============================================  =============================
"""
from __future__ import annotations

from typing import Any, NamedTuple
from uuid import uuid4

#: The two top-level JSONB keys that hold the trial authority. Only the named
#: transitions in ``_teams_trial_transitions`` may write them.
GENERATION_KEY = "trial_generation"
ACTIVE_RUN_KEY = "active_trial_run_id"
LIFECYCLE_KEYS = (GENERATION_KEY, ACTIVE_RUN_KEY)

#: The two halves of one verdict (TD-0030) — they share a lifecycle.
STATUS_KEY = "trial_status"
RESULTS_KEY = "trial_results"

#: Values that mean "this half holds no verdict".
_EMPTY_STATUS = ({}, None)
_EMPTY_RESULTS = ([], None)


class TrialStateError(RuntimeError):
    """Base for every trial-lifecycle refusal. Never raised directly."""


class MalformedTrialStateError(TrialStateError):
    """The persisted authority cannot be interpreted — refuse, never guess.

    Raised while a row lock is held, so the transaction rolls back and no partial
    write survives.
    """


class ContradictoryTrialWriteError(TrialStateError):
    """The requested write cannot be a legal state of the machine."""


class StaleTrialError(TrialStateError):
    """A completion lost the race: a newer start or an invalidation already moved
    the authority on, so this verdict is not written at all."""


class TrialAuthority(NamedTuple):
    """The authority read off one row. ``generation`` 0 + ``active_run_id`` None is
    the legacy/absent reading, which is NOT written back by reading it."""

    generation: int
    active_run_id: str | None


class TrialStartToken(NamedTuple):
    """What a start transition returns and a completion must present back."""

    generation: int
    run_id: str


def new_trial_run_id() -> str:
    """A fresh globally-unique active-run id. Two competing starts therefore never
    collide, so the loser's completion cannot match the winner's predicate."""
    return f"trun_{uuid4().hex}"


def read_trial_authority(blob: dict[str, Any]) -> TrialAuthority:
    """Interpret the authority keys of ``blob``.

    Absent → ``TrialAuthority(0, None)`` (legacy row: generation 0, no active run).
    Anything that is not an ``int >= 0`` / not a ``str`` fails loud —
    ``bool`` is rejected explicitly because ``isinstance(True, int)`` is true.
    """
    generation = blob.get(GENERATION_KEY)
    if generation is None and GENERATION_KEY not in blob:
        generation_value = 0
    elif generation is None:
        # An explicit null is not a generation. Distinguished from absence on
        # purpose: absence is a legacy row, null is a corrupt write.
        raise MalformedTrialStateError(
            f"{GENERATION_KEY} is null; expected an absent key or a non-negative integer"
        )
    elif isinstance(generation, bool) or not isinstance(generation, int):
        raise MalformedTrialStateError(
            f"{GENERATION_KEY} must be a non-negative integer, got "
            f"{type(generation).__name__}"
        )
    elif generation < 0:
        raise MalformedTrialStateError(
            f"{GENERATION_KEY} must be a non-negative integer, got {generation}"
        )
    else:
        generation_value = generation

    active = blob.get(ACTIVE_RUN_KEY)
    if active is not None and not isinstance(active, str):
        raise MalformedTrialStateError(
            f"{ACTIVE_RUN_KEY} must be a string or null, got {type(active).__name__}"
        )
    if isinstance(active, str) and not active.strip():
        raise MalformedTrialStateError(f"{ACTIVE_RUN_KEY} must not be blank")
    return TrialAuthority(generation_value, active)


def _clears_status(patch: dict[str, Any]) -> bool:
    return STATUS_KEY in patch and patch[STATUS_KEY] in _EMPTY_STATUS


def _clears_results(patch: dict[str, Any]) -> bool:
    return RESULTS_KEY in patch and patch[RESULTS_KEY] in _EMPTY_RESULTS


def assert_no_lifecycle_keys(patch: dict[str, Any]) -> None:
    """The generic write door must not carry authority keys.

    Only the named transitions may move ``trial_generation`` /
    ``active_trial_run_id``; a route that sets them directly would defeat the
    compare-and-set, so it is refused instead of merged.
    """
    offenders = sorted(key for key in LIFECYCLE_KEYS if key in patch)
    if offenders:
        raise ContradictoryTrialWriteError(
            f"{', '.join(offenders)} may only be written by a named trial transition "
            "(begin_trial / invalidate_trial / record_trial_not_ready / complete_trial)"
        )


def assert_verdict_halves_agree(patch: dict[str, Any]) -> None:
    """Refuse the one explicit pair that cannot be a state of the machine.

    ``trial_status`` empty while ``trial_results`` carries rows is the TD-0030 bug
    verbatim: the FE renders a red banner citing a column the user already fixed.
    Before Package 3B the store honoured it silently whenever BOTH keys were
    explicit; now it fails loud.

    The mirror pair (a real verdict with zero rows) is LEGAL and deliberately not
    refused — both ``not_ready`` and an executed run over an empty team produce it.
    """
    if STATUS_KEY not in patch or RESULTS_KEY not in patch:
        return
    if _clears_status(patch) and not _clears_results(patch):
        rows = patch[RESULTS_KEY]
        # Senior review [P2]: the count is for the MESSAGE only. A non-sized value
        # (``trial_results=5``) used to raise ``TypeError`` from this f-string, replacing
        # the typed refusal with an opaque one — the refusal must never depend on the
        # shape of the thing being refused.
        try:
            count: Any = len(rows)
        except TypeError:
            count = repr(rows)
        raise ContradictoryTrialWriteError(
            f"{STATUS_KEY} is empty while {RESULTS_KEY} carries "
            f"{count} row(s) — the two halves of one verdict must "
            "share a lifecycle; use invalidate_trial to clear both"
        )


def is_invalidating_patch(patch: dict[str, Any]) -> bool:
    """True when ``patch`` clears the verdict, i.e. it IS the no-verdict transition.

    Every wizard reset (propose, spec edit, graph op, undo, re-analyze) already
    expresses itself this way, so recognising the shape at the single write door
    routes all of them through the locked transition without a per-route branch.

    When BOTH halves are explicit the caller's intent is authoritative and both must
    be empty to count as a clear: a real verdict beside zero rows is a legal state
    (``not_ready``, and an executed run over an empty team), not an invalidation. The
    inverse pair — empty verdict beside real rows — never reaches here; it is refused
    by :func:`assert_verdict_halves_agree`.
    """
    status_present = STATUS_KEY in patch
    results_present = RESULTS_KEY in patch
    if status_present and results_present:
        return _clears_status(patch) and _clears_results(patch)
    return _clears_status(patch) or _clears_results(patch)


def no_verdict_payload(generation: int) -> dict[str, Any]:
    """The ``no_verdict`` state at ``generation``: both halves empty, no active run."""
    return {
        GENERATION_KEY: generation,
        ACTIVE_RUN_KEY: None,
        STATUS_KEY: {},
        RESULTS_KEY: [],
    }


def not_ready_payload(generation: int, latest: dict[str, Any]) -> dict[str, Any]:
    """The ``not_ready`` state at ``generation``.

    ``trial_status`` is REPLACED by ``{"latest": latest}`` — the whole per-mode map
    goes, so a previously green ``mode_b`` can no longer satisfy the publish gate
    for this proposal revision. ``trial_results`` is emptied in the SAME payload,
    hence the same statement and the same transaction: there is no window in which
    the rows and the verdict disagree.
    """
    if not isinstance(latest, dict):
        raise ContradictoryTrialWriteError("not-ready latest must be an object")
    return {
        GENERATION_KEY: generation,
        ACTIVE_RUN_KEY: None,
        STATUS_KEY: {"latest": dict(latest)},
        RESULTS_KEY: [],
    }


def start_payload(generation: int, run_id: str) -> dict[str, Any]:
    """The ``pending`` shape: bump the revision and claim the run id."""
    return {GENERATION_KEY: generation, ACTIVE_RUN_KEY: run_id}


def executed_payload(
    prior_status: dict[str, Any] | None,
    *,
    summary: dict[str, Any],
    mode_key: str,
    results: list[dict[str, Any]],
) -> dict[str, Any]:
    """The ``executed`` state: ``latest`` + the per-mode slot, plus this run's rows.

    ``prior_status`` is the value read UNDER THE ROW LOCK, not a snapshot taken at
    the start of the request, so merging the per-mode slot cannot lose a sibling
    mode written meanwhile (the shallow-merge lost-update characterised in Stage
    14). ``trial_generation`` is deliberately absent from the payload: the rows
    belong to the generation the compare-and-set matched, so it must not move.
    """
    if mode_key not in ("mode_a", "mode_b"):
        raise ContradictoryTrialWriteError(f"unknown trial mode slot {mode_key!r}")
    if not isinstance(summary, dict):
        raise ContradictoryTrialWriteError("executed summary must be an object")
    # ``prior_status`` comes off the ROW, so a corrupt value is malformed PERSISTED state,
    # not a bad request — senior review [P2]: ``dict("corrupt")`` used to raise a bare
    # ``ValueError`` here, the one shape in the matrix that failed loud but untyped.
    if prior_status is not None and not isinstance(prior_status, dict):
        raise MalformedTrialStateError(
            f"{STATUS_KEY} on the row must be an object or null, got "
            f"{type(prior_status).__name__}"
        )
    status = dict(prior_status or {})
    status["latest"] = summary
    status[mode_key] = summary
    return {STATUS_KEY: status, RESULTS_KEY: list(results or []), ACTIVE_RUN_KEY: None}


__all__ = [
    "ACTIVE_RUN_KEY",
    "GENERATION_KEY",
    "LIFECYCLE_KEYS",
    "RESULTS_KEY",
    "STATUS_KEY",
    "ContradictoryTrialWriteError",
    "MalformedTrialStateError",
    "StaleTrialError",
    "TrialAuthority",
    "TrialStartToken",
    "TrialStateError",
    "assert_no_lifecycle_keys",
    "assert_verdict_halves_agree",
    "executed_payload",
    "is_invalidating_patch",
    "new_trial_run_id",
    "no_verdict_payload",
    "not_ready_payload",
    "read_trial_authority",
    "start_payload",
]
