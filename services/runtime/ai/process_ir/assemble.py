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
(``governance.apply_governance``) → data completions (``derive.derive_ir``: sample binding,
a source for an unsourced input, a map's iterate parameter) → validation (``validate.validate_ir``) → business checks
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
from .derive import derive_ir, rewire_streams
from .enums import (
    IR_VERSION,
    KEPT_APPROVAL_INTENTS,
    READABLE_IR_VERSIONS,
    SKILL_SECTIONS,
    IrElement,
    PendingReason,
)
from .governance import apply_governance
from .validate import (
    DROPPED,
    QUESTION,
    QUESTIONS,
    SECTIONS,
    IrInvalidError,
    IrIssue,
    locate,
    nfc,
    question,
    turn_parts,
    validate_ir,
)

#: Extra part key carrying per-step Rule IR extractions: ``[{"step": id, "rule": RuleIr}]``.
RULES = "rules"
_ID_TAIL_RE = re.compile(r"[^a-z0-9_]+")

#: Question copy per issue code — the ONE owner of issue → question text (D-15: platform copy,
#: never model text). Every template names the element (``{name}``) and the missing part from
#: the issue's typed ``detail``; ``<code>.<variant>`` (variant = ``detail.field`` /
#: ``detail.spec``) is preferred over ``<code>``. ``{files}`` renders " (a, b)" or nothing.
#: Every code a module emits as a question must have a template (asserted by a test).
_QUESTION_TEXT: dict[str, str] = {
    "evidence_missing": "Em chưa tìm thấy câu anh/chị nói về «{name}» — anh/chị mô tả lại "
                        "giúp em?",
    "ir_evidence_missing": "«{name}» chưa có câu nào của anh/chị làm căn cứ — anh/chị xác nhận "
                           "lại giúp em?",
    "schema_invalid": "«{name}» chưa đủ thông tin để dựng (thiếu hoặc sai: {path}) — anh/chị "
                      "nói rõ thêm phần này giúp em?",
    "duplicate_id": "Có hai phần cùng tên «{name}» — đó là một bước hay hai bước khác nhau?",
    "dangling_reference.inputs": "Bước «{name}» đọc dữ liệu «{target}» nhưng em chưa thấy nguồn "
                                 "đó — dữ liệu của bước này lấy từ file nào đã tải lên{files} "
                                 "hay từ trang/hệ thống nào?",
    "forward_reference.inputs": "Bước «{name}» đọc kết quả của «{target}», nhưng bước đó lại "
                                "làm sau — bước «{name}» lấy dữ liệu từ đâu (file đã tải "
                                "lên{files} hay bước nào trước nó)?",
    "dangling_reference.input": "Kết quả «{name}» xuất từ «{target}» nhưng em không thấy phần "
                                "đó — anh/chị muốn xuất kết quả của bước nào?",
    "unused_step_output": "Kết quả của bước «{name}» chưa được bước hay báo cáo nào dùng — "
                          "bước nào (hoặc kết quả nào) cần đọc kết quả này?",
    "dangling_reference.after": "Thông báo «{name}» gửi sau «{target}» nhưng em không thấy "
                                "phần đó — thông báo này gửi sau bước nào?",
    "dangling_reference.before_step": "Bước duyệt «{name}» đứng trước «{target}» nhưng em "
                                      "không thấy bước đó — cần duyệt trước bước nào?",
    "map_param_missing": "Nguồn «{name}» lặp lại cho từng giá trị nhưng chưa rõ lặp theo gì "
                         "({param}) — anh/chị cho em danh sách cần chạy (vd từng chi nhánh, "
                         "từng tài khoản)?",
    "spec_missing.reconcile": "Bước đối chiếu «{name}» chưa nêu khoá và cột so sánh — khớp "
                              "theo cột nào và so cột nào?",
    "spec_missing.join": "Bước ghép «{name}» chưa nêu cột ghép — ghép hai bảng theo cột nào?",
    "spec_missing.rule": "Bước «{name}» chưa có quy tắc cụ thể — anh/chị cho em biết lọc / đổi "
                         "cột nào, theo giá trị nào?",
    "input_arity": "Bước «{name}» đang nhận {inputs} bảng đầu vào, không đúng với loại bước này "
                   "— bước này đọc những bảng nào?",
    "join_keys_unpaired": "Bước ghép «{name}» có số cột khoá hai bên không bằng nhau — ghép "
                          "theo những cặp cột nào?",
    "sample_unbound": "Nguồn «{name}» dùng file mẫu nào trong các file đã tải lên{files}?",
    "column_missing": "Ở «{name}», em không thấy cột {columns} trong dữ liệu — anh/chị kiểm tra "
                      "lại tên cột?",
    "reconcile_compare_is_key": "Ở bước «{name}», cột {columns} là khoá đối soát nên không có gì "
                                "để so — anh/chị muốn so sánh cột nào giữa hai bên?",
    "reconcile_key_missing": "Ở bước «{name}», cột khoá {columns} không có ở một bên đối chiếu "
                             "— anh/chị chọn cột khoá tương ứng?",
    "reconcile_key_not_covered": "Ở bước «{name}», anh/chị nói khớp theo {said}, nhưng khoá "
                                 "đang là {keys} — dùng đủ các cột đó làm khoá?",
    "tolerance_mismatch": "Ở bước «{name}», anh/chị nêu mức lệch {stated}, nhưng dung sai đang "
                          "là {tolerance} — dùng mức nào?",
    "tolerance_not_stated": "Ở bước «{name}», dung sai {tolerance} chưa được anh/chị nêu — lệch "
                            "bao nhiêu thì coi là lệch?",
    "tolerance_unit_percent": "Ở bước «{name}», dung sai theo phần trăm chưa hỗ trợ — anh/chị "
                              "cho mức lệch bằng số tiền?",
    "key_type_mismatch": "Ở bước «{name}», cột khoá {column} ở hai bên khác kiểu (số và chữ) — "
                         "anh/chị muốn chuẩn hoá thế nào?",
    "concat_should_join": "Ở bước «{name}», anh/chị nói ghép theo {on} — em ghép (join) theo "
                          "cột đó thay vì nối dòng nhé?",
    "join_key_missing": "Ở bước «{name}», cột ghép {columns} không có ở một bảng — anh/chị "
                        "chọn cột tương ứng?",
    # ``<code>.candidates``: the sample grounding (``ground_columns``) found counterparts
    # but no single winner — the question names them (x2 REQUEST 1).
    "column_missing.candidates": "Ở «{name}», em không thấy cột {columns} ở một bên — cột "
                                "tương ứng là cột nào trong: {candidates}?",
    "reconcile_key_missing.candidates": "Ở bước «{name}», cột khoá {columns} không có ở một "
                                        "bên đối chiếu — cột tương ứng là cột nào trong: "
                                        "{candidates}?",
    "join_key_missing.candidates": "Ở bước «{name}», cột ghép {columns} không có ở một bảng "
                                   "— cột tương ứng là cột nào trong: {candidates}?",
    "join_many_to_many": "Ở bước «{name}», khoá ghép bị trùng ở cả hai bảng (nhân dòng) — "
                         "anh/chị kiểm tra lại khoá ghép?",
    "normalizer_unknown": "Ở bước «{name}», cách chuẩn hoá {normalizers} chưa được hỗ trợ — "
                          "anh/chị chọn cách khác hoặc bỏ qua?",
    # D-34 (T-32 field_grounding): a value leaf no turn of this skill and no sample cell
    # supports — {values} = the dropped values, already shown as «…».
    "ir_field_ungrounded": "Ở «{name}», em chưa thấy anh/chị nói {values} — anh/chị giữ giá "
                           "trị này hay sửa lại? (nhắc lại đúng giá trị giúp em)",
}
_REASON_TEXT = "«{name}» cần anh/chị xác nhận thêm trước khi chạy."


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


def element_label(el: Mapping[str, Any]) -> str:
    """How a question names an element: its name, else its parameter label, else its id."""
    param = el.get("param") if isinstance(el.get("param"), Mapping) else {}
    return str(el.get("name") or param.get("label") or el.get("id") or "")


def question_text(issue: IrIssue, name: str = "") -> str:
    """The question of ``issue`` naming element ``name`` (default: its id) and the missing
    part from ``detail`` — the variant template ``<code>.<field|spec|candidates>`` first."""
    def show(v: Any) -> str:
        return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)
    detail = {k: ", ".join(map(show, v)) if isinstance(v, (list, tuple)) else show(v)
              for k, v in issue.detail.items()}
    files = issue.detail.get("files")
    detail["files"] = f" ({', '.join(map(str, files))})" if files else ""
    detail["name"] = name or issue.element_id
    variant = issue.detail.get("field") or issue.detail.get("spec") \
        or ("candidates" if issue.detail.get("candidates") else None)
    template = (_QUESTION_TEXT.get(f"{issue.code}.{variant}") if variant else None) \
        or _QUESTION_TEXT.get(issue.code)
    try:
        return (template or _REASON_TEXT).format(**detail)
    except (KeyError, IndexError):
        return _REASON_TEXT.format(name=detail["name"])


def question_id(element_id: str, code: str) -> str:
    """The deterministic id of the question an issue ``code`` puts on ``element_id``."""
    return "q_" + _ID_TAIL_RE.sub("_", f"{element_id}_{code}".lower())


def attach_questions(ir: Mapping[str, Any], issues: Sequence[IrIssue]) -> dict[str, Any]:
    """One ``Question`` per open issue whose element is in ``ir`` (dropped / adjusted
    issues are audit only). Existing questions are kept; ids are deterministic.

    A question may also name a whole element KIND (``element_id`` = an :class:`IrElement`
    value, T-4 AD-T4-7: no valid answer for that kind at all) — kept, never dropped for
    lacking an element: the compiler surfaces it as a pending card (activation waits)."""
    out = copy.deepcopy(dict(ir))
    present = {el.get("id") for section, _ in SECTIONS for el in out.get(section) or []
               if isinstance(el, Mapping)} | {k.value for k in IrElement}
    labels = {el.get("id"): element_label(el) for section, _ in SECTIONS
              for el in out.get(section) or [] if isinstance(el, Mapping)}
    questions = [q for q in out.get(QUESTIONS) or [] if isinstance(q, Mapping)
                 and q.get("element_id") in present]
    seen = {q.get("id") for q in questions}
    for issue in issues:
        if issue.action != QUESTION or issue.element_id not in present or not issue.reason:
            continue
        qid = question_id(issue.element_id, issue.code)
        if qid in seen:
            continue
        seen.add(qid)
        questions.append({"id": qid, "element_id": issue.element_id,
                          "reason": issue.reason.value,
                          "text": question_text(issue, labels.get(issue.element_id, ""))})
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
    derived = derive_ir(ir, samples)
    ir = derived.ir
    issues = assembled.issues + gov + derived.issues + rewire_streams(ir) \
        + validate_ir(ir, turns=turns, samples=samples) \
        + business_issues(ir, turns=turns, samples=samples, frames=frames)
    return Prepared(attach_questions(ir, issues), issues)


# ── IR 2.0 → 2.1 (D-29): stable skill letters ─────────────────────────────────────────────


def skill_letter(index: int) -> str:
    """0 → ``A`` … 25 → ``Z``, 26 → ``AA`` (spreadsheet-column order, D-21)."""
    if index < 0:
        raise ValueError("skill letter index must be >= 0")
    out = ""
    n = index + 1
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def letter_index(letter: str) -> int:
    """Inverse of :func:`skill_letter` (``ValueError`` on anything but ``[A-Z]+``)."""
    if not letter or not letter.isascii() or not letter.isupper() or not letter.isalpha():
        raise ValueError(f"not a skill letter: {letter!r}")
    n = 0
    for ch in letter:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _skill_deps(el: Mapping[str, Any], section: str) -> list[Any]:
    if section == "steps":
        return list(el.get("inputs") or [])
    if section == "outputs":
        return [el.get("input")]
    if section == "notifications":
        return [el.get("after")]
    return []


def skill_order(ir: Mapping[str, Any]) -> list[str]:
    """Skill element ids (D-21: sources, steps, outputs, notifications) in proposal order
    (D-22): topological over the IR reference fields, ties broken by where the evidence
    first appears (``turn``, ``start``), then compile order. A notification without
    ``after`` runs at the end of the flow, so it comes last. Deterministic; references to
    non-skills are ignored and a cycle (a validation error elsewhere) never loops — its
    members follow in tie-break order."""
    import heapq

    nodes: dict[str, tuple[tuple[Any, ...], list[str]]] = {}
    pos = 0
    for section in SKILL_SECTIONS:
        for el in ir.get(section) or []:
            if not isinstance(el, Mapping) or not isinstance(el.get("id"), str):
                continue
            spans = [(e["turn"], e.get("start", 1 << 30)) for e in el.get("evidence") or []
                     if isinstance(e, Mapping) and isinstance(e.get("turn"), int)]
            at_end = section == "notifications" and not el.get("after")
            key = (int(at_end), *(min(spans) if spans else (1 << 30, 1 << 30)), pos)
            nodes.setdefault(el["id"], (key, [str(d) for d in _skill_deps(el, section) if d]))
            pos += 1
    deps = {eid: {d for d in ds if d in nodes and d != eid} for eid, (_, ds) in nodes.items()}
    users: dict[str, list[str]] = {eid: [] for eid in nodes}
    for eid, ds in deps.items():
        for d in ds:
            users[d].append(eid)
    ready = [(nodes[e][0], e) for e, ds in deps.items() if not ds]
    heapq.heapify(ready)
    order: list[str] = []
    while len(order) < len(nodes):
        if not ready:  # cycle: release the earliest remaining node
            rest = min((nodes[e][0], e) for e in nodes if e not in order)
            deps[rest[1]].clear()
            ready.append(rest)
        _, eid = heapq.heappop(ready)
        if eid in order:
            continue
        order.append(eid)
        for user in users[eid]:
            deps[user].discard(eid)
            if not deps[user] and user not in order:
                heapq.heappush(ready, (nodes[user][0], user))
    return order


def upgrade_ir(ir: Mapping[str, Any]) -> dict[str, Any]:
    """Read an IR of any readable version as IR 2.1 (D-29) — deterministic, idempotent.

    ``ir_version`` → 2.1; every skill element without a ``letter`` gets the next free one in
    :func:`skill_order`, numbered after the highest letter already present (a letter is never
    reused within the document). ``review`` is never invented. Raises
    :class:`.validate.IrInvalidError` for a version no reader supports (fail loud)."""
    if not isinstance(ir, Mapping):
        raise IrInvalidError("process IR must be an object")
    version = ir.get("ir_version")
    if version not in READABLE_IR_VERSIONS:
        raise IrInvalidError(f"process IR version not supported: {version!r}")
    out = copy.deepcopy(dict(ir))
    out["ir_version"] = IR_VERSION
    by_id = {el["id"]: el for section in SKILL_SECTIONS for el in out.get(section) or []
             if isinstance(el, dict) and isinstance(el.get("id"), str)}
    used = [letter_index(el["letter"]) for el in by_id.values()
            if isinstance(el.get("letter"), str)]
    nxt = max(used) + 1 if used else 0
    for eid in skill_order(out):
        if not isinstance(by_id[eid].get("letter"), str):
            by_id[eid]["letter"] = skill_letter(nxt)
            nxt += 1
    return out


__all__ = ["Assembled", "IR_VERSION", "Prepared", "RULES", "assemble_ir", "attach_questions",
           "element_label", "letter_index", "prepare_ir", "question_text", "skill_letter",
           "skill_order", "upgrade_ir"]
