"""pack_lint ``user_text``: what a person sees on an approval card or an evidence image.

Spec use-case-contract R-12 (#2361): the card an approver decides on and the image a
ticket keeps carry the problem, the data checked and the conclusion — never a run id, an API or
system name, a tool / field / step name or a zone name. The patterns are data:
``scripts/_pack_lint_user_text.json`` (``scope`` ``text`` = the literal text a step writes,
``ref`` = the body of a ``${…}`` reference, so ``${run_id}`` is caught before it prints).

Scanned, per workflow: an approval step's ``payload.title`` / ``summary`` / ``why``; a step's
``degrade_when_skipped`` reasons (the default and each case's); a ``table_evidence_image``
step's ``inputs.title`` / ``inputs.source_note``, ``params.info`` labels and literal values,
``params.column_map`` ``as`` and ``params.columns``. A template is
followed back through the ``column_derive`` derivations that build it with the helpers of
``_pack_lint_ticket_note`` (imported, one closure walker): a derivation's string literals count,
its column / key names do not.

Ratchet (same shape as the ticket-note one): today's hits are listed in
``scripts/.user-text-baseline.tsv`` (pack, workflow, step, pattern); a hit not listed is a
finding, and a listed row with no hit any more is a finding too — the list only shrinks.
``python scripts/_pack_lint_user_text.py`` prints every current hit, listed or not.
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
from _pack_lint_ticket_note import _REF, _from_value, load_baseline  # noqa: E402

BASELINE = SCRIPTS / ".user-text-baseline.tsv"
IMAGE_SKILL = "table_evidence_image"
#: ``(label, scope, compiled pattern)`` — DATA (``_pack_lint_user_text.json``): the code knows no
#: team, use case or system name.
_FORBIDDEN = tuple(
    (str(r["label"]), str(r["scope"]), re.compile(str(r["pattern"]), re.IGNORECASE))
    for r in json.loads((SCRIPTS / "_pack_lint_user_text.json").read_text("utf-8"))["forbidden"])


def _stop_reasons(step: dict) -> list[str]:
    """The stop reasons a run shows (``degrade_when_skipped`` — ``specs/text_render``): the
    default one and every case's (#2947: the chat answered «… (W1-02)» from one of them)."""
    degrade = step.get("degrade_when_skipped")
    if not isinstance(degrade, dict):
        return []
    reasons = [degrade.get("reason")] + [c.get("reason") for c in degrade.get("cases") or []
                                         if isinstance(c, dict)]
    return [r for r in reasons if isinstance(r, str)]


def _shown(step: dict) -> list[str]:
    """The template / literal strings of one step that a reader sees."""
    params = step.get("params") or {}
    out = _stop_reasons(step)
    if step.get("type") == "approval":
        payload = step.get("payload") or {}
        return out + [payload[k] for k in ("title", "summary", "why")
                      if isinstance(payload.get(k), str)]
    if (step.get("skill_ref") or {}).get("skill_id") != IMAGE_SKILL:
        return out
    inputs = step.get("inputs") or {}
    out += [inputs[k] for k in ("title", "source_note") if isinstance(inputs.get(k), str)]
    for line in params.get("info") or []:
        out += [line[k] for k in ("label", "value") if isinstance(line, dict)
                and isinstance(line.get(k), str)]
    out += [str(m["as"]) for m in params.get("column_map") or []
            if isinstance(m, dict) and m.get("as")]
    out += [c for c in params.get("columns") or [] if isinstance(c, str)]
    return out


def user_text_hits(workflow: dict) -> list[tuple[str, str]]:
    """``[(step id, pattern label)]`` of every forbidden pattern a reader would see (sorted,
    unique)."""
    steps = {s.get("id"): s for s in (workflow.get("definition") or {}).get("steps") or []
             if isinstance(s, dict)}
    hits: set[tuple[str, str]] = set()
    for sid, step in steps.items():
        for value in _shown(step):
            text = "\n".join(_from_value(steps, value, set()))
            refs = _REF.findall(value)
            hits |= {(sid, label) for label, scope, rx in _FORBIDDEN
                     if (scope == "text" and rx.search(text))
                     or (scope == "ref" and any(rx.search(r) for r in refs))}
    return sorted(hits)


def pack_hits(pack: dict) -> set[tuple[str, str, str, str]]:
    pid = str(pack.get("pack_id") or "")
    return {(pid, str(w.get("id")), sid, label)
            for w in pack.get("workflows") or [] if isinstance(w, dict)
            for sid, label in user_text_hits(w)}


def check_user_text(pack: dict, ctx: Any = None,
                    baseline: set[tuple[str, str, str, str]] | None = None) -> list[Finding]:
    """New hits (not in the baseline) and stale baseline rows of this pack."""
    listed = load_baseline(BASELINE) if baseline is None else baseline
    pid = str(pack.get("pack_id") or "")
    hits = pack_hits(pack)
    mine = {r for r in listed if r[0] == pid}
    out = [Finding("user_text", f"$.workflows[{wid}].{sid}",
                   f"chữ người dùng thấy ghi «{label}» — thẻ duyệt / ảnh bằng chứng chỉ nêu vấn đề, "
                   "dữ liệu đã kiểm, kết luận (R-12, #2361)")
           for (_p, wid, sid, label) in sorted(hits - mine)]
    out += [Finding("user_text", f"$.workflows[{wid}].{sid}",
                    f"«{label}» không còn trong chữ người dùng thấy — xoá dòng khỏi {BASELINE.name}")
            for (_p, wid, sid, label) in sorted(mine - hits)]
    return out


def main() -> int:
    packs = SCRIPTS.parent / "services/runtime/workforce_seed/packs"
    listed = load_baseline(BASELINE) if BASELINE.is_file() else set()
    for path in sorted(p for p in packs.glob("*.json") if not p.name.startswith("library-")):
        for row in sorted(pack_hits(json.loads(path.read_text("utf-8")))):
            print(("baseline " if row in listed else "NEW      ") + "\t".join(row))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
