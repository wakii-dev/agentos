"""Builders for the nine ``chat_card`` kinds (G-17) — PURE, no I/O.

Harness component: **Context** (grounding what the user sees in real data) +
**Validation** (every card leaves here schema-checked).

Two rules this module exists to enforce, both from the Golden-2 plan §2:

1. **Chips and forms are DATA, never model output** (plan decision B-e): a
   ``next_steps`` chip comes from the pinned workflow definition's own
   ``next_steps`` list or from the router's RBAC-filtered top candidates — facts
   the platform already holds. No prose parsed, no label invented.
2. **Dates and numbers are computed by CODE** (plan §2.4): "thứ 3 tuần sau" is
   resolved by :func:`derive_date` against the tenant's calendar day — the model
   never fills a date.

Every function is pure in its arguments (the caller passes ``today`` instead of
this module reading a clock, so a test pins the calendar) and every return value
passes ``chat_card_schema.validate_card``, so an impossible card cannot ship.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

from .chat_card_schema import (
    CARD_APPROVAL, CARD_CITATION, CARD_CLARIFY, CARD_CONFIRM, CARD_ERROR_RECOVERY,
    CARD_HELD, CARD_NEXT_STEPS, CARD_PERMISSION_REQUEST, CARD_RUN_RESULT,
    CARD_RUN_STATUS, CARD_SHEET_PREVIEW, CARD_THINKING, CARD_WORK_PLAN,
    MANAGER_SOURCES, RUN_PHASES, SHEET_PREVIEW_MAX_SAMPLE_ROWS, WAIT_KINDS, card_clarify_reason,
    validate_card,
)
# The typed form (plan §2.4) is built in ``chat_card_form`` — one builder, re-exported.
from .chat_card_form import (  # noqa: F401
    MAX_FIELDS, form_from_definition, missing_form, value_problems,
)
from .chat_card_values import _coerce, _default_of, _field_type, derive_date  # noqa: F401

#: Hard caps so one odd definition cannot produce an unrenderable card.
MAX_NEXT_STEPS = 4
MAX_ROWS = 12
#: Snippet ceiling for a value echoed into a confirm row.
ROW_VALUE_CHARS = 120

#: Vietnamese copy per run phase — one place; every RUN_PHASES value must appear.
_PHASE_TEXT: dict[str, str] = {
    "pending": "Đã nhận việc, đang xếp lịch chạy…",
    "running": "Đang chạy…",
    "awaiting_approval": "Đang chờ quản lý duyệt…",
    "awaiting_login": "Đang chờ anh chị đăng nhập hệ thống liên quan để chạy tiếp…",
    "degraded": "Đã dừng giữa chừng — cần anh chị xem lại.",
    "succeeded": "Xong việc.",
    "partially_failed": "Xong việc, nhưng một số dòng chưa làm được — anh chị xem lý do từng dòng.",
    "failed": "Việc chạy không thành công.",
    "cancelled": "Việc đã bị huỷ.",
}
#: ``awaiting_login`` whose cause is the person's own lapsed sign-in (``wait_kind="session"``,
#: #2374): nothing to register — reopening Portal resumes the run by itself.
SESSION_WAIT_TEXT = ("Phiên đăng nhập đã hết hạn — anh chị mở lại / đăng nhập lại Portal, "
                     "việc sẽ tự chạy tiếp.")
#: ``wait_kind="session"`` on ANOTHER person's sign-in (#2418): the run reads as the chosen
#: Monitor (``item_actor_sso``), so only that person can resume it — say who, not "anh chị".
SESSION_WAIT_FOR_TEXT = ("Đang chờ {person} đăng nhập lại Portal — phiên đăng nhập của người đứng tên "
                         "tra cứu ({person}) đã hết hạn. Nhờ {person} mở Portal và đăng nhập, việc sẽ "
                         "tự chạy tiếp; anh chị không cần đăng ký kết nối.")
#: ``degraded`` for a BUSINESS stop (GitLab #1828): the run reached its conclusion and a
#: declared step stops before hand-off — a person takes it from here; nothing to sign in
#: to and re-run. The plain ``degraded`` text above stays for a cause the person can fix
#: (sign-in / connection / permission) and for an unknown cause.
DEGRADED_HANDOFF_TEXT = "Đã có kết quả — cần anh chị xử lý tiếp."
#: A refused approval ends the run ``succeeded`` + ``outcome = rejected`` (``run_outcome``):
#: the phase alone would read "Xong việc." over work that was stopped.
REJECTED_TEXT = "Yêu cầu không được duyệt."


def rejected_text(run: Mapping[str, Any]) -> str:
    """:data:`REJECTED_TEXT` for a run whose approval was refused, else ``""`` (the phase's
    own text). One rule for the run message and the transcript's live status card."""
    refused = str(run.get("status") or "") == "succeeded" \
        and str(run.get("outcome") or "") == "rejected"
    return REJECTED_TEXT if refused else ""


# ── simple cards ─────────────────────────────────────────────────────────────

def thinking(text: str) -> dict[str, Any]:
    return validate_card({"card": CARD_THINKING, "text": str(text)})


def held(reason: str, text: str) -> dict[str, Any]:
    return validate_card({"card": CARD_HELD, "reason": str(reason),
                          "text": str(text)})


def citation(*, doc_id: str, title: str, section: str = "",
             url: str | None = None) -> dict[str, Any]:
    return validate_card({"card": CARD_CITATION, "doc_id": str(doc_id),
                          "title": str(title), "section": str(section or ""),
                          "url": url})


def citations_from_kb(
    citations: Sequence[Mapping[str, Any]] | None,
) -> list[dict[str, Any]]:
    """KB ``done.data.citations[]`` → ``citation`` cards (one shape in, one out).

    The producer side of this boundary is ``kb_answer_frames.citation_from_hit``:
    ``doc_code`` is the human reference and ``document_id`` the surrogate key, so
    ``doc_id`` prefers the code and falls back to the id — never empty, because a
    citation with no reference is not evidence a person can check.
    """
    cards: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in citations or ():
        doc_id = str(item.get("doc_code") or item.get("document_id") or "").strip()
        title = str(item.get("title") or "").strip() or doc_id
        section = str(item.get("section_path") or "").strip()
        if not doc_id:
            continue
        key = (doc_id, section)
        if key in seen:
            continue
        seen.add(key)
        cards.append(citation(doc_id=doc_id, title=title, section=section))
    return cards


def clarify(*, turn_id: str, reason: str, question: str,
            options: Iterable[Mapping[str, Any]] = (),
            allow_free_text: bool = True) -> dict[str, Any]:
    """The gateway's clarify outcome as a card (options already RBAC-bounded)."""
    rendered = [{"label": str(option.get("label") or ""),
                 "title": str(option.get("title") or option.get("label") or ""),
                 "p": float(option.get("p") or 0.0)}
                for option in list(options)[:MAX_NEXT_STEPS]]
    return validate_card({
        "card": CARD_CLARIFY, "turn_id": str(turn_id), "reason": card_clarify_reason(reason),
        "question": str(question), "allow_free_text": bool(allow_free_text),
        "options": rendered})


# ── next steps (DATA, not a model) ───────────────────────────────────────────

def next_steps(options: Sequence[Mapping[str, Any]],
               turn_id: str | None = None) -> dict[str, Any] | None:
    """A ``next_steps`` card, or ``None`` when there is nothing to offer.

    ``None`` rather than an empty card: the schema requires at least one option,
    because an empty chip row is UI noise that tells the user nothing.
    ``turn_id`` is the turn the chips answer (the chip turn posts it back as
    ``of_turn``); on a plain answer turn NO other card carries one, so omitting
    it makes the chip unclickable.
    """
    rendered: list[dict[str, Any]] = []
    seen: set[str] = set()
    for option in options:
        identifier = str(option.get("id") or "").strip()
        label = str(option.get("label") or "").strip()
        kind = str(option.get("kind") or "chip").strip()
        if not identifier or not label or identifier in seen:
            continue
        seen.add(identifier)
        rendered.append({"id": identifier, "label": label, "kind": kind})
        if len(rendered) >= MAX_NEXT_STEPS:
            break
    if not rendered:
        return None
    return validate_card({"card": CARD_NEXT_STEPS, "options": rendered,
                          "turn_id": (turn_id or None)})


def next_steps_from_definition(
    definition: Mapping[str, Any] | None,
    turn_id: str | None = None,
) -> dict[str, Any] | None:
    """Chips authored IN the workflow definition (``definition_json.next_steps``).

    Step 16 of the golden path: after a run finishes the follow-up offers come
    from the PINNED version's own data, so they are reviewable, diffable and
    identical on every surface. An entry may name a ``target`` label (round-trip
    safe, so the chip can actually start the work) or just a free-form ``id``.
    """
    raw = (definition or {}).get("next_steps")
    if not isinstance(raw, list):
        return None
    options: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        # ``target`` (an intent label) FIRST: the chip turn posts it back as
        # ``chosen_label`` and the gateway only accepts a label it allows, so a
        # label-shaped id is the round-trip-safe form.
        identifier = str(item.get("target") or item.get("id")
                         or item.get("label") or "").strip()
        label = str(item.get("label") or item.get("title")
                    or item.get("id") or "").strip()
        kind = "link" if item.get("url") or item.get("kind") == "link" else "chip"
        options.append({"id": identifier, "label": label, "kind": kind})
    return next_steps(options, turn_id)


def next_steps_from_candidates(
    candidates: Sequence[Mapping[str, Any]], *, titles: Mapping[str, str],
    allowed: Iterable[str], exclude: Iterable[str] = (),
    turn_id: str | None = None,
) -> dict[str, Any] | None:
    """Chips for the EFFECTFUL labels the router itself ranked for this turn.

    Why this is data and not a guess: ``candidates`` is the turn's own kNN top-k
    (``GatewayOutcome.t0_top``) against the seeded example corpus and ``allowed``
    is the S1 RBAC-filtered set — so the chip after a policy answer is the
    workflow whose own examples are nearest to the question, and only if the
    caller may run it. A label with no registered title is skipped, not shown
    raw: a chip must be readable.

    ``id`` is the intent LABEL, which the chip turn pins as ``chosen_label``:
    the gateway re-checks it, so a tampered chip cannot widen access.
    """
    allowed_set = set(allowed)
    skip = set(exclude)
    options: list[dict[str, Any]] = []
    for item in candidates:
        label = str(item.get("label") or "")
        if label in skip or label not in allowed_set:
            continue
        if not label.startswith(("workflow:", "skill:", "action:")):
            continue  # kb/teach/brain are answers, not "next steps"
        title = str(titles.get(label) or "").strip()
        if not title:
            continue
        options.append({"id": label, "label": title.split(" — ")[0][:80],
                        "kind": "chip"})
    return next_steps(options, turn_id)


# ── confirm / run / approval ─────────────────────────────────────────────────

def _labels_of(definition: Mapping[str, Any] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for spec in ((definition or {}).get("inputs") or ()):
        if isinstance(spec, Mapping):
            name = str(spec.get("name") or spec.get("key") or "")
            if name:
                out[name] = str(spec.get("label") or spec.get("title") or name)
    return out


#: ``plan.context_refs["slot_sources"]`` values that were read from the turn, not typed
#: into a form (spec capability-registry R-9 / T-11).
#: ``"link"`` = derived from a pasted link (``intent/slot_derive.SOURCE_LINK``, spec
#: access-request-chat-self-service R-4/R-5) — said as such, so the person checks it.
#: ``"slot"`` = derived from another input's value (``intent/slot_derive.SOURCE_SLOT``,
#: R-21) — the row names that input (``context_refs["slot_derived_from"]``).
AUTO_FILLED_SOURCES = ("text", "model", "link", "slot")
AUTO_FILLED_SUFFIX = " (em hiểu từ câu chat — anh chị kiểm lại)"
#: The suffix per source; a source without its own wording uses :data:`AUTO_FILLED_SUFFIX`.
AUTO_FILLED_SUFFIXES: dict[str, str] = {
    "link": " (em suy ra từ link — anh chị kiểm lại)",
    "slot": " (em suy ra từ ô khác — anh chị kiểm lại)",
}
#: ``"slot"`` suffix when the source input's label is known.
FROM_SLOT_SUFFIX = " (em suy ra từ «{label}» — anh chị kiểm lại)"


def auto_filled_suffix(source: str | None, from_label: str | None = None) -> str:
    """The confirm-row suffix of a value the platform filled itself, else ``""``.
    ``from_label`` = the label of the input a ``"slot"`` value was read from."""
    if source not in AUTO_FILLED_SOURCES:
        return ""
    if source == "slot" and from_label:
        return FROM_SLOT_SUFFIX.format(label=from_label)
    return AUTO_FILLED_SUFFIXES.get(str(source), AUTO_FILLED_SUFFIX)


def into_field(definition: Mapping[str, Any] | None, name: str) -> str:
    """The field an OBJECT input shows (``x-agentos-derive.into``, #2201), else ``""``."""
    for spec in ((definition or {}).get("inputs") or ()):
        if isinstance(spec, Mapping) and str(spec.get("name") or spec.get("key") or "") == name:
            raw = spec.get("x-agentos-derive")
            return str(raw.get("into") or "") if isinstance(raw, Mapping) else ""
    return ""


def row_value_text(value: Any, into: str = "") -> str:
    """A confirm-row value as a person reads it: a list (an ``array`` input, e.g. several order
    codes read from one sentence — intent/slots ``KIND_PATTERN_LIST``) is its items joined by
    ", ", never Python's ``['A', 'B']``. An object shows its ``into`` field (a derive ``into``
    input, ``{key: FADS-1}`` → ``FADS-1``, #2407); any other object reads ``a: 1, b: 2``;
    never a Python or JSON repr. Anything else is ``str(value)``."""
    if isinstance(value, (list, tuple)):
        parts = (row_value_text(v, into) for v in value if v is not None)
        return ", ".join(t for t in parts if t)
    if isinstance(value, Mapping):
        if into and value.get(into) not in (None, ""):
            return row_value_text(value[into])
        parts = ((str(k), row_value_text(v)) for k, v in value.items() if v is not None)
        return ", ".join(f"{k}: {t}" for k, t in parts if t)
    return str(value)


def confirm_from_plan(
    plan: Any, *, definition: Mapping[str, Any] | None = None,
    title: str = "", manager: Mapping[str, Any] | None = None,
    confirm_label: str = "Đồng ý", cancel_label: str = "Thôi",
    rows: Sequence[Mapping[str, Any]] | None = None,
    edit_form: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The "here is exactly what I will do" card, bound to ``plan.plan_hash``.

    ``edit_form`` (``chat_card_form.edit_form``) = the "Sửa" form; display only.

    Every row is a plan parameter rendered with the definition's own label, so
    the preview cannot show one thing and run another: the hash the user sends
    back is computed over these very parameters (``intent/plan.py::plan_hash``).
    """
    from services.runtime.intent.slot_options import shown_params

    labels = _labels_of(definition)
    # ``rows`` given: a plan whose params are ids/hashes (a sheet plan) shows what
    # they STAND FOR (file, row count …); the hash still binds those very params.
    # Otherwise a value the platform READ from the chat turn (code or the checked
    # light-tier proposal, intent/slots.py) is flagged, so the person checks it first.
    refs = getattr(plan, "context_refs", {}) or {}
    sources = dict(refs.get("slot_sources") or {})
    read_from = dict(refs.get("slot_derived_from") or {})  # R-21: input → its source input
    pairs = ([(str(r["label"]), r["value"], "") for r in rows] if rows is not None
             else [(labels.get(name, name) + auto_filled_suffix(
                 sources.get(name), labels.get(str(read_from.get(name) or ""))), value,
                 into_field(definition, name))
                   for name, value in shown_params(plan).items()])  # R-4: label of a code
    shown = [{"label": label, "value": row_value_text(value, into)[:ROW_VALUE_CHARS]}
             for label, value, into in pairs[:MAX_ROWS]]
    if manager:
        source = str(manager.get("source") or "")
        who = str(manager.get("display_name") or manager.get("username") or "")
        suffix = f" (nguồn: {source})" if source in MANAGER_SOURCES else ""
        shown.append({"label": "Người duyệt", "value": f"{who}{suffix}"[:ROW_VALUE_CHARS]})
    level = int(getattr(plan, "delegation_level", 0) or 0)
    extra = {"edit_form": dict(edit_form)} if edit_form else {}
    return validate_card({
        **extra,
        "card": CARD_CONFIRM, "turn_id": str(getattr(plan, "turn_id", "")),
        "plan_hash": str(getattr(plan, "plan_hash", "")),
        "title": str(title or "Xác nhận trước khi làm"),
        "effects": str(getattr(plan, "effects", "read")),
        "delegation_level": f"L{max(0, min(5, level))}",
        "rows": shown, "confirm_label": str(confirm_label),
        "cancel_label": str(cancel_label)})


# ── sheet row enrich (spec cowork-sheet-row-enrich §Design "Registry thẻ") ───

def sheet_preview(
    *, attachment_id: str, filename: str, profile: Mapping[str, Any],
    link_column: str | None = None, sample_rows: Sequence[Sequence[Any]] = (),
) -> dict[str, Any]:
    """``sheet_preview`` from a ``sheet_profile.profile_sheet`` profile (facts, no model)."""
    return validate_card({
        "card": CARD_SHEET_PREVIEW, "attachment_id": str(attachment_id),
        "filename": str(filename), "sheet": profile.get("sheet"),
        "sheets": [str(s) for s in profile.get("sheets") or []],
        "row_count": max(0, int(profile.get("row_count") or 0)),
        "columns": [{"name": str(c.get("name") or ""), "kind": str(c.get("kind")),
                     "filled": max(0, int(c.get("filled") or 0))}
                    for c in profile.get("columns") or []],
        "link_column": link_column,
        "sample_rows": [["" if v is None else str(v) for v in row]
                        for row in list(sample_rows)[:SHEET_PREVIEW_MAX_SAMPLE_ROWS]]})


def work_plan(plan: Mapping[str, Any], *, turn_id: str, plan_hash: str) -> dict[str, Any]:
    """A ``work_plan`` the Run button can confirm: the client sends ``{kind: "confirm",
    of_turn: plan_id, plan_hash}``, so ``plan_id`` IS the turn the confirmation is
    parked under and ``plan_hash`` its hash (Cowork contract, stage 2b)."""
    return validate_card({**dict(plan), "card": CARD_WORK_PLAN, "plan_id": str(turn_id),
                          "plan_hash": str(plan_hash)})


def permission_request(*, request_id: str, origin: str, reason: str,
                       level: str = "Q1", scope: str = "read") -> dict[str, Any]:
    """Ask the person to allow a site (the decision itself stays in the host, ADR-0059)."""
    return validate_card({"card": CARD_PERMISSION_REQUEST, "request_id": str(request_id),
                          "level": level, "origin": str(origin), "scope": scope,
                          "reason": str(reason)})


def error_recovery(*, title: str, reason_text: str, actions: Sequence[Mapping[str, Any]],
                   run_id: str | None = None,
                   failed_rows: int | None = None) -> dict[str, Any]:
    card: dict[str, Any] = {
        "card": CARD_ERROR_RECOVERY, "title": str(title), "reason_text": str(reason_text),
        "actions": [{"id": str(a["id"]), "label": str(a["label"]), "kind": str(a["kind"])}
                    for a in actions]}
    if run_id:
        card["run_id"] = str(run_id)
    if failed_rows is not None:
        card["failed_rows"] = max(0, int(failed_rows))
    return validate_card(card)


def with_row_details(card: Mapping[str, Any], *, diff: Sequence[Mapping[str, Any]] | None,
                     summary: Mapping[str, Any] | None) -> dict[str, Any]:
    """A ``run_result`` card plus the per-row ``diff`` / ``summary`` (H10), re-validated."""
    out = dict(card)
    if out.get("card") != CARD_RUN_RESULT:
        raise ValueError("row details only extend a run_result card")
    if diff is not None:
        out["diff"] = [dict(d) for d in diff]
    if summary is not None:
        out["summary"] = dict(summary)
    return validate_card(out)


def run_status(
    *, run_id: str, workflow_id: str, phase: str, step_index: int = 0,
    steps_total: int = 0, step_id: str | None = None,
    status_text: str = "", degraded_reason: str | None = None,
    artifacts: Sequence[str] = (), wait_kind: str | None = None,
    wait_for: str | None = None,
) -> dict[str, Any]:
    """One live card for the whole run (plan AD-5 folds progress + result).

    ``phase`` is ``runs.status`` verbatim; ``degraded_reason`` is set ONLY on the
    ``degraded`` phase, which is what makes "it stopped, here is why"
    distinguishable from "it failed".
    """
    from .chat_run_chain import public_reason  # one rule for what the chat quotes (#2113)

    normalised = phase if phase in RUN_PHASES else "running"
    kind = wait_kind if normalised == "awaiting_login" and wait_kind in WAIT_KINDS else None
    person = str(wait_for or "").strip() if kind == "session" else ""
    default_text = (SESSION_WAIT_FOR_TEXT.format(person=person) if person
                    else SESSION_WAIT_TEXT if kind == "session" else _PHASE_TEXT.get(normalised, ""))
    return validate_card({
        **({"wait_kind": kind} if kind else {}),
        **({"wait_for": person} if person else {}),
        "card": CARD_RUN_STATUS, "run_id": str(run_id),
        "workflow_id": str(workflow_id), "phase": normalised,
        "step_index": max(0, int(step_index)),
        "steps_total": max(0, int(steps_total)), "step_id": step_id,
        "status_text": str(status_text or default_text),
        "degraded_reason": (public_reason(degraded_reason) or None)
        if normalised == "degraded" else None,
        "artifacts": [str(a) for a in artifacts]})


def approval(
    *, approval_id: str, run_id: str, state: str = "pending",
    approver_role: str = "", approver_display: str = "",
    manager_source: str = "user_override", requested_at: str = "",
    decided_by: str | None = None, decided_at: str | None = None,
    comment: str | None = None,
) -> dict[str, Any]:
    """The approval barrier as a card (who signs, where that came from)."""
    return validate_card({
        "card": CARD_APPROVAL, "approval_id": str(approval_id),
        "run_id": str(run_id), "state": str(state),
        "approver_role": str(approver_role),
        "approver_display": str(approver_display or approver_role),
        "manager_source": str(manager_source), "requested_at": str(requested_at),
        "decided_by": decided_by, "decided_at": decided_at, "comment": comment})


def approval_from_row(row: Mapping[str, Any]) -> dict[str, Any]:
    """An ``approvals`` row → the card. Reads ``payload_json.manager`` for the
    person (plan §2.7 keeps routing on ``approver_role`` and identity in the
    payload, so no new column is needed)."""
    payload = row.get("payload_json") or {}
    manager = payload.get("manager") if isinstance(payload, Mapping) else {}
    manager = manager if isinstance(manager, Mapping) else {}
    source = str(manager.get("source") or "user_override")
    created = row.get("created_at")
    decided = row.get("decided_at")
    return approval(
        approval_id=str(row.get("approval_id") or ""),
        run_id=str(row.get("run_id") or ""),
        state=str(row.get("status") or "pending"),
        approver_role=str(row.get("approver_role") or ""),
        approver_display=str(manager.get("display_name")
                             or manager.get("username")
                             or row.get("approver_role") or ""),
        manager_source=source if source in MANAGER_SOURCES else "user_override",
        requested_at=created.isoformat() if hasattr(created, "isoformat")
        else str(created or ""),
        decided_by=str(row["decided_by"]) if row.get("decided_by") else None,
        decided_at=decided.isoformat() if hasattr(decided, "isoformat")
        else (str(decided) if decided else None),
        comment=str(row["comment"]) if row.get("comment") else None)


def approval_for_viewer(card: Mapping[str, Any], *, can_decide: bool,
                        blocked_reason: str | None) -> dict[str, Any]:
    """``card`` + what THIS viewer may do with it NOW (``api/_kb_chat_viewer``; never
    stored in the transcript, spec chat-inline-approval R-2)."""
    return validate_card({**card, "can_decide": bool(can_decide),
                          "blocked_reason": blocked_reason})


__all__ = [
    "AUTO_FILLED_SOURCES", "AUTO_FILLED_SUFFIX", "AUTO_FILLED_SUFFIXES", "FROM_SLOT_SUFFIX",
    "MAX_FIELDS",
    "MAX_NEXT_STEPS", "MAX_ROWS", "REJECTED_TEXT", "approval", "approval_for_viewer",
    "approval_from_row", "auto_filled_suffix",
    "citation", "citations_from_kb", "clarify", "confirm_from_plan",
    "derive_date", "error_recovery", "form_from_definition", "held", "missing_form",
    "next_steps",
    "next_steps_from_candidates", "next_steps_from_definition", "permission_request",
    "run_status", "sheet_preview", "thinking", "value_problems", "with_row_details",
    "work_plan",
]
