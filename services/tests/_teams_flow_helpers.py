"""Shared helpers for the teams/new wizard flow test suites.

Extracted so the multiple suites that drive the recruit→propose→trial→activate
flow (``test_routes_teams``, ``test_ai_team_e2e``, ``test_tenant_isolation``) reuse
ONE copy instead of importing a private helper out of a sibling TEST module
(cross-test-module coupling). Import from here.
"""
from __future__ import annotations


def _refine_scaffolds(session_id: str) -> None:
    """R-05 (no-silent): the composer emits a `needs_detail` detect scaffold (predicate
    `expr: False`) that the activate/readiness gate INTENTIONALLY blocks until the user
    refines it. These tests exercise the post-refinement happy path, so simulate that
    refinement here — give every flagged no-op placeholder a real (non-sentinel) predicate
    and de-scaffold its id/description (what the per-worker edit form does). Mirrors the gate
    in services/runtime/ai/_contract_noop.py (the SoT for what counts as unrefined)."""
    from services.api._teams_session import get_store
    from services.runtime.ai._contract_noop import is_unrefined_noop_op

    store = get_store()
    sess = store.get(session_id) or {}
    specs = sess.get("skill_specs") or []
    changed = False
    for spec in specs:
        for op in (spec.get("operations") or []):
            if not isinstance(op, dict) or not is_unrefined_noop_op(op):
                continue
            changed = True
            if op.get("id") in {"needs_detail", "op_needs_detail"}:
                op["id"] = f"{op['id']}_refined"
            desc = op.get("description")
            if isinstance(desc, str):
                op["description"] = desc.lstrip("⚠").strip()
            params = op["params"] if isinstance(op.get("params"), dict) else {}
            if op.get("kind") == "detect":
                params["checks"] = [{"id": "chk_refined", "predicate": "expr: 1 == 1", "severity": "warn"}]
                op["params"] = params
            elif op.get("kind") == "transform":
                for r in (params.get("rules") or []):
                    if isinstance(r, dict) and r.get("type") in {"drop_rows", "keep_rows", "filter"}:
                        r["predicate"] = "expr: 1 == 1"
    if changed:
        store.update(session_id, skill_specs=specs)



def _seed_upload_samples(session_id: str) -> bool:
    """Give every ``source: "upload"`` input a tiny persisted row sample.

    spec trial-sample-grounding R-2 (OQ-1 = 1-B): an upload input is the user's OWN file and is
    NEVER synthesized, so a proposed team whose sources are uploads has nothing real to run on
    until a sample exists — Mode A then refuses as ``not_ready`` naming the source. Suites that
    want to drive the REAL run past the trial step must provide one first. Slots keyed by the
    input name resolve directly (the sample-columns ``input_name`` lane).

    Returns False when the proposal has no upload input (nothing to seed)."""
    from services.api._teams_session import get_store

    store = get_store()
    sess = store.get(session_id) or {}
    samples = {
        inp["name"]: {"row_sample": [{"txn_id": "T1", "amount": 100.0},
                                     {"txn_id": "T2", "amount": 200.0}]}
        for spec in (sess.get("skill_specs") or [])
        for inp in (spec.get("inputs") or [])
        if isinstance(inp, dict) and inp.get("source") == "upload" and inp.get("name")
    }
    if not samples:
        return False
    store.update(session_id, intake_spec={"sample_columns": samples})
    return True


__all__ = ["_refine_scaffolds", "_seed_upload_samples"]
