"""How the LEXICAL leg orders its candidates: cover density per unit length (R-8).

Split out of :mod:`lexical_leg` (which owns *which* chunks qualify) because this is a
separate question — *in what order* — and ``lexical_leg`` sits at its size budget.

**The defect** (spec ``kb-learning-loop`` R-8, RCA 2026-10-29 group B). The leg
ordered by ``ts_rank_cd(tsv, query)`` with the default normalization ``0``, which
"ignores the document length" (PostgreSQL 16 docs, §12.3.3). Cover density SUMS over
covers, so a chunk scores roughly in proportion to how many times the question's
syllables occur in it. On the CI corpus the flowchart/table chunks of four documents
— hundreds of repeated syllables ("ngày", "giai đoạn") each — ranked lexical 1–3 for
84 of 114 unanswered questions and took rank 1 overall for 13 of them as the lexical
leg's champion (``_hybrid_fuse._with_leg_champions``); 68 % of top-5 slots carried no
lexical rank of their own, so retrieval was effectively vector-only.

**Why density with a floor.** Measured on the retrieval benchmark, dev and held-out
splits (numbers in ``docs/_handoff/kb-learning-loop-stage-2-retrieval.md``); the
PostgreSQL bits are those of §12.3.3:

* bit ``0`` (raw, before R-8): dev recall 93/124, held-out 42/68;
* bit ``1`` (÷ 1 + log length): 96 and 45 — the score grows linearly with length, the
  damping only logarithmically, so the dense long chunk still wins;
* a pivot at the chunk budget (÷ length/1200 only above 1200 chars): 93 and 44 — the
  magnets are not only the over-budget tables, dense mid-size prose wins too;
* bit ``2`` (÷ length): 106 and 51 — but it REWARDS BREVITY: a document's one-line
  preamble ("Quyết định số … về chế độ nghỉ phép năm.") then heads the leg for a
  question in its title words (``test_kb_ingest_retrieve`` caught it), as did 1–2
  line passages of other documents on the bench;
* the same density with a FLOOR — divide by ``max(floor, length)``, so nothing is
  credited for being shorter than the floor. With every R-8 fix in place, graded
  turns · recall · leaks over both splits: floor 1 = 153 · 157 · 54, **100 = 156 ·
  158 · 52**, 150 = 157 · 152 · 50. 100 keeps the best recall and removes the
  preamble advantage (preambles run ~50–90 characters).

PostgreSQL has no floor bit, so this is written as ``ts_rank_cd(…, 0)`` divided in SQL
(the bit-``2`` transformation, by characters of ``kb_chunk.text`` instead of words).

Density is also what makes FUSION safe: fusion is rank-based (RRF + one guaranteed
slot per leg champion), so once a long chunk no longer heads the lexical leg it no
longer takes the champion's slot either — no second rule is needed in
:mod:`_hybrid_fuse`. Module constant, not config: it changes retrieval semantics.
"""
from __future__ import annotations

#: Characters below which a chunk is NOT credited for being short: the divisor is
#: ``max(LENGTH_FLOOR_CHARS, char_length(text))``. Measured, see the module docstring.
LENGTH_FLOOR_CHARS = 100


def normalised_rank_sql(tsquery_sql: str, *, floor: int = LENGTH_FLOOR_CHARS) -> str:
    """Cover density per character over chunk alias ``c``, floored at ``floor``.

    ``tsquery_sql`` is a SQL fragment producing a ``tsquery`` (built by
    :func:`lexical_leg.or_tsquery` from a bind parameter — never user text); the floor
    is an int embedded as a literal, so nothing but a module constant reaches the SQL.
    ``floor <= 0`` returns the raw ``ts_rank_cd`` (the pre-R-8 statement), which is how
    a test proves the normalisation is load-bearing.
    """
    raw = f"ts_rank_cd(c.tsv, {tsquery_sql})"
    if int(floor) <= 0:
        return raw
    return f"({raw} / GREATEST({int(floor)}, char_length(c.text))::float8)"


__all__ = ["LENGTH_FLOOR_CHARS", "normalised_rank_sql"]
