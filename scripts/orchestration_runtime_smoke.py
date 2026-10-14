"""Live-cluster orchestration runtime smoke (MR-Q / G-1, BONUS).

Runs INSIDE a pod (uses the pod's own AGENTOPS_DB_URL + AGENTOPS_TEMPORAL_HOST;
no secret extraction) to spot-check that the orchestration fixes hold against the
REAL deployed Temporal service + Postgres — the live counterpart of the
``services/tests/runtime_proof`` WorkflowEnvironment proofs.

Run:
    kubectl exec -n ho-agentops deploy/agentops-api -- \
        python3 scripts/orchestration_runtime_smoke.py

What it checks (read-only against the SoT, self-cleaning rows):
  * P0-2/P0-3 — ``create_scheduled_run`` mints a VISIBLE, tenant-stamped ``runs``
    row (the cron audit trail) — exercised directly (the DB-I/O activity body),
    not the full Schedule, so it is safe to run repeatedly in prod.
  * Hazard-2 / P3-1 — the ``set_run_status`` terminal guard refuses to clobber a
    ``cancelled`` run to ``failed`` on REAL Postgres (the int-into-BOOLEAN /
    terminal-guard gap SQLite masks).
  * MR-E / P1-2 — a ``policy_decisions`` row persists on REAL Postgres (the
    SQLite-only-columns bug that silently no-persisted on prod).

The full WorkflowEnvironment proofs (which stand up a worker) are the primary
deliverable; this script is the operational confidence check that the SAME
behaviours hold against the live backends. Exit 0 = all checks pass.
"""
from __future__ import annotations

import sys
import uuid

from services.runtime.store import PgStore, Store

FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'PASS' if cond else 'FAIL'}  {name}"
          + (f"  — {detail}" if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


def main() -> int:
    store = Store()  # uses AGENTOPS_DB_URL → real Postgres in-pod
    if not isinstance(store, PgStore):
        print("REFUSING: not a PgStore — AGENTOPS_DB_URL is not postgresql. This "
              "smoke must run on REAL Postgres in-cluster. Aborting.")
        return 2
    print(f"Store dialect: {store.dialect} (real Postgres) — orchestration smoke\n")

    tag = f"orchsmoke_{uuid.uuid4().hex[:8]}"
    run_ids: list[str] = []
    try:
        # ── P0-2/P0-3: a scheduled run row is VISIBLE + tenant-stamped ──────────
        rid = store.create_run(
            workflow_id=tag, workflow_version="1.0.0",
            inputs={"chain": "fptshop"}, workspace="/tmp/orchsmoke",
            initiator="scheduler")
        run_ids.append(rid)
        row = store.get_run(rid)
        check("P0-2 scheduled run row visible", row is not None)
        check("P0-3 run tenant-stamped from chain",
              bool(row) and row["tenant_id"] == "fptshop",
              detail=f"tenant_id={row.get('tenant_id') if row else None!r}")
        items, _ = store.list_runs(page=1, page_size=50, tenant_id="fptshop")
        check("P0-2 scheduled run appears in tenant list_runs",
              rid in {r["run_id"] for r in items})

        # ── Hazard-2 / P3-1: terminal guard on REAL Postgres ───────────────────
        store.set_run_status(rid, "cancelled", error="Cancelled by user")
        store.set_run_status(rid, "failed", error="late clobber attempt")
        after = store.get_run(rid)
        check("Hazard-2 cancelled survives a late failed write",
              bool(after) and after["status"] == "cancelled",
              detail=f"status={after.get('status') if after else None!r}")

        # ── MR-E / P1-2: a policy_decisions row persists on REAL Postgres ──────
        from services.runtime.activities.governance import (
            _decision_invocation_id, _persist_decision,
        )
        inv = _persist_decision(
            rid, {"policy_name": tag, "policy_version": "1.0.0",
                  "effect": "deny", "reason": "smoke",
                  "accountable_role": "finance.tax_lead",
                  "decision_hash": "h", "input_hash": "i"},
            task_id="gate", store=store)
        with store._conn() as c:
            prow = store._fetchone(
                c, "SELECT effect FROM policy_decisions WHERE invocation_id=%s",
                (inv,))
        check("MR-E policy_decisions row persisted on Postgres",
              prow is not None and dict(prow)["effect"] == "deny")
        check("MR-E invocation_id is deterministic",
              inv == _decision_invocation_id(rid, "gate"))
    finally:
        # Self-clean (a failure leaves rows for forensics is not desired in prod;
        # clean unconditionally — the assertions already captured the verdicts).
        for rid in run_ids:
            try:
                with store._conn() as c:
                    store._exec(c, "DELETE FROM policy_decisions WHERE policy_name=%s",
                                (tag,))
                    store._exec(c, "DELETE FROM audit_events WHERE run_id=%s", (rid,))
                    store._exec(c, "DELETE FROM runs WHERE run_id=%s", (rid,))
            except Exception as exc:  # noqa: BLE001 - cleanup is best-effort
                print(f"  (cleanup warning for {rid}: {exc})")

    print()
    if FAILED:
        print(f"SMOKE FAILED: {len(FAILED)} check(s) — {FAILED}")
        return 1
    print("SMOKE PASSED: all orchestration runtime checks hold on live backends.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
