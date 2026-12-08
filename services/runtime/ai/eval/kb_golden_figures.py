"""R-8 check 8 of the KB golden scorer — which figures of a reply trace to nothing.

Split out of :mod:`.kb_golden_score` (at its 500-LOC budget, rules §6.2) when the
check learned the two-part answer shape (#2863). Judged by the PRODUCTION claim
layer only — :mod:`..kb_number_grounding` says what a figure is,
:func:`..kb_number_operands.calc_verdict` whether a computed total is proven — so
the scorer and the gate cannot disagree on either.

**Two parts, two rules (ADR-0074 §Decision 6).** A reply is the verified prose
(part 1) and, optionally, the code-built calculation block (part 2): the fixed
:data:`~..kb_number_grounding.CALC_BLOCK_HEADER` and its ``•`` lines, up to the
first blank line (what follows — a gap line, the closer — is prose again).

* Prose: every figure must trace to a cited passage — the whole passage when the
  golden ships its corpus (:mod:`.kb_golden_passages`, the unit the product verifier
  grounds on), else the saved snippet window (#2869).
* Block: a figure traces to a snippet OR to a run of ``done.calc_runs`` (the
  proven ``kb_calc`` runs the server shipped) that RE-PROVES here — the same
  :func:`calc_verdict` over the snippets of the turn's citations and the question
  the employee asked (plus its recorded rewrite). Only that run's total and its
  used operand values are admitted.

Fail-closed: no ``calc_runs``, a total that does not recompute, an operand span
not in its cited snippet (a snippet is a window, LESS than the chunk the server
had) or a ``lookup`` operand (its row is not on the wire) ⇒ the block's figures
stay fabricated. A false "fabricated" is visible; a false pass is not.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from services.runtime.ai import kb_calc_expr as expr_mod
from services.runtime.ai import kb_number_grounding as grounding
from services.runtime.ai import kb_number_operands as operands_mod


def split_reply(reply: str) -> tuple[str, str]:
    """``(prose, block)``: the block is the header up to the first blank line."""
    head, sep, tail = str(reply or "").partition(grounding.CALC_BLOCK_HEADER)
    if not sep:
        return head, ""
    block, _blank, after = tail.partition("\n\n")
    return "\n\n".join(p for p in (head, after) if p), sep + block


def cited_text(cite: Mapping[str, Any]) -> str:
    """What a citation grounds: its full ``passage`` when the scorer resolved one
    (:mod:`.kb_golden_passages`), else the ``snippet`` window the run saved."""
    return str(cite.get("passage") or cite.get("snippet") or "")


def proven_tokens(calc_runs: Any, citations: list[dict[str, Any]] | None,
                  question: str) -> set[str]:
    """Claim tokens of the ``calc_runs`` that re-prove against this turn's record."""
    evidence = {int(c["chunk_id"]): cited_text(c)
                for c in citations or [] if isinstance(c, dict)
                and isinstance(c.get("chunk_id"), int)}
    tokens: set[str] = set()
    for run in calc_runs if isinstance(calc_runs, list) else ():
        if not isinstance(run, Mapping):
            continue
        arguments = {"expr": run.get("expr"), "operands": run.get("operands")}
        if operands_mod.calc_verdict(arguments, run.get("total"), evidence=evidence,
                                     question=question, lookups=()) != "":
            continue
        _total, _formula, used = expr_mod.evaluate(run.get("expr"), run.get("operands"))
        values = [run.get("total"), *(run["operands"][n].get("value") for n in used)]
        tokens |= {t for t in (grounding.number_token(v) for v in values) if t}
    return tokens


def figure_check(reply: str, citations: list[dict[str, Any]] | None,
                 calc_runs: Any = (), *, question: str = "",
                 ) -> tuple[tuple[str, ...], int]:
    """``(figures tracing to no source, figures stated)`` for one answered turn.

    ``calc_runs`` is ``done.calc_runs``; ``question`` the text the employee asked
    (and the recorded rewrite), where a ``question`` operand's span must occur.
    """
    source = " \n ".join(cited_text(c) for c in citations or [] if isinstance(c, dict))
    stated = grounding.claim_set(grounding.strip_list_ordinals(reply))
    prose, block = split_reply(reply)
    bad = set(grounding.ungrounded_numbers(prose, source))
    if block:
        bad |= set(grounding.ungrounded_numbers(block, source)) - proven_tokens(
            calc_runs, citations, question)
    return tuple(sorted(bad)), len(stated)


__all__ = ["cited_text", "figure_check", "proven_tokens", "split_reply"]
