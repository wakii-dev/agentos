"""Process-IR assembly (spec teach-compose-v2 R-1, D-2, D-15, D-20).

Harness mapping (rules §0): **Context** + **Validation**. The per-element extraction calls
(T-4) each return a list of elements with model-shaped evidence ``{turn, quote}``; this
module merges them into ONE ``ProcessIr`` document and computes every evidence offset
deterministically on the REDACTED instruction text of that turn (the same text the model
saw) — the model never counts characters:

* quote found on an instruction line ⇒ ``start``/``end`` written, ``quote`` set to the exact
  slice (case / whitespace differences resolved by :func:`.validate.locate`);
* quote found only in a pasted data block ⇒ ``ir_evidence_in_data``: the evidence item is
  removed, and an element left with no other evidence is DROPPED (D-15 — words planted in a
  cell never become a step, a message or an approval);
* quote nowhere ⇒ ``evidence_missing``: the element stays at its position with its
  unlocated quote and a question (compiles ``pending``, D-6);
* a cell evidence must name a real sample file / row / column.

:func:`prepare_ir` is the deterministic pipeline T-8 calls: assemble → governance
(``governance.apply_governance``) → validation (``validate.validate_ir``) → business checks
(``business_checks.business_issues``) → :func:`attach_questions` (one ``Question`` per open
issue, tied to its element; the compiler turns an element with a question into a pending
node). Pure, no LLM, no I/O.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ...notify_recipient_policy import RecipientPolicy
from .business_checks import business_issues
from .enums import KEPT_APPROVAL_INTENTS, IrElement, PendingReason
from .governance import apply_governance
from .validate import (
    DROPPED,
    QUESTION,
    QUESTIONS,
    SECTIONS,
    IrIssue,
    locate,
    nfc,
    question,
    turn_parts,
    validate_ir,
)

IR_VERSION = "2.0"
#: Extra part key carrying per-step Rule IR extractions: ``[{"step": id, "rule": RuleIr}]``.
RULES = "rules"
_ID_TAIL_RE = re.compile(r"[^a-z0-9_]+")

#: Question copy per issue code (product language; names come from ``detail``).
_QUESTION_TEXT: dict[str, str] = {
    "evidence_missing": "Em chưa tìm thấy câu anh/chị nói về bước này — anh/chị mô tả lại giúp em?",
    "ir_evidence_missing": "Bước này chưa có câu nào của anh/chị làm căn cứ — anh/chị xác nhận lại giúp em?",
    "schema_invalid": "Bước này chưa đủ thông tin để dựng — anh/chị nói rõ thêm giúp em?",
    "column_missing": "Em không thấy cột {columns} trong dữ liệu ở bước này — anh/chị kiểm tra lại tên cột?",
    "reconcile_key_missing": "Cột khoá {columns} không có ở một bên đối chiếu — anh/chị chọn cột khoá tương ứng?",
    "reconcile_key_not_covered": "Anh/chị nói khớp theo {said}, nhưng khoá đang là {keys} — dùng đủ các cột đó làm khoá?",
    "tolerance_mismatch": "Anh/chị nêu mức lệch {stated}, nhưng dung sai đang là {tolerance} — dùng mức nào?",
    "tolerance_not_stated": "Dung sai {tolerance} chưa được anh/chị nêu — lệch bao nhiêu thì coi là lệch?",
    "tolerance_unit_percent": "Dung sai theo phần trăm chưa hỗ trợ — anh/chị cho mức lệch bằng số tiền?",
    "key_type_mismatch": "Cột khoá {column} ở hai bên khác kiểu (số và chữ) — anh/chị muốn chuẩn hoá thế nào?",
    "concat_should_join": "Anh/chị nói ghép theo {on} — em ghép (join) theo cột đó thay vì nối dòng nhé?",
    "join_key_missing": "Cột ghép {columns} không có ở một bảng — anh/chị chọn cột tương ứng?",
    "join_many_to_many": "Khoá ghép bị trùng ở cả hai bảng (nhân dòng) — anh/chị kiểm tra lại khoá ghép?",
    "normalizer_unknown": "Cách chuẩn hoá {normalizers} chưa được hỗ trợ — anh/chị chọn cách khác hoặc bỏ qua?",
}
_REASON_TEXT = "Bước này cần anh/chị xác nhận thêm trước khi chạy."


@dataclass(frozen=True)
class Assembled:
    ir: dict[str, Any]
    issues: list[IrIssue]


def _ids(parts: Mapping[str, Sequence[Any]]) -> tuple[dict[str, list[dict[str, Any]]],
                                                       dict[str, str]]:
    """Copy each section, keep a valid unique model id, else assign ``<prefix><n>``.
    Returns ``(sections, renamed old→new)`` so references follow a renamed id."""
    out: dict[str, list[dict[str, Any]]] = {}
    taken: set[str] = set()
    renamed: dict[str, str] = {}
    for section, prefix in SECTIONS:
        out[section] = []
        for n, raw in enumerate(parts.get(section) or [], 1):
            if not isinstance(raw, Mapping):
                continue
            el = copy.deepcopy(dict(raw))
            old = el.get("id")
            ok = isinstance(old, str) and re.fullmatch(rf"{prefix}[a-z0-9_]+", old) \
                and old not in taken
            if not ok:
                tail = _ID_TAIL_RE.sub("_", str(old or "").lower()).strip("_") or str(n)
                new, k = f"{prefix}{tail}", 2
                while new in taken:
                    new, k = f"{prefix}{tail}_{k}", k + 1
                if isinstance(old, str) and old and old not in renamed:
                    renamed[old] = new
                el["id"] = new
            taken.add(el["id"])
            out[section].append(el)
    return out, renamed


def _rewire(sections: dict[str, list[dict[str, Any]]], renamed: Mapping[str, str]) -> None:
    def ref(v: Any) -> Any:
        return renamed.get(v, v) if isinstance(v, str) else v
    for step in sections["steps"]:
        step["inputs"] = [ref(i) for i in step.get("inputs") or []]
    for out in sections["outputs"]:
        out["input"] = ref(out.get("input"))
    for ntf in sections["notifications"]:
        if "after" in ntf:
            ntf["after"] = ref(ntf["after"])
    for apr in sections["approvals"]:
        apr["before_step"] = ref(apr.get("before_step"))


def _cell_ok(ev: Mapping[str, Any], samples: Sequence[Mapping[str, Any]]) -> bool:
    for s in samples:
        if isinstance(s, Mapping) and nfc(s.get("file")).casefold() == nfc(ev.get("file")).casefold():
            row = ev.get("row")
            return nfc(ev.get("column")) in [nfc(c) for c in s.get("columns") or []] \
                and isinstance(row, int) and not isinstance(row, bool) \
                and 0 <= row < len(s.get("rows") or [])
    return False


def _ground_evidence(el: dict[str, Any], turns: Sequence[str],
                     samples: Sequence[Mapping[str, Any]]) -> tuple[str, list[IrIssue]]:
    """Locate every evidence item of ``el`` in place. Returns ``(verdict, issues)`` with
    verdict ``ok`` · ``missing`` (keep + question) · ``data`` (drop the element)."""
    kept, unlocated, in_data = [], [], 0
    for ev in el.get("evidence") or []:
        if not isinstance(ev, Mapping):
            continue
        if "turn" not in ev:
            (kept if _cell_ok(ev, samples) else unlocated).append(dict(ev))
            continue
        parts = turn_parts(turns, ev.get("turn"))
        span = locate(ev.get("quote"), parts[0]) if parts else None
        if span:
            kept.append({"turn": ev["turn"], "quote": parts[0][span[0]:span[1]],
                         "start": span[0], "end": span[1]})
        elif parts and locate(ev.get("quote"), parts[1]):
            in_data += 1
        else:
            unlocated.append({"turn": ev.get("turn"), "quote": ev.get("quote")})
    eid = el.get("id", "")
    issues = [IrIssue("ir_evidence_in_data", eid, None, DROPPED, {"count": in_data})] \
        if in_data else []
    if kept:
        el["evidence"] = kept
        return "ok", issues
    if in_data:
        return "data", issues
    if unlocated:
        el["evidence"] = unlocated
        return "missing", issues + [question("evidence_missing", eid,
                                             PendingReason.EVIDENCE_MISSING)]
    return "missing", issues  # no evidence at all: the schema check names it


def assemble_ir(parts: Mapping[str, Sequence[Any]], *, turns: Sequence[str],
                samples: Sequence[Mapping[str, Any]] = ()) -> Assembled:
    """Merge per-element extraction outputs into one ``ProcessIr`` (module docstring).
    ``parts`` keys: the IR section names + optional :data:`RULES`; ``turns`` = the redacted
    chat turns exactly as sent to the model; ``samples`` = ``[{file, columns, rows}]``."""
    turns = [nfc(t) for t in turns]
    sections, renamed = _ids(parts)
    _rewire(sections, renamed)
    issues: list[IrIssue] = []
    steps = {s["id"]: s for s in sections["steps"]}
    for item in parts.get(RULES) or []:
        sid = renamed.get(item.get("step"), item.get("step")) if isinstance(item, Mapping) else None
        if sid in steps and isinstance(item.get("rule"), Mapping):
            steps[sid]["rule"] = copy.deepcopy(dict(item["rule"]))
    approvals = []
    for apr in sections["approvals"]:
        if apr.get("intent", "approve") in {i.value for i in KEPT_APPROVAL_INTENTS}:
            approvals.append(apr)
        else:
            issues.append(IrIssue("approval_intent_not_approve", apr["id"], None, DROPPED,
                                  {"intent": str(apr.get("intent"))}))
    sections["approvals"] = approvals
    for section, _ in SECTIONS:
        kept = []
        for el in sections[section]:
            verdict, found = _ground_evidence(el, turns, samples)
            issues += found
            if verdict != "data":
                kept.append(el)
        sections[section] = kept
    ir = {"ir_version": IR_VERSION, **sections,
          QUESTIONS: [copy.deepcopy(dict(q)) for q in parts.get(QUESTIONS) or []
                      if isinstance(q, Mapping)]}
    return Assembled(ir, issues)


def question_text(issue: IrIssue) -> str:
    template = _QUESTION_TEXT.get(issue.code)
    if not template:
        return _REASON_TEXT
    def show(v: Any) -> str:
        return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)
    detail = {k: ", ".join(map(show, v)) if isinstance(v, (list, tuple)) else show(v)
              for k, v in issue.detail.items()}
    try:
        return template.format(**detail)
    except (KeyError, IndexError):
        return _REASON_TEXT


def attach_questions(ir: Mapping[str, Any], issues: Sequence[IrIssue]) -> dict[str, Any]:
    """One ``Question`` per open issue whose element is in ``ir`` (dropped / adjusted
    issues are audit only). Existing questions are kept; ids are deterministic.

    A question may also name a whole element KIND (``element_id`` = an :class:`IrElement`
    value, T-4 AD-T4-7: no valid answer for that kind at all) — kept, never dropped for
    lacking an element: the compiler surfaces it as a pending card (activation waits)."""
    out = copy.deepcopy(dict(ir))
    present = {el.get("id") for section, _ in SECTIONS for el in out.get(section) or []
               if isinstance(el, Mapping)} | {k.value for k in IrElement}
    questions = [q for q in out.get(QUESTIONS) or [] if isinstance(q, Mapping)
                 and q.get("element_id") in present]
    seen = {q.get("id") for q in questions}
    for issue in issues:
        if issue.action != QUESTION or issue.element_id not in present or not issue.reason:
            continue
        qid = "q_" + _ID_TAIL_RE.sub("_", f"{issue.element_id}_{issue.code}".lower())
        if qid in seen:
            continue
        seen.add(qid)
        questions.append({"id": qid, "element_id": issue.element_id,
                          "reason": issue.reason.value, "text": question_text(issue)})
    out[QUESTIONS] = questions
    return out


@dataclass(frozen=True)
class Prepared:
    ir: dict[str, Any]
    issues: list[IrIssue]


def prepare_ir(parts: Mapping[str, Sequence[Any]], *, turns: Sequence[str],
               channels: Mapping[str, Sequence[str]],
               samples: Sequence[Mapping[str, Any]] = (),
               recipient_policy: RecipientPolicy | None = None,
               frames: Mapping[str, Mapping[str, Any]] | None = None) -> Prepared:
    """The deterministic T-5 pipeline (module docstring). Raises
    :class:`.validate.IrInvalidError` only for a broken document root."""
    assembled = assemble_ir(parts, turns=turns, samples=samples)
    ir, gov = apply_governance(assembled.ir, turns=turns, channels=channels,
                               recipient_policy=recipient_policy)
    issues = assembled.issues + gov + validate_ir(ir, turns=turns, samples=samples) \
        + business_issues(ir, turns=turns, samples=samples, frames=frames)
    return Prepared(attach_questions(ir, issues), issues)


__all__ = ["Assembled", "IR_VERSION", "Prepared", "RULES", "assemble_ir", "attach_questions",
           "prepare_ir", "question_text"]
