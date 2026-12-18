"""Rule cases: what a changed formula must give, checked on the rows the test runs really made
(spec agentos-process-design-skill R-20, R-22, #3234).

A run can end with the right conclusion while one branch of a formula is wrong. So a design
that changes a rule carries ``brief.rule_cases``: ``when`` (column → value of a row) and
``then`` (column → value that row must have), in the outputs of ``step``. The user approves
them on the plan page; ``check_runs.py`` compares them with every row of the test runs.

Values compare strictly: ``null``, ``""`` and ``false`` are three different values (that
difference is often the rule); ``"<blank>"`` stands for null, missing or an empty text.
A result carries counts and column names only, never a row: rows may hold personal data.
Pure: data in, data or HTML out.
"""

from __future__ import annotations

import json
from typing import Any

from _spec_common import E

BLANK = "<blank>"
#: params keys that hold a rule (``column_derive`` formulas, ``row_rule_check`` conditions)
RULE_KEYS = ("expr", "conditions")
PASS, FAIL, NOT_SEEN = "pass", "fail", "not_seen"


def rows_of(value: Any) -> list[dict] | None:
    """The rows of one step output: a list of objects, or a saved table
    (``{"__kind__", "columns", "records"}``); ``None`` when it is not a table."""
    if isinstance(value, dict) and isinstance(value.get("records"), list):
        value = value["records"]
    if isinstance(value, list) and all(isinstance(r, dict) for r in value):
        return value
    return None


def step_rows(run: dict, step: str, output: str | None = None) -> list[dict] | None:
    """The rows step ``step`` made in this run: its output ``output``, else its longest table.
    ``None`` when the step did not run or has no table."""
    rows = [s for s in run.get("steps") or [] if s.get("step_id") == step]
    outputs = (rows[-1].get("outputs") if rows else None) or {}
    if not isinstance(outputs, dict):
        return None
    tables = {k: t for k, v in outputs.items() if (t := rows_of(v)) is not None}
    if output:
        return tables.get(output)
    return max(tables.values(), key=len) if tables else None


def same(actual: Any, wanted: Any) -> bool:
    if wanted == BLANK:
        return actual is None or (isinstance(actual, str) and not actual.strip())
    if isinstance(actual, bool) or isinstance(wanted, bool):  # True == 1 in Python
        return actual is wanted
    return actual == wanted


def check(cases: list[dict], runs: list[dict]) -> list[dict]:
    """One result per case over the rows of every run: ``pass`` (seen, all right), ``fail``
    (a wrong row, or a column the rows do not have), ``not_seen`` (no such row: NOT proof)."""
    out = []
    for c in cases:
        seen = wrong = 0
        absent: set[str] = set()
        for run in runs:
            rows = step_rows(run, c["step"], c.get("output")) or []
            if not rows:
                continue
            have = {k for r in rows for k in r}
            if lost := {*c["when"], *c["then"]} - have:
                absent |= lost
                continue
            for r in rows:
                if all(same(r.get(k), v) for k, v in c["when"].items()):
                    seen += 1
                    wrong += not all(same(r.get(k), v) for k, v in c["then"].items())
        if absent:
            status = FAIL
            why = f"kết quả bước {c['step']} không có cột {', '.join(sorted(absent))}"
        elif wrong:
            status, why = FAIL, f"{wrong}/{seen} dòng sai"
        elif seen:
            status, why = PASS, f"{seen} dòng đúng"
        else:
            status, why = NOT_SEEN, "dữ liệu chạy thử không có dòng nào như vậy"
        out.append({"id": c["id"], "status": status, "seen": seen, "wrong": wrong, "why": why})
    return out


def _rules(value: Any) -> list[str]:
    if isinstance(value, dict):
        own = [f"{k}={json.dumps(v, sort_keys=True)}" for k, v in value.items() if k in RULE_KEYS]
        return own + [x for k, v in value.items() if k not in RULE_KEYS for x in _rules(v)]
    if isinstance(value, list):
        return [x for v in value for x in _rules(v)]
    return []


def steps_to_ask(brief: dict, drafted: list[dict], repo: Any) -> list[str]:
    """Steps of the brief whose rules differ from the step they replace or copy, and that no
    rule case covers."""
    covered = {c["step"] for c in brief.get("rule_cases") or []}
    draft = {s["id"]: s for s in drafted}
    out = []
    for st in brief.get("steps") or []:
        if st["id"] in covered or st["id"] not in draft:
            continue
        before = (
            repo.step(st["copy_from"])
            if st.get("copy_from")
            else repo.step(f"{brief['wf_id']}.{st['id']}")
        ) or {}
        now = _rules(draft[st["id"]].get("params"))
        if now and sorted(now) != sorted(_rules(before.get("params"))):
            out.append(st["id"])
    return out


def _value(v: Any) -> str:
    if v == BLANK:
        return "trống"
    return "«»" if v == "" else json.dumps(v, ensure_ascii=False)


def _pairs(values: dict) -> str:
    return "<br>".join(f"<code>{E(k)}</code> = {E(_value(v))}" for k, v in values.items())


BADGE = {
    PASS: ("pass", "Đạt"),
    FAIL: ("missing", "Không đạt"),
    NOT_SEEN: ("", "Chưa gặp"),
    None: ("", "Chưa thử"),
}


def section(brief: dict, report: dict | None) -> str:
    """The «Luật cần đúng» section: each case in words, and what the test runs showed."""
    cases = brief.get("rule_cases") or []
    if not cases:
        return ""
    got = {r["id"]: r for r in (report or {}).get("rules") or []}
    rows = []
    for c in cases:
        r = got.get(c["id"]) or {}
        tone, label = BADGE[r.get("status")]
        rows.append(
            f"<tr><td><code>{E(c['id'])}</code> {E(c.get('note') or '')}</td>"
            f"<td>{_pairs(c['when'])}</td><td>{_pairs(c['then'])}</td>"
            f'<td><span class="badge {tone}">{label}</span> {E(r.get("why") or "")}</td></tr>'
        )
    return (
        '<section class="block" id="rules" aria-labelledby="h-rules">'
        '<h2 id="h-rules">Luật cần đúng</h2>'
        '<p class="sub">Dòng có giá trị ở cột «Khi» phải ra giá trị ở cột «Thì». '
        "«Chưa gặp» nghĩa là dữ liệu chạy thử không có dòng như vậy: luật đó chưa được "
        "chứng minh trên dữ liệu thật.</p>"
        '<div class="table-wrap"><table><tr><th>Ca</th><th>Khi</th><th>Thì</th>'
        f"<th>Chạy thử</th></tr>{''.join(rows)}</table></div></section>"
    )


__all__ = [
    "BLANK",
    "FAIL",
    "NOT_SEEN",
    "PASS",
    "check",
    "rows_of",
    "same",
    "section",
    "step_rows",
    "steps_to_ask",
]
