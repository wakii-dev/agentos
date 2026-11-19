"""Operation contract + registry (skill-fidelity spec, R-03).

An *operation* is one parameterized, deterministic step inside a worker spec
(``merge`` / ``transform`` / ``reconcile`` / ``detect`` / ``report`` / ``fetch``).
The interpreter (``services/runtime/specs/interpreter.py``) resolves each
operation's ``input_ref`` to a concrete table (or tables), then dispatches to the
registered executor for that ``kind``. Dispatch is **fail-closed**: an unknown
kind raises — it never silently falls back to the legacy ``activities/tax.py``
path.

Contract (mirrors ``activities/`` but with schema-typed params):

    async def execute(params: dict, data: OpInput, ctx: OpContext) -> OpOutput

- ``params``  — the operation's ``params`` dict, already schema-validated.
- ``data``    — the resolved input: a ``pandas.DataFrame``, a ``list`` of frames
                (``merge``), a ``dict`` of named frames (``reconcile``), or
                ``None`` (``fetch``).
- ``ctx``     — shared :class:`OpContext` (expr engine, workspace, passthrough).
- returns     — a ``pandas.DataFrame`` (the canonical table) or a
                :class:`ReportArtifact` (terminal ``report`` op).

pandas is the table engine (dominant in this runtime — ``preview.py``,
``activities/tax.py``; avoids a second dataframe engine). Operations must be
deterministic: no wall-clock, no randomness, stable row order.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

import pandas as pd

from services.runtime.operation_errors import OperationError
from services.runtime.specs.expr_engine import ExprEngine

#: A resolved operation input.
OpInput = Any  # pd.DataFrame | list[pd.DataFrame] | dict[str, pd.DataFrame] | None
OpOutput = Any  # pd.DataFrame | ReportArtifact


class SessionNotBoundError(OperationError):
    """A browser-recording / live fetch op has NO login session bound to its worker.

    DETERMINISTIC and fail-closed: no retry can conjure a missing run-start binding —
    the user must bind / re-authenticate a session for the worker. Subclassing
    ``OperationError`` makes ``_is_deterministic_spec_error`` (workflow.py) mark it
    ``non_retryable``, so the run fails in SECONDS instead of retry-storming for many
    minutes (the "run sat in 'Đang chạy' for 30+ min then failed" bug). Carries
    ``worker_id`` + ``recording_id`` so the failed-run UI can offer a targeted
    "create + bind a login session for THIS step" call-to-action.
    """

    def __init__(self, message: str, *, op_id: str | None = None,
                 worker_id: str | None = None, recording_id: str | None = None) -> None:
        self.worker_id = worker_id
        self.recording_id = recording_id
        super().__init__(message, op_id=op_id, kind="fetch")


class AwaitingLoginError(SessionNotBoundError):
    """The runner has no LIVE login session of their OWN — resolvable by one action.

    Spec ``docs/specs/v3-teach-byot.html`` O-5. Distinct from its parent on purpose:
    ``SessionNotBoundError`` means "this step has no session bound at all" (a wiring
    gap an admin fixes), while this means "the session exists but belongs to somebody
    else / has expired, and the ONE person who can fix it is the person this run acts
    for". The shift therefore does not end — it parks in ``awaiting_login`` until that
    person logs in (``session_resume``).

    Why a separate CLASS and not a flag on the parent: Temporal preserves only the
    failure's TYPE NAME and message across the activity boundary
    (``ApplicationError(str(exc), type=type(exc).__name__)`` in ``workflow.py``), so
    the class name is the only reliable way for the deterministic workflow body to
    tell "wait for a login" apart from "fail the run" — matching on message text
    would break the first time the copy is reworded.

    Staying a subclass keeps every existing consumer correct without a change:
    ``_is_deterministic_spec_error`` still marks it ``non_retryable`` (surface in
    seconds, no retry storm — the wait is the workflow's job, not the retry policy's),
    and the run page still classifies it as a SESSION failure with a login CTA.

    #2327 H-27: ``str(exc)`` is what Temporal logs (traceback, Log Center) and carries across
    the activity boundary, so the raiser passes a NAME-FREE ``message``
    (``session_runner_gate.awaiting_login_log_message``) and the words the person reads —
    their name included — as :attr:`user_message` (inbox task, ``awaiting_login`` status and
    the step's error row, see ``workflow_step_policy.step_error_text``). Logs identify the
    person by the opaque run / task ids they already carry.
    """

    def __init__(self, message: str, *, user_message: str | None = None,
                 on_behalf_of: str | None = None, **kw: Any) -> None:
        self.user_message = user_message or message
        self.on_behalf_of = on_behalf_of
        super().__init__(message, **kw)


class UnknownOperationKind(OperationError):
    """The operation ``kind`` is not in the registry (fail-closed)."""


@dataclass
class OpContext:
    """Shared, immutable-ish context handed to every operation."""

    expr: ExprEngine
    workspace: Path | None = None
    #: Free-form passthrough (store, tenant_id, principal, fixtures…). Operations
    #: must not mutate shared state through this.
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class ReportArtifact:
    """Terminal output of a ``report`` operation — describes a produced report.

    The bytes are not written here (that is an action with I/O); the artifact
    carries enough to render or persist it downstream, and keeps the data frame
    so a trial can still inspect it.
    """

    format: str
    filename: str | None
    columns: list[str]
    row_count: int
    frame: pd.DataFrame | None
    # Inline projection and private downloadable payloads for generic delivery.
    text: str | None = None
    deliveries: tuple[Any, ...] = ()
    # Immutable, branch-specific provenance snapshot. ``None`` preserves the exact
    # legacy export path; only the xlsx materializer consumes this sidecar.
    column_lineage: Any | None = None
    # Grouped image deliverable (#2297): ``{group_by, groups, max_groups, over_cap, values}`` of
    # the first ``split_by`` deliverable; ``None`` (absent from the public form) otherwise.
    split: dict[str, Any] | None = None

    def public_dict(self) -> dict[str, Any]:
        """The artifact's PUBLIC dict form — the ONE projection every boundary uses.

        Two independent projections used to exist (``vars(artifact)`` in the perf
        spill mirror and an explicit field list in ``jsonsafe_outputs._coerce``); the
        moment ``column_lineage`` was added they diverged and the in-process sidecar
        leaked into persisted ``outputs_json`` as a Python ``repr`` string. Keeping
        the projection ON the object means a new field is private by default: it only
        reaches JSON when it is listed here on purpose.
        """
        public = {
            "format": self.format,
            "filename": self.filename,
            "columns": self.columns,
            "row_count": self.row_count,
            "frame": self.frame,
            "text": self.text,
            "deliverables": [
                value.public_dict() if hasattr(value, "public_dict") else value
                for value in self.deliveries
            ],
        }
        # The file a later step takes (``${<step>.report.ref}``); absent for every other report.
        ref = next((d.ref for d in self.deliveries if getattr(d, "ref", None)), None)
        public = {**public, "ref": ref} if ref else public
        return {**public, "split": dict(self.split)} if self.split is not None else public


#: ``(params, data, ctx) -> awaitable output``.
OperationFn = Callable[[dict, OpInput, OpContext], Awaitable[OpOutput]]

#: kind -> executor. Populated by ``register`` at import time.
REGISTRY: dict[str, OperationFn] = {}
ACCEPTED_CONTENT_KINDS: dict[str, frozenset[str]] = {}


def register(kind: str, *, accepted_content_kinds: frozenset[str] = frozenset({"table"})) -> Callable[[OperationFn], OperationFn]:
    """Decorator registering an operation executor under ``kind``."""

    def deco(fn: OperationFn) -> OperationFn:
        if kind in REGISTRY:
            raise ValueError(f"operation kind {kind!r} already registered")
        REGISTRY[kind] = fn
        ACCEPTED_CONTENT_KINDS[kind] = accepted_content_kinds
        return fn

    return deco


def get(kind: str) -> OperationFn:
    """Look up an executor; raise :class:`UnknownOperationKind` if absent."""
    try:
        return REGISTRY[kind]
    except KeyError:
        raise UnknownOperationKind(
            f"no operation registered for kind {kind!r}; known: {sorted(REGISTRY)}",
            kind=kind,
        ) from None


def known_kinds() -> list[str]:
    return sorted(REGISTRY)


def accepted_content_kinds(kind: str) -> frozenset[str]:
    return ACCEPTED_CONTENT_KINDS.get(kind, frozenset({"table"}))
