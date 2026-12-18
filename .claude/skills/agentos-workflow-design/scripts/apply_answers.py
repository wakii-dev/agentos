#!/usr/bin/env python3
"""Answers pasted back from a design spec → the brief (spec agentos-process-design-skill R-11).

    apply_answers.py --brief brief.json --spec plan.html --answers pasted.txt   # or - (stdin)

Reads the ``AGENTOS-ANSWERS {json}`` line of the pasted text (any text around it is
ignored; the last such line wins), checks it was made for THIS brief (slug) and for
questions that spec asked (its embedded question data), and merges the answers into
``brief.answers`` (``{question id: text}``); an empty answer is ignored, a later answer
replaces an earlier one. The brief is rewritten in place. It does not change steps, inputs
or anything else: acting on an answer (e.g. adding a ``need`` step) stays the agent's job,
done in the brief before the page is updated. ``next`` in the answer says so: saving answers
is not a result the user can see, the updated plan page is.

The page is one file that changes, so a block may come from a tab opened before its last
update: an answer to a question answered earlier still counts, and ``warning`` says the
block is older than the page.

Stdlib only. Exit 0 · 4 no block, other slug, unknown question id, unreadable input.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _stdio  # noqa: E402,F401  (UTF-8 output on Windows)
from _plan_file import LOG_ID, read_log  # noqa: E402
from _spec_questions import DATA_ID, page_questions, parse  # noqa: E402


def apply(brief: dict, asked: list[dict], doc: dict) -> tuple[dict, list[str]]:
    """``(new brief, ids applied)``; raises ``ValueError`` on another slug / unknown ids."""
    if doc.get("slug") != brief.get("slug"):
        raise ValueError(f"answers are for {doc.get('slug')!r}, the brief is {brief.get('slug')!r}")
    known = {q["id"] for q in asked} | set(brief.get("answers") or {})
    given = {str(k): str(v).strip() for k, v in doc["answers"].items() if str(v).strip()}
    if unknown := sorted(set(given) - known):
        raise ValueError(f"the spec did not ask {unknown} (asked: {sorted(known)})")
    answers = {**(brief.get("answers") or {}), **given}
    return {**brief, "answers": answers}, sorted(given)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--brief", type=Path, required=True)
    ap.add_argument("--spec", type=Path, required=True, help="the spec the answers were for")
    ap.add_argument("--answers", required=True, help="file with the pasted text, or -")
    a = ap.parse_args(argv)
    try:
        text = sys.stdin.read() if a.answers == "-" else Path(a.answers).read_text(encoding="utf-8")
        brief = json.loads(a.brief.read_text(encoding="utf-8"))
        page = a.spec.read_text(encoding="utf-8")
        is_plan = LOG_ID in page
        # a plan page with nothing left to ask has no question data
        asked = [] if is_plan and f'id="{DATA_ID}"' not in page else page_questions(page)
        doc = parse(text)
        new, applied = apply(brief, asked, doc)
        now = len(read_log(a.spec, brief["slug"])) if is_plan else None
    except (OSError, ValueError) as exc:
        print(f"apply_answers: {exc}", file=sys.stderr)
        return 4
    a.brief.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    left = [q["id"] for q in asked if q["id"] not in new["answers"]]
    todo = (
        "act on the answers in the brief, then draft_pack.py, check_api.py and gen_plan.py "
        "(it updates the same plan.html); send that page in this same turn"
    )
    out = {"applied": applied, "still_open": left, "next": todo}
    if now and doc.get("round") != now:
        out["warning"] = (
            f"the answers come from update {doc.get('round')} of the page, which is now at "
            f"update {now}: check they still fit, and ask the user to reload the page"
        )
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
