"""Phiếu 6 RÕ — the projection of the story + the ask-back answers (spec work-intake R-6).

The 15 field ids are READ from their one owner, the contract
``contracts/schemas/work-intake-six-clear.schema.json`` (``WorkIntakeSixClearFieldId``);
this module never lists them a second time. What it adds, per id, is the server side of
the form (prototype ``RO``, P:431-437): the label, which workplace modes require it,
its flow-diagram lane (:data:`GROUP` — the table bank and LLM questions take their
``group`` from), and how its text is prefilled. Import fails loud when the contract and
this table disagree.

Only hand edits are stored (``work_intake.six_ro_overrides`` = ``{field_id: {value, at,
base}}``, :func:`apply_edits`); every other field is recomputed from the story on each
read, so editing the story updates every field that was not edited by hand. ``base`` is
a digest of the prefill the person saw when editing; when the prefill moves on, the edit
is kept and flagged ``stale``.

Pure: no DB, no I/O beyond reading the contract once at import.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from . import WORKPLACE_MODES, WorkIntakeValidationError
from . import links as _links
from . import story as _story

SCHEMA_PATH = (Path(__file__).resolve().parents[3] / "contracts" / "schemas"
               / "work-intake-six-clear.schema.json")
_SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
#: The 15 keys, in form order — from the contract (the one list).
FIELD_IDS: tuple[str, ...] = tuple(_SCHEMA["$defs"]["WorkIntakeSixClearFieldId"]["enum"])
#: The six field states of the form (P:441-442), from the same contract.
STATES: tuple[str, ...] = tuple(_SCHEMA["$defs"]["WorkIntakeSixClearState"]["enum"])
#: Max characters of one field value (contract ``WorkIntakeSixClearField.value``).
MAX_VALUE: int = _SCHEMA["$defs"]["WorkIntakeSixClearField"]["properties"]["value"]["maxLength"]

#: Field id → flow-diagram lane (spec §Design "Hợp đồng câu hỏi"); absent = no node.
GROUP: dict[str, str] = {"goal.systems": "get", "goal.users": "out",
                         "output.steps": "do", "output.result": "out"}

_ALL = WORKPLACE_MODES
_OFFICE = _story.GO_LIVE_REQUIRED_MODES
#: Field id → (label of the form, modes that require it, prefill state when filled).
#: Prefill state: story = "Điền sẵn từ lời kể", answer = "Điền sẵn từ câu xác nhận",
#: suggested = "Gợi ý của Oshin số"; None = never prefilled (only a hand edit fills it).
_FIELDS: dict[str, tuple[str, tuple[str, ...], str | None]] = {
    "problem.current": ("Thực trạng hiện nay", _ALL, "story"),
    "problem.pain": ("Khó khăn và số liệu", _ALL, "story"),
    "problem.ask": ("Yêu cầu Oshin số làm gì", _ALL, "story"),
    "problem.kpi": ("Hiệu quả kỳ vọng và cách đo", _ALL, None),
    "goal.why": ("Lý do cần làm", _ALL, "suggested"),
    "goal.systems": ("Làm trên hệ thống nào", _ALL, "story"),
    "goal.users": ("Ai sử dụng kết quả", _ALL, "story"),
    "deadline.target": ("Thời gian mong muốn và lý do", _OFFICE, "story"),
    "deadline.roadmap": ("Lộ trình: thử trước ở đâu, hay áp dụng toàn bộ", (), None),
    "output.steps": ("Các bước nghiệp vụ", _ALL, "answer"),
    "output.result": ("Kết quả mong đợi", _ALL, "answer"),
    "owner.pic": ("Người quyết định cuối cùng", _ALL, "story"),
    "owner.teacher": ("Người dạy việc cho Oshin số", _ALL, "story"),
    "owner.units": ("Phòng ban liên quan", (), None),
    "budget": ("Nguồn và loại ngân sách", (), "suggested"),
}
if tuple(_FIELDS) != FIELD_IDS:  # fail loud: the contract is the one list
    raise RuntimeError(f"six_ro table drifted from {SCHEMA_PATH.name}: "
                       f"{tuple(_FIELDS)} != {FIELD_IDS}")
if not set(GROUP) <= set(FIELD_IDS):
    raise RuntimeError("six_ro.GROUP names a field the contract does not have")

LABELS: dict[str, str] = {k: v[0] for k, v in _FIELDS.items()}
#: Group titles of the form, with the field ids of each (4+3+2+2+3+1).
GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = tuple(
    (title, tuple(f for f in FIELD_IDS if f.split(".")[0] == prefix))
    for title, prefix in (("1. Rõ bài toán", "problem"), ("2. Rõ mục tiêu", "goal"),
                          ("3. Rõ thời hạn", "deadline"), ("4. Rõ kết quả đầu ra", "output"),
                          ("5. Rõ người phụ trách", "owner"), ("6. Rõ ngân sách", "budget")))

#: Name of the whole job's result when no step says what it ends with.
DEFAULT_RESULT = "Kết quả"
#: The bank question whose FIRST option ("everywhere") extends "Lý do cần làm" (P:433).
SCALE_QUESTION_ID = "bank.scale"


def group_of(field_id: str) -> str | None:
    """Flow-diagram lane of a field (``None`` = not a diagram node)."""
    if field_id not in _FIELDS:
        raise WorkIntakeValidationError(f"không có ô 6 RÕ {field_id!r}")
    return GROUP.get(field_id)


def is_required(field_id: str, mode: str) -> bool:
    return mode in _FIELDS[field_id][1]


def field_specs() -> list[dict[str, Any]]:
    """``GET /work-intake/settings`` ``six_ro_fields``: id, required modes, lane."""
    return [{"field_id": f, "required_modes": list(_FIELDS[f][1]), "group": GROUP.get(f)}
            for f in FIELD_IDS]


# ── answers ──────────────────────────────────────────────────────────────────

def answer_text(question: Mapping[str, Any], answer: Mapping[str, Any] | None) -> str:
    """The text an answer stands for (prototype ``aval``): the typed text when the
    question allows "other" and the person chose its open (last) option or no option;
    else the chosen option; ``""`` when unanswered."""
    if not answer:
        return ""
    choice = _story._text(answer.get("choice"))
    other = _story._text(answer.get("other_text"))
    options = list(question.get("options") or [])
    open_option = options[-1] if options else None
    if question.get("allow_other") and other and (not choice or choice == open_option):
        return other
    return choice


def _answered(askback: Mapping[str, Any]) -> list[tuple[Mapping[str, Any], str]]:
    by_id = {a.get("question_id"): a for a in askback.get("answers") or []}
    return [(q, answer_text(q, by_id.get(q.get("question_id"))))
            for q in askback.get("questions") or []]


# ── prefill (prototype RO[].val, P:431-437) ──────────────────────────────────

class _Ctx:
    def __init__(self, title: str, mode: str, story: Mapping[str, Any],
                 askback: Mapping[str, Any], files: list[Mapping[str, Any]]) -> None:
        self.title, self.mode, self.story, self.files = title, mode, story, files
        self.qa = _answered(askback)
        self.hours = _story.hours_per_month(story)

    def first(self, group: str) -> tuple[Mapping[str, Any], str] | None:
        return next(((q, a) for q, a in self.qa if q.get("group") == group), None)


def _steps_text(c: _Ctx) -> str:
    lines = []
    shown = [s for s in c.story.get("steps") or [] if s.get("where") or _story.actions(s)]
    for i, step in enumerate(shown, 1):
        head = f"Bước {i}"
        if step.get("where"):
            head += f" ({_story._text(step.get('system_name')) or _story.where_label(step)})"
        body = "".join(f"\n  {i}.{k}. {a}" for k, a in enumerate(_story.actions(step), 1))
        after = _story._text(step.get("have_after"))
        lines.append(head + ":" + body + (f"\n  → {after}" if after else ""))
    pain = _story._text(c.story.get("pain"))
    return "\n".join(lines) + (f"\nHay sai hoặc mất thời gian: {pain}" if pain else "")


def _pain_text(c: _Ctx) -> str:
    if c.hours is None:
        return ""
    volume = c.story.get("volume") or {}
    unit = _story.PER.get(volume.get("per") or "month", _story.PER["month"])[0]
    return (f"{_story.format_number(volume.get('n'))} lần mỗi {unit}, mỗi lần "
            f"{_story.format_number(volume.get('minutes'))} phút, khoảng "
            f"{_story.format_hours(c.hours)} giờ mỗi tháng")


def _why_text(c: _Ctx) -> str:
    if c.hours is None:
        return ""
    text = f"Giảm khoảng {_story.format_hours(c.hours)} giờ làm tay mỗi tháng"
    scale = next(((q, a) for q, a in c.qa if q.get("question_id") == SCALE_QUESTION_ID), None)
    if scale and scale[1] and scale[1] == (scale[0].get("options") or [""])[0]:
        unit = _story.MODE_UNIT[c.mode]
        text += f" cho mỗi {unit}, {unit} nào cũng làm việc này"
    return text


def _systems_text(c: _Ctx) -> str:
    seen: list[str] = []
    for step in c.story.get("steps") or []:
        if not step.get("where"):
            continue
        email = _story.EMAIL_MODES.get(step.get("email_mode") or "", "")
        name = ", ".join(p for p in (_story._text(step.get("system_name")),
                                     _links.display(step.get("access_link")),
                                     email.replace("(", "").replace(")", "")) if p)
        line = name if step["where"] == _story.WHERE_OTHER and name else \
            _story.where_label(step) + (f" ({name})" if name else "")
        if line not in seen:
            seen.append(line)
    return "\n".join(seen)


def _deadline_text(c: _Ctx) -> str:
    go = c.story.get("go_live") or {}
    date, why = _story._text(go.get("date")), _story._text(go.get("why"))
    if not date:
        return ""
    return "Chạy từ " + "/".join(reversed(date.split("-"))) + (f". {why}" if why else "")


def _output_steps_text(c: _Ctx) -> str:
    lines = []
    run = _story.run_text(c.story)
    if run:
        lines.append("Cách chạy: " + run)
    inputs = _story.file_names(c.files, "input")
    if inputs:
        get = c.first("get")
        lines.append("Lấy dữ liệu: " + ", ".join(inputs) + (f" ({get[1]})" if get and get[1]
                                                             else ""))
    lines += [f"{q.get('node_label')}: {a}" for q, a in c.qa if q.get("group") == "do" and a]
    return "\n".join(lines)


def result_name(story: Mapping[str, Any]) -> str:
    """What the whole job ends with: the last step's "Xong bước này … có gì trong tay?"
    (``have_after``), else :data:`DEFAULT_RESULT`."""
    afters = [_story._text(s.get("have_after")) for s in story.get("steps") or []]
    return next((a for a in reversed(afters) if a), DEFAULT_RESULT)


def _result_text(c: _Ctx) -> str:
    to = _story._text(c.story.get("recipient"))
    if not to:
        return ""
    app = c.first("out")
    return f"{result_name(c.story)}, gửi {to}" + (f". {app[1]}" if app and app[1] else "")


def _teacher_text(c: _Ctx) -> str:
    return _story._text(c.story.get("teacher_name")) or (
        "Người gửi" if _story._text(c.story.get("pic_name")) else "")


_PREFILL: dict[str, Callable[[_Ctx], str]] = {
    "problem.current": _steps_text,
    "problem.pain": _pain_text,
    "problem.ask": lambda c: _story._text(c.title),
    "problem.kpi": lambda c: "",
    "goal.why": _why_text,
    "goal.systems": _systems_text,
    "goal.users": lambda c: _story._text(c.story.get("recipient")),
    "deadline.target": _deadline_text,
    "deadline.roadmap": lambda c: "",
    "output.steps": _output_steps_text,
    "output.result": _result_text,
    "owner.pic": lambda c: _story._text(c.story.get("pic_name")),
    "owner.teacher": _teacher_text,
    "owner.units": lambda c: "",
    "budget": lambda c: "Chưa rõ",
}
if tuple(_PREFILL) != FIELD_IDS:
    raise RuntimeError("six_ro prefill table drifted from the contract")


def _cap(text: str) -> str:
    """Keep a value within the contract cap; a cut is visible (``…``), never silent."""
    return text if len(text) <= MAX_VALUE else text[:MAX_VALUE - 1] + "…"


def digest(value: str) -> str:
    """Short, stable digest of a prefill (the ``base`` of a hand edit)."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def prefill(*, title: str, mode: str, story: Mapping[str, Any],
            askback: Mapping[str, Any] | None = None,
            files: Iterable[Mapping[str, Any]] = ()) -> dict[str, str]:
    """Field id → prefilled text (empty string when there is none), ignoring edits."""
    if mode not in WORKPLACE_MODES:
        raise WorkIntakeValidationError(f"workplace_mode không hợp lệ: {mode!r}")
    ctx = _Ctx(title, mode, story, askback or {}, list(files))
    return {f: _cap(_PREFILL[f](ctx)) for f in FIELD_IDS}


def project(*, title: str, mode: str, story: Mapping[str, Any],
            askback: Mapping[str, Any] | None = None,
            overrides: Mapping[str, Any] | None = None,
            files: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The whole form ``{"fields": [15 × {field_id, value, state, required, stale}]}``
    (contract ``WorkIntakeSixClear``). State: a hand edit is ``override`` (even when
    emptied); else the field's prefill state when it has text; else ``missing`` when
    required in ``mode`` and ``optional`` otherwise."""
    values = prefill(title=title, mode=mode, story=story, askback=askback, files=files)
    edits = overrides or {}
    fields = []
    for f in FIELD_IDS:
        required = is_required(f, mode)
        edit = edits.get(f)
        if isinstance(edit, Mapping):
            base = edit.get("base")
            fields.append({"field_id": f, "value": _cap(str(edit.get("value") or "")),
                           "state": "override", "required": required,
                           "stale": bool(base) and base != digest(values[f])})
            continue
        state = (_FIELDS[f][2] if values[f] else None) or (
            "missing" if required else "optional")
        fields.append({"field_id": f, "value": values[f], "state": state,
                       "required": required, "stale": False})
    return {"fields": fields}


def missing_required(six_ro: Mapping[str, Any]) -> list[str]:
    """Required fields still without text (submit gate 1b; the FE disables "Tôi xác nhận
    phiếu 6 RÕ" on the same list — ``required`` travels with each field)."""
    return [f["field_id"] for f in six_ro["fields"] if f["required"] and not f["value"].strip()]


def apply_edits(overrides: Mapping[str, Any], edits: Mapping[str, Any], *,
                prefilled: Mapping[str, str], at: str) -> dict[str, Any]:
    """New ``six_ro_overrides`` after ``PUT /six-clear``: ``value`` (str) records a hand
    edit with the prefill it replaced as ``base``; ``None`` drops the edit (the field
    follows the story again). An unknown field id or a value over the cap is a 422."""
    out = {k: dict(v) for k, v in (overrides or {}).items() if k in _FIELDS}
    for field_id, value in edits.items():
        if field_id not in _FIELDS:
            raise WorkIntakeValidationError(f"không có ô 6 RÕ {field_id!r}")
        if value is None:
            out.pop(field_id, None)
            continue
        if not isinstance(value, str) or len(value) > MAX_VALUE:
            raise WorkIntakeValidationError(
                f"ô {field_id} phải là chữ, tối đa {MAX_VALUE} ký tự")
        out[field_id] = {"value": value, "at": at,
                         "base": digest(prefilled.get(field_id, ""))}
    return out


__all__ = [
    "DEFAULT_RESULT", "FIELD_IDS", "GROUP", "GROUPS", "LABELS", "MAX_VALUE",
    "SCALE_QUESTION_ID", "SCHEMA_PATH", "STATES", "answer_text", "apply_edits", "digest",
    "field_specs", "group_of", "is_required", "missing_required", "prefill", "project",
    "result_name",
]
