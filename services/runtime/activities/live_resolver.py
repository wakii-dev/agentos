"""Generic LIVE-fetch resolver — run-path wiring for ``source=='live'`` fetch ops.

Mirrors ``resolve_price_fetch_data`` / ``resolve_api_fetch_data`` /
``resolve_browser_recording_fetch_data``: it iterates the ``source=='live'`` fetch ops
in an ``skill_spec``, looks the op's ``access_method`` up in the GENERIC live-capability
registry (:mod:`services.runtime.specs.live_capabilities`), invokes the bound activity,
and threads the returned rows into ``fetch_data[op_id]``. Dispatch is REGISTRY-DRIVEN —
no per-usecase branch (rules.md §3: a new live source is a registry
entry + a records-returning activity, never code here).

Double-resolution guard (TWO layers):
  1. a capability with ``generic_resolvable=False`` is SKIPPED — either a dedicated
     resolver owns it (price → ``resolve_price_fetch_data``, wired EARLIER in
     ``workflow.py`` with target-resolution + ToS allowlist + fail-closed) or its wiring
     is a follow-up (the tax portals — they need a bound session AND return file paths,
     not a row table; see the SDD);
  2. an op already present in ``fetch_data`` (a fixture snapshot, or a value a prior
     resolver threaded) is left untouched.

Fail-closed: a generically-resolvable op whose activity yields zero rows RAISES (never a
silent empty frame) — unless its capability declares ``allow_empty`` (``prior_run_table``: "no
saved run" is the answer). A live op pointing at a NON-EMPTY but UNREGISTERED ``access_method``
RAISES (a deterministic config error). A live op with NO ``access_method`` (an
incompletely-configured bare 'live') is left untouched → the fetch op honestly
fail-closes to ``FetchNotAvailable`` downstream. Runs ONLY in the prod ``run_skill_spec``
activity (like the siblings); a pre-activation trial never calls it, so a live op on
sample data fail-closes rather than firing a real fetch.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


async def resolve_live_fetch_data(
    skill_spec: dict, fetch: dict | None, *, run_id, task_id, inputs: dict, store,
    tenant_id: str | None = None,
) -> dict:
    """Resolve every generically-resolvable ``source=='live'`` fetch op in
    ``skill_spec``, threading the bound activity's rows into ``fetch_data[op_id]``.
    No-op unless the spec carries such an op (see module docstring for the guards)."""
    from ..specs.live_capabilities import LIVE_CAPABILITY_BY_METHOD, live_capability

    ops = (skill_spec or {}).get("operations") or []
    live_ops = [
        op for op in ops
        if op.get("kind") == "fetch" and (op.get("params") or {}).get("source") == "live"
    ]
    if not live_ops:
        return dict(fetch or {})

    from . import REGISTRY
    from ..specs.run_skill_spec_exec import records_to_frame

    out = dict(fetch or {})
    fetch_data = dict(out.get("fetch_data") or {})
    ctx = {"run_id": run_id, "task_id": task_id, "store": store,
           "inputs": inputs, "tenant_id": tenant_id}
    for op in live_ops:
        op_id = op.get("id")
        params = op.get("params") or {}
        access_method = params.get("access_method")
        if not access_method:
            # An incompletely-configured bare 'live' op (no capability chosen) — leave it
            # to fail-closed FetchNotAvailable downstream, never crash the run.
            continue
        cap = live_capability(access_method)
        if cap is None:
            # A live op referencing an UNREGISTERED capability is a deterministic config
            # error (a direct spec-edit can bypass the apply_fetch_config validation).
            raise RuntimeError(
                f"live fetch {op_id!r} references unknown capability {access_method!r}; "
                f"registered: {sorted(LIVE_CAPABILITY_BY_METHOD)}")
        if not cap.generic_resolvable:
            # Dedicated resolver owns it (price), or not wired yet (tax). Skip — its
            # owner threads it, or it fail-closes downstream.
            continue
        if op_id in fetch_data:
            continue  # already supplied (a fixture snapshot in a trial / a prior resolver)
        activity_fn = REGISTRY.get(cap.activity_name)
        if activity_fn is None:
            raise RuntimeError(
                f"live capability {access_method!r} is bound to unregistered activity "
                f"{cap.activity_name!r}")
        # The generic contract: a live activity takes (ctx, *, run_id, fetch, …) and
        # returns {records_key: [row, …]} — pass the op's params through so per-op config
        # (e.g. targets) is found, mirroring resolve_price_fetch_data.
        result = await activity_fn(ctx, run_id=run_id, fetch=dict(params))
        rows = (result or {}).get(cap.records_key) or []
        if not rows and cap.allow_empty:
            fetch_data[op_id] = records_to_frame([])  # "nothing found" IS the answer
            logger.info("live fetch %r (%s) found no rows (allowed)", op_id, access_method)
            continue
        if not rows:
            raise RuntimeError(
                f"live fetch {op_id!r} ({access_method}) produced no rows "
                f"(records_key={cap.records_key!r}) — refusing to fabricate an empty frame")
        fetch_data[op_id] = records_to_frame(rows)
        logger.info("live fetch %r resolved %d row(s) via %s", op_id, len(rows), access_method)
    out["fetch_data"] = fetch_data
    return out


__all__ = ["resolve_live_fetch_data"]
