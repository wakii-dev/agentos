"""Shared teardown for the E2E lanes: retire every workflow a lane publishes (TD-0613).

Why it exists: a published workflow is a routing candidate. Activation writes its
intent examples, so a lane that leaves "e2e-ui-… Đối soát sao kê" published puts a
near-duplicate of a real workflow into its owner's intent corpus — which is exactly
how the intent golden lost two turns on 2026-10-20 (orchestrator re-verification of
tax-reconciliation-onboarding stage 3).

Two halves, both through the PUBLIC API as the lane's own user (never SQL writes):

* :class:`Published` — a lane records every id it publishes and retires them in a
  ``finally`` (``POST /workflows/{id}/deprecate``: it leaves ``published``, so the
  intent context stops offering it; the row and its runs are kept).
* :func:`retire_leftovers` — a crashed lane cannot run its ``finally``. At start a
  lane sweeps what an EARLIER run of the same kind left behind, matched by name and
  older than ``min_age_s`` so a run of the same lane in another slice is never hit.

Deprecate is owner-only on the API, so a sweep can only ever retire the caller's own
workflows; anything it cannot retire is returned, never swallowed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Iterable

#: Every lane artefact starts with this (``e2e-ui-``, ``e2e-recon-``, ``e2e-dev-`` …).
LANE_PREFIX = "e2e-"
#: Chat-compiled ephemeral plans (``intent/dispatch.insert_ephemeral_workflow`` — id
#: ``wf_eph_<hex>``, status ``published``, TTL-expired, never routable). A lane user's own
#: chat turns create them (e.g. an MCP read plan), so they are that lane's artefacts: every
#: sweep retires them too, or a re-run sees them as "still published" (E2E-2, intent_chat).
EPHEMERAL_PREFIX = "wf_eph_"
#: Default age before a matching workflow counts as a leftover, not a sibling run's.
LEFTOVER_AGE_S = 3600.0


def _age_s(item: dict) -> float:
    stamp = str(item.get("published_at") or item.get("created_at") or "")
    try:
        when = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - when).total_seconds()


def deprecate(http: Any, session: Any, workflow_id: str, *, reason: str) -> str:
    """Retire one workflow. Returns ``""`` on success, else a short error."""
    import httpx

    try:
        answer = http.post(f"/workflows/{workflow_id}/deprecate", headers=session.headers,
                           json={"reason": reason})
    except httpx.HTTPError as exc:   # transport down: report it, keep retiring the rest
        return f"{workflow_id}: {type(exc).__name__}: {exc}"
    if answer.status_code == 200:
        return ""
    return f"{workflow_id}: HTTP {answer.status_code} {answer.text[:160]}"


#: Run states after which there is nothing left to cancel.
TERMINAL_RUN = frozenset({"succeeded", "failed", "cancelled", "rejected", "timed_out"})


def cancel_live_run(http: Any, session: Any, run_id: str) -> str:
    """Cancel ``run_id`` unless it is already terminal. ``""`` = nothing left running."""
    import httpx

    try:
        state = http.get(f"/runs/{run_id}", headers=session.headers)
        if state.status_code == 200 and str(state.json().get("status")) in TERMINAL_RUN:
            return ""
        answer = http.post(f"/runs/{run_id}/cancel", headers=session.headers, json={})
    except httpx.HTTPError as exc:
        return f"{run_id}: {type(exc).__name__}: {exc}"
    return "" if answer.status_code == 200 else \
        f"{run_id}: cancel HTTP {answer.status_code} {answer.text[:160]}"


def published_by(http: Any, session: Any, username: str, *, q: str = "") -> list[dict]:
    """The caller's tenant workflows that are ``published`` and created by ``username``."""
    out: list[dict] = []
    page = 1
    while True:
        answer = http.get("/workflows", headers=session.headers,
                          params={"q": q, "page": page, "page_size": 200})
        answer.raise_for_status()
        body = answer.json()
        items = body.get("items") or []
        out += [w for w in items if w.get("status") == "published"
                and w.get("created_by") == username]
        if page * 200 >= int(body.get("total") or 0) or not items:
            return out
        page += 1


def retire_leftovers(
    http: Any, session: Any, username: str, *, match: Callable[[str], bool],
    reason: str, min_age_s: float = LEFTOVER_AGE_S, q: str = "",
) -> tuple[list[str], list[str]]:
    """Retire ``username``'s published workflows whose name ``match``es and that are
    older than ``min_age_s``, plus every ephemeral chat plan of theirs
    (:data:`EPHEMERAL_PREFIX`, any age). Returns ``(retired_ids, errors)``."""
    retired, errors = [], []
    for item in published_by(http, session, username, q=q):
        ephemeral = str(item.get("id") or "").startswith(EPHEMERAL_PREFIX)
        if not ephemeral and (not match(str(item.get("name") or ""))
                              or _age_s(item) < min_age_s):
            continue
        error = deprecate(http, session, str(item["id"]), reason=reason)
        (errors if error else retired).append(error or str(item["id"]))
    return retired, errors


@dataclass
class Published:
    """What one lane run published, retired on :meth:`retire_all` (call in ``finally``)."""

    http: Any
    session: Any
    reason: str
    ids: list[str] = field(default_factory=list)
    #: runs the lane started; any still live at teardown is cancelled, so a failed
    #: lane never leaves a run holding worker activity slots or queued machine jobs.
    runs: list[str] = field(default_factory=list)

    def add(self, workflow_id: str) -> str:
        if workflow_id and workflow_id not in self.ids:
            self.ids.append(workflow_id)
        return workflow_id

    def extend(self, workflow_ids: Iterable[str]) -> None:
        for workflow_id in workflow_ids:
            self.add(workflow_id)

    def add_run(self, run_id: str) -> str:
        if run_id and run_id not in self.runs:
            self.runs.append(run_id)
        return run_id

    def retire_all(self) -> list[str]:
        """Cancel live runs, retire every workflow; returns the errors (empty = clean)."""
        errors = [e for e in (cancel_live_run(self.http, self.session, rid)
                              for rid in self.runs) if e]
        errors += [e for e in (deprecate(self.http, self.session, wid, reason=self.reason)
                               for wid in self.ids) if e]
        if errors:
            print("  teardown could NOT retire: " + "; ".join(errors))
        return errors


__all__ = ["LANE_PREFIX", "LEFTOVER_AGE_S", "TERMINAL_RUN", "Published", "cancel_live_run",
           "deprecate", "published_by", "retire_leftovers"]
