"""An approval whose run ended can no longer be decided (#2111).

``Store.set_run_status`` closes a run's pending approvals (``cancelled``) when the run
ends (``runtime.run_waits``). This is the decide-side gate, part of
``routes_approvals._decidable`` so ``/decide``, the option loads and the chat card's
``decide_refusal`` all answer the same: 409 ``APPROVAL_RUN_ENDED`` for

* an approval already closed by its run (``cancelled``), and
* a still-``pending`` approval whose run has ended (``run_waits.run_has_ended``: a row
  the closing write never reached) — refused BEFORE anything is written, so no decision
  or signal goes to a run that is gone.

A decided row (``approved``/``rejected``) keeps the terminal re-delivery path.
"""
from __future__ import annotations

from typing import Any


def refuse_if_run_ended(store: Any, appr: dict, approval_id: str) -> None:
    from ..runtime.run_waits import run_has_ended
    from .errors import workflow_problem

    status = str(appr.get("status") or "")
    if status not in ("pending", "cancelled"):
        return
    run = (store.get_run(appr["run_id"]) or {}) if appr.get("run_id") else {}
    run_status = str(run.get("status") or "")
    if status == "pending" and not run_has_ended(run):
        return
    raise workflow_problem(
        "APPROVAL_RUN_ENDED",
        detail="Ca làm của phiếu này đã kết thúc nên phiếu không còn cần duyệt.",
        detail_en="The shift behind this approval has ended, so it no longer needs a decision.",
        resolution="Tải lại hộp duyệt; nếu vẫn cần làm việc này, mở một yêu cầu mới.",
        resolution_en="Reload the inbox; if the work is still needed, open a new request.",
        scope="approvals", phase="approval", resource_id=approval_id,
        extensions={"reason": "run_ended", "run_status": run_status or None})


__all__ = ["refuse_if_run_ended"]
