"""Tím's explanation of one skill, generated from the IR (spec teach-compose-v2 R-17, D-24).

Harness mapping (rules §0): **Context** (what the teacher reads is derived from the IR that
will run, so the explanation can never "sound right but be wrong") + **Validation** (no free
model text reaches the skill card). Deterministic: the same element ⇒ the same words.

``explain(ir, element_id, samples)`` → ``TeachSkillLoopExplanation``
``{inputs: [{letter, name, columns}], rule_text, output: [columns]}``:

* ``inputs`` — the skills the element reads (by stable letter + name) and the columns of each
  input the element uses (the Rule IR / join / reconcile / projection columns that input
  carries — :func:`.validate.stream_columns`, the propagated column schema);
* ``rule_text`` — a sentence per Rule IR row step / join / reconcile / source / output /
  notification, from a closed template table. Expressions and conditions are worded by
  :mod:`.explain_copy` (``expr_text`` / ``cond_text``), the SAME copy the per-row reasons use,
  so the card and the test table never phrase a rule two ways;
* ``output`` — the output columns of the propagated column schema (``[]`` when not knowable
  without running, e.g. a reconcile — the skill test shows them).

:func:`skill_name` = the element's ``name`` or the platform default name of its kind (D-21).
Pure: no model, no gateway, no I/O.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from .compile_dag import output_projection
from .enums import SKILL_SECTIONS, SkillKind
from .explain_copy import cond_text, expr_text, value
from .validate import expr_columns, stream_columns

#: Platform default name of a skill without ``name`` (D-21), by :class:`.enums.SkillKind`.
DEFAULT_NAMES: dict[str, str] = {
    SkillKind.SOURCE.value: "Đọc dữ liệu", SkillKind.CLEAN.value: "Làm sạch dữ liệu",
    SkillKind.MERGE_CONCAT.value: "Gộp bảng", SkillKind.JOIN.value: "Ghép bảng",
    SkillKind.AGGREGATE.value: "Tổng hợp", SkillKind.RECONCILE.value: "Đối soát",
    SkillKind.OUTPUT.value: "Xuất báo cáo", SkillKind.NOTIFICATION.value: "Gửi thông báo",
}
_SECTION_KIND = {"sources": SkillKind.SOURCE.value, "outputs": SkillKind.OUTPUT.value,
                 "notifications": SkillKind.NOTIFICATION.value}
_AGG_FN = {"sum": "tổng", "count": "số dòng", "mean": "trung bình", "min": "nhỏ nhất",
           "max": "lớn nhất", "nunique": "số giá trị khác nhau", "first": "giá trị đầu",
           "last": "giá trị cuối"}
_JOIN_HOW = {"inner": "chỉ giữ các dòng khớp ở cả hai bên",
             "left": "giữ mọi dòng của bảng đầu", "right": "giữ mọi dòng của bảng sau",
             "outer": "giữ mọi dòng của cả hai bên"}
_ACQUIRE = {"upload": "file tải lên", "device_recording": "bước làm trên máy đã ghi lại",
            "mcp": "kết nối hệ thống", "api": "kết nối API"}


def _q(column: Any) -> str:
    return f"«{column}»"


def _cols(columns: Sequence[Any]) -> str:
    return ", ".join(_q(c) for c in columns)


def skill_kind(section: str, el: Mapping[str, Any]) -> str:
    """``TeachSkillLoopSkillKind`` of an element of ``section``."""
    return str(el.get("kind")) if section == "steps" else _SECTION_KIND[section]


def skill_name(section: str, el: Mapping[str, Any]) -> str:
    """The IR ``name``, else the platform default name of the kind (never empty)."""
    name = el.get("name")
    return name.strip() if isinstance(name, str) and name.strip() \
        else DEFAULT_NAMES[skill_kind(section, el)]


# ── Rule IR → sentences ──────────────────────────────────────────────────────────────

def _row_step(rs: Mapping[str, Any]) -> str:
    if "keep_rows" in rs:
        return f"Giữ các dòng có {cond_text(rs['keep_rows'])}"
    if "drop_rows" in rs:
        return f"Bỏ các dòng có {cond_text(rs['drop_rows'])}"
    if "select_columns" in rs:
        return f"Chỉ giữ các cột {_cols(rs['select_columns'])} (theo thứ tự này)"
    if "rename" in rs:
        return "Đổi tên " + ", ".join(f"cột {_q(p['from'])} thành {_q(p['to'])}"
                                      for p in rs["rename"])
    if "derive" in rs:
        return f"Tính cột {_q(rs['derive']['as'])} = {expr_text(rs['derive']['expr'])}"
    if "normalize" in rs:
        n = rs["normalize"]
        into = f" vào cột {_q(n['as'])}" if n.get("as") else ""
        return f"Chuẩn hoá cột {_q(n['column'])} theo cách «{n['normalizer']}»{into}"
    if "dedupe" in rs:
        d = rs["dedupe"]
        by = f"trùng {_cols(d['keys'])}" if d.get("keys") else "trùng nhau ở mọi cột"
        keep = "dòng cuối" if d.get("keep") == "last" else "dòng đầu"
        return f"Bỏ các dòng {by}, giữ {keep}"
    agg = rs["aggregate"]
    group = f"Gộp theo {_cols(agg['group_by'])}" if agg.get("group_by") \
        else "Gộp toàn bộ thành một dòng"
    measures = ", ".join(f"{_AGG_FN.get(m['fn'], m['fn'])} của {_q(m['col'])} thành "
                         f"{_q(m['as'])}" for m in agg.get("measures") or [])
    return f"{group}: {measures}"


def rule_sentences(rule: Mapping[str, Any] | None) -> list[str]:
    """One sentence per Rule IR row step, in order."""
    return [_row_step(rs) for rs in (rule or {}).get("steps") or [] if isinstance(rs, Mapping)]


def _rule_columns(rule: Mapping[str, Any] | None) -> list[str]:
    """Input columns a Rule IR reads (operands, keys, sources of rename/normalize)."""
    out: list[str] = []
    for rs in (rule or {}).get("steps") or []:
        if not isinstance(rs, Mapping):
            continue
        out += list(expr_columns(rs))
        out += [str(p["from"]) for p in rs.get("rename") or []]
        if "normalize" in rs:
            out.append(str(rs["normalize"]["column"]))
        if "dedupe" in rs:
            out += [str(k) for k in rs["dedupe"].get("keys") or []]
        if "aggregate" in rs:
            agg = rs["aggregate"]
            out += [str(c) for c in agg.get("group_by") or []]
            out += [str(m["col"]) for m in agg.get("measures") or []]
        if "select_columns" in rs:
            out += [str(c) for c in rs["select_columns"]]
    return list(dict.fromkeys(out))


# ── element sentences ────────────────────────────────────────────────────────────────

def _step_text(el: Mapping[str, Any], names: Sequence[str]) -> list[str]:
    kind, ins = str(el.get("kind")), ", ".join(names) or "dữ liệu phía trước"
    out: list[str] = []
    if kind == "join" and el.get("join"):
        j = el["join"]
        pairs = ", ".join(f"{_q(a)} = {_q(b)}" if a != b else _q(a)
                          for a, b in zip(j.get("left_on") or [], j.get("right_on") or []))
        out.append(f"Ghép {ins} theo {pairs}, {_JOIN_HOW.get(str(j.get('how')), j.get('how'))}")
    elif kind == "merge_concat":
        out.append(f"Nối các bảng {ins} thành một bảng")
    elif kind == "reconcile" and el.get("reconcile"):
        r = el["reconcile"]
        tol = r.get("tolerance")
        diff = f" (lệch quá {value(tol)} mới tính là lệch)" if tol else ""
        out.append(f"Đối soát {ins} theo {_cols(r.get('keys') or [])}, so sánh "
                   f"{_cols(r.get('compare_fields') or [])}{diff}")
    return out + rule_sentences(el.get("rule"))


def _used(section: str, el: Mapping[str, Any]) -> list[str]:
    if section == "outputs":
        return [str(c) for c in el.get("columns") or []]
    spec = el.get("join") or {}
    rec = el.get("reconcile") or {}
    return list(dict.fromkeys([*map(str, spec.get("left_on") or []),
                               *map(str, spec.get("right_on") or []),
                               *map(str, rec.get("keys") or []),
                               *map(str, rec.get("compare_fields") or []),
                               *_rule_columns(el.get("rule"))]))


def _deps(section: str, el: Mapping[str, Any]) -> list[str]:
    if section == "steps":
        return [str(i) for i in el.get("inputs") or [] if i]
    ref = el.get("input") if section == "outputs" else (
        el.get("after") if section == "notifications" else None)
    return [str(ref)] if ref else []


def explain(ir: Mapping[str, Any], element_id: str,
            samples: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The ``TeachSkillLoopExplanation`` of skill ``element_id`` (``ir`` read as 2.1, letters
    present). ``KeyError`` for an id that is not a skill (caller bug, fail loud)."""
    skills = {el["id"]: (section, el) for section in SKILL_SECTIONS
              for el in ir.get(section) or []
              if isinstance(el, Mapping) and isinstance(el.get("id"), str)}
    section, el = skills[element_id]
    columns = stream_columns(ir, samples)
    deps = [d for d in _deps(section, el) if d in skills]
    used = _used(section, el)
    inputs = []
    for dep in deps:
        have = columns.get(dep) or []
        inputs.append({"letter": str(skills[dep][1].get("letter") or ""),
                       "name": skill_name(*skills[dep]),
                       "columns": [c for c in used if c in have] if have else list(used)})
    names = [f"{i['letter']} «{i['name']}»" for i in inputs]
    if section == "sources":
        where = el.get("sample_file") or _ACQUIRE.get(str(el.get("acquire")), "nguồn dữ liệu")
        sentences = [f"Đọc dữ liệu từ {_q(where)}"]
        output = list(columns.get(element_id) or el.get("columns") or [])
    elif section == "outputs":
        have = columns.get(deps[0]) if deps else None
        output = output_projection(el.get("columns"), have) if el.get("columns") \
            else list(have or [])
        sentences = [f"Xuất báo cáo {_q(skill_name(section, el))} dạng "
                     f"{str(el.get('format') or '').upper()} từ {', '.join(names) or 'kết quả'}"
                     + (f", gồm các cột {_cols(output)}" if output else "")]
    elif section == "notifications":
        who = ", ".join(str(r) for r in el.get("recipients") or []) or "người nhận theo chính sách"
        after = f" sau {names[0]}" if names else " khi quy trình xong"
        sentences, output = [f"Gửi thông báo qua {el.get('channel')} tới {who}{after}"], []
    else:
        sentences = _step_text(el, names)
        output = list(columns.get(element_id) or [])
    return {"inputs": inputs, "rule_text": ". ".join(sentences) + "." if sentences else "",
            "output": output}


__all__ = ["DEFAULT_NAMES", "explain", "rule_sentences", "skill_kind", "skill_name"]
