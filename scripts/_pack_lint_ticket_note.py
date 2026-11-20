"""pack_lint ``ticket_note``: the check note a use case hands to WF-W1-02 is ticket text.

W1-02 appends the hand-off input ``ticket_note`` verbatim to the comment it writes on the
ticket for the project team (R-6, #2335). The support team asked that comment to carry the
problem, the data checked and the conclusion only — never the project's routing, instructions
to the support team, values read off an attached image or system names. The patterns are data:
``scripts/_pack_lint_ticket_note.json``.

The check follows every ``workflow_handoff`` step's ``handoff_inputs.ticket_note`` back
through the ``column_derive`` derivations (and their ``${step.rows_derived.*.col}`` inputs)
that build it, and scans the TEXT those expressions write — string literals, never column
or key names. A hit names the pack, the workflow, the hand-off step and the pattern.

Ratchet (code-health baseline style): today's violators are listed in
``scripts/.ticket-note-baseline.tsv``; a hit not listed there is a finding (new violation),
and a listed row with no hit any more is a finding too (remove it: the list only shrinks).
``python scripts/_pack_lint_ticket_note.py`` prints every current hit, listed or not.
Offline, deterministic, no use case in the code.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).resolve().parent
for _p in (str(SCRIPTS.parent), str(SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from _pack_lint_checks import Finding  # noqa: E402

BASELINE = SCRIPTS / ".ticket-note-baseline.tsv"
NOTE_INPUT = "ticket_note"
#: (label, pattern) — case-insensitive; what a project-team comment must not say.
#: ``[{"label", "pattern"}]`` — case-insensitive; what a project-team comment must not say.
#: DATA (``_pack_lint_ticket_note.json``), like ``_pack_lint_sensitive.json``: the code knows no
#: team, use case or system name.
FORBIDDEN: tuple[tuple[str, str], ...] = tuple(
    (str(r["label"]), str(r["pattern"]))
    for r in json.loads((SCRIPTS / "_pack_lint_ticket_note.json").read_text("utf-8"))["forbidden"])
_PATTERNS = tuple((label, re.compile(rx, re.IGNORECASE)) for label, rx in FORBIDDEN)
_REF = re.compile(r"\$\{([^}]*)\}")
_STEP_COL = re.compile(r"^\s*([A-Za-z0-9_]+)\.rows_derived\.(?:\*|\d+)\.([A-Za-z0-9_]+)")
_KEY = re.compile(r"(?:col\[|map_value\()\s*'[^']*'")
_LITERAL = re.compile(r"'((?:[^'\\]|\\.)*)'")
_COL = re.compile(r"col\[\s*'([^']+)'\s*\]|map_value\(\s*'([^']+)'\s*,\s*col")


def _texts_of_expr(expr: str) -> list[str]:
    """The text an expression writes: its string literals, minus column / key names."""
    return _LITERAL.findall(_KEY.sub("", expr))


def _template_text(value: str) -> str:
    """A template's literal text, ``${…}`` spans removed."""
    return _REF.sub(" ", value)


def _closure(steps: dict[str, dict], step_id: str, column: str, seen: set) -> list[str]:
    """Every literal the derivation ``step_id.column`` is built from (this step and, through
    its row inputs, the derivations of the steps it reads)."""
    if (step_id, column) in seen:
        return []
    seen.add((step_id, column))
    step = steps.get(step_id) or {}
    derivations = {d.get("as"): str(d.get("expr") or "")
                   for d in (step.get("params") or {}).get("derivations") or []
                   if isinstance(d, dict)}
    rows = (step.get("inputs") or {}).get("rows")
    row = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else {}
    out: list[str] = []
    pending = [column]
    done: set[str] = set()
    while pending:
        col = pending.pop()
        if col in done:
            continue
        done.add(col)
        if col in derivations:
            expr = derivations[col]
            out += _texts_of_expr(expr)
            pending += [a or b for a, b in _COL.findall(expr)]
        elif isinstance(row.get(col), str):
            out += _from_value(steps, row[col], seen)
    if isinstance(rows, str):  # a whole upstream table: the column may be derived there
        out += _from_value(steps, rows.replace("rows_derived}", f"rows_derived.*.{column}}}"),
                           seen)
    return out


def _from_value(steps: dict[str, dict], value: str, seen: set) -> list[str]:
    out = [_template_text(value)]
    for body in _REF.findall(value):
        for part in body.split("||"):
            match = _STEP_COL.match(part.strip().rstrip("?"))
            if match:
                out += _closure(steps, match.group(1), match.group(2), seen)
    return out


def note_hits(workflow: dict) -> list[tuple[str, str]]:
    """``[(hand-off step id, pattern label)]`` of every forbidden pattern a hand-off's
    ``ticket_note`` writes (sorted, unique)."""
    steps = {s.get("id"): s for s in (workflow.get("definition") or {}).get("steps") or []
             if isinstance(s, dict)}
    hits: set[tuple[str, str]] = set()
    for sid, step in steps.items():
        value = ((step.get("params") or {}).get("handoff_inputs") or {}).get(NOTE_INPUT)
        if not isinstance(value, str):
            continue
        text = "\n".join(_from_value(steps, value, set()))
        hits |= {(sid, label) for label, rx in _PATTERNS if rx.search(text)}
    return sorted(hits)


def load_baseline(path: Path = BASELINE) -> set[tuple[str, str, str, str]]:
    rows = set()
    for line in path.read_text("utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 4:
            raise ValueError(f"{path.name}: expected 4 tab-separated columns, got {line!r}")
        rows.add(tuple(parts))
    return rows


def pack_hits(pack: dict) -> set[tuple[str, str, str, str]]:
    pid = str(pack.get("pack_id") or "")
    return {(pid, str(w.get("id")), sid, label)
            for w in pack.get("workflows") or [] if isinstance(w, dict)
            for sid, label in note_hits(w)}


def check_ticket_notes(pack: dict, ctx: Any = None,
                       baseline: set[tuple[str, str, str, str]] | None = None) -> list[Finding]:
    """New hits (not in the baseline) and stale baseline rows of this pack."""
    listed = load_baseline() if baseline is None else baseline
    pid = str(pack.get("pack_id") or "")
    hits = pack_hits(pack)
    mine = {r for r in listed if r[0] == pid}
    out = [Finding("ticket_note", f"$.workflows[{wid}].{sid}",
                   f"ticket_note của hand-off ghi «{label}» — comment cho team dự án chỉ nêu vấn "
                   "đề, dữ liệu đã kiểm, kết luận (R-6, #2335)")
           for (_p, wid, sid, label) in sorted(hits - mine)]
    out += [Finding("ticket_note", f"$.workflows[{wid}].{sid}",
                    f"«{label}» không còn trong ticket_note — xoá dòng khỏi {BASELINE.name}")
            for (_p, wid, sid, label) in sorted(mine - hits)]
    return out


def main() -> int:
    packs = Path(__file__).resolve().parents[1] / "services/runtime/workforce_seed/packs"
    listed = load_baseline()
    for path in sorted(p for p in packs.glob("*.json") if not p.name.startswith("library-")):
        for row in sorted(pack_hits(json.loads(path.read_text("utf-8")))):
            print(("baseline " if row in listed else "NEW      ") + "\t".join(row))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
