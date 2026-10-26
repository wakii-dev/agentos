"""Retry ("Thử lại các dòng lỗi") — re-run only the failed rows of a page-read run (spec
cowork-sheet-row-enrich R-9; the server half of the ``retry_failed`` chip).

Harness mapping (rules §0): **Orchestration** (the retry is an ordinary run of the SAME
activated workflow, started through ``POST /runs``'s own implementation,
``routes_runs.start_run``; the subset is the generic ``map_items.ONLY_ROWS_INPUT`` run
input, so nothing in the definition changes) · **Governance** (only the person who
started the run may retry it; the read grant is checked again exactly as for the first
run) · **Context** (the rows to retry come from the run's own outputs — the map's
``parts`` and the per-row read frames — never from the client).

What the retry run reads and writes:

* its upload input is the PREVIOUS run's result copy (the report's download artifact,
  copied under ``tenants/<tenant>/uploads/…`` because a run input must be a tenant key),
  so every row the previous run already updated keeps its new values;
* ``ONLY_ROWS_INPUT = {<map step id>: [the failed row keys]}`` ⇒ only those rows reach a
  machine; the report rewrites only the rows it read (``update_cells_by_key`` touches the
  rows of its frame), so the new copy holds every row.

Idempotent per source run (stricter than per chip turn): the first retry is recorded in
the proposal's teach session (``page_read_plan.retries[<run_id>]``) under a transaction
advisory lock per teach session, so a double click, a second chip turn or a replayed
request returns the run the first one started. A retry of the retry run is a retry of
THAT run. Every blocking step (the lock wait included) runs in a worker thread: a second
request waiting on the lock must never block the event loop the first one needs to
finish (review pass 2).
"""
from __future__ import annotations

import json
import logging
import secrets
from pathlib import PurePosixPath
from typing import Any, Mapping

logger = logging.getLogger("agentos.runtime.ai.page_read_plan_retry")

#: Run statuses a retry may start from (the run is over; it may have left failed rows).
RETRYABLE_STATUSES = frozenset({"succeeded", "partially_failed", "failed", "degraded"})
#: ``proposal`` blob key: ``{<source run_id>: {run_id, workflow_id, turn_id, rows}}``.
RETRIES_KEY = "retries"
_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class RetryNotFound(LookupError):
    """No page-read run of this id for this person (someone else's, unknown, or not a
    sheet run — the same error: no oracle on the reason)."""


class RetryUnavailable(ValueError):
    """The run exists and is the caller's, but there is nothing to retry (yet).
    ``reason``: ``run_not_finished`` | ``nothing_to_retry`` | ``storage_unavailable``."""

    def __init__(self, reason: str, message: str) -> None:
        self.reason = reason
        super().__init__(message)


def _one(conn: Any, sql: str, params: tuple) -> dict | None:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return dict(row) if row else None


def _json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def _source(conn: Any, *, tenant_id: str, user_sub: str, run_id: str
            ) -> tuple[dict, dict, str, dict]:
    """``(run row, workflow definition, teach session id, stored proposal)`` of the
    caller's own page-read run, else :class:`RetryNotFound`."""
    from . import page_read_plan as prp

    run = _one(conn, "SELECT run_id, workflow_id, status, initiator, inputs_json, "
                     "outputs_json FROM runs WHERE run_id = %s AND tenant_id = %s",
               (run_id, tenant_id))
    if not run or not user_sub or str(run.get("initiator") or "") != user_sub:
        raise RetryNotFound(run_id)
    workflow = _one(conn, "SELECT definition_json, activated_by_session FROM workflows "
                          "WHERE id = %s AND tenant_id = %s", (run["workflow_id"], tenant_id))
    sid = str((workflow or {}).get("activated_by_session") or "")
    sess = prp._sessions().get_scoped(sid, tenant_id) if sid else None
    held = (sess or {}).get(prp.PROPOSAL_KEY)
    if not sess or sess.get("owner") != user_sub or not isinstance(held, dict) \
            or not held.get("run_input"):
        raise RetryNotFound(run_id)
    return run, _json(workflow.get("definition_json")) or {}, sid, held


def _map_id(definition: Mapping[str, Any], run_input: str) -> str:
    from .. import map_step

    for step in definition.get("steps") or []:
        over = ((step.get("map") or {}).get("over") or {}) if map_step.is_map_step(step) else {}
        if over.get("input") == run_input:
            return str(step["id"])
    raise RetryNotFound(f"no map over {run_input!r}")


def failed_rows(run: Mapping[str, Any], steps: list, map_id: str) -> list[str]:
    """Row keys the run left failed: the map's failed ``parts`` (device failures, rows the
    breaker paused, rows whose read failed — TD-1907) ∪ the per-row read frames with
    ``__read_status == "failed"`` (runs recorded before TD-1907). File order is restored
    by the expansion (``map_items.only_rows``)."""
    from ..intent.sheet_run_end import read_rows

    keys: list[str] = []
    outputs = _json(run.get("outputs_json"))
    collected = outputs.get(map_id) if isinstance(outputs, dict) else None
    parts = collected.get("parts") if isinstance(collected, dict) else None
    for part in parts if isinstance(parts, list) else []:
        if isinstance(part, dict) and not part.get("ok") and part.get("row_key"):
            keys.append(str(part["row_key"]))
    keys += [str(r["__row_key"]) for r in read_rows(steps)
             if r.get("__read_status") == "failed" and r.get("__row_key")]
    return list(dict.fromkeys(keys))


def _result_copy(store: Any, run: Mapping[str, Any], *, tenant_id: str, run_input: str
                 ) -> str:
    """A TENANT key holding the previous run's result copy (the report's download of the
    same kind of file as the run's input); no copy ⇒ the previous run's own input."""
    from services.infra.object_key_scope import require_tenant_scoped_key, tenant_key_prefix

    from ..report_delivery.materialize import upload_rendered_content
    from ..report_delivery.template_writer import TEMPLATE_MAX_BYTES
    from ..specs.artifact_data import resolve_artifact_bytes

    previous = (_json(run.get("inputs_json")) or {}).get(run_input)
    previous = previous[0] if isinstance(previous, list) and len(previous) == 1 else previous
    suffix = PurePosixPath(str(previous or "")).suffix.lower()
    prefix = f"runs/{run['run_id']}/"
    copies = [a for a in store.list_artifacts(str(run["run_id"]))
              if str(a.get("path") or "").startswith(prefix)
              and PurePosixPath(str(a["path"])).suffix.lower() == suffix]
    if not copies:
        return require_tenant_scoped_key(str(previous or ""), tenant_id)
    copy_row = copies[-1]
    body, _type = resolve_artifact_bytes(store, str(copy_row["path"]),
                                         max_bytes=TEMPLATE_MAX_BYTES)
    name = PurePosixPath(str(copy_row.get("name") or copy_row["path"])).name
    key = tenant_key_prefix(tenant_id, "uploads", f"rty_{secrets.token_hex(8)}") + name
    media = str(copy_row.get("content_type") or "") or _XLSX
    if upload_rendered_content(body, key=key, media_type=media) is None:
        raise RetryUnavailable("storage_unavailable",
                               "Chưa lưu được bản sao để chạy lại (kho tệp chưa cấu hình).")
    return key


def _lock(conn: Any, *, tenant_id: str, sid: str) -> None:
    """Serialise retries of the runs of ONE teach session (they share the proposal blob
    that records them) until the caller's transaction ends."""
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (f"page_read_retry|{tenant_id}|{sid}",))


def _held(sid: str, fallback: dict) -> dict:
    """The session's proposal as committed NOW (read after the lock, so a retry another
    request just recorded is seen)."""
    from . import page_read_plan as prp

    held = (prp._sessions().get(sid) or {}).get(prp.PROPOSAL_KEY)
    return held if isinstance(held, dict) else fallback


def _prepare(conn: Any, *, tenant_id: str, user_sub: str, run_id: str) -> dict[str, Any]:
    """Every synchronous step before the run starts (DB, object store) — run in a worker
    thread so a request waiting on the lock never blocks the API event loop the request
    holding it needs to finish. ``{"done": {...}}`` when this run was already retried."""
    from . import page_read_plan as prp

    run, definition, sid, held = _source(conn, tenant_id=tenant_id, user_sub=user_sub,
                                         run_id=run_id)
    _lock(conn, tenant_id=tenant_id, sid=sid)
    held = _held(sid, held)
    done = (held.get(RETRIES_KEY) or {}).get(run_id)
    if isinstance(done, dict) and done.get("run_id"):
        return {"done": {"run_id": str(done["run_id"]), "workflow_id": str(done["workflow_id"])}}
    if str(run.get("status") or "") not in RETRYABLE_STATUSES:
        raise RetryUnavailable("run_not_finished", "Lượt chạy này chưa kết thúc.")
    store = prp._app_store()
    map_id = _map_id(definition, str(held["run_input"]))
    keys = failed_rows(run, store.list_steps(run_id), map_id)
    if not keys:
        raise RetryUnavailable("nothing_to_retry", "Lượt chạy này không còn dòng lỗi nào.")
    if not prp._granted(store, conn, tenant_id=tenant_id, user_sub=user_sub,
                        origin=str(held["origin"])):
        raise prp.PermissionRequired(str(held["origin"]))
    source_key = _result_copy(store, run, tenant_id=tenant_id,
                              run_input=str(held["run_input"]))
    return {"sid": sid, "held": held, "map_id": map_id, "keys": keys,
            "source_key": source_key, "workflow_id": str(run["workflow_id"])}


def _record(prepared: Mapping[str, Any], *, run_id: str, out: dict, turn_id: str | None
            ) -> None:
    """``retries[<run_id>]`` on the session's proposal (still under the session lock)."""
    from . import page_read_plan as prp

    sid = str(prepared["sid"])
    latest = _held(sid, dict(prepared["held"]))
    retries = {**(latest.get(RETRIES_KEY) or {}),
               run_id: {**out, "turn_id": turn_id, "rows": len(prepared["keys"])}}
    prp._sessions().update(sid, **{prp.PROPOSAL_KEY: {**latest, RETRIES_KEY: retries}})


async def retry(conn: Any, *, principal: Any, tenant_id: str, run_id: str,
                turn_id: str | None = None) -> dict[str, str]:
    """Start a run of ``run_id``'s workflow that re-reads only its failed rows on its
    result copy → ``{run_id, workflow_id}`` (see the module docstring). Raises
    :class:`RetryNotFound`, :class:`RetryUnavailable`, ``PermissionRequired`` (no read
    grant on the reader's origin any more) or the canonical problem+json of
    ``routes_runs.start_run``. ``conn`` = the chat surface's connection; its transaction
    holds the per-session lock until the caller's ``with`` block ends."""
    import asyncio

    from services.api.routes_runs import RunRequest, start_run

    from .. import map_items

    user_sub = str(getattr(principal, "username", "") or "")
    prepared = await asyncio.to_thread(_prepare, conn, tenant_id=tenant_id,
                                       user_sub=user_sub, run_id=run_id)
    if "done" in prepared:
        return prepared["done"]
    workflow_id = str(prepared["workflow_id"])
    run_input = str(prepared["held"]["run_input"])
    started = await start_run(RunRequest(workflow_id=workflow_id, inputs={
        run_input: prepared["source_key"],
        map_items.ONLY_ROWS_INPUT: {prepared["map_id"]: prepared["keys"]}}),
        principal, None)
    out = {"run_id": str(started["run_id"]), "workflow_id": workflow_id}
    await asyncio.to_thread(_record, prepared, run_id=run_id, out=out, turn_id=turn_id)
    logger.info("page-read retry of %s started run %s (%d rows, workflow %s)", run_id,
                out["run_id"], len(prepared["keys"]), workflow_id)
    return out


__all__ = ["RETRYABLE_STATUSES", "RetryNotFound", "RetryUnavailable", "failed_rows",
           "retry"]
