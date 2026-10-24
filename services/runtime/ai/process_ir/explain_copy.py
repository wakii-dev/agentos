"""Platform copy of the per-row reasons of a skill test (spec teach-compose-v2 R-19, D-23).

Harness mapping (rules §0): **Context** — what the teacher reads under the before/after
table. :mod:`.explain` derives every reason (a code + the real operand values read from the
executor frames); this module is the ONLY place that turns a ``(code, values)`` pair into a
Vietnamese sentence (platform copy, like ``assemble._QUESTION_TEXT``, AD-T5-7). Nothing
here is model text and nothing here goes into a prompt (R-27).

* Numbers use the vi-VN format (``.`` thousands, ``,`` decimals): ``1500`` → ``1.500``.
* A currency suffix (``đ``) is written only when the teacher's own evidence quote states
  that amount with a currency unit (the amount grammar of ``business_checks``, AD-T5-5) —
  the currency is never guessed.
* Dates read ``dd/MM/yyyy`` (``HH:mm`` added when the time is not midnight).

Every code :mod:`.explain` emits has a template here (asserted by a test). Pure, no I/O.
"""
from __future__ import annotations

import datetime as _dt
import math
from typing import Any, Callable, Iterable, Mapping

import pandas as pd

from .business_checks import _AMOUNT_RE, _SCALE, _number
from .validate import nfc

#: Units of the amount grammar that name a currency (``k`` / ``triệu`` alone are only a
#: magnitude — "500k" may be pieces — so they never earn a suffix on their own).
_CURRENCY_UNITS = frozenset({"đ", "đồng", "vnđ", "vnd"})
CURRENCY_SUFFIX = "đ"
_EMPTY = "(trống)"
_MAX_DECIMALS = 4

_CMP_TEXT = {"eq": ("=", "≠"), "ne": ("≠", "="), "gt": (">", "≤"), "ge": ("≥", "<"),
             "lt": ("<", "≥"), "le": ("≤", ">"), "contains": ("có chứa", "không chứa"),
             "in": ("thuộc", "không thuộc")}
_ARITH_TEXT = {"add": "+", "sub": "−", "mul": "×", "div": "÷"}


# ── values ────────────────────────────────────────────────────────────────────────────
def cell(v: Any) -> Any:
    """One frame cell as a ``TeachSkillLoopCell`` (JSON-safe): NaN/NaT → None, numpy →
    Python, a date → ISO (``2026-10-22``; with the time when it is not midnight)."""
    if isinstance(v, (list, tuple)):
        return [cell(x) for x in v]
    if v is None or (pd.api.types.is_scalar(v) and pd.isna(v)):
        return None
    if isinstance(v, pd.Timestamp):
        v = v.to_pydatetime()
    elif hasattr(v, "item") and not isinstance(v, (str, bytes)):
        v = v.item()
    if isinstance(v, _dt.datetime):
        return v.date().isoformat() if v.time() == _dt.time() else v.isoformat()
    if isinstance(v, _dt.date):
        return v.isoformat()
    return v if isinstance(v, (bool, int, float, str)) else str(v)


def number(value: float | int, unit: str | None = None) -> str:
    """vi-VN number text: ``1500`` → ``1.500``, ``1500.5`` → ``1.500,5``."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, int):
        body = f"{abs(value):,}".replace(",", ".")
    else:
        whole, _, frac = f"{abs(value):,.{_MAX_DECIMALS}f}".partition(".")
        frac = frac.rstrip("0")
        body = whole.replace(",", ".") + (f",{frac}" if frac else "")
    text = ("-" if value < 0 else "") + body
    return f"{text}{unit}" if unit else text


def value(v: Any, unit: str | None = None) -> str:
    """One operand / cell value as the teacher reads it."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return _EMPTY
    if isinstance(v, bool):
        return "đúng" if v else "sai"
    if isinstance(v, (int, float)):
        return number(v, unit)
    if isinstance(v, (_dt.datetime, _dt.date)):
        return _date(v)
    if isinstance(v, list):
        return ", ".join(value(x, unit) for x in v) or _EMPTY
    text = str(v)
    parsed = _iso_date(text)
    return _date(parsed) if parsed is not None else (text if text.strip() else _EMPTY)


def _iso_date(text: str) -> _dt.datetime | None:
    if len(text) < 10 or text[4:5] != "-" or text[7:8] != "-":
        return None
    try:
        return _dt.datetime.fromisoformat(text)
    except ValueError:
        return None


def _date(d: _dt.date) -> str:
    out = f"{d.day:02d}/{d.month:02d}/{d.year:04d}"
    if isinstance(d, _dt.datetime) and (d.hour or d.minute):
        out += f" {d.hour:02d}:{d.minute:02d}"
    return out


def currency_amounts(quotes: Iterable[Any]) -> frozenset[float]:
    """The amounts the teacher's evidence quotes state WITH a currency unit."""
    found: set[float] = set()
    for q in quotes:
        for m in _AMOUNT_RE.finditer(nfc(q)):
            if m.group("unit").lower() in _CURRENCY_UNITS:
                found.add(_number(m.group("num")) * _SCALE.get(m.group("unit").lower(), 1.0))
    return frozenset(found)


# ── Rule IR expressions as text ───────────────────────────────────────────────────────
def expr_text(e: Mapping[str, Any], cells: Mapping[str, Any] | None = None) -> str:
    """A Rule IR expression in words; ``cells`` (column → value) puts the row's values in
    place of the column names (``max(215 − 208, 0)``)."""
    return _expr(e, cells, top=True)


def _expr(e: Mapping[str, Any], cells: Mapping[str, Any] | None, *, top: bool = False) -> str:
    if "col" in e:
        name = str(e["col"])
        return value(cells.get(name)) if cells is not None else name
    if "lit" in e:
        return value(e["lit"])
    if "run_date" in e:
        return "ngày chạy"
    if "date_add" in e:
        days = int(e["date_add"]["days"])
        sign = "+" if days >= 0 else "−"
        return f"{_expr(e['date_add']['x'], cells)} {sign} {abs(days)} ngày"
    if "op" in e:
        body = f" {_ARITH_TEXT[e['op']]} ".join(_expr(a, cells) for a in e["args"])
        return body if top else f"({body})"
    if "fn" in e:
        return f"{e['fn']}({', '.join(_expr(a, cells, top=True) for a in e['args'])})"
    if "if" in e:
        return (f"(nếu {cond_text(e['if'], cells)} thì {_expr(e['then'], cells, top=True)} "
                f"không thì {_expr(e['else'], cells, top=True)})")
    return "?"


def cond_text(c: Mapping[str, Any], cells: Mapping[str, Any] | None = None) -> str:
    if "and" in c or "or" in c:
        key = "and" if "and" in c else "or"
        joiner = " và " if key == "and" else " hoặc "
        return "(" + joiner.join(cond_text(x, cells) for x in c[key]) + ")"
    if "not" in c:
        return f"không phải {cond_text(c['not'], cells)}"
    if "test" in c:
        return f"{_expr(c['arg'], cells)} {'trống' if c['test'] == 'is_empty' else 'có giá trị'}"
    return f"{_expr(c['left'], cells)} {_CMP_TEXT[c['cmp']][0]} {_expr(c['right'], cells)}"


def operand_label(e: Mapping[str, Any]) -> str | None:
    """How an operand is named in a reason: the column, the expression, or nothing for a
    plain literal (its value says it all)."""
    if "lit" in e:
        return None
    return str(e["col"]) if "col" in e else expr_text(e)


# ── reasons ───────────────────────────────────────────────────────────────────────────
def _side(name: Any, v: Any, unit: str | None) -> str:
    return f"{name} = {value(v, unit)}" if name else value(v, unit)


def _outcome(vals: Mapping[str, Any]) -> str:
    return f"dòng {vals['row']} {'được giữ' if vals['kept'] else 'bị loại'} vì"


def _keys(vals: Mapping[str, Any]) -> str:
    return ", ".join(f"{k} = {value(v)}" for k, v in zip(vals["keys"], vals["key"])) \
        or "toàn bộ cột"


def _filter_cmp(v: Mapping[str, Any]) -> str:
    unit = v.get("unit")
    if v["op"] in ("eq", "ne") and v["left_name"] and not v["right_name"]:  # "Loại là X"
        equal = bool(v["holds"]) == (v["op"] == "eq")
        tail = "" if equal else f", khác {value(v['right'], unit)}"
        return f"{_outcome(v)} {v['left_name']} là {value(v['left'], unit)}{tail}"
    op = _CMP_TEXT[str(v["op"])][0 if v["holds"] else 1]
    return (f"{_outcome(v)} {_side(v['left_name'], v['left'], v.get('unit'))} {op} "
            f"{_side(v['right_name'], v['right'], v.get('unit'))}")


def _filter_test(v: Mapping[str, Any]) -> str:
    empty = (v["test"] == "is_empty") == bool(v["holds"])
    state = "trống" if empty else f"có giá trị {value(v['arg'])}"
    return f"{_outcome(v)} {v['arg_name'] or value(v['arg'])} {state}"


def _derived(v: Mapping[str, Any]) -> str:
    formula = v.get("formula")
    result = value(v["result"])
    if formula and formula != result:
        return f"{v['field']} = {formula} = {result}"
    return f"{v['field']} = {result}"


def _reconcile_diff(v: Mapping[str, Any]) -> str:
    unit = v.get("unit")
    if v.get("diff") is None:
        return f"{v['field']} khác nhau: {value(v['left'])} ≠ {value(v['right'])}"
    return (f"{v['field']} lệch: {value(v['left'], unit)} ≠ {value(v['right'], unit)} "
            f"(chênh {value(v['diff'], unit)} > dung sai {value(v['tolerance'], unit)})")


_TEXT: dict[str, Callable[[Mapping[str, Any]], str]] = {
    "filter_cmp": _filter_cmp,
    "filter_test": _filter_test,
    "derived": _derived,
    "renamed": lambda v: "đổi tên cột " + ", ".join(
        f"{a} → {b}" for a, b in zip(v["from"], v["to"])),
    "normalized": lambda v: (f"{v['column']} chuẩn hoá: {value(v['before'])} → "
                             f"{value(v['after'])}"),
    "unchanged": lambda v: f"{v['column']} giữ nguyên {value(v['value'])}",
    "columns_selected": lambda v: ("giữ các cột " + ", ".join(v["columns"])
                                   + (f"; bỏ cột {', '.join(v['dropped'])}"
                                      if v["dropped"] else "")),
    "dedupe_unique": lambda v: f"dòng {v['row']} được giữ vì không trùng ({_keys(v)})",
    "dedupe_kept": lambda v: (f"dòng {v['row']} được giữ, các dòng "
                              f"{value(v['duplicates'])} trùng với nó ({_keys(v)})"),
    "duplicate_of": lambda v: (f"dòng {v['row']} bị loại vì trùng ({_keys(v)}) với dòng "
                               f"{v['kept_row']}"),
    "group": lambda v: (f"nhóm {_keys(v)} gồm dòng {value(v['rows'])}: " + ", ".join(
        f"{m} = {value(r)}" for m, r in zip(v["measures"], v["results"]))),
    "joined": lambda v: "ghép " + " với ".join(
        f"dòng {r} ({i})" for r, i in zip(v["rows"], v["inputs"])) + f" theo {_keys(v)}",
    "join_no_match": lambda v: (f"dòng {v['source_row']} ({v['side']}) không có dòng khớp "
                                f"để ghép ({_keys(v)})"),
    "concat_row": lambda v: f"dòng {v['source_row']} của {v['input']}",
    "reconcile_match": lambda v: (f"khớp theo {_keys(v)} (dòng {v['left_row']} bên trái ↔ "
                                  f"dòng {v['right_row']} bên phải)"),
    "reconcile_diff": _reconcile_diff,
    "reconcile_only_left": lambda v: (f"chỉ có ở bên trái (dòng {v['source_row']}): "
                                      f"{_keys(v)}"),
    "reconcile_only_right": lambda v: (f"chỉ có ở bên phải (dòng {v['source_row']}): "
                                       f"{_keys(v)}"),
    "source_row": lambda v: f"dòng {v['row']} đọc từ file mẫu",
    "output_row": lambda v: f"dòng {v['row']} đưa vào báo cáo",
    "notify_owner": lambda v: f"người dạy (người chạy quy trình) luôn nhận tin qua {v['channel']}",
    "notify_recipient": lambda v: (f"{v['recipient']} được nêu trong lời dạy và chính sách "
                                   f"người nhận cho phép"),
}

#: The person teaching (= the run owner, always notified) in a notification test (D-21).
NOTIFY_OWNER = "(người dạy)"
#: Columns of a notification skill test: nothing is sent, the card lists who would get it.
NOTIFY_COLUMNS = ("Kênh", "Người nhận")
#: A reconcile status (``_match``, operations/reconcile.py) in the Portal's words (R-18) —
#: what a report column the person named for the status shows (AD-ORCH-3).
OUTCOME_WORDS: Mapping[str, str] = {"match": "khớp", "mismatch": "lệch",
                                    "missing_right": "thiếu bên phải",
                                    "missing_left": "thiếu bên trái"}

#: The reason-code vocabulary (``TeachSkillLoopRowReason.code``).
CODES: frozenset[str] = frozenset(_TEXT)


def reason_text(code: str, values: Mapping[str, Any]) -> str:
    """The sentence of one reason; an unknown code is a programming error (raises)."""
    return _TEXT[code](values)


def reason(code: str, values: Mapping[str, Any]) -> dict[str, Any]:
    """A ``TeachSkillLoopRowReason``: the code, its sentence, the operand values as cells."""
    vals = {k: cell(v) for k, v in values.items()}
    return {"code": code, "text": reason_text(code, vals), "values": vals}


def lead_in(rows: int) -> str:
    """The connective copy above the table ("Em thử trên 5 dòng mẫu: …")."""
    return f"Em thử trên {number(rows)} dòng mẫu:"


def truncated_note(shown: int, total: int) -> str:
    return f"Bảng chỉ hiện {number(shown)} trên {number(total)} dòng."


__all__ = ["CODES", "CURRENCY_SUFFIX", "NOTIFY_COLUMNS", "NOTIFY_OWNER", "OUTCOME_WORDS", "cell",
           "cond_text", "currency_amounts", "expr_text", "lead_in", "number", "operand_label", "reason", "reason_text", "truncated_note",
           "value"]
