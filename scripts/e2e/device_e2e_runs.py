"""device_e2e_runs.py — which runs (and so which device jobs) belong to THIS lane.

Why this exists: the outbox leases a user's queued jobs to any of that user's
machines (`devices/jobs.py::lease`, scope `device_id IS NULL AND user_scope = ?`,
oldest first). A lane that takes "the next job it is handed" therefore picks up
whatever an earlier, interrupted run of the same lane left queued — and the job it
is actually waiting for is never seen, so every later wait expires (device1 29/35,
`docs/_handoff/teach-recorded-workflow-e2e-final-measure-2.md` §3).

The harness fix is two halves, both through the PUBLIC API only (no DB writes):

* **settle leftovers** at lane start and teardown: the lane user's own live runs of
  the lane's workflow are cancelled with `POST /runs/{run_id}/cancel`. Cancelling a
  run is the product's own way to end its device work: the lease transaction settles
  a job whose run ended (`jobs_transitions.settle_ended`) and the cancelled
  `edge_dispatch` activity settles it too — so nothing is left for the next run.
* **accept only own jobs**: `RunLedger.accept` is installed as `Machine.accept_job`;
  a leased job whose `run_id` is not the run the current scenario started is never
  processed. If it is the lane's own (this run or a leftover of the lane's
  workflow) its run is cancelled; anything else is left untouched and reported.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import device_e2e_lib as L

#: Run statuses `POST /runs/{id}/cancel` accepts (`_run_lifecycle_service.
#: assert_run_cancellable`). Anything else is already over — nothing to settle.
CANCELLABLE = frozenset({"running", "awaiting_approval", "awaiting_login"})
#: GET /runs is newest-first; a leftover is old, so look further than one page,
#: but bounded (a lane user with more history than this has a different problem).
_PAGE_SIZE = 200
_MAX_PAGES = 10


def own_live_runs(http: Any, session: Any, *, workflow_id: str) -> list[str]:
    """The lane user's live run ids of `workflow_id` (GET /runs is initiator-scoped
    for a non-admin, so this never sees another person's runs)."""
    found: list[str] = []
    for page in range(1, _MAX_PAGES + 1):
        answer = http.get("/runs", headers=session.headers,
                          params={"page": page, "page_size": _PAGE_SIZE})
        if answer.status_code != 200:
            raise RuntimeError(f"GET /runs refused: {answer.status_code} {answer.text[:200]}")
        body = answer.json()
        items = body.get("items") or []
        found += [str(r["run_id"]) for r in items
                  if r.get("workflow_id") == workflow_id and r.get("status") in CANCELLABLE]
        if page * _PAGE_SIZE >= int(body.get("total") or 0) or not items:
            break
    return found


def cancel_run(http: Any, session: Any, run_id: str) -> bool:
    """Cancel one run through the public route. True = cancelled now; False = it had
    already ended (409 CANCEL_INVALID_STATE). Any other answer fails loud."""
    answer = http.post(f"/runs/{run_id}/cancel", headers=session.headers)
    if answer.status_code == 200:
        return True
    if answer.status_code == 409:
        return False
    raise RuntimeError(f"POST /runs/{run_id}/cancel refused: "
                       f"{answer.status_code} {answer.text[:200]}")


def settle_leftovers(http: Any, session: Any, *, workflow_id: str = L.WORKFLOW_ID,
                     keep: frozenset[str] = frozenset()) -> list[str]:
    """Cancel every live run of the lane's workflow owned by the lane user, except
    `keep`. Returns the run ids actually cancelled."""
    return [run_id for run_id in own_live_runs(http, session, workflow_id=workflow_id)
            if run_id not in keep and cancel_run(http, session, run_id)]


@dataclass
class RunLedger:
    """The runs this lane started, and the one the current scenario waits on."""

    http: Any
    session: Any
    workflow_id: str = L.WORKFLOW_ID
    started: list[str] = field(default_factory=list)
    current: str = ""
    skipped: list[str] = field(default_factory=list)

    def start(self, *, file_name: str) -> str:
        """`L.start_run`, remembered: its job is the only one a scenario accepts next."""
        run_id = L.start_run(self.http, self.session, file_name=file_name)
        self.started.append(run_id)
        self.current = run_id
        return run_id

    def _is_lane_run(self, run_id: str) -> bool:
        if run_id in self.started:
            return True
        answer = self.http.get(f"/runs/{run_id}", headers=self.session.headers)
        return answer.status_code == 200 and \
            answer.json().get("workflow_id") == self.workflow_id

    async def accept(self, job: dict) -> bool:
        """`Machine.accept_job`: only the current scenario's run is processed."""
        run_id = str(job.get("run_id") or "")
        if run_id and run_id == self.current:
            return True
        self.skipped.append(str(job.get("job_id")))
        if run_id and self._is_lane_run(run_id):
            cancelled = cancel_run(self.http, self.session, run_id)
            note = "cancelled its run" if cancelled else "its run had already ended"
        else:
            note = "not this lane's workflow — left untouched"
        print(f"    {L.YELLOW}(skipped job {job.get('job_id')} of run {run_id or '?'}: "
              f"not the run this scenario started ({self.current or 'none'}); "
              f"{note}){L.RESET}")
        return False

    def settle(self, *, keep_current: bool = False) -> list[str]:
        """Cancel the lane's live runs (own + leftovers) — lane start / teardown."""
        keep = frozenset({self.current}) if keep_current and self.current else frozenset()
        return settle_leftovers(self.http, self.session, workflow_id=self.workflow_id,
                                keep=keep)
