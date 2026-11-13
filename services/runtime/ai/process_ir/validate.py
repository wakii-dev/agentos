"""Process-IR validation (spec teach-compose-v2 R-1, D-2, D-6, D-15) — deterministic.

Harness mapping (rules §0): **Validation** + **Context**. Every check returns typed
:class:`IrIssue` values; an issue that is not ``dropped`` becomes ONE IR ``Question`` on its
element (``assemble.attach_questions``), and an element with an open question compiles to a
``pending`` node (D-6) — degrade-to-resolvable, never a silently dropped stage.

* :func:`schema_issues` — the contract (``contracts/schemas/process-ir.schema.json``, loaded
  by ``$id`` like ``specs/validator.py``); an element without evidence is
  ``ir_evidence_missing``; a broken root (``ir_version``…) raises :class:`IrInvalidError`.
* :func:`reference_issues` — ids unique, every reference resolves, step inputs read only
  sources / EARLIER steps (no cycle), kind ⇒ spec (join/reconcile/rule), a step whose result
  nothing reads is asked (``unused_step_output``, k9b K3). (map ⇒ an iterate param is
  completed — or asked — by :mod:`.derive`, which runs before this check.)
* :func:`span_issues` — every turn evidence is a located span of that turn's redacted
  instruction text (the assembler wrote ``start``/``end``; the model never does).
* :func:`column_issues` — every column a Rule IR / output / join names exists in the stream
  at that point (renames, derives, selects, aggregates tracked in order).

Span helpers (:func:`turn_parts`, :func:`locate`, :func:`sentence_spans`,
:func:`clause_spans`) are shared by the assembler, governance and business checks — the
instruction/data split is ``_text_provenance`` (imported, never copied). Pure, no LLM.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping, Sequence

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from .._op_grounding import fold
from .._text_provenance import text_provenance
from .enums import STEP_INPUT_ARITY, PendingReason

#: Repo root → ``contracts/schemas`` (images must ship it — handoff REQUEST).
SCHEMA_DIR = Path(__file__).resolve().parents[4] / "contracts" / "schemas"
_SCHEMA_FILES = ("process-ir.schema.json", "rule-ir.schema.json",
                 "recording-param-schema.schema.json")

#: IR sections that hold elements, in compile order, with their id prefix.
SECTIONS: tuple[tuple[str, str], ...] = (
    ("sources", "src_"), ("steps", "stp_"), ("outputs", "out_"),
    ("notifications", "ntf_"), ("approvals", "apr_"), ("params", "prm_"))
QUESTIONS = "questions"

#: ``action`` of an issue: ``question`` (element stays, asks; compiles pending),
#: ``dropped`` (element removed — e.g. evidenced only by pasted data, D-15),
#: ``adjusted`` (a deterministic governance default was applied — audit only).
QUESTION, DROPPED, ADJUSTED = "question", "dropped", "adjusted"


class IrInvalidError(ValueError):
    """The IR document itself is unusable (root shape / version) — fail loud."""


@dataclass(frozen=True)
class IrIssue:
    """One finding on one element. ``code`` is a stable machine code; ``detail`` carries
    names for the question text (column / normalizer names, amounts) — never sent to a
    metric label."""

    code: str
    element_id: str
    reason: PendingReason | None
    action: str = QUESTION
    detail: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "element_id": self.element_id,
                "reason": self.reason.value if self.reason else None,
                "action": self.action, "detail": dict(self.detail)}


def question(code: str, element_id: str, reason: PendingReason, **detail: Any) -> IrIssue:
    return IrIssue(code, element_id, reason, QUESTION, detail)


# ── text spans ────────────────────────────────────────────────────────────────────────

#: Sentence ends: ``. ! ? ;`` not between digits ("1.000đ" stays one token) and followed by
#: a space / the end (an address or file name — ``bao.ve@example.test``, ``a.xlsx`` — is one
#: token, G-N), or a newline.
_SENTENCE_END_RE = re.compile(r"(?<!\d)[.!?;](?!\d)(?=\s|$)|\n")
#: Clause separators inside a sentence: a comma not between digits ("1,5 triệu").
_CLAUSE_END_RE = re.compile(r"(?<!\d),(?!\d)")


def nfc(text: Any) -> str:
    return unicodedata.normalize("NFC", str(text or ""))


@lru_cache(maxsize=256)
def _provenance(turn_text: str) -> tuple[str, str]:
    prov = text_provenance(turn_text)
    return prov["instruction"], prov["data"]


def turn_parts(turns: Sequence[str], turn: Any) -> tuple[str, str] | None:
    """``(instruction, data)`` of the redacted turn ``turn`` (``None`` = no such turn)."""
    if isinstance(turn, bool) or not isinstance(turn, int) or not 0 <= turn < len(turns):
        return None
    return _provenance(nfc(turns[turn]))


def locate(quote: Any, text: str) -> tuple[int, int] | None:
    """First ``(start, end)`` of ``quote`` in ``text``: exact, else the same words with any
    whitespace and any case (NFC). Deterministic; ``None`` when not written there."""
    q = nfc(quote).strip()
    if not q or not text:
        return None
    at = text.find(q)
    if at >= 0:
        return at, at + len(q)
    words = q.split()
    m = re.search(r"\s+".join(re.escape(w) for w in words), text, re.IGNORECASE)
    return (m.start(), m.end()) if m else None


def _spans(text: str, end_re: re.Pattern[str], lo: int = 0, hi: int | None = None
           ) -> list[tuple[int, int]]:
    hi = len(text) if hi is None else hi
    out, start = [], lo
    for m in end_re.finditer(text, lo, hi):
        out.append((start, m.start()))
        start = m.end()
    out.append((start, hi))
    trimmed = []
    for a, b in out:
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        if b > a:
            trimmed.append((a, b))
    return trimmed


def sentence_spans(text: str) -> list[tuple[int, int]]:
    return _spans(text, _SENTENCE_END_RE)


def clause_spans(text: str) -> list[tuple[int, int]]:
    """Clauses = comma-separated parts of each sentence."""
    return [c for s in sentence_spans(text) for c in _spans(text, _CLAUSE_END_RE, *s)]


def enclosing(spans: Iterable[tuple[int, int]], start: int, end: int) -> tuple[int, int]:
    """The span of ``spans`` overlapping ``[start, end)`` widened to all of them."""
    hit = [(a, b) for a, b in spans if a < end and start < b]
    return (min(a for a, _ in hit), max(b for _, b in hit)) if hit else (start, end)


def evidence_sentences(element: Mapping[str, Any], turns: Sequence[str]) -> list[str]:
    """The instruction sentences that contain the element's located turn evidence."""
    out: list[str] = []
    for ev in element.get("evidence") or []:
        parts = turn_parts(turns, ev.get("turn")) if isinstance(ev, Mapping) else None
        if not parts or not isinstance(ev.get("start"), int) or not isinstance(ev.get("end"), int):
            continue
        a, b = enclosing(sentence_spans(parts[0]), ev["start"], ev["end"])
        if parts[0][a:b] not in out:
            out.append(parts[0][a:b])
    return out


def turn_spans(element: Mapping[str, Any]) -> list[tuple[int, int, int]]:
    """``(turn, start, end)`` of every located turn evidence of ``element``."""
    return [(ev["turn"], ev["start"], ev["end"]) for ev in element.get("evidence") or []
            if isinstance(ev, Mapping) and all(isinstance(ev.get(k), int)
                                               for k in ("turn", "start", "end"))]


# ── schema ────────────────────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    docs = {}
    for name in _SCHEMA_FILES:
        path = SCHEMA_DIR / name
        if not path.is_file():
            raise FileNotFoundError(f"process IR contract missing: {path} (ship contracts/schemas)")
        docs[name] = json.loads(path.read_text(encoding="utf-8"))
    registry: Registry = Registry().with_resources(
        (d["$id"], Resource.from_contents(d)) for d in docs.values())
    return Draft202012Validator(docs["process-ir.schema.json"], registry=registry)


def elements(ir: Mapping[str, Any]) -> Iterator[tuple[str, int, dict[str, Any]]]:
    """``(section, index, element)`` of every element, in compile order."""
    for section, _ in SECTIONS:
        for i, el in enumerate(ir.get(section) or []):
            if isinstance(el, dict):
                yield section, i, el


def element_index(ir: Mapping[str, Any]) -> dict[str, tuple[str, dict[str, Any]]]:
    out: dict[str, tuple[str, dict[str, Any]]] = {}
    for section, _, el in elements(ir):
        if isinstance(el.get("id"), str):
            out.setdefault(el["id"], (section, el))
    return out


def schema_issues(ir: Mapping[str, Any]) -> list[IrIssue]:
    """Contract errors per element. Root errors (version, missing section) raise."""
    if not isinstance(ir, Mapping):
        raise IrInvalidError("process IR must be an object")
    out: dict[tuple[str, str], IrIssue] = {}
    for err in sorted(_validator().iter_errors(dict(ir)), key=lambda e: list(e.absolute_path)):
        path = list(err.absolute_path)
        if len(path) < 2 or path[0] not in dict(SECTIONS):
            if path[:1] == [QUESTIONS]:
                continue  # a malformed question is rebuilt by attach_questions
            raise IrInvalidError(f"process IR root invalid: {err.message}")
        el = (ir.get(path[0]) or [])[path[1]]
        eid = el.get("id") if isinstance(el, Mapping) and isinstance(el.get("id"), str) \
            else f"{path[0]}[{path[1]}]"
        evidence = "evidence" in path[2:3] or ("evidence" in str(err.message)
                                               and err.validator == "required")
        code, reason = (("ir_evidence_missing", PendingReason.EVIDENCE_MISSING) if evidence
                        else ("schema_invalid", PendingReason.SCHEMA_INVALID))
        out.setdefault((eid, code), question(code, eid, reason, path="/".join(map(str, path))))
    return list(out.values())


# ── references ────────────────────────────────────────────────────────────────────────

def reference_issues(ir: Mapping[str, Any], files: Sequence[str] = ()) -> list[IrIssue]:
    """``files`` = the uploaded sample names: an unresolved step input's question names them
    (the person answers which file / source feeds the step)."""
    issues: list[IrIssue] = []
    uploads = sorted({str(f) for f in files if f})
    seen: set[str] = set()
    for _, _, el in elements(ir):
        eid = el.get("id")
        if isinstance(eid, str) and eid in seen:
            issues.append(question("duplicate_id", eid, PendingReason.SCHEMA_INVALID))
        seen.add(eid)
    index = element_index(ir)
    sources = {e["id"] for e in ir.get("sources") or [] if isinstance(e, dict)}
    maps = {e["id"] for e in ir.get("sources") or []
            if isinstance(e, dict) and isinstance(e.get("map_over"), dict)}

    def ref(eid: str, target: Any, sections: tuple[str, ...], what: str) -> None:
        if not isinstance(target, str) or index.get(target, ("",))[0] not in sections:
            issues.append(question("dangling_reference", eid, PendingReason.SCHEMA_INVALID,
                                   field=what, target=str(target)))

    earlier: set[str] = set(sources)
    for step in ir.get("steps") or []:
        if not isinstance(step, dict):
            continue
        sid = step.get("id", "")
        for inp in step.get("inputs") or []:
            if inp not in earlier:
                code = "forward_reference" if inp in index else "dangling_reference"
                issues.append(question(code, sid, PendingReason.SCHEMA_INVALID,
                                       field="inputs", target=str(inp), files=uploads))
        issues += _kind_issues(step, maps)
        earlier.add(sid)
    for out in ir.get("outputs") or []:
        if isinstance(out, dict):
            ref(out.get("id", ""), out.get("input"), ("sources", "steps"), "input")
    for ntf in ir.get("notifications") or []:
        if isinstance(ntf, dict) and "after" in ntf:
            ref(ntf.get("id", ""), ntf["after"], ("sources", "steps", "outputs"), "after")
    for apr in ir.get("approvals") or []:
        if isinstance(apr, dict):
            ref(apr.get("id", ""), apr.get("before_step"), ("sources", "steps", "outputs"),
                "before_step")
    if any(isinstance(o, Mapping) for o in ir.get("outputs") or []):  # results flow elsewhere
        issues += [question("unused_step_output", sid, PendingReason.SCHEMA_INVALID)
                   for sid in dead_end_steps(ir)]
    return issues


def _readers(ir: Mapping[str, Any]) -> dict[str, list[str]]:
    """element id → the steps / outputs / notifications reading its result."""
    readers: dict[str, list[str]] = {}
    for sec, key in (("steps", "inputs"), ("outputs", "input"), ("notifications", "after")):
        for el in ir.get(sec) or []:
            got = el.get(key) if isinstance(el, Mapping) else None
            for ref in got if isinstance(got, list) else [got] if got else []:
                readers.setdefault(str(ref), []).append(str(el.get("id")))
    return readers


def downstream(ir: Mapping[str, Any], start: str) -> set[str]:
    """Every element that reads ``start``'s result, directly or through others."""
    readers, reach, todo = _readers(ir), set(), [start]
    while todo:
        for r in readers.get(todo.pop(), []):
            if r not in reach:
                reach.add(r)
                todo.append(r)
    return reach


def dead_end_steps(ir: Mapping[str, Any], start: str | None = None) -> list[str]:
    """Steps whose result no step / output / notification reads, in IR order (a silent
    dead end: the work is done and dropped). With ``start``: only those downstream of it."""
    readers = _readers(ir)
    steps = [str(s.get("id")) for s in ir.get("steps") or [] if isinstance(s, Mapping)]
    reach = set(steps) if start is None else downstream(ir, start)
    return [s for s in steps if s in reach and not readers.get(s)]


def _kind_issues(step: Mapping[str, Any], maps: Iterable[str] = ()) -> list[IrIssue]:
    """D-2 rules the schema cannot express: kind ⇒ spec + input arity (``STEP_INPUT_ARITY``,
    the compiler's table; a ``merge_concat`` whose only input is a map source is the map's
    own fan-in — ``compile_dag`` — and reads one input by design)."""
    sid, kind, n = step.get("id", ""), step.get("kind"), len(step.get("inputs") or [])
    fan_in = kind == "merge_concat" and n == 1 and (step.get("inputs") or [None])[0] in set(maps)
    need = {"join": "join", "reconcile": "reconcile", "clean": "rule", "aggregate": "rule"}
    out: list[IrIssue] = []
    if kind in need and not isinstance(step.get(need[kind]), dict):
        out.append(question("spec_missing", sid, PendingReason.SCHEMA_INVALID,
                            spec=need[kind]))
    lo, hi = (1, None) if fan_in else STEP_INPUT_ARITY.get(str(kind), (1, None))
    if n < lo or (hi is not None and n > hi):
        out.append(question("input_arity", sid, PendingReason.SCHEMA_INVALID, inputs=n))
    if kind == "join" and isinstance(step.get("join"), dict):
        j = step["join"]
        if len(j.get("left_on") or []) != len(j.get("right_on") or []):
            out.append(question("join_keys_unpaired", sid, PendingReason.SCHEMA_INVALID))
    return out


# ── spans ─────────────────────────────────────────────────────────────────────────────

def span_issues(ir: Mapping[str, Any], turns: Sequence[str]) -> list[IrIssue]:
    """Every turn evidence must be a located span of its turn's instruction text."""
    issues: list[IrIssue] = []
    for _, _, el in elements(ir):
        for ev in el.get("evidence") or []:
            if not isinstance(ev, Mapping) or "turn" not in ev:
                continue
            parts = turn_parts(turns, ev.get("turn"))
            start, end = ev.get("start"), ev.get("end")
            ok = parts is not None and isinstance(start, int) and isinstance(end, int) \
                and parts[0][start:end] == nfc(ev.get("quote"))
            if not ok:
                issues.append(question("evidence_missing", el.get("id", ""),
                                       PendingReason.EVIDENCE_MISSING))
                break
    return issues


# ── columns ───────────────────────────────────────────────────────────────────────────

def expr_columns(node: Any) -> Iterator[str]:
    """Every ``{"col": name}`` under a Rule IR expression / condition (literals skipped)."""
    if isinstance(node, Mapping):
        if isinstance(node.get("col"), str) and len(node) == 1:
            yield node["col"]
            return
        for key, value in node.items():
            if key != "lit":
                yield from expr_columns(value)
    elif isinstance(node, list):
        for item in node:
            yield from expr_columns(item)


def rule_flow(rule: Any, cols: Sequence[str] | None) -> tuple[list[str], list[str] | None]:
    """``(missing columns, columns after the rule)`` walking the ordered Rule IR steps."""
    if cols is None or not isinstance(rule, Mapping):
        return [], None
    avail, missing = [nfc(c) for c in cols], []

    def need(names: Iterable[Any]) -> None:
        for n in names:
            if isinstance(n, str) and nfc(n) not in avail and n not in missing:
                missing.append(n)

    for step in rule.get("steps") or []:
        if not isinstance(step, Mapping) or len(step) != 1:
            continue
        (kind, body), = step.items()
        if kind in ("keep_rows", "drop_rows"):
            need(expr_columns(body))
        elif kind == "select_columns":
            need(body or [])
            avail = [nfc(c) for c in body or [] if isinstance(c, str)]
        elif kind == "rename":
            pairs = [p for p in body or [] if isinstance(p, Mapping)]
            need(p.get("from") for p in pairs)
            ren = {nfc(p.get("from")): nfc(p.get("to")) for p in pairs}
            avail = [ren.get(c, c) for c in avail]
        elif kind == "derive" and isinstance(body, Mapping):
            need(expr_columns(body.get("expr")))
            avail.append(nfc(body.get("as")))
        elif kind == "normalize" and isinstance(body, Mapping):
            need([body.get("column")])
            if body.get("as"):
                avail.append(nfc(body["as"]))
        elif kind == "dedupe" and isinstance(body, Mapping):
            need(body.get("keys") or [])
        elif kind == "aggregate" and isinstance(body, Mapping):
            measures = [m for m in body.get("measures") or [] if isinstance(m, Mapping)]
            need(list(body.get("group_by") or []) + [m.get("col") for m in measures])
            avail = [nfc(c) for c in body.get("group_by") or []] + \
                [nfc(m.get("as")) for m in measures]
    return missing, list(dict.fromkeys(avail))


def _sample_columns(samples: Sequence[Mapping[str, Any]], name: Any) -> list[str] | None:
    for s in samples:
        if isinstance(s, Mapping) and nfc(s.get("file")).casefold() == nfc(name).casefold():
            return [str(c) for c in s.get("columns") or []]
    return None


def stream_columns(ir: Mapping[str, Any], samples: Sequence[Mapping[str, Any]] = ()
                   ) -> dict[str, list[str] | None]:
    """Columns each source / step yields (``None`` = not knowable here)."""
    out: dict[str, list[str] | None] = {}
    for src in ir.get("sources") or []:
        if isinstance(src, dict):
            cols = src.get("columns") or _sample_columns(samples, src.get("sample_file"))
            out[src.get("id", "")] = [nfc(c) for c in cols] if cols else None
    for step in ir.get("steps") or []:
        if not isinstance(step, dict):
            continue
        ins = [out.get(i) for i in step.get("inputs") or []]
        known = bool(ins) and all(c is not None for c in ins)
        kind = step.get("kind")
        if not known or kind == "reconcile":
            cols = None
        elif kind in ("merge_concat", "join"):
            cols = list(dict.fromkeys(c for cs in ins for c in cs or []))
        else:
            cols = rule_flow(step.get("rule"), ins[0])[1]
        out[step.get("id", "")] = cols
    return out


def _stated(column: str, sentences: Sequence[str]) -> bool:
    """``column`` is written in one of ``sentences`` (folded, whole words)."""
    col = fold(column)
    return bool(col) and any(f" {col} " in f" {fold(s)} " for s in sentences)


def column_issues(ir: Mapping[str, Any], samples: Sequence[Mapping[str, Any]] = (),
                  turns: Sequence[str] = ()) -> list[IrIssue]:
    """Rule IR / output columns must exist in the stream at that point (``column_missing``).
    An output column the stream lacks is asked only when the person wrote it in the output's
    own sentence; one they never said is not theirs to answer — the report projects what the
    stream has (``compile_dag.output_projection``) and the drop is audited
    (``output_column_unstated``, G-O)."""
    cols = stream_columns(ir, samples)
    issues: list[IrIssue] = []
    for step in ir.get("steps") or []:
        if isinstance(step, dict) and step.get("kind") in ("clean", "aggregate"):
            first = (step.get("inputs") or [None])[0]
            missing, _ = rule_flow(step.get("rule"), cols.get(first))
            if missing:
                issues.append(question("column_missing", step.get("id", ""),
                                       PendingReason.COLUMN_MISSING, columns=missing))
    for out in ir.get("outputs") or []:
        have = cols.get(out.get("input")) if isinstance(out, dict) else None
        if have is None:
            continue
        missing = [c for c in out.get("columns") or [] if nfc(c) not in have]
        said = evidence_sentences(out, turns)
        asked = [c for c in missing if _stated(c, said)]
        if asked:
            issues.append(question("column_missing", out.get("id", ""),
                                   PendingReason.COLUMN_MISSING, columns=asked))
        if len(asked) < len(missing):
            issues.append(IrIssue("output_column_unstated", out.get("id", ""), None, ADJUSTED,
                                  {"columns": [c for c in missing if c not in asked]}))
    return issues


def validate_ir(ir: Mapping[str, Any], *, turns: Sequence[str],
                samples: Sequence[Mapping[str, Any]] = ()) -> list[IrIssue]:
    """Schema → references → spans → columns, every finding (no early exit)."""
    files = [s.get("file") for s in samples if isinstance(s, Mapping)]
    return (schema_issues(ir) + reference_issues(ir, files) + span_issues(ir, turns)
            + column_issues(ir, samples, turns))


__all__ = [
    "ADJUSTED", "DROPPED", "QUESTION", "QUESTIONS", "SCHEMA_DIR", "SECTIONS", "IrInvalidError",
    "IrIssue", "clause_spans", "column_issues", "dead_end_steps", "downstream", "element_index", "elements", "enclosing",
    "evidence_sentences", "expr_columns", "locate", "nfc", "question", "reference_issues",
    "rule_flow", "schema_issues", "sentence_spans", "span_issues", "stream_columns",
    "turn_parts", "turn_spans", "validate_ir",
]
