"""The end of a ``sheet_page_read`` run as chat cards (spec ``cowork-sheet-row-enrich``
H10, R-8, R-9).

Harness components: **Validation** (every number comes from the run's own step
outputs, never a model; every card passes ``validate_card``) + **Context** (the
person sees "old → new" per cell and why a row was left as it was).

Producer contract (what the run writes, read here):

* ``diff`` / ``summary`` — the report step puts them in its outputs (H1, from H7
  ``update_cells_by_key``): any SUCCEEDED step output, at any depth ≤ 4, holding a
  ``diff`` list (``_RUN_DIFF`` shape) and/or a ``summary`` object
  ``{ok, partial, failed, total}``. The latest step wins.
* per-row read frames (H4/H6) — inline records carrying ``__read_status`` /
  ``__read_reason`` / ``__url``. Used for the summary when the report did not give
  one, and to name the site to sign in to when rows hit ``login_wall`` (in the
  sentence — no ``open_login`` button: nothing can open it for a capture-only run).

``retry_failed`` ("Thử lại các dòng lỗi", R-9) is offered whenever the run left failed
rows: its id is the chip label ``sheet_read:retry:<run_id>``
(:func:`.sheet_page_read.retry_label`) — the chip re-runs ONLY those rows on the run's
own result copy (``ai/page_read_plan_retry``). Rows the breaker did not open
(``paused_after_failures``, R-6) get a sentence of their own: the site is probably
blocking or wants a sign-in.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

#: Read statuses (H4 ``__read_status``) → ``run_result.summary`` buckets.
_BUCKETS = {"ok": "ok", "partial": "partial", "failed": "failed"}
#: A row the page refused to show without signing in (H3 reason code).
LOGIN_WALL = "login_wall"
#: A row the map breaker did not dispatch (``map_items.PAUSED_REASON``).
PAUSED = "paused_after_failures"
RETRY_LABEL = "Thử lại các dòng lỗi"
_MAX_DEPTH = 4
#: How deep a fetch op sits in a workflow definition: steps → step → map → body → skill
#: → config → skill_spec → operations → op (9), with headroom.
_DEFINITION_DEPTH = 12


def _walk(value: Any, depth: int = 0, max_depth: int = _MAX_DEPTH) -> Iterable[Any]:
    if depth > max_depth:
        return
    yield value
    if isinstance(value, Mapping):
        for item in value.values():
            yield from _walk(item, depth + 1, max_depth)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item, depth + 1, max_depth)


def _succeeded_outputs(steps: Sequence[Mapping[str, Any]]) -> list[Any]:
    return [s.get("outputs_json") for s in steps if s.get("status") == "succeeded"]


def row_details(steps: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """``{"diff"?: [...], "summary"?: {...}}`` from the report step's outputs."""
    found: dict[str, Any] = {}
    for outputs in _succeeded_outputs(steps):
        for node in _walk(outputs):
            if not isinstance(node, Mapping):
                continue
            if isinstance(node.get("diff"), list):
                found["diff"] = [dict(d) for d in node["diff"] if isinstance(d, Mapping)]
            summary = node.get("summary")
            if isinstance(summary, Mapping) and {"ok", "failed", "total"} <= set(summary):
                found["summary"] = {k: max(0, int(summary.get(k) or 0))
                                    for k in ("ok", "partial", "failed", "total")}
    return found


def read_rows(steps: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Every inline per-row read record (``__read_status`` set), first seen per row."""
    seen: dict[str, Mapping[str, Any]] = {}
    for outputs in _succeeded_outputs(steps):
        for node in _walk(outputs):
            if isinstance(node, Mapping) and node.get("__read_status") in _BUCKETS:
                key = str(node.get("__row_key") or len(seen))
                seen.setdefault(key, node)
    return list(seen.values())


def _summary_of(rows: Sequence[Mapping[str, Any]]) -> dict[str, int] | None:
    if not rows:
        return None
    out = {"ok": 0, "partial": 0, "failed": 0, "total": len(rows)}
    for row in rows:
        out[_BUCKETS[str(row["__read_status"])]] += 1
    return out


def _login_origin(rows: Sequence[Mapping[str, Any]]) -> str | None:
    from urllib.parse import urlsplit

    from services.runtime.devices.site_grants import SiteGrantError, normalise_origin

    for row in rows:
        if row.get("__read_status") == "failed" and row.get("__read_reason") == LOGIN_WALL:
            parts = urlsplit(str(row.get("__url") or ""))
            try:
                return normalise_origin(f"{parts.scheme}://{parts.netloc}")
            except SiteGrantError:
                continue
    return None


def _paused_after(rows: Sequence[Mapping[str, Any]]) -> str:
    """``"<K> dòng"`` of the breaker when it paused this run (a row ended :data:`PAUSED`),
    else ``""``. K is the configured breaker (``AGENTOS_MAP_BREAKER_CONSECUTIVE``)."""
    if not any(row.get("__read_status") == "failed" and row.get("__read_reason") == PAUSED
               for row in rows):
        return ""
    from services.api.config_tunables import get_map_breaker_consecutive

    k = get_map_breaker_consecutive()
    return f"{k} dòng" if k else "nhiều dòng"


def recovery_card(*, run_id: str, phase: str, summary: Mapping[str, Any] | None,
                  rows: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """``error_recovery`` for a ``partially_failed`` / ``failed`` run, else ``None``."""
    from services.runtime.ai import chat_cards as cards

    if phase not in ("partially_failed", "failed"):
        return None
    from .sheet_page_read import retry_label

    failed = int((summary or {}).get("failed") or 0)
    total = int((summary or {}).get("total") or 0)
    # No ``open_login`` button: a reader replay is capture-only (H1) so it never parks on a
    # sign-in page, and the open-login door needs a session probe this run does not have —
    # the button would be a dead end. The sentence names the site instead (review pass 1).
    actions: list[dict[str, str]] = [{"id": "dismiss", "label": "Để sau", "kind": "dismiss"}]
    if failed and total:  # a retry re-runs exactly these rows — nothing to retry otherwise
        actions.insert(0, {"id": retry_label(run_id), "label": RETRY_LABEL,
                           "kind": "retry_failed"})
    origin = _login_origin(rows)
    paused = _paused_after(rows)
    if paused:
        title = (f"Em tạm dừng sau {paused} lỗi liên tiếp — trang có thể đang chặn "
                 "hoặc cần đăng nhập")
        reason = (f"{failed}/{total} dòng chưa có số mới. " if total else "") + (
            "Em chưa mở các dòng còn lại để trang không chặn thêm; số cũ được giữ nguyên. "
            "Anh chị mở thử một link trên Chrome rồi bấm «Thử lại các dòng lỗi».")
    elif phase == "partially_failed":
        title = "Một số dòng chưa đọc được"
        reason = (f"{failed}/{total} dòng chưa có số mới. " if total else "") + (
            "Em giữ nguyên số cũ của các dòng đó và ghi lý do ở cột ghi chú.")
    else:
        title = "Lượt chạy chưa thành công"
        reason = "Em chưa đọc được trang nào trong lượt này — file của anh chị không bị đổi."
    if origin:
        host = origin.split("://", 1)[-1]
        reason += (f" Một số trang cần anh chị đăng nhập {host} trên Chrome trước, "
                   "rồi chạy lại.")
    return cards.error_recovery(title=title, reason_text=reason, actions=actions,
                                run_id=run_id, failed_rows=failed if total else None)


def result_text(phase: str, summary: Mapping[str, Any] | None) -> str:
    """One templated line for the end of the turn (numbers only, no model)."""
    if not summary or not summary.get("total"):
        return ""
    ok, total = int(summary.get("ok") or 0), int(summary.get("total") or 0)
    if phase == "succeeded":
        return f"Xong: {ok}/{total} dòng có số mới. Anh chị tải bản đã cập nhật ở thẻ kết quả."
    if phase == "partially_failed":
        return (f"Xong {ok}/{total} dòng có số mới · {total - ok} dòng chưa đọc được "
                "(xem lý do từng dòng).")
    return ""


def _end_state(steps: Sequence[Mapping[str, Any]]
               ) -> tuple[dict[str, Any], list[Mapping[str, Any]], dict[str, Any] | None]:
    """``(row details, per-row read records, row summary)`` of a finished run."""
    details = row_details(steps)
    rows = read_rows(steps)
    return details, rows, details.get("summary") or _summary_of(rows)


def reads_pages(definition: Any) -> bool:
    """Whether a workflow definition reads pages with a reader profile (H4: an op whose
    ``params.page_reader`` names one) — the runs ``error_recovery`` / its retry are for."""
    for node in _walk(definition, max_depth=_DEFINITION_DEPTH):
        params = node.get("params") if isinstance(node, Mapping) else None
        if isinstance(params, Mapping) and isinstance(params.get("page_reader"), str) \
                and params["page_reader"]:
            return True
    return False


def run_recovery(*, run_id: str, phase: str, steps: Sequence[Mapping[str, Any]]
                 ) -> dict[str, Any] | None:
    """The ``error_recovery`` card :func:`end_cards` would show for this run, read from its
    steps alone — for a result read after the chat relay (``run_summary.load``)."""
    _details, rows, summary = _end_state(steps)
    return recovery_card(run_id=run_id, phase=phase, summary=summary, rows=rows)


def end_cards(*, run_id: str, phase: str, base_card: Mapping[str, Any] | None,
              steps: Sequence[Mapping[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """``(text, cards)`` once the run is terminal: ``run_result`` (+ ``diff`` /
    ``summary``) when there is a result, then ``error_recovery`` when rows failed."""
    from services.runtime.ai import chat_cards as cards

    details, rows, summary = _end_state(steps)
    out: list[dict[str, Any]] = []
    if base_card is not None and phase in ("succeeded", "partially_failed", "degraded"):
        out.append(cards.with_row_details(base_card, diff=details.get("diff"),
                                          summary=summary))
    recovery = recovery_card(run_id=run_id, phase=phase, summary=summary, rows=rows)
    if recovery is not None:
        out.append(recovery)
    return result_text(phase, summary), out


__all__ = ["LOGIN_WALL", "PAUSED", "RETRY_LABEL", "end_cards", "read_rows", "reads_pages",
           "recovery_card", "result_text", "row_details", "run_recovery"]
