"""End-of-run summary — the deterministic part of spec teach-recorded-workflow-e2e D-12.

Harness components: **Validation** (the numbers are computed by code from the run's
own outputs, never by a model) and **Observability** (one ``run_summaries`` row, one
``run_result`` run event, one chat card, ``agentos_run_summary_total``).

What a summary is
-----------------
``numbers.counts`` — named integers from the LAST step whose output carries the
reconcile ``_match`` column (the op's own vocabulary, ``operations/reconcile.py``):
``match`` → ``matched``, ``mismatch`` → ``mismatched``, ``missing_right`` (only in the
left input) → ``only_left``, ``missing_left`` → ``only_right``. A value outside that
closed set is counted as ``unclassified`` (fail-loud in the numbers, never dropped).
With no reconcile output, the last report artifact gives ``result_rows``.

``numbers.rules`` — the per-rule impact measured on THIS run's data: every step that
traces business rules (``source_br`` on the spec/op/step provenance — the same carriers
``ai/rule_coverage.py`` reads) and whose row counts are known on both sides
(``rows_before`` = its upstream frames, ``rows_after`` = its own frame). A step whose
counts cannot be determined is left out ("where available"), never guessed.

Generic on purpose (rules §3, R-17): no column, domain or use-case name appears here.

Lifecycle
---------
* :func:`finalize` — the run-completion hook (``worker.py`` wraps the
  ``set_run_status`` activity; ``GET /runs/{id}/summary`` is the backstop for a run
  whose hook never fired). Idempotent: the row is inserted once (``ON CONFLICT DO
  NOTHING``) and only the inserting caller publishes, so the card is pushed once.
* :func:`attach_narrative` — the hook Stage 2 (T-8) calls with the verifier/guard
  outcome. Unverified text is never stored (``chk_run_summaries_narrative_held``).
* :func:`summary_text` — the deterministic message the ``notify_send`` activity sends.
"""
from __future__ import annotations

import logging
from typing import Any, Iterable

from prometheus_client import Counter

from .tenant_stamp import inherited_tenant_params, inherited_tenant_sql

logger = logging.getLogger("agentos.runtime.run_summary")

#: Run statuses that get a summary (a failed / cancelled run has no result to sum up).
#: ``partially_failed`` (a map with ``on_item_error="collect"`` where some rows failed,
#: spec cowork-sheet-row-enrich H6) still produced its result — the rows that worked.
SUMMARY_STATUSES: frozenset[str] = frozenset({"succeeded", "degraded", "partially_failed"})
#: ``RunSummary.diff`` keeps the cells of the first N sheet rows (by ``row_key``) — the
#: downloaded copy holds every row; the summary only has to show what changed.
DIFF_MAX_ROWS = 200
#: Run statuses whose summary may carry ``recovery`` (the ``error_recovery`` card).
RECOVERY_STATUSES: frozenset[str] = frozenset({"partially_failed", "failed"})
NARRATIVE_STATUSES: tuple[str, ...] = ("verified", "held", "none")
#: The run-stream event kind (contract ``RunResultEvent``) and the chat card kind.
RUN_RESULT = "run_result"
#: The reconcile op's status column and its closed vocabulary → summary count names.
MATCH_COLUMN = "_match"
COUNT_NAMES: dict[str, str] = {
    "match": "matched", "mismatch": "mismatched",
    "missing_right": "only_left", "missing_left": "only_right",
}
UNCLASSIFIED = "unclassified"
#: Vietnamese labels of the count names (display copy only; keys stay English).
COUNT_LABELS_VI: dict[str, str] = {
    "matched": "Khớp", "mismatched": "Lệch", "only_left": "Chỉ có ở nguồn thứ nhất",
    "only_right": "Chỉ có ở nguồn thứ hai", "unclassified": "Chưa phân loại",
    "result_rows": "Số dòng kết quả",
}

RUN_SUMMARY_TOTAL = Counter(
    "agentos_run_summary_total",
    "End-of-run summaries written or updated, by narrative status",
    ["narrative_status"],
)


def _count_metric(status: str) -> None:
    try:
        RUN_SUMMARY_TOTAL.labels(status).inc()
    except Exception:  # noqa: BLE001 - metrics are best-effort
        logger.debug("run summary metric failed", exc_info=True)


# ── frames inside persisted step outputs ─────────────────────────────────────

def _is_records(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(r, dict) for r in value)


def _frame_shape(value: Any) -> tuple[int, list[str]] | None:
    """``(rows, columns)`` of a frame in its persisted wire form — inline records, a
    frame-envelope or a TableRef (``perf/table_transport``) — else ``None``."""
    from services.runtime.perf import table_transport as tt

    if tt.is_table_ref(value):
        return int(value.get("rows") or 0), [str(c) for c in value.get("columns") or []]
    if tt.is_frame_envelope(value):
        records = value.get("records") or []
        return len(records), [str(c) for c in value.get("columns") or []]
    if _is_records(value):
        return len(value), [str(c) for c in value[0].keys()]
    return None


def _match_values(value: Any) -> list[Any]:
    """The ``_match`` column of a frame (a spilled frame is read column-projected)."""
    from services.runtime.perf import table_transport as tt

    if tt.is_table_ref(value):
        frame = tt.resolve_ref(value, columns=[MATCH_COLUMN])
        return list(frame[MATCH_COLUMN])
    records = value.get("records") if tt.is_frame_envelope(value) else value
    return [r.get(MATCH_COLUMN) for r in records or []]


def _walk_frames(value: Any, depth: int = 0) -> Iterable[Any]:
    """Every frame in an output tree (dicts / lists), shallowest first."""
    if depth > 4:
        return
    if _frame_shape(value) is not None:
        yield value
        return
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk_frames(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_frames(item, depth + 1)


def _top_frames(outputs: Any) -> list[Any]:
    """Frames that are DIRECT outputs of a step (not nested inside a report artifact)."""
    if not isinstance(outputs, dict):
        return [outputs] if _frame_shape(outputs) is not None else []
    return [v for v in outputs.values() if _frame_shape(v) is not None]


def match_counts(value: Any) -> dict[str, int]:
    counts: dict[str, int] = {}
    for raw in _match_values(value):
        name = COUNT_NAMES.get(str(raw), UNCLASSIFIED)
        counts[name] = counts.get(name, 0) + 1
    if counts.get(UNCLASSIFIED):
        logger.warning("run summary: %d row(s) with a %s value outside %s",
                       counts[UNCLASSIFIED], MATCH_COLUMN, sorted(COUNT_NAMES))
    return counts


def _rule_ids(step: dict, spec: dict | None) -> list[str]:
    ids: list[str] = []
    carriers = [step.get("provenance"), (spec or {}).get("provenance")]
    carriers += [op for op in (spec or {}).get("operations") or [] if isinstance(op, dict)]
    for carrier in carriers:
        if isinstance(carrier, dict):
            ids += [str(v) for v in carrier.get("source_br") or [] if v]
    return list(dict.fromkeys(ids))


def compute_numbers(steps: list[dict], definition: dict | None) -> dict[str, Any]:
    """The deterministic numbers of a run from its ``run_steps`` rows (``list_steps``
    order) and its pinned definition. Pure apart from reading a spilled frame."""
    done = [s for s in steps if s.get("status") == "succeeded"]
    outputs = {str(s.get("step_id")): s.get("outputs_json") for s in done}
    counts: dict[str, int] = {}
    for row in reversed(done):
        frame = next((f for f in _walk_frames(row.get("outputs_json"))
                      if MATCH_COLUMN in (_frame_shape(f) or (0, []))[1]), None)
        if frame is not None:
            counts = match_counts(frame)
            break
    if not counts:
        for row in reversed(done):
            out = row.get("outputs_json")
            report = next((v for v in (out.values() if isinstance(out, dict) else [])
                           if isinstance(v, dict) and "row_count" in v and "format" in v), None)
            if report is not None:
                counts = {"result_rows": int(report.get("row_count") or 0)}
                break
    from .run_result_tables import result_counts, summary_from_results
    if not counts and summary_from_results(definition):  # opt-in (hr-07b AD-27)
        counts = result_counts(steps, definition)
    rules: list[dict[str, Any]] = []
    for step in (definition or {}).get("steps") or []:
        if not isinstance(step, dict):
            continue
        spec = ((step.get("config") or {}).get("skill_spec")
                if isinstance(step.get("config"), dict) else None)
        ids = _rule_ids(step, spec if isinstance(spec, dict) else None)
        sid = str(step.get("id") or "")
        own = _top_frames(outputs.get(sid))
        ups = [_top_frames(outputs.get(str(d))) for d in step.get("depends_on") or []]
        if not ids or len(own) != 1 or not ups or any(len(u) != 1 for u in ups):
            continue
        after = _frame_shape(own[0])[0]
        before = sum(_frame_shape(u[0])[0] for u in ups)
        label = str(step.get("title") or sid)
        rules += [{"rule_id": rid, "label": label, "rows_before": before,
                   "rows_after": after} for rid in ids]
    numbers: dict[str, Any] = {"counts": counts}
    if rules:
        numbers["rules"] = rules
    return numbers


# ── persistence ──────────────────────────────────────────────────────────────

def _store(store: Any | None) -> Any:
    if store is not None:
        return store
    from .store import Store
    return Store()


def _iso(value: Any) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else (str(value) if value else None)


def _public(row: dict) -> dict[str, Any]:
    """A ``run_summaries`` row → the contract ``RunSummary``."""
    import json

    def _j(v: Any, default: Any) -> Any:
        if isinstance(v, str):
            try:
                return json.loads(v)
            except ValueError:
                return default
        return default if v is None else v

    return {"run_id": row["run_id"], "numbers": _j(row.get("numbers"), {"counts": {}}),
            "narrative": row.get("narrative"),
            "narrative_status": row.get("narrative_status") or "none",
            "artifacts": _j(row.get("object_keys"), []),
            "created_at": _iso(row.get("created_at"))}


def _artifact_refs(st: Any, run_id: str, stored: list[Any]) -> list[dict[str, Any]]:
    """``[{artifact_id, name}]`` — what a client may hold of a result file (review UI-9:
    an id it opens through the permission-checked download route, never the storage
    key). A summary stored before carries ``object_key``: resolved to its run artifact
    by that exact key (never by name), an unresolvable one dropped."""
    known: dict[str, dict] | None = None
    out = []
    for a in stored:
        if not isinstance(a, dict):
            continue
        ident = a.get("artifact_id")
        if not ident:
            if known is None:
                known = {str(x["path"]): x for x in st.list_artifacts(run_id) if x.get("path")}
            hit = known.get(str(a.get("object_key") or ""))
            if hit is None:
                continue
            ident = hit["id"]
        out.append({"artifact_id": int(ident), "name": str(a.get("name") or "")})
    return out


def bounded_diff(diff: list[dict[str, Any]], max_rows: int = DIFF_MAX_ROWS
                 ) -> list[dict[str, Any]]:
    """The ``diff`` cells of the first ``max_rows`` distinct ``row_key`` s, in order."""
    keys: set[str] = set()
    out = []
    for cell in diff:
        key = str(cell.get("row_key"))
        if key not in keys:
            if len(keys) >= max_rows:
                continue
            keys.add(key)
        out.append(cell)
    return out


def row_details(steps: list[dict]) -> dict[str, Any]:
    """``{"diff"?, "summary"?}`` of a run that updated a copy of a sheet row by row
    (spec cowork-sheet-row-enrich H7/H10): read from the report step's own outputs by
    the same reader the chat run-end uses (``intent/sheet_run_end.row_details``), so
    a result read after the chat relay shows exactly what the chat would have."""
    from .intent.sheet_run_end import row_details as _from_steps

    found = _from_steps(steps)
    if "diff" in found:
        found["diff"] = bounded_diff(found["diff"])
    return found


def recovery(st: Any, run_id: str, steps: list[dict]) -> dict[str, Any] | None:
    """The ``error_recovery`` card of a ``partially_failed`` / ``failed`` run that read
    pages (spec cowork-sheet-row-enrich R-9) — built by the SAME builder the chat run-end
    uses (``intent/sheet_run_end.run_recovery``, validated by ``validate_card``), so a run
    that ended after the chat relay still offers "Thử lại các dòng lỗi". ``None`` for any
    other run (status, or no ``page_reader`` op in its pinned definition)."""
    run = st.get_run(run_id) or {}
    phase = str(run.get("status") or "")
    if phase not in RECOVERY_STATUSES:
        return None
    from .intent.sheet_run_end import reads_pages, run_recovery
    from .workflow_versions.runtime_load import definition_for_activity

    definition, _source = definition_for_activity(st, str(run.get("workflow_id") or ""),
                                                  run_id=run_id)
    if not reads_pages(definition):
        return None
    return run_recovery(run_id=run_id, phase=phase, steps=steps)


def load(run_id: str, *, store: Any | None = None) -> dict[str, Any] | None:
    st = _store(store)
    with st._conn() as c:
        row = st._fetchone(c, "SELECT * FROM run_summaries WHERE run_id=%s", (run_id,))
    if not row:
        return None
    summary = _public(dict(row))
    summary["artifacts"] = _artifact_refs(st, run_id, summary["artifacts"])
    steps = st.list_steps(run_id)
    summary.update(row_details(steps))
    card = recovery(st, run_id, steps)
    if card is not None:
        summary["recovery"] = card
    return summary


def finalize(run_id: str, *, store: Any | None = None,
             narrate: bool = True) -> dict[str, Any] | None:
    """Compute + store the summary of a finished run (idempotent) → the summary, or
    ``None`` when the run is unknown or did not finish with a result.

    ``narrate=False`` (the API read backstop, review NE-12) stores and publishes the
    deterministic numbers only — no model call inside a request thread."""
    st = _store(store)
    run = st.get_run(run_id)
    if not run or run.get("status") not in SUMMARY_STATUSES:
        return None
    existing = load(run_id, store=st)
    if existing is not None:
        return existing
    from .workflow_versions.runtime_load import definition_for_activity

    definition, _source = definition_for_activity(st, str(run.get("workflow_id") or ""),
                                                  run_id=run_id)
    numbers = compute_numbers(st.list_steps(run_id), definition)
    artifacts = [{"artifact_id": int(a["id"]), "name": str(a.get("name") or "")}
                 for a in st.list_artifacts(run_id) if a.get("path") and a.get("id")]
    with st._conn() as c:
        cur = st._exec(
            c, "INSERT INTO run_summaries (run_id, tenant_id, numbers, narrative_status, "
               f"object_keys) VALUES (%s,{inherited_tenant_sql('runs', 'run_id')},%s,'none',%s) "
               "ON CONFLICT (run_id) DO NOTHING RETURNING run_id",  # TD-1207: never ''
            (run_id, *inherited_tenant_params(run.get("tenant_id"), run_id),
             st._json(numbers), st._json(artifacts)))
        inserted = cur.fetchone() is not None
    summary = load(run_id, store=st)
    if inserted and summary is not None:
        _count_metric("none")
        publish(summary, run=run, store=st)
        if not narrate:
            return summary
        # T-8 hook: the optional narrative AFTER the numbers are out (verifier + guard;
        # off unless the tenant turned it on). Never raises.
        from .ai.run_summary_narrative import narrate

        summary = narrate(summary, run=run, store=st) or summary
    return summary


def attach_narrative(run_id: str, text: str | None, status: str, *,
                     store: Any | None = None) -> dict[str, Any] | None:
    """Stage-2 hook (T-8): record the narrative outcome. ``text`` is stored ONLY when
    ``status == 'verified'`` (the verifier + ``check_output`` passed); ``held`` stores
    no text, so the client shows the numbers only. Re-publishes the event + card."""
    if status not in NARRATIVE_STATUSES:
        raise ValueError(f"narrative_status {status!r} not in {NARRATIVE_STATUSES}")
    if status == "verified" and not (text or "").strip():
        raise ValueError("a verified narrative needs text")
    st = _store(store)
    keep = text.strip() if status == "verified" and text else None
    with st._conn() as c:
        cur = st._exec(c, "UPDATE run_summaries SET narrative=%s, narrative_status=%s "
                          "WHERE run_id=%s RETURNING run_id", (keep, status, run_id))
        updated = cur.fetchone() is not None
    if not updated:
        return None
    _count_metric(status)
    summary = load(run_id, store=st)
    if summary is not None:
        publish(summary, run=st.get_run(run_id), store=st)
    return summary


# ── message + chat push ──────────────────────────────────────────────────────

def portal_run_link(run_id: str, tenant_id: str | None) -> str:
    """Portal run page. Base = tenant data ``integration.portal_url`` (admin-set); with
    none configured the link is the Portal-relative path."""
    from services.api.config_tunables import integration_url

    base = (integration_url("portal", "", tenant_id) or "").rstrip("/")
    return f"{base}/runs/{run_id}"


def summary_text(summary: dict[str, Any] | None, *, workflow_name: str, run_id: str,
                 link: str) -> str:
    """Deterministic message text: only code-owned copy, the numbers and — when it
    was verified — the narrative. Never a data file, never unverified text."""
    lines = [f"Kết quả lượt chạy «{workflow_name}» ({run_id}):"]
    numbers = (summary or {}).get("numbers") or {}
    for name, value in (numbers.get("counts") or {}).items():
        lines.append(f"• {COUNT_LABELS_VI.get(name, name)}: {value}")
    for rule in numbers.get("rules") or []:
        lines.append(f"• {rule['label']} ({rule['rule_id']}): "
                     f"{rule['rows_before']} → {rule['rows_after']} dòng")
    if summary and summary.get("narrative_status") == "verified" and summary.get("narrative"):
        lines.append(str(summary["narrative"]))
    if len(lines) == 1:
        lines.append("Lượt chạy đã xong.")
    lines.append(f"Xem chi tiết: {link}")
    return "\n".join(lines)


def run_result_card(summary: dict[str, Any], *,
                    results: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The ``run_result`` chat card (shape owned by ``ai/chat_card_schema``: the
    contract ``RunSummary`` minus ``created_at``), validated against the closed union —
    a card the union does not admit raises (unverified narrative included). ``results``
    = the chat result tables (``run_result_chat.chat_results``); ``None`` ⇒ no key."""
    from services.runtime.ai.chat_card_schema import validate_card

    numbers = summary.get("numbers") or {}
    card_numbers: dict[str, Any] = {"counts": dict(numbers.get("counts") or {})}
    if numbers.get("rules"):
        card_numbers["rules"] = list(numbers["rules"])
    card: dict[str, Any] = {
        "card": RUN_RESULT, "run_id": summary["run_id"], "numbers": card_numbers,
        "narrative": summary.get("narrative"),
        "narrative_status": summary.get("narrative_status") or "none",
        "artifacts": [{"artifact_id": a["artifact_id"], "name": a["name"]}
                      for a in summary.get("artifacts") or []],
    }
    for key in ("diff", "summary"):
        if summary.get(key) is not None:
            card[key] = summary[key]
    if results is not None:
        card["results"] = results
    return validate_card(card)


def publish(summary: dict[str, Any], *, run: dict | None, store: Any) -> None:
    """Run event ``run_result`` (``/runs/{id}/events``, Portal + Cowork) + the card in
    the owner's teach chat. Best-effort: the summary row is already durable and
    readable through ``GET /runs/{id}/summary``; a failed push is logged, not raised."""
    tenant = (run or {}).get("tenant_id") or ""
    try:
        store.audit(event_type=RUN_RESULT, run_id=summary["run_id"], tenant_id=tenant,
                    payload={"narrative_status": summary.get("narrative_status") or "none"})
    except Exception:  # noqa: BLE001 - durable row exists; GET is the backstop
        logger.warning("run_result event failed (run=%s)", summary.get("run_id"), exc_info=True)
    try:
        _push_chat_card(summary, run=run or {}, store=store)
    except Exception:  # noqa: BLE001 - durable row exists; GET is the backstop
        logger.warning("run_result chat card failed (run=%s)", summary.get("run_id"),
                       exc_info=True)


def _push_chat_card(summary: dict[str, Any], *, run: dict, store: Any) -> None:
    """Append the card to the transcript of the teach session the workflow was
    activated from (``workflows.activated_by_session``) — the owner's chat, which both
    doors replay. A workflow with no teach session has no chat to push into."""
    workflow_id = str(run.get("workflow_id") or "")
    tenant = run.get("tenant_id") or ""
    with store._conn() as c:
        row = store._fetchone(c, "SELECT name, activated_by_session FROM workflows "
                                 "WHERE id=%s", (workflow_id,))
    session_id = (dict(row).get("activated_by_session") if row else None) or None
    if not session_id or not tenant:
        return
    from .run_result_chat import result_card_for  # imports this module (cycle)

    card = result_card_for(run, door="teach_chat", summary=summary, store=store)
    if card is None:
        return
    text = summary_text(summary, workflow_name=str(dict(row).get("name") or workflow_id),
                        run_id=summary["run_id"],
                        link=portal_run_link(summary["run_id"], tenant))
    from services.api.teams_chat_store import get_teams_chat_store

    get_teams_chat_store().append_message(
        session_id, tenant, "assistant", text, RUN_RESULT,
        f"{RUN_RESULT}:{summary['run_id']}:{summary.get('narrative_status') or 'none'}",
        tool_calls=[{"card": card}])


__all__ = [
    "COUNT_NAMES", "DIFF_MAX_ROWS", "MATCH_COLUMN", "NARRATIVE_STATUSES", "RECOVERY_STATUSES",
    "RUN_RESULT", "SUMMARY_STATUSES", "attach_narrative", "bounded_diff", "compute_numbers",
    "finalize", "load", "match_counts", "portal_run_link", "publish", "recovery",
    "row_details", "run_result_card", "summary_text",
]
