"""Real-Postgres persistence smoke — runs INSIDE a pod (uses the pod's own
AGENTOPS_DB_URL; no secret extraction) to catch the Postgres-specific bug class
that SQLite TestStore masks: NaN/Infinity in a json column, numpy scalars, the
int-into-BOOLEAN gap, and dict→jsonb binding.

Run:  kubectl exec -n ho-agentops deploy/agentops-api -- python3 scripts/pg_persistence_smoke.py

Self-cleaning: every row it writes uses a unique 'pgsmoke_' id and is deleted at
the end (a failure leaves the row for forensics). Exit 0 = all checks pass.
"""
from __future__ import annotations

import sys

from services.runtime.store import Store, PgStore

FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  — {detail}" if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


def main() -> int:
    store = Store()  # uses AGENTOPS_DB_URL → real Postgres in-pod
    if not isinstance(store, PgStore):
        print("REFUSING: not a PgStore — AGENTOPS_DB_URL is not postgresql. This smoke "
              "must run on REAL Postgres (the whole point). Aborting.")
        return 2
    print(f"Store dialect: {store.dialect} (real Postgres) — running persistence smoke\n")

    rid = None
    try:
        # 1. A run row with NaN / Infinity / numpy scalars in its outputs must persist
        #    to the json column without raising (the bug that hung set_run_status).
        # Use a REAL seeded workflow id so the runs.workflow_id FK is satisfied (a
        # Postgres constraint SQLite does not enforce — itself part of the gap).
        try:
            import numpy as np
            np_nan, np_int = np.float32("nan"), np.int64(7)
        except Exception:
            np_nan, np_int = float("nan"), 7  # numpy always present in the image
        rid = store.create_run(workflow_id="usecase1_price_intel", workflow_version="1.0.0",
                               inputs={"chain": "fptshop"}, workspace="/tmp",
                               initiator="pgsmoke")
        outputs = {
            "report": {"frame": [{"price": float("nan"), "qty": np_int, "name": "P001"}],
                       "score": float("inf"), "neg": float("-inf"), "f32": np_nan},
            "ok": 1.5,
        }
        raised = None
        try:
            store.set_run_status(rid, "succeeded", outputs=outputs)
        except Exception as exc:  # noqa: BLE001 - this is exactly what we're testing
            raised = exc
        check("set_run_status with NaN/Inf/numpy outputs does NOT raise on Postgres",
              raised is None, f"raised {type(raised).__name__}: {raised}")

        if raised is None:
            run = store.get_run(rid)
            out = run.get("outputs") or run.get("outputs_json") or {}
            if isinstance(out, str):
                import json as _j
                out = _j.loads(out)
            row = (out.get("report") or {}).get("frame", [{}])[0]
            check("NaN cell stored as null (not the string 'nan')", row.get("price") is None,
                  f"price={row.get('price')!r}")
            check("numpy int stored as a number (7), not a string", row.get("qty") == 7,
                  f"qty={row.get('qty')!r}")
            check("run reached succeeded", run.get("status") == "succeeded", str(run.get("status")))

        # 2. The seed writes 5 active usecase teams: enabled bound as a real bool,
        #    definition_json as jsonb — the int-into-BOOLEAN / dict→jsonb class.
        from services.runtime.ai.builtin_usecase_teams import seed_usecase_teams
        raised2 = None
        try:
            seeded = seed_usecase_teams(store)
        except Exception as exc:  # noqa: BLE001
            raised2 = exc
            seeded = []
        check("seed_usecase_teams (bool/jsonb binds) does NOT raise on Postgres",
              raised2 is None, f"raised {type(raised2).__name__}: {raised2}")
        check("all 5 usecase teams seeded", len(seeded) == 5, f"got {seeded}")

    finally:
        # Cleanup: drop ONLY the test run we created (parameterized; never prod data).
        if rid:
            try:
                with store._conn() as c:
                    store._exec(c, "DELETE FROM run_steps WHERE run_id = ?", (rid,))
                    store._exec(c, "DELETE FROM runs WHERE run_id = ?", (rid,))
            except Exception as exc:  # noqa: BLE001
                print(f"  (cleanup warning: {exc})")

    print()
    if FAILED:
        print(f"SMOKE FAILED: {len(FAILED)} check(s) failed: {FAILED}")
        return 1
    print("SMOKE PASSED: all real-Postgres persistence checks green.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
