"""Plain-Python table + skill helpers for build_cases_v3 (spec teach-compose-v2 T-17a, D-27).

Independent-author tool (rules §7.3): no pandas, no repo code. Every expected table is
computed here from the sample rows of ``cases_v2.json``, so each number can be redone by hand.
"""

from __future__ import annotations

from collections import OrderedDict

OWNER = "(người dạy)"  # the person teaching = implicit recipient of a notification
CHANNEL = "FPT Chat"
# Per-row reconcile outcome, worded as the Portal shows it (R-18).
OUTCOME = {
    "matched": "khớp",
    "mismatched": "lệch",
    "left_only": "thiếu bên phải",
    "right_only": "thiếu bên trái",
}
KINDS = {"source", "clean", "merge_concat", "join", "aggregate", "reconcile", "output",
         "notification"}
WHEN = {"rows_extra", "rows_missing", "values_wrong", "columns_wrong", "kind_wrong", "pending"}
COMPARE = {"ordered", "unordered", "key_outcome"}


# ── frames (rows = list[dict]) ───────────────────────────────────────────────


def frame(case: dict, i: int) -> tuple[list[str], list[dict]]:
    s = case["samples"][i]
    return list(s["columns"]), [dict(zip(s["columns"], r)) for r in s["rows"]]


def table(cols: list[str], rows: list[dict], compare: str = "ordered") -> dict:
    return {"columns": list(cols), "rows": [[d.get(c) for c in cols] for d in rows],
            "compare": compare}


def fold(v: object, strip_zeros: bool = False) -> str:
    """Key normaliser of the descriptions: drop every space, upper-case, optional lstrip '0'."""
    s = "".join(str(v).split()).upper()
    if strip_zeros:
        s = s.lstrip("0") or "0"
    return s


def remap(rows: list[dict], col: str, fn) -> list[dict]:
    return [{**d, col: fn(d[col])} for d in rows]


def rename(rows: list[dict], old: str, new: str) -> list[dict]:
    return [{(new if k == old else k): v for k, v in d.items()} for d in rows]


def dedupe_first(rows: list[dict], keys: list[str]) -> list[dict]:
    seen, out = set(), []
    for d in rows:
        k = tuple(d[c] for c in keys)
        if k not in seen:
            seen.add(k)
            out.append(d)
    return out


def group_sum(rows: list[dict], keys: list[str], sums: list[str]) -> list[dict]:
    """Group by ``keys`` in first-seen order and add up ``sums``."""
    acc: OrderedDict = OrderedDict()
    for d in rows:
        k = tuple(d[c] for c in keys)
        g = acc.setdefault(k, {**{c: d[c] for c in keys}, **{c: 0 for c in sums}})
        for c in sums:
            g[c] += d[c]
    return list(acc.values())


def reconcile(left, right, lkeys, rkeys, lval=None, rval=None, tol=0, kfn=lambda v: v):
    """One record per key: left order first, then right-only keys in right order.

    ``lval``/``rval`` read the compared amount of a row (None = key-only reconcile);
    a pair is matched when ``abs(lval - rval) <= tol``.
    """
    li = OrderedDict((tuple(kfn(d[k]) for k in lkeys), d) for d in left)
    ri = OrderedDict((tuple(kfn(d[k]) for k in rkeys), d) for d in right)
    assert len(li) == len(left) and len(ri) == len(right), "reconcile keys must be unique"
    recs = []
    for k, d in li.items():
        if k not in ri:
            recs.append({"key": k, "outcome": "left_only", "l": d, "r": None})
        elif lval is None or abs(lval(d) - rval(ri[k])) <= tol:
            recs.append({"key": k, "outcome": "matched", "l": d, "r": ri[k]})
        else:
            recs.append({"key": k, "outcome": "mismatched", "l": d, "r": ri[k]})
    recs += [{"key": k, "outcome": "right_only", "l": None, "r": d}
             for k, d in ri.items() if k not in li]
    return recs


def key_outcome(recs: list[dict]) -> dict:
    """Expected test table of a reconcile skill: normalised key ('A|B') + per-row outcome."""
    return {"columns": ["Khoá", "Kết quả"],
            "rows": [["|".join(r["key"]), OUTCOME[r["outcome"]]] for r in recs],
            "compare": "key_outcome"}


def recon_rows(recs, lkeys, rkeys, lcols=(), rcols=()) -> tuple[list[str], list[dict]]:
    """User-facing result of a reconcile: key under the LEFT names (taken from whichever
    side holds it, already normalised), the named amount columns, and ``Kết quả``."""
    cols = list(lkeys) + list(lcols) + list(rcols) + ["Kết quả"]
    rows = []
    for r in recs:
        d = dict(zip(lkeys, r["key"]))
        for c in lcols:
            d[c] = r["l"][c] if r["l"] else None
        for c in rcols:
            d[c] = r["r"][c] if r["r"] else None
        d["Kết quả"] = OUTCOME[r["outcome"]]
        rows.append(d)
    return cols, rows


def result(file: str, cols: list[str], rows: list[dict], keys: list[str]) -> dict:
    return {"file": file, "columns": list(cols), "rows": [[d.get(c) for c in cols] for d in rows],
            "keys": list(keys)}


# ── skills ───────────────────────────────────────────────────────────────────


def skill(ref, slot, kind, keywords, expected_output, fallback, **corrections) -> dict:
    for w in corrections:
        assert w in WHEN, w
    return {
        "ref": ref,
        "slot": slot,
        "match": {"kind": kind, "keywords": list(keywords)},
        "expected_output": expected_output,
        "corrections": [{"when": w, "text": t} for w, t in corrections.items()],
        "fallback": fallback,
    }


def source(ref, slot, case, i, keywords, say) -> dict:
    cols, rows = frame(case, i)
    f = case["samples"][i]["file"]
    return skill(
        ref, slot, "source", keywords, table(cols, rows), say,
        rows_missing=f"Đọc nguyên file mẫu {f}, không bỏ dòng nào.",
        rows_extra=f"Chỉ đọc file mẫu {f}, không thêm dòng nào.",
        columns_wrong=f"Dùng đúng file {f}, giữ đủ các cột như trong file.",
    )


def union(ref, slot, case, i, keywords, say) -> dict:
    cols, rows = frame(case, i)
    keep = "Bước gộp chỉ nối các file cùng mẫu lại với nhau, giữ nguyên mọi dòng, chưa lọc gì."
    return skill(
        ref, slot, "merge_concat", keywords, table(cols, rows), say,
        rows_missing=keep, rows_extra=keep,
        kind_wrong="Bước này là gộp nối tiếp các file cùng mẫu, không ghép theo khoá.",
    )


def output(ref, res, keywords, say) -> dict:
    exp = {"columns": res["columns"], "rows": res["rows"], "compare": "unordered"}
    same = "Báo cáo lấy đúng kết quả của bước ngay trước, không lọc hay cộng thêm."
    return skill(ref, "out", "output", keywords, exp, say,
                 columns_wrong=say, rows_missing=same, rows_extra=same)


def notify(ref, extras=(), keywords=("FPT Chat", "nhắn", "thông báo")) -> dict:
    exp = {"columns": ["Kênh", "Người nhận"],
           "rows": [[CHANNEL, OWNER]] + [[CHANNEL, e] for e in extras],
           "compare": "unordered"}
    who = "cho em" + "".join(f" và cho {e}" for e in extras)
    say = f"Nhắn tóm tắt kết quả qua FPT Chat {who}."
    return skill(ref, "send", "notification", keywords, exp, say,
                 values_wrong=say, rows_missing=say, rows_extra=f"Chỉ nhắn {who}, không gửi ai khác.")


def case_v3(skills, wiring, wiring_edges, res, exam_fallback) -> dict:
    add_missing = [
        {"ref": s["ref"], "kind": _first(s["match"]["kind"]), "text": "Còn thiếu bước: " + s["fallback"]}
        for s in skills
    ]
    return {
        "expected_result": res,
        "skills": skills,
        "add_missing": add_missing,
        "wiring": wiring,
        "wiring_edges": wiring_edges,
        "exam_fallback": exam_fallback,
        "budget": {"k": len(skills)},
    }


def _first(kind):
    return kind[0] if isinstance(kind, list) else kind
