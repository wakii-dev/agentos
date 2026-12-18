"""Run dispatch service — durable/in-process dispatch helpers for ``POST /runs``.

Split out of ``routes_runs.py`` via ``_run_start_service`` (code-health guardrail,
MR394 package 2A.1). Behaviour-preserving move: verbatim bodies, same ordering, same
canonical problem, same log lines. The endpoint still decides WHICH path runs (it
resolves the Temporal client through ``routes_runs``' monkeypatchable accessor and
keeps the ``start_workflow`` call itself), so dispatch semantics are unchanged.

The logger deliberately keeps the ORIGINAL ``agentos.api.routes_runs`` name so the
emitted log stream (logger name included) is unchanged by the split.
"""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import HTTPException

from .config import get_require_temporal, get_temporal_host
from .errors import workflow_problem

logger = logging.getLogger("agentos.api.routes_runs")


async def persist_sources_or_fail(store, run_id: str, run_inputs: dict) -> None:
    """UC10 R2: persist uploaded sources to S3 (runs/{run_id}/sources/{name}) so
    ANY worker replica can materialize them — the upload landed on the API
    pod's LOCAL filesystem, invisible to a multi-replica worker pod. FAIL LOUD
    on an un-persistable source (mirror the start_workflow except-block: set
    the run failed first) rather than dispatch a run guaranteed to die
    file-not-found deep inside transform. Offloaded so the blocking S3 upload
    never stalls the API event loop. No-op when S3 is unset (in-process dev
    reads the API-local path on the same host)."""
    from ..runtime.activities._s3 import (
        SourcePersistError,
        persist_uploaded_sources,
    )

    try:
        await asyncio.to_thread(persist_uploaded_sources, run_id, run_inputs)
    except SourcePersistError as exc:
        store.set_run_status(run_id, "failed", error=str(exc))
        raise HTTPException(500, f"failed to persist uploaded source: {exc}")


def refuse_or_warn_temporal_unavailable(workflow_id: str) -> None:
    """client is None — Temporal is unavailable (host unset OR connect failed; see
    ``app._get_temporal_client`` which logs which). Gating MR2 item B step 2:
    fail loud in prod, degrade-with-warning in dev."""
    _host = get_temporal_host()
    _cause = "AGENTOS_TEMPORAL_HOST unset" if not _host else "Temporal connect failed"
    if get_require_temporal():
        # Prod policy: NO non-durable fallback
        logger.error(
            "Run submission refused: durable engine (Temporal) unavailable (%s) "
            "and AGENTOS_REQUIRE_TEMPORAL is set",
            _cause,
        )
        raise workflow_problem(
            "DEPENDENCY_UNAVAILABLE",
            detail="Dịch vụ thực thi durable (Temporal) không khả dụng, không thể khởi chạy.",
            detail_en="The durable execution engine (Temporal) is unavailable; the run cannot start.",
            resolution="Thử lại sau. Nếu lỗi tiếp diễn, liên hệ quản trị viên hệ thống.",
            resolution_en="Try again later. If the problem continues, contact a system administrator.",
            scope="run", phase="start",
            phase_label="Khởi chạy", phase_label_en="Run start",
            step_name="Kết nối Temporal", step_name_en="Temporal connection",
            step_task="Khởi chạy workflow durable.",
            step_task_en="Start the durable workflow.",
            resource_id=workflow_id,
        )

    # Dev fallback: in-process executor (non-durable). Warn clearly — this path
    # does NOT provide durability and its governance gating can diverge from the
    # Temporal workflow body.
    logger.warning(
        "Temporal unavailable (%s) and AGENTOS_REQUIRE_TEMPORAL not set — "
        "using NON-DURABLE in-process executor (dev only; prod must fail loud)",
        _cause,
    )


async def start_in_process_run(
    executor, wf_data: dict, run_inputs: dict, *, workflow_id: str, initiator: str
) -> str:
    """Dev fallback dispatch on the in-process executor.

    Use the PERSISTED workflow id (storage id) for the run's FK — parity with the
    Temporal path (which passes ``req.workflow_id``). The parsed definition's
    internal ``id`` is the AUTHORING id and can differ from the generated
    ``workflows.id`` (``domain.slug_hex``) under which ``create_workflow`` stored it;
    on Postgres the ``runs.workflow_id`` FK rejects that mismatch (SQLite's unenforced
    FK had masked it — surfaced by the PG-only harness on test_temporal_fail_loud /
    test_start_run_session_required)."""
    from ..runtime import parse_workflow

    defn = wf_data.get("definition_json") or wf_data
    if isinstance(defn, str):
        defn = json.loads(defn)
    wf = parse_workflow(defn)
    wf.id = workflow_id
    return await executor.start(wf, run_inputs, initiator=initiator)


def _calls_mcp(defn: object) -> bool:
    from services.runtime.tools.mcp_gate import MCP_CALL_ACTIVITIES

    steps = defn.get("steps") if isinstance(defn, dict) else None
    return any(isinstance(s, dict) and s.get("activity") in MCP_CALL_ACTIVITIES
               for s in steps or [])


def vault_requester_token(vault, defn: object, wf_data: dict, creds, tenant_id: str,
                          run_id: str, actor: str) -> dict:
    """The requester's bearer for an MCP ``user``-strategy tool (spec mcp-enablement
    R-3), vaulted against ``run_id`` exactly as chat dispatch does
    (``intent/dispatch.py`` → ``tools/mcp_user_token.store_user_token``), bound to the
    digital worker that owns the workflow so the ``mcp_call`` activity can read it as a
    service caller. Returns the extra workflow inputs (``{"worker_id": …}``).

    Only a definition with an ``mcp_call`` step vaults anything (no token at rest for a
    run that never presents it). A vault failure raises: the run is not started, rather
    than failing later with "missing credential" after side effects began."""
    if not _calls_mcp(defn) or creds is None or not getattr(creds, "credentials", None):
        return {}
    from ..runtime.tools.mcp_user_token import store_user_token

    worker_id = wf_data.get("worker_id") or None
    store_user_token(vault, tenant_id=tenant_id, run_id=run_id, token=creds.credentials,
                     actor=actor, worker_id=worker_id)
    return {"worker_id": worker_id} if worker_id else {}
