#!/usr/bin/env python3
"""Answers pasted back from a design spec → the brief (spec agentos-process-design-skill R-11).

    apply_answers.py --brief brief.json --spec spec-r1.html --answers pasted.txt   # or - (stdin)

Reads the ``AGENTOS-ANSWERS {json}`` line of the pasted text (any text around it is
ignored; the last such line wins), checks it was made for THIS brief (slug) and for
questions that spec asked (its embedded question data), and merges the answers into
``brief.answers`` (``{question id: text}``); an empty answer is ignored, a later answer
replaces an earlier one. The brief is rewritten in place. It does not change steps, inputs
or anything else: acting on an answer (e.g. adding a ``need`` step) stays the agent's job,
done in the brief before the next round. ``next`` in the answer names that round: saving
answers is not a result the user can see, the new plan page is.

Stdlib only. Exit 0 · 4 no block, other slug, unknown question id, unreadable input.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _spec_questions import page_questions, parse  # noqa: E402


def apply(brief: dict, asked: list[dict], doc: dict) -> tuple[dict, list[str]]:
    """``(new brief, ids applied)``; raises ``ValueError`` on another slug / unknown ids."""
    if doc.get("slug") != brief.get("slug"):
        raise ValueError(f"answers are for {doc.get('slug')!r}, the brief is {brief.get('slug')!r}")
    known = {q["id"] for q in asked}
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
        asked = page_questions(a.spec.read_text(encoding="utf-8"))
        new, applied = apply(brief, asked, parse(text))
    except (OSError, ValueError) as exc:
        print(f"apply_answers: {exc}", file=sys.stderr)
        return 4
    a.brief.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    left = [q["id"] for q in asked if q["id"] not in new["answers"]]
    asked_in = parse(text).get("round")
    nth = asked_in + 1 if isinstance(asked_in, int) else "<N+1>"
    todo = (
        f"act on the answers in the brief, then draft_pack.py, check_api.py and gen_plan.py "
        f"--round {nth}; send that page in this same turn"
    )
    print(json.dumps({"applied": applied, "still_open": left, "next": todo}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
