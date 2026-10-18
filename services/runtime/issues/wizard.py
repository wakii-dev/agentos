"""Deep-link an issue into the RIGHT wizard step, with the evidence (R-23).

The owner must land where the mistake can actually be corrected, not on a generic
page. The target is resolved from facts, never guessed:

* the workflow's originating wizard session is ``workflows.activated_by_session``
  (the column the publish/activate path already writes);
* the wizard lives at ``/workflows/new/:sessionId`` and ``/workflows/new``
  (``services/ui-v2/src/App.tsx``; O-7 retired the ``/teams/*`` surface and the
  remaining ``/teams/*`` routes are bare ``<Navigate>`` redirects that DROP the
  query string, so this module must emit the canonical path directly — a redirect
  hop would silently lose ``?issue=…&step=…`` and land the owner on a blank
  wizard), and its steps are numbered **2–5** with
  phases ``propose(2) · orchestrate(3) · trial(4) · activate(5)``
  (``components/wizard/wizardResume.ts::STEP_PHASE``);
* a workflow with no originating session was not built by the wizard, so the
  honest target is its detail page ``/workflows/:id`` (``App.tsx:36``).

Which step, and why
-------------------
``wrong_output`` / ``wrong_skill`` / ``outdated`` are all "the chain does the
wrong thing" → step **3** (``orchestrate``), where the skills and their op-chain
are edited. An issue that disputes the EXPECTED RESULT (it carries ``expected``
but no ``step_id``) is a trial-data problem → step **4** (``trial``), where the
expected output is compared. Nothing else is inferred: ``other`` without a step
goes to step 3 too, which is where the owner can see the whole chain.

The returned ``wizard_path`` is ASCII lowercase kebab-case English (rules.md
§13.1), and the FE navigates with ``useNavigate`` — this module only computes the
path, it never asks for a redirect.
"""
from __future__ import annotations

import logging
from urllib.parse import urlencode

from . import IssueNotFound

logger = logging.getLogger("agentos.runtime.issues.wizard")

#: Wizard step numbers, from ``wizardResume.ts::STEP_PHASE`` — not invented here.
STEP_PROPOSE, STEP_ORCHESTRATE, STEP_TRIAL, STEP_ACTIVATE = 2, 3, 4, 5

STEP_PHASES = {STEP_PROPOSE: "propose", STEP_ORCHESTRATE: "orchestrate",
               STEP_TRIAL: "trial", STEP_ACTIVATE: "activate"}


def target_step(issue: dict) -> int:
    """Which wizard step can fix this issue (see the module docstring)."""
    if issue.get("step_id") or issue.get("skill_id"):
        return STEP_ORCHESTRATE
    if (issue.get("expected") or "").strip():
        return STEP_TRIAL
    return STEP_ORCHESTRATE


def _evidence(store, issue: dict, tenant_id: str) -> dict:
    """The run/step facts the owner needs to reproduce the report.

    Tenant-scoped reads; a missing run or step yields ``None`` rather than raising
    — the issue is still openable, just with less context (degrade-to-resolvable).
    ``evidence_refs`` stay POINTERS: the object-store payload is never inlined
    here, so a wrong result containing sensitive data is not copied into a second
    place.
    """
    run_id, step_id = issue.get("run_id"), issue.get("step_id")
    out: dict = {"refs": issue.get("evidence_refs") or [], "run": None, "step": None}
    if not run_id:
        return out
    with store._conn() as c:
        run = store._fetchone(
            c,
            "SELECT run_id, workflow_id, workflow_version_id, status, started_at, "
            "finished_at, error FROM runs WHERE run_id=%s AND tenant_id=%s",
            (run_id, tenant_id))
        step = None
        if step_id:
            step = store._fetchone(
                c,
                "SELECT step_id, step_type, skill_id, status, inputs_json, "
                "outputs_json, error, started_at, finished_at FROM run_steps "
                "WHERE run_id=%s AND step_id=%s AND tenant_id=%s "
                "ORDER BY id DESC LIMIT 1",
                (run_id, step_id, tenant_id))
    run_data = store._row(run)
    if run_data:
        out["run"] = {k: (v.isoformat() if hasattr(v, "isoformat") else v)
                      for k, v in run_data.items()}
    step_data = store._row(step, json_cols=["inputs_json", "outputs_json"])
    if step_data:
        out["step"] = {k: (v.isoformat() if hasattr(v, "isoformat") else v)
                       for k, v in step_data.items()}
    return out


def open_in_wizard(store, tenant_id: str, issue: dict) -> dict:
    """The deep-link contract for one issue.

    Shape (recorded as INTEGRATION REQUEST IR-L4 — the OpenAPI document carries no
    ``/issues/{id}/open-in-wizard`` yet)::

        {issue_id, workflow_id, workflow_version_id, run_id, step_id,
         step, phase, session_id, wizard_path, evidence:{run, step, refs}}

    ``wizard_path`` is relative and query-stringed so the FE can route it as-is;
    ``issue`` is carried in the query so the wizard can show "you are fixing this
    report" instead of the owner having to remember which one they opened.
    """
    issue_id = issue.get("issue_id")
    workflow_id = issue.get("workflow_id")
    session_id = None
    if workflow_id:
        with store._conn() as c:
            row = store._fetchone(
                c,
                "SELECT activated_by_session FROM workflows "
                "WHERE id=%s AND tenant_id=%s",
                (workflow_id, tenant_id))
        if not row:
            # The issue points at a workflow this tenant cannot see: the pointer is
            # dangling (or foreign), and silently returning a link to it would be a
            # cross-tenant leak.
            raise IssueNotFound(
                f"Không tìm thấy quy trình {workflow_id} của báo sai {issue_id}")
        session_id = (store._row(row) or {}).get("activated_by_session")
    step = target_step(issue)
    query = {"issue": issue_id or ""}
    if issue.get("step_id"):
        query["step_id"] = issue["step_id"]
    if session_id:
        query["step"] = str(step)
        path = f"/workflows/new/{session_id}?{urlencode(query)}"
    elif workflow_id:
        # Not wizard-built (or the session is gone): the workflow detail page is
        # the real place to act. No fabricated session id.
        path = f"/workflows/{workflow_id}?{urlencode(query)}"
    else:
        # Skill-only issue: the owner opens the wizard fresh at the chain step.
        query["step"] = str(step)
        if issue.get("skill_id"):
            query["skill_id"] = issue["skill_id"]
        path = f"/workflows/new?{urlencode(query)}"
    return {
        "issue_id": issue_id,
        "workflow_id": workflow_id,
        "workflow_version_id": issue.get("workflow_version_id"),
        "run_id": issue.get("run_id"),
        "step_id": issue.get("step_id"),
        "skill_id": issue.get("skill_id"),
        "session_id": session_id,
        "step": step,
        "phase": STEP_PHASES[step],
        "wizard_path": path,
        "evidence": _evidence(store, issue, tenant_id),
    }


__all__ = [
    "STEP_ACTIVATE",
    "STEP_ORCHESTRATE",
    "STEP_PHASES",
    "STEP_PROPOSE",
    "STEP_TRIAL",
    "open_in_wizard",
    "target_step",
]
