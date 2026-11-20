"""What a run HELD after a system fault, and what it had already read (spec
approvals-rejected-block-failed-runs R-3, R-4; B 2026-11-20, #2352).

Harness (rules.md §0): **Observability** of the **Governance** hold. OQ-4 = A stays: after a
system fault nothing leaves (no comment, no transition, no handoff). So that AMS can see the state
of the ticket and finish by hand, the "Chạy lỗi" detail shows three blocks, built here:

* **read results** — the run's ``succeeded`` MCP calls from the ledger ``tool_invocations``
  (``response_redacted``: the output AFTER redaction, never ``run_steps.outputs_json``), one short
  summary each, plus ``write`` (the tool policy says it writes: it already left before the fault);
* **faults** — ``auto_run_failures.faults`` (``run_faults.Fault.as_dict``), unchanged;
* **held writes** — one ``run_held_writes`` row per write / handoff a door kept back, written AT
  THE HOLD by :func:`record` (the failure row is only created when the run ends). The two doors of
  ``run_faults.assert_no_system_fault`` pass a builder (:func:`held_write` / :func:`held_handoff`),
  called only when the door actually holds, so a clean call pays nothing.

The payload is the REDACTED request: an MCP write keeps the ``request_redacted`` the ledger would
have stored (``activities.mcp_call._redact``, fail-closed marker on a redaction fault), a handoff
its business inputs through the same redactor. Sizes are bounded (:func:`clip`): one string at
:data:`TEXT_MAX` (a Jira comment's own limit is 32 767), :data:`ITEMS_MAX` keys / items per level;
a cut value ends in :data:`CUT` and the row says ``payload_truncated``.

:func:`record` never raises: the hold itself is the safety property and must still refuse
(R-7). It writes on its OWN connection (the door's transaction rolls back with the refusal) and
only for a run that exists outside the caller's transaction (``WHERE EXISTS``), so a rollback-only
trial leaves nothing behind. Outcomes are counted (``agentos_run_held_writes_total``).
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Callable

from prometheus_client import Counter

logger = logging.getLogger("agentos.runtime.run_held_writes")

TABLE = "run_held_writes"
#: One string of a held payload; a Jira comment is at most 32 767 characters.
TEXT_MAX = 32_000
#: Keys of a dict / items of a list kept per level of a held payload.
ITEMS_MAX = 200
#: One read result's summary in the detail.
SUMMARY_MAX = 500
#: Rows per block in the detail (read results, held writes); more ⇒ ``*_cut``.
LIST_MAX = 50
#: The end of a value that was cut (the row / item also says so as a flag).
CUT = " …[đã cắt]"

#: The INSERT columns, in parameter order (the golden engine's ledger reads them back).
COLUMNS = ("tenant_id", "run_id", "step_id", "kind", "server_key", "tool_name",
           "target_workflow", "payload_redacted", "payload_truncated")

RECORDED = Counter("agentos_run_held_writes_total",
                   "Writes / handoffs a hold door kept back, as recorded for the Failed runs tab",
                   ["kind", "outcome"])                    # outcome: recorded | no_run | error

_INSERT = (
    f"INSERT INTO {TABLE} ({', '.join(COLUMNS)}) "
    f"SELECT {', '.join(['%s'] * len(COLUMNS))} "
    "WHERE EXISTS (SELECT 1 FROM runs WHERE run_id = %s) "
    "ON CONFLICT (tenant_id, run_id, step_id, kind) DO UPDATE SET "
    "server_key = EXCLUDED.server_key, tool_name = EXCLUDED.tool_name, "
    "target_workflow = EXCLUDED.target_workflow, payload_redacted = EXCLUDED.payload_redacted, "
    "payload_truncated = EXCLUDED.payload_truncated, held_at = NOW() RETURNING id")


@dataclass(frozen=True)
class HeldWrite:
    """One write / handoff a door kept back. ``payload`` is ALREADY redacted."""

    kind: str                       # ``run_faults.DOORS`` key: mcp_write | handoff
    step_id: str
    payload: Any
    server: str | None = None
    tool: str | None = None
    target_workflow: str | None = None


def held_write(*, step_id: str | None, server: str, tool: str,
               request_redacted: Any) -> HeldWrite:
    """The ``mcp_call`` door: the arguments as the ledger stores them (already redacted)."""
    return HeldWrite("mcp_write", str(step_id or ""), request_redacted, server=server, tool=tool)


def held_handoff(*, step_id: str | None, target_workflow: Any, inputs: Any,
                 tenant_id: str) -> HeldWrite:
    """The handoff door: the target and the BUSINESS inputs (platform keys dropped, as
    ``start_handoff`` drops them), through the ledger's redactor."""
    from .activities.handoff import _business_inputs
    from .activities.mcp_call import _redact

    business = _business_inputs(inputs if isinstance(inputs, dict) else {})
    return HeldWrite("handoff", str(step_id or ""), _redact(business, tenant_id),
                     target_workflow=str(target_workflow or "") or None)


def clip(value: Any, limit: int = TEXT_MAX) -> tuple[Any, bool]:
    """``(value, was_cut)``: strings longer than ``limit`` end in :data:`CUT`; dicts / lists keep
    their first :data:`ITEMS_MAX` entries. Scalars pass unchanged."""
    if isinstance(value, str):
        return (value, False) if len(value) <= limit else (value[:limit] + CUT, True)
    if isinstance(value, dict):
        out, cut = {}, len(value) > ITEMS_MAX
        for key, item in list(value.items())[:ITEMS_MAX]:
            out[str(key)], inner = clip(item, limit)
            cut = cut or inner
        return out, cut
    if isinstance(value, (list, tuple)):
        pairs = [clip(item, limit) for item in list(value)[:ITEMS_MAX]]
        return [v for v, _ in pairs], len(value) > ITEMS_MAX or any(c for _, c in pairs)
    return value, False


def record(store: Any, *, tenant_id: str, run_id: str | None,
           held: HeldWrite | Callable[[], HeldWrite], kind: str | None = None) -> bool:
    """Write ``held`` (or what the builder ``held()`` returns) for ``run_id`` on a connection of
    its own; ``True`` when a row was written. ``kind`` labels the metric when ``held`` is a
    builder (the door's name). Never raises (module docstring): an error — of the builder or of
    the write — is logged and counted, the hold goes on."""
    if not run_id:
        return False
    label = held.kind if isinstance(held, HeldWrite) else str(kind or "")
    try:
        item = held if isinstance(held, HeldWrite) else held()
        label = item.kind
        payload, cut = clip(item.payload)
        params = (tenant_id, run_id, item.step_id, item.kind, item.server, item.tool,
                  item.target_workflow, store._json(payload), cut, run_id)
        with store._conn() as conn:
            row = store._exec(conn, _INSERT, params).fetchone()
    except Exception:  # noqa: BLE001 - the hold must still refuse; the error is loud in logs
        logger.exception("run %s: could not record a held %s", run_id, label)
        RECORDED.labels(label, "error").inc()
        return False
    RECORDED.labels(label, "recorded" if row else "no_run").inc()
    return bool(row)


def summarize(value: Any) -> tuple[str, bool]:
    """A short one-line text of a redacted tool output: compact JSON, cut at
    :data:`SUMMARY_MAX`."""
    if value is None:
        return "", False
    text = value if isinstance(value, str) else json.dumps(
        value, ensure_ascii=False, separators=(", ", ": "), default=str)
    return (text, False) if len(text) <= SUMMARY_MAX else (text[:SUMMARY_MAX] + CUT, True)


def _writes(conn: Any, tenant_id: str) -> Any:
    """``(server, tool) → is_write`` through the hub's policy door, memoised for one detail;
    a tool the policy no longer resolves ⇒ ``None`` (unknown, never guessed)."""
    from .tools.mcp_policy import McpPolicyDenied, resolve_tool_policy

    seen: dict[tuple[str, str], bool | None] = {}

    def is_write(server: str, tool: str) -> bool | None:
        if (server, tool) not in seen:
            try:
                seen[(server, tool)] = resolve_tool_policy(
                    conn, tenant_id=tenant_id, server_key=server, tool_name=tool).is_write
            except McpPolicyDenied:
                seen[(server, tool)] = None
        return seen[(server, tool)]

    return is_write


def detail(store: Any, conn: Any, *, tenant_id: str, run_id: str) -> dict[str, Any]:
    """The two blocks of the "Chạy lỗi" detail this module owns, for one run (module docstring):
    ``read_results`` + ``held_writes``, each at most :data:`LIST_MAX` rows (``*_cut`` = more)."""
    reads = store._fetchall(
        conn, "SELECT step_id, server_key, tool_name, status, response_redacted, finished_at "
              "FROM tool_invocations WHERE tenant_id = %s AND run_id = %s "
              "AND status = 'succeeded' ORDER BY finished_at NULLS LAST, step_id LIMIT %s",
        (tenant_id, run_id, LIST_MAX + 1)) or []
    held = store._fetchall(
        conn, f"SELECT step_id, kind, server_key, tool_name, target_workflow, payload_redacted, "
              f"payload_truncated, held_at FROM {TABLE} WHERE tenant_id = %s AND run_id = %s "
              "ORDER BY held_at, id LIMIT %s", (tenant_id, run_id, LIST_MAX + 1)) or []
    is_write = _writes(conn, tenant_id)
    read_results = []
    for row in list(reads)[:LIST_MAX]:
        summary, cut = summarize(row["response_redacted"])
        read_results.append({
            "step_id": row["step_id"], "server": row["server_key"], "tool": row["tool_name"],
            "status": row["status"], "write": is_write(row["server_key"], row["tool_name"]),
            "summary": summary, "summary_truncated": cut, "at": row["finished_at"]})
    held_writes = [{
        "step_id": row["step_id"], "kind": row["kind"], "server": row["server_key"],
        "tool": row["tool_name"], "target_workflow": row["target_workflow"],
        "payload_redacted": row["payload_redacted"],
        "payload_truncated": bool(row["payload_truncated"]), "held_at": row["held_at"]}
        for row in list(held)[:LIST_MAX]]
    return {"read_results": read_results, "read_results_cut": len(reads) > LIST_MAX,
            "held_writes": held_writes, "held_writes_cut": len(held) > LIST_MAX}


__all__ = ["COLUMNS", "CUT", "HeldWrite", "ITEMS_MAX", "LIST_MAX", "RECORDED", "SUMMARY_MAX",
           "TABLE", "TEXT_MAX", "clip", "detail", "held_handoff", "held_write", "record",
           "summarize"]
