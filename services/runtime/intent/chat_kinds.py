"""What a chat surface SHOWS for the read-only gateway kinds ``teach`` + ``status``.

Spec tax-reconciliation-onboarding R-1. Harness component: **Context** (the reply
is grounded in rows the platform holds — the caller's own runs, a real teach
session id — never model prose) + **Orchestration** (one renderer for both
surfaces, so Portal Tím and Cowork cannot drift).

Every card is built by ``ai/chat_cards`` and therefore validated against the
closed ``chat_card`` union — no new card kind is introduced:

* ``teach``  → text + a ``next_steps`` card with ONE ``link`` option whose ``id``
  is the Portal path of the opened teach session (``/workflows/new/<session>``).
* ``status`` → text + up to :data:`MAX_STATUS_RUNS` ``run_status`` cards, newest
  first. ``status:<workflow_id>`` lists that workflow; bare ``status`` lists the
  caller's latest runs across the workflows they may run.

Run visibility is the SAME rule ``GET /runs`` applies to a non-admin (tenant AND
``initiator`` = the caller): a status card cannot become a side door onto a
co-worker's run history. A workflow outside the caller's allowed set never
reaches here — ``status:<id>`` is only offered for allowed workflows
(``intent/context.py``) and the S5 gate refuses anything else.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from .labels import BARE_LABELS, ref_of

#: How many runs one status reply shows (a chat card, not a run list page).
MAX_STATUS_RUNS = 3

#: Portal path of a teach session (``services/ui-v2/src/App.tsx``).
TEACH_PATH = "/workflows/new/{session_id}"
#: Portal path of the run list, offered when there is nothing to show.
RUNS_PATH = "/runs"

_RUNS_SQL = """
    SELECT r.run_id, r.workflow_id, r.status, r.error, r.started_at, r.inputs_json,
           w.name AS workflow_name, w.domain, w.definition_json
    FROM runs r JOIN workflows w ON w.id = r.workflow_id
    WHERE r.tenant_id = %(tenant)s AND r.initiator = %(sub)s
      AND r.workflow_id = ANY(%(workflows)s::text[])
    ORDER BY r.started_at DESC
    LIMIT %(cap)s
"""

_STEPS_SQL = "SELECT step_id, status FROM run_steps WHERE run_id = %s ORDER BY id"
#: read only for a degraded run (#2953): the outputs say whether the stop was a business one.
_STEP_OUTPUTS_SQL = "SELECT step_id, status, outputs_json FROM run_steps WHERE run_id = %s ORDER BY id"


#: Plan kinds this module renders.
READ_KINDS: frozenset[str] = frozenset({"teach", "status"})


class TeachUnavailable(Exception):
    """The surface could not open a teach session (e.g. the tenant's hourly
    session budget is spent). ``message_vi`` is shown instead of a link."""

    def __init__(self, message_vi: str) -> None:
        self.message_vi = message_vi
        super().__init__(message_vi)


@dataclass(frozen=True)
class KindReply:
    """Text + validated cards for one turn."""

    text: str
    cards: tuple[dict[str, Any], ...] = field(default_factory=tuple)


def teach_reply(session_id: str, *, title: str = "") -> KindReply:
    """The teach hand-over: a link to the session the surface just opened."""
    from services.runtime.ai import chat_cards as cards

    path = TEACH_PATH.format(session_id=str(session_id))
    link = cards.next_steps([{"id": path, "kind": "link",
                              "label": "Mở phiên Dạy việc"}])
    name = f" «{title}»" if title else ""
    text = (f"Dạ, em đã mở một phiên Dạy việc{name} cho anh chị. Anh chị kể lại "
            "các bước mình làm, kéo file mẫu vào, em dựng bản nháp để xem lại "
            "và chạy thử nhé.")
    return KindReply(text, (link,) if link else ())


def _workflow_ids(target: str, allowed_labels: Sequence[str]) -> list[str]:
    """``status:<id>`` → ``[id]``; bare ``status`` → every allowed workflow id."""
    if target not in BARE_LABELS:
        return [ref_of(target)]
    return [label.split(":", 1)[1] for label in allowed_labels
            if label.startswith("workflow:")]


def _steps_total(definition: Any) -> int:
    steps = definition.get("steps") if isinstance(definition, Mapping) else None
    return len(steps) if isinstance(steps, list) else 0


def _when(value: Any) -> str:
    return value.strftime("%d/%m %H:%M") if hasattr(value, "strftime") else ""


def status_reply(
    conn: Any, *, principal: Any, tenant_id: str, target: str,
    allowed_labels: Sequence[str], title: str = "",
) -> KindReply:
    """Latest runs of ``target`` the caller started, as ``run_status`` cards."""
    from services.runtime.ai import chat_cards as cards
    from services.runtime.ai.chat_stream import _step_progress

    sub = str(getattr(principal, "username", "") or "")
    workflows = _workflow_ids(target, allowed_labels)
    rows: list[Mapping[str, Any]] = []
    if workflows and sub:
        with conn.cursor() as cur:
            cur.execute(_RUNS_SQL, {"tenant": tenant_id, "sub": sub,
                                    "workflows": workflows,
                                    "cap": MAX_STATUS_RUNS})
            rows = list(cur.fetchall())
    subject = f"«{title}»" if title else "các quy trình của anh chị"
    if not rows:
        link = cards.next_steps([{"id": RUNS_PATH, "kind": "link",
                                  "label": "Mở danh sách lượt chạy"}])
        return KindReply(
            f"Em chưa thấy lượt chạy nào của {subject} do anh chị khởi chạy.",
            (link,) if link else ())
    built: list[dict[str, Any]] = []
    lines: list[str] = []
    for row in rows:
        with conn.cursor() as cur:
            cur.execute(_STEPS_SQL, (row["run_id"],))
            step_rows = list(cur.fetchall())
        done, current = _step_progress(step_rows)
        phase = str(row["status"] or "pending")
        recheck = _recheck_of(conn, row) if phase == "degraded" else None
        card = cards.run_status(
            run_id=str(row["run_id"]), workflow_id=str(row["workflow_id"]),
            phase=phase, step_index=done,
            steps_total=max(_steps_total(row["definition_json"]), done),
            step_id=current, recheck=recheck,
            degraded_reason=(str(row["error"] or "") or None)
            if phase == "degraded" else None)
        built.append(card)
        lines.append(f"• {cards.display_title(row['workflow_name'] or row['workflow_id'], row.get('domain'))} — "
                     f"{_when(row['started_at'])}: {card['status_text']}")
    text = f"Dạ, {len(rows)} lượt chạy gần nhất của {subject}:\n" + "\n".join(lines)
    return KindReply(text, tuple(built))


def _recheck_of(conn: Any, row: Mapping[str, Any]) -> bool | None:
    """``chat_run_followup.recheck_offered`` on the run's PINNED definition (the workflow's live
    one only for a run never pinned) and its step rows with outputs; ``None`` = not readable."""
    from services.runtime.ai.chat_run_followup import recheck_offered
    from services.runtime.workflow_versions.store import pinned_definition_for_run

    try:
        with conn.cursor() as cur:
            cur.execute(_STEP_OUTPUTS_SQL, (row["run_id"],))
            step_rows = list(cur.fetchall())
            definition = pinned_definition_for_run(cur, str(row["run_id"]))
        return recheck_offered(definition or row["definition_json"] or {}, row, step_rows)
    except Exception:  # noqa: BLE001 - the card then says the plain text, never fails the reply
        return None


def reply_for_plan(
    conn: Any, *, plan: Any, principal: Any, tenant_id: str, allowed: Any,
    text: str, open_teach: Callable[[str], str] | None,
) -> KindReply:
    """Render a ``teach`` / ``status`` plan. ``open_teach(text) -> session_id`` is
    the surface's door into the teach-session store (an API concern, injected so
    this package stays free of HTTP-layer imports)."""
    if plan.kind == "teach":
        if open_teach is None:
            raise ValueError("a teach plan needs the surface's open_teach door")
        try:
            return teach_reply(open_teach(text))
        except TeachUnavailable as exc:
            return KindReply(exc.message_vi)
    if plan.kind == "status":
        title = ""
        if plan.target not in BARE_LABELS:
            title = allowed.title_of(f"workflow:{ref_of(plan.target)}").split(" — ")[0]
        return status_reply(conn, principal=principal, tenant_id=tenant_id,
                            target=plan.target, allowed_labels=allowed.labels,
                            title=title)
    raise ValueError(f"chat_kinds does not render plan kind {plan.kind!r}")


__all__ = [
    "MAX_STATUS_RUNS", "READ_KINDS", "RUNS_PATH", "TEACH_PATH", "KindReply",
    "TeachUnavailable", "reply_for_plan", "status_reply", "teach_reply",
]
