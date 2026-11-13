"""Instruction coverage of the extracted elements (spec teach-compose-v2 R-1, R-3, D-2;
handoff teach-compose-v2-x1 G-S1).

Harness mapping (rules §0): **Validation** + **Context**. The step list comes from ONE model
call; its recall on a multi-clause instruction varies with the prompt context (the same lane
text yielded three steps without the sample-file listing and one step with it). Nothing
compared the person's instruction with what was extracted, so a dropped clause was a silently
missing step. This module makes the gap measurable and deterministic:

* :func:`uncovered_clauses` — the instruction clauses (``validate.clause_spans`` of each
  turn's instruction part, the same text the model saw) that no element's evidence quote
  overlaps. Pasted data is never a clause (``turn_parts`` cuts it).
* :func:`answering` — of the supplemental steps, only those whose evidence lies in an
  uncovered clause (an answer that restates an already covered clause is a duplicate, and
  one without a located quote answers nothing that was asked);
* :func:`merge_in_order` — supplemental steps placed among the existing ones by the
  position of their evidence (the order the person said them).

Pure + deterministic, no LLM, no I/O. :mod:`.extract` asks one more step call for exactly
the uncovered clauses; anything the model still leaves out stays out (no invented step).
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from .validate import clause_spans, locate, turn_parts

#: A clause shorter than this many words names no work on its own ("Rồi", "sau đó").
MIN_CLAUSE_WORDS = 3


def _located(element: Mapping[str, Any], turns: Sequence[str]) -> list[tuple[int, int, int]]:
    """``(turn, start, end)`` of every evidence quote of ``element`` found in its turn."""
    out = []
    for ev in element.get("evidence") or []:
        if not isinstance(ev, Mapping):
            continue
        parts = turn_parts(turns, ev.get("turn"))
        span = locate(ev.get("quote"), parts[0]) if parts else None
        if span:
            out.append((int(ev["turn"]), span[0], span[1]))
    return out


def _overlaps(spans: Sequence[tuple[int, int, int]], turn: int, a: int, b: int) -> bool:
    return any(t == turn and s < b and a < e for t, s, e in spans)


def uncovered_clauses(turns: Sequence[str], elements: Sequence[Mapping[str, Any]]
                      ) -> list[tuple[int, int, int, str]]:
    """``(turn, start, end, clause text)`` of every instruction clause no element's evidence
    overlaps, in the order written."""
    spans = [s for el in elements if isinstance(el, Mapping) for s in _located(el, turns)]
    out: list[tuple[int, int, int, str]] = []
    for turn in range(len(turns)):
        parts = turn_parts(turns, turn)
        if not parts:
            continue
        for a, b in clause_spans(parts[0]):
            text = parts[0][a:b]
            if len(text.split()) < MIN_CLAUSE_WORDS:
                continue
            if not _overlaps(spans, turn, a, b):
                out.append((turn, a, b, text))
    return out


def answering(more: Sequence[dict[str, Any]], gaps: Sequence[tuple[int, int, int, str]],
              turns: Sequence[str]) -> list[dict[str, Any]]:
    """The supplemental steps whose located evidence overlaps an uncovered clause."""
    asked = [(t, a, b) for t, a, b, _ in gaps]
    return [step for step in more
            if any(_overlaps(asked, t, s, e) for t, s, e in _located(step, turns))]


def merge_in_order(steps: list[dict[str, Any]], more: list[dict[str, Any]],
                   turns: Sequence[str]) -> list[dict[str, Any]]:
    """``steps`` with ``more`` inserted by evidence position (module docstring)."""
    def key(step: Mapping[str, Any]) -> tuple[int, int] | None:
        found = _located(step, turns)
        return min((t, s) for t, s, _ in found) if found else None

    out = list(steps)
    for step in more:
        at = key(step)
        index = len(out)
        if at is not None:
            index = next((i for i, cur in enumerate(out)
                          if (k := key(cur)) is not None and k > at), len(out))
        out.insert(index, step)
    return out


__all__ = ["MIN_CLAUSE_WORDS", "answering", "merge_in_order", "uncovered_clauses"]
