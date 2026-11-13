"""Deterministic wiring checks of the teaching loop (spec teach-compose-v2 R-22, D-26; T-20).

Harness mapping (rules §0): **Validation**. Pure helpers of :mod:`.wiring` — the IR's skill
edges (the existing reference fields ``Step.inputs`` / ``Output.input`` / ``Notification.after``),
the stable topological step order the compiler needs (a step reads only earlier steps, D-5)
and the six R-22 checks over a wired IR:
no cycle; every rule / report column present upstream (the propagated column schema,
:func:`.validate.stream_columns`); join keys on every input and reconcile with exactly two
sides keyed / compared on both (:mod:`.ground_columns`, the compiler's own plan); every skill
reaches an output; every approval gates an existing element. Messages name skill letters.
No model, no I/O. Split from :mod:`.wiring` for the 500-LOC budget (AD-W6-1).
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping, Sequence

from . import ground_columns as gc
from . import refs
from .assemble import skill_order
from .enums import WiringCheckCode
from .validate import element_index, nfc, rule_flow, stream_columns

#: The reference field that holds a skill's (or an approval's) upstream, per IR section.
FIELD = {"steps": "inputs", "outputs": "input", "notifications": "after",
         "approvals": "before_step"}

# ── digests + edges ──────────────────────────────────────────────────────────────────

def canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sha(value: Any) -> str:
    return hashlib.sha256(canon(value).encode()).hexdigest()


def refs_of(el: Mapping[str, Any], section: str) -> list[str]:
    if section == "steps":
        return [str(i) for i in el.get("inputs") or []]
    value = el.get(FIELD.get(section, ""))
    return [str(value)] if value else []


def skill_edges(ir: Mapping[str, Any]) -> list[tuple[str, str]]:
    """``(from id, to id)`` of every skill reference field, in proposal order."""
    index = element_index(ir)
    return [(src, eid) for eid in skill_order(ir) for src in refs_of(index[eid][1],
                                                                     index[eid][0])]


def order_steps(ir: Mapping[str, Any]) -> dict[str, Any]:
    """``steps`` in a stable topological order (a step reads only earlier steps — the
    compiler's rule, D-5); unchanged when a cycle makes that impossible (``no_cycle``)."""
    out = dict(ir)
    steps = [s for s in ir.get("steps") or [] if isinstance(s, Mapping)]
    ids = [str(s.get("id")) for s in steps]
    placed: list[int] = []
    while len(placed) < len(steps):
        done = {ids[i] for i in placed}
        nxt = next((i for i, s in enumerate(steps) if i not in placed and all(
            d in done or d not in ids for d in refs_of(s, "steps"))), None)
        if nxt is None:
            return out
        placed.append(nxt)
    out["steps"] = [steps[i] for i in placed]
    return out


def letters(ids: Sequence[str], ir: Mapping[str, Any]) -> list[str]:
    known = {e.element_id: e.letter for e in refs.skill_entries(ir)}
    return [str(known.get(i) or i) for i in ids]




# ── the six deterministic checks (R-22) ──────────────────────────────────────────────

_CHECK_TEXT: dict[WiringCheckCode, tuple[str, str]] = {
    WiringCheckCode.NO_CYCLE: ("Không có vòng lặp.", "Có vòng lặp giữa {0}."),
    WiringCheckCode.COLUMNS_AVAILABLE: ("Mỗi bước có đủ cột cần từ bước trước.",
                                        "Bước {0} cần cột chưa có ở đầu vào: {1}."),
    WiringCheckCode.JOIN_KEYS_PRESENT: ("Khoá ghép có ở mọi đầu vào.",
                                        "Bước ghép {0} thiếu cột khoá ở một đầu vào."),
    WiringCheckCode.RECONCILE_SIDES: ("Đối soát có đúng hai phía, đủ cột khoá và cột so sánh.",
                                      "Bước đối soát {0} cần đúng hai đầu vào có đủ cột khoá "
                                      "và cột so sánh."),
    WiringCheckCode.REACHES_OUTPUT: ("Mọi bước đều dẫn tới đầu ra.",
                                     "Bước {0} chưa dẫn tới đầu ra nào."),
    WiringCheckCode.APPROVAL_TARGET: ("Bước duyệt trỏ đúng một bước có thật.",
                                      "Bước duyệt trỏ tới bước không có."),
}


def _cycle_members(ir: Mapping[str, Any]) -> list[str]:
    users: dict[str, list[str]] = {}
    for src, dst in skill_edges(ir):
        users.setdefault(src, []).append(dst)
    order = skill_order(ir)
    members = []
    for eid in order:
        seen, stack = set(), list(users.get(eid, []))
        while stack:
            cur = stack.pop()
            if cur == eid:
                members.append(eid)
                break
            if cur not in seen:
                seen.add(cur)
                stack += users.get(cur, [])
    return members


def _dangling(ir: Mapping[str, Any]) -> list[str]:
    index, edges = element_index(ir), skill_edges(ir)
    sinks = {e for e, (sec, el) in index.items() if sec == "outputs"
             or (sec == "notifications" and el.get("after"))}
    users: dict[str, set[str]] = {}
    for src, dst in edges:
        users.setdefault(src, set()).add(dst)
    reach = set(sinks)
    grew = True
    while grew:
        grew = False
        for src, dsts in users.items():
            if src not in reach and dsts & reach:
                reach.add(src)
                grew = True
    left = [e for e in skill_order(ir) if index[e][0] in ("sources", "steps") and e not in reach]
    ends = [e for e in left if not users.get(e)]
    if not ir.get("outputs") and len(ends) == 1:  # no report: the one end is the flow's end
        return [e for e in left if e not in ends and not _reaches(e, ends[0], users)]
    return ends


def _reaches(a: str, b: str, users: Mapping[str, set[str]]) -> bool:
    seen, stack = set(), [a]
    while stack:
        cur = stack.pop()
        if cur == b:
            return True
        if cur not in seen:
            seen.add(cur)
            stack += users.get(cur, ())
    return False


def check(ir: Mapping[str, Any], samples: Sequence[Mapping[str, Any]] = ()
          ) -> list[dict[str, Any]]:
    """One ``TeachSkillLoopWiringCheck`` per R-22 code over ``ir`` (already wired)."""
    index = element_index(ir)
    cols = stream_columns(ir, samples)
    frames = gc.source_frames(ir, samples)
    bad: dict[WiringCheckCode, list[str]] = {c: [] for c in WiringCheckCode}
    missing_cols: list[str] = []
    bad[WiringCheckCode.NO_CYCLE] = _cycle_members(ir)
    for st in (s for s in ir.get("steps") or [] if isinstance(s, Mapping)):
        sid, kind, ins = str(st.get("id")), st.get("kind"), refs_of(st, "steps")
        if not ins:
            bad[WiringCheckCode.COLUMNS_AVAILABLE].append(sid)
        elif kind in ("clean", "aggregate"):
            need, _ = rule_flow(st.get("rule"), cols.get(ins[0]))
            if need:
                bad[WiringCheckCode.COLUMNS_AVAILABLE].append(sid)
                missing_cols += [str(c) for c in need]
        elif kind in ("join", "reconcile"):
            code = (WiringCheckCode.JOIN_KEYS_PRESENT if kind == "join"
                    else WiringCheckCode.RECONCILE_SIDES)
            spec = st.get(kind)
            arity = len(ins) >= 2 if kind == "join" else len(ins) == 2
            plan = gc.plan_step(st, ir, frames, cols.get) if arity and spec else None
            links = plan if isinstance(plan, list) else [plan] if plan else []
            if not arity or not isinstance(spec, Mapping) or any(p.questions for p in links):
                bad[code].append(sid)
    for out in (o for o in ir.get("outputs") or [] if isinstance(o, Mapping)):
        have = cols.get(str(out.get("input")))
        lack = [c for c in out.get("columns") or [] if have is not None and nfc(c) not in have]
        if lack:
            bad[WiringCheckCode.COLUMNS_AVAILABLE].append(str(out["id"]))
            missing_cols += [str(c) for c in lack]
    bad[WiringCheckCode.REACHES_OUTPUT] = _dangling(ir)
    for apr in (a for a in ir.get("approvals") or [] if isinstance(a, Mapping)):
        target = apr.get("before_step")
        if index.get(str(target), ("",))[0] not in ("sources", "steps", "outputs"):
            bad[WiringCheckCode.APPROVAL_TARGET].append(str(target))
    out_checks = []
    for code, ids in bad.items():
        named = letters(list(dict.fromkeys(ids)), ir)
        ok_text, bad_text = _CHECK_TEXT[code]
        text = ok_text if not ids else bad_text.format(
            ", ".join(named), ", ".join(dict.fromkeys(missing_cols)))
        out_checks.append({"code": code.value, "ok": not ids, "letters": named,
                           "text": text})
    return out_checks


def readback(edges: Sequence[Sequence[str]], locked: Sequence[str],
             approvals: Mapping[str, str], ir: Mapping[str, Any]) -> str:
    """The deterministic read-back of a proposal (D-26): "Em hiểu: A → B, …"."""
    said = ", ".join(f"{a} → {b}" for a, b in edges) or "chưa có cạnh nào"
    text = f"Em hiểu: {said}."
    for target in approvals.values():
        text += f" Duyệt trước khi chạy {', '.join(letters([target], ir))}."
    if locked:
        names = ", ".join(letters(locked, ir))
        text += f" Nối dây này đổi đầu vào của bước đã khoá {names} — xác nhận sẽ mở khoá {names}."
    return text


__all__ = ["FIELD", "canon", "check", "letters", "order_steps", "readback",
           "refs_of", "sha", "skill_edges"]
