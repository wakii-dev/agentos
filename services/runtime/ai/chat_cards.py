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

import re
from datetime import date, timedelta
from typing import Any, Iterable, Mapping, Sequence

from .chat_card_schema import (
    CARD_APPROVAL, CARD_CITATION, CARD_CLARIFY, CARD_CONFIRM, CARD_FORM,
    CARD_HELD, CARD_NEXT_STEPS, CARD_RUN_STATUS, CARD_THINKING, FIELD_TYPES,
    MANAGER_SOURCES, RUN_PHASES, validate_card,
)

#: Hard caps so one odd definition cannot produce an unrenderable card.
MAX_NEXT_STEPS = 4
MAX_FIELDS = 24
MAX_ROWS = 12
#: Snippet ceiling for a value echoed into a confirm row.
ROW_VALUE_CHARS = 120

#: Vietnamese weekday words → ISO weekday (Mon=1 … Sun=7). "thứ hai" is Monday,
#: so "thứ 3" (Tuesday) is ISO 2 — that off-by-one is why this is a table.
_WEEKDAYS: dict[str, int] = {
    "2": 1, "hai": 1, "3": 2, "ba": 2, "4": 3, "tư": 3, "tu": 3, "bốn": 3,
    "5": 4, "năm": 4, "nam": 4, "6": 5, "sáu": 5, "sau": 5, "7": 6, "bảy": 6,
    "bay": 6,
}
_SUNDAY_WORDS = ("chủ nhật", "chu nhat", "cn")
_NEXT_WEEK_WORDS = ("tuần sau", "tuan sau", "tuần tới", "tuan toi", "tuần kế")
_WEEKDAY_RE = re.compile(r"th[ứu]\s*([2-7]|hai|ba|t[ưu]|b[ốo]n|n[ăa]m|s[áa]u|b[ảa]y)",
                         re.IGNORECASE)
_ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY_RE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?\b")

#: Vietnamese copy per run phase — one place; every RUN_PHASES value must appear.
_PHASE_TEXT: dict[str, str] = {
    "pending": "Đã nhận việc, đang xếp lịch chạy…",
    "running": "Đang chạy…",
    "awaiting_approval": "Đang chờ quản lý duyệt…",
    "awaiting_login": "Đang chờ anh chị đăng nhập hệ thống liên quan để chạy tiếp…",
    "degraded": "Đã dừng giữa chừng — cần anh chị xem lại.",
    "succeeded": "Xong việc.",
    "failed": "Việc chạy không thành công.",
    "cancelled": "Việc đã bị huỷ.",
}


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
        "card": CARD_CLARIFY, "turn_id": str(turn_id), "reason": str(reason),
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


# ── typed form (plan §2.4) ───────────────────────────────────────────────────

def derive_date(text: str, *, today: date) -> date | None:
    """Resolve a Vietnamese date expression to a calendar date, or ``None``.

    Deterministic and tiny on purpose — the "computed by CODE" half of plan
    §2.4. Understood: an ISO date, ``d/m`` (optional year), "hôm nay" /
    "ngày mai" / "ngày mốt", "thứ N" (the next such weekday AFTER today) and
    "thứ N tuần sau|tuần tới" (that weekday in the FOLLOWING ISO week). Anything
    else returns ``None``: the field stays empty and the form asks, which is the
    degrade-to-resolvable direction (rules.md §0 invariant 4).

    ``today`` is passed in (the caller resolves the tenant timezone through
    ``services.api.config.tenant_timezone``) so one expression cannot mean two
    different days on two machines.
    """
    raw = str(text or "")
    lowered = raw.lower()
    iso = _ISO_RE.search(raw)
    if iso:
        try:
            return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        except ValueError:
            return None
    dmy = _DMY_RE.search(raw)
    if dmy:
        day, month = int(dmy.group(1)), int(dmy.group(2))
        year_raw = dmy.group(3)
        year = today.year if year_raw is None else int(year_raw)
        if year < 100:
            year += 2000
        try:
            return date(year, month, day)
        except ValueError:
            return None
    if "hôm nay" in lowered or "hom nay" in lowered:
        return today
    if "ngày mai" in lowered or "ngay mai" in lowered or lowered.strip() == "mai":
        return today + timedelta(days=1)
    if "mốt" in lowered or "mot" in lowered.split():
        return today + timedelta(days=2)
    next_week = any(word in lowered for word in _NEXT_WEEK_WORDS)
    target = None
    if any(word in lowered for word in _SUNDAY_WORDS):
        target = 7
    else:
        match = _WEEKDAY_RE.search(lowered)
        if match:
            target = _WEEKDAYS.get(match.group(1).lower())
    if target is None:
        return today + timedelta(days=7) if next_week else None
    if next_week:
        monday_next = today - timedelta(days=today.isoweekday() - 1) + timedelta(days=7)
        return monday_next + timedelta(days=target - 1)
    ahead = (target - today.isoweekday()) % 7
    return today + timedelta(days=ahead or 7)


def _field_type(raw: Any) -> str:
    """Definition type → a renderable field type (degrade to text, never fail).

    A pack naming a type the client cannot draw must not break the whole turn:
    rendering it as text still lets the person supply the value (resolvable);
    refusing the turn is not.
    """
    name = str(raw or "text").strip().lower()
    aliases = {"string": "text", "str": "text", "number": "integer",
               "int": "integer", "bool": "boolean", "select": "enum"}
    name = aliases.get(name, name)
    return name if name in FIELD_TYPES else "text"


def _coerce(value: Any, field_type: str) -> Any:
    if value is None:
        return "" if field_type != "integer" else None
    if field_type == "integer":
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    if field_type == "boolean":
        return bool(value)
    if field_type == "date" and isinstance(value, date):
        return value.isoformat()
    return str(value)


def _build_field(
    spec: Mapping[str, Any], *, params: Mapping[str, Any], text: str,
    today: date,
) -> dict[str, Any]:
    name = str(spec.get("name") or spec.get("key") or "").strip()
    field_type = _field_type(spec.get("type"))
    required = not (spec.get("required") is False or spec.get("optional") is True)
    source = "default"
    note: str | None = None
    if name in params and params[name] not in (None, ""):
        value: Any = params[name]
        source = "user"
    elif field_type == "date":
        derived = derive_date(text, today=today)
        value = derived.isoformat() if derived else ""
        if derived is not None:
            source = "derived"
            note = ("Suy ra từ câu của anh chị, tính theo múi giờ của đơn vị — "
                    "anh chị sửa được.")
        else:
            value = spec.get("default") or ""
    else:
        value = spec.get("default")
    field: dict[str, Any] = {
        "name": name, "type": field_type,
        "label": str(spec.get("label") or spec.get("title") or name),
        "required": bool(required), "value": _coerce(value, field_type),
        "source": source,
    }
    if note:
        field["note"] = note
    for key in ("min", "max", "max_length"):
        if spec.get(key) is not None:
            try:
                field[key] = int(spec[key])
            except (TypeError, ValueError):
                pass
    values = spec.get("values") or spec.get("enum")
    if isinstance(values, list) and values:
        field["values"] = [str(v) for v in values]
    return field


def form_from_definition(
    definition: Mapping[str, Any] | None, *, form_id: str, turn_id: str,
    plan_hash: str, title: str, params: Mapping[str, Any] | None = None,
    text: str = "", today: date, submit_label: str = "Tiếp tục",
) -> dict[str, Any]:
    """The typed form for a workflow, built from ``definition_json.inputs``.

    The definition is the contract (``intent/plan.py::_workflow_schema`` reads
    the SAME list to decide what is required), so form and plan cannot disagree
    about what the work needs. Fields flagged ``advanced`` in the data go to the
    ``advanced`` bucket — friendly-first (rules.md §3.5).
    """
    inputs = (definition or {}).get("inputs")
    fields: list[dict[str, Any]] = []
    advanced: list[dict[str, Any]] = []
    for spec in (inputs if isinstance(inputs, list) else []):
        if isinstance(spec, str):
            spec = {"name": spec}
        if not isinstance(spec, Mapping):
            continue
        built = _build_field(spec, params=params or {}, text=text, today=today)
        if not built["name"]:
            continue
        bucket = advanced if spec.get("advanced") else fields
        if len(bucket) < MAX_FIELDS:
            bucket.append(built)
    return validate_card({
        "card": CARD_FORM, "form_id": str(form_id), "turn_id": str(turn_id),
        "plan_hash": str(plan_hash), "title": str(title),
        "submit_label": str(submit_label), "fields": fields,
        "advanced": advanced})


# ── confirm / run / approval ─────────────────────────────────────────────────

def _labels_of(definition: Mapping[str, Any] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for spec in ((definition or {}).get("inputs") or ()):
        if isinstance(spec, Mapping):
            name = str(spec.get("name") or spec.get("key") or "")
            if name:
                out[name] = str(spec.get("label") or spec.get("title") or name)
    return out


def confirm_from_plan(
    plan: Any, *, definition: Mapping[str, Any] | None = None,
    title: str = "", manager: Mapping[str, Any] | None = None,
    confirm_label: str = "Đồng ý", cancel_label: str = "Thôi",
) -> dict[str, Any]:
    """The "here is exactly what I will do" card, bound to ``plan.plan_hash``.

    Every row is a plan parameter rendered with the definition's own label, so
    the preview cannot show one thing and run another: the hash the user sends
    back is computed over these very parameters (``intent/plan.py::plan_hash``).
    """
    labels = _labels_of(definition)
    rows: list[dict[str, Any]] = []
    for name, value in dict(getattr(plan, "params", {}) or {}).items():
        rows.append({"label": labels.get(name, name),
                     "value": str(value)[:ROW_VALUE_CHARS]})
        if len(rows) >= MAX_ROWS:
            break
    if manager:
        source = str(manager.get("source") or "")
        who = str(manager.get("display_name") or manager.get("username") or "")
        suffix = f" (nguồn: {source})" if source in MANAGER_SOURCES else ""
        rows.append({"label": "Người duyệt", "value": f"{who}{suffix}"[:ROW_VALUE_CHARS]})
    level = int(getattr(plan, "delegation_level", 0) or 0)
    return validate_card({
        "card": CARD_CONFIRM, "turn_id": str(getattr(plan, "turn_id", "")),
        "plan_hash": str(getattr(plan, "plan_hash", "")),
        "title": str(title or "Xác nhận trước khi làm"),
        "effects": str(getattr(plan, "effects", "read")),
        "delegation_level": f"L{max(0, min(5, level))}",
        "rows": rows, "confirm_label": str(confirm_label),
        "cancel_label": str(cancel_label)})


def run_status(
    *, run_id: str, workflow_id: str, phase: str, step_index: int = 0,
    steps_total: int = 0, step_id: str | None = None,
    status_text: str = "", degraded_reason: str | None = None,
    artifacts: Sequence[str] = (),
) -> dict[str, Any]:
    """One live card for the whole run (plan AD-5 folds progress + result).

    ``phase`` is ``runs.status`` verbatim; ``degraded_reason`` is set ONLY on the
    ``degraded`` phase, which is what makes "it stopped, here is why"
    distinguishable from "it failed".
    """
    normalised = phase if phase in RUN_PHASES else "running"
    return validate_card({
        "card": CARD_RUN_STATUS, "run_id": str(run_id),
        "workflow_id": str(workflow_id), "phase": normalised,
        "step_index": max(0, int(step_index)),
        "steps_total": max(0, int(steps_total)), "step_id": step_id,
        "status_text": str(status_text or _PHASE_TEXT.get(normalised, "")),
        "degraded_reason": degraded_reason if normalised == "degraded" else None,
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


__all__ = [
    "MAX_FIELDS", "MAX_NEXT_STEPS", "MAX_ROWS", "approval", "approval_from_row",
    "citation", "citations_from_kb", "clarify", "confirm_from_plan",
    "derive_date", "form_from_definition", "held", "next_steps",
    "next_steps_from_candidates", "next_steps_from_definition", "run_status",
    "thinking",
]
