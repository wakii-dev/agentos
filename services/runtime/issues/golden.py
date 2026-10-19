"""A reported error becomes a regression ("golden") case (R-23).

> "case báo sai thành ví dụ golden … golden cũ + case mới PASS trước publish"

What this is — and what it deliberately is not
----------------------------------------------
There is **no new table**. A regression case is a *projection* of the ``issues``
row that already stores every fact a case needs: the inputs that produced it
(``runs.inputs_json``), the step that produced it, the version it was produced on,
what the person expected instead, and pointers to the stored evidence. Minting a
``golden_cases`` table would create a second copy that drifts from the issue the
moment anyone edits ``expected`` — and the issue is the thing the reporter and
owner actually work with.

So: :func:`golden_case_from_issue` derives the case deterministically (same issue
⇒ byte-identical case, including a stable ``case_id`` that is the issue id — the
natural key), and :func:`regression_suite` returns the whole set for a workflow —
"golden cũ" (cases already proven fixed on an earlier version) plus "case mới"
(cases not yet proven).

The gate
--------
:func:`pending_cases` is the deterministic check a publish path calls: the cases
of this workflow that are **not yet proven on a published version**. A case counts
as proven only when its issue reached ``fixed`` AND carries
``fixed_in_version_id`` — a status alone is a claim, the version id is evidence
(``store.patch_issue`` enforces that pairing).

It is exposed and tested, but NOT wired as a hard refusal inside
``POST /workflows/{id}/publish``: every workflow with an open report would
instantly become unpublishable, which changes the behaviour of a route the UI
already calls, on data that exists today. Turning it into a refusal is the trial
task's call once a trial can actually RUN a case — recorded as IR-L6. Until then
the owner sees the pending set at ``GET /issues/regressions``.
"""
from __future__ import annotations

import logging
from typing import Any

from . import OPEN_STATUSES

logger = logging.getLogger("agentos.runtime.issues.golden")

#: Case source marker — a case derived from a human report, as opposed to one an
#: author wrote by hand. Keeps the two distinguishable in a suite.
SOURCE_ISSUE = "issue"


def golden_case_from_issue(issue: dict, *, run_inputs: Any = None) -> dict:
    """One ``issues`` row → one regression case (pure, deterministic).

    ``case_id`` IS the issue id: one report is one case, so the case cannot be
    duplicated by running this twice, and the case always links back to the human
    who reported it.

    ``inputs`` come from the RUN that produced the wrong result when the caller
    loads them (:func:`regression_suite` does). They are the only way to re-run
    the case; an absent run leaves ``inputs=None``, which marks the case as
    "not replayable yet" instead of pretending an empty input set is the truth.
    """
    return {
        "case_id": issue.get("issue_id"),
        "source": SOURCE_ISSUE,
        "kind": issue.get("kind"),
        "workflow_id": issue.get("workflow_id"),
        "skill_id": issue.get("skill_id"),
        "step_id": issue.get("step_id"),
        "observed_on_version_id": issue.get("workflow_version_id"),
        "run_id": issue.get("run_id"),
        "inputs": run_inputs,
        "expected": issue.get("expected"),
        "description": issue.get("description"),
        "evidence_refs": issue.get("evidence_refs") or [],
        "reported_by": issue.get("reporter_sub"),
        "reported_at": issue.get("created_at"),
        # Proven = the owner declared it fixed AND named the version that fixes it.
        "proven_on_version_id": issue.get("fixed_in_version_id"),
        "proven": bool(issue.get("status") == "fixed"
                       and issue.get("fixed_in_version_id")),
        "replayable": bool(run_inputs is not None
                           and (issue.get("expected") or "").strip()),
    }


def _run_inputs(store, tenant_id: str, run_ids: list[str]) -> dict[str, Any]:
    """``{run_id: inputs_json}`` for a set of runs — ONE batch query, tenant-scoped.

    Batched on purpose: a suite of N cases must not become N round-trips (the N+1
    the workflows list already had to fix).
    """
    if not run_ids:
        return {}
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT run_id, inputs_json FROM runs "
            "WHERE tenant_id=%s AND run_id = ANY(%s)",
            (tenant_id, run_ids))
    out: dict[str, Any] = {}
    for row in rows:
        data = store._row(row, json_cols=["inputs_json"]) or {}
        if data.get("run_id"):
            out[data["run_id"]] = data.get("inputs_json")
    return out


def regression_suite(store, tenant_id: str, workflow_id: str) -> dict:
    """Every issue-derived case for a workflow → ``{cases, proven, pending, …}``.

    This is the "golden cũ + case mới" set in one place: ``proven`` are the cases
    an earlier fix already closed (they must keep passing), ``pending`` are the
    ones the next version has to close.
    """
    from .store import serialize
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT * FROM issues WHERE tenant_id=%s AND workflow_id=%s "
            "ORDER BY created_at ASC, id ASC",
            (tenant_id, workflow_id))
    issues = [serialize(store._row(r, json_cols=["evidence_refs"]) or {})
              for r in rows]
    inputs = _run_inputs(store, tenant_id,
                         [i["run_id"] for i in issues if i.get("run_id")])
    cases = [golden_case_from_issue(i, run_inputs=inputs.get(i.get("run_id")))
             for i in issues]
    proven = [c for c in cases if c["proven"]]
    pending = [c for c in cases if not c["proven"]]
    return {
        "workflow_id": workflow_id,
        "cases": cases,
        "proven": proven,
        "pending": pending,
        "total": len(cases),
        "proven_count": len(proven),
        "pending_count": len(pending),
        # How many pending cases can actually be replayed today (inputs + expected
        # present). The difference from ``pending_count`` is the honest measure of
        # how much of the suite is still only a human description.
        "replayable_pending_count": len([c for c in pending if c["replayable"]]),
    }


def pending_cases(store, tenant_id: str, workflow_id: str) -> list[dict]:
    """Cases of this workflow not yet proven on a published version (the gate set).

    Reads the issue statuses directly: anything still in
    :data:`~services.runtime.issues.OPEN_STATUSES`, plus anything marked fixed
    without a version id (which ``patch_issue`` refuses to create, so a row like
    that can only be legacy data — surfaced rather than ignored).
    """
    suite = regression_suite(store, tenant_id, workflow_id)
    return suite["pending"]


def unresolved_summary(store, tenant_id: str, workflow_id: str) -> dict:
    """A one-line verdict a publish path (or a reviewer) can act on.

    Returns ``{ok, pending_count, open_count, pending_case_ids}``. ``ok`` is simply
    "nothing pending" — deterministic, no model call, no threshold to tune.
    """
    suite = regression_suite(store, tenant_id, workflow_id)
    open_count = len([c for c in suite["pending"]
                      if not c["proven_on_version_id"]])
    return {
        "ok": suite["pending_count"] == 0,
        "pending_count": suite["pending_count"],
        "open_count": open_count,
        "open_statuses": list(OPEN_STATUSES),
        "pending_case_ids": [c["case_id"] for c in suite["pending"]],
    }


__all__ = [
    "SOURCE_ISSUE",
    "golden_case_from_issue",
    "pending_cases",
    "regression_suite",
    "unresolved_summary",
]
