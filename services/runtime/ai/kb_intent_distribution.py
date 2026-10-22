"""Is the T0 kNN comparison IN DISTRIBUTION for this question? (R-6, Orchestration)

The T0 router compares the question's embedding against ``kb_intent_example``
rows. Those rows are written by humans and seeded from published FAQs, i.e. they
are **accented Vietnamese**. When the employee types without diacritics the two
sides of the comparison are no longer the same language surface: every similarity
degrades, and — this is the part that costs a turn — the *ranking between labels*
stops meaning anything, because the degradation is not uniform across labels.

Measured failure (golden ``20261017-ci-restore-s200t``, conversation
``g_para_001258``, tenant ``long_chau``): *"toi muon dc ho tro xac nhan thoi gian
cong tac tai cong ty"* — a real request for a service-confirmation letter — scored
``smalltalk = 0.880`` and was ENDED at ``T0_smalltalk`` with the greeting copy.
The same request typed WITH diacritics is routed ``policy_question``. Nothing in
the router could see the difference, because it only ever looks at the numbers.

Why the rule lives at the SHORT-CIRCUIT branch and nowhere else
(rules.md §0 invariant 2 — engineer the harness, not the model):

* ``smalltalk`` / ``out_of_scope`` / ``action:*`` END the turn with a canned
  reply. There is no retrieval, no evidence gate and no verifier behind them, so
  an out-of-distribution comparison is the whole decision.
* ``policy_question`` is the router's documented fail-safe ("below the kNN
  threshold the router does not escalate — it returns ``policy_question`` and
  lets retrieval run"). Retrieval is accent-insensitive by construction (the
  lexical leg and ``kb_chunk.tsv`` both run through ``kb_unaccent``, pinned by
  ``test_kb_shorthand::test_unaccented_question_retrieves_accented_document``),
  and the evidence gate + verifier still decide whether anything may be said.

So an unaccented question keeps every tier that can CHECK itself and loses only
the tier that cannot. The error direction is the safe one: at worst the turn pays
for a retrieval that refuses, instead of greeting an employee who asked for a
document.

What this module deliberately does NOT do: restore diacritics (a model task —
and "ask the model to be better" is the anti-pattern), or compare folded text on
both sides. True both-sides folding needs a SECOND embedding column over folded
example text (``kb_intent_example``), i.e. a migration + a re-embed job, which was
outside this slice's file scope; it was logged as **TD-0520** (the earlier pointer to
TD-0472 was wrong — that row is the ``knowledge/metrics.py`` + ``doc_ingest.py`` LOC
split, a different debt entirely). **TD-0520 is now closed** by spec
kb-harness-wave-3 R-15 / T-6: ``kb_intent_example.text_folded`` (GENERATED) +
``embedding_folded`` + the partial HNSW index (``migrations/kb_intent_folded``), both
vectors written by ``intent_seed`` and rebuilt by ``knowledge/reembed``, and
``kb_answer_router.route_intent`` scores the folded lane when :func:`comparable` is
False. :func:`comparable` keeps its original job: it is the SURFACE TEST that picks
the lane, and the short-circuit tiers stay withheld on it until a bake-off calibrates
the folded bars. This rule is the part that can be made correct without new data, and
it is deterministic.

Greetings are unaffected: :func:`kb_intent_guards.is_greeting_only` is a
deterministic word-list check on FOLDED text and runs BEFORE any similarity rule,
so "hello", "hi em" and "chao em" are still smalltalk with ``path="greeting"``.
"""
from __future__ import annotations

import re
import unicodedata

#: Letters that make a text unambiguously accented Vietnamese on their own: "đ"/"Đ"
#: carry no combining mark, so NFD cannot expose them.
_BARE_VIETNAMESE = ("đ", "Đ")

#: A question with no letters at all (digits, punctuation) carries no language
#: surface to judge, so the rule does not apply to it.
_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)


def has_diacritics(text: str) -> bool:
    """``True`` when ``text`` carries at least one Vietnamese diacritic.

    Pure and alphabet-driven: NFD decomposition plus the two bare letters above.
    No word list, so it behaves the same for every tenant and every topic.
    """
    if not text:
        return False
    if any(ch in text for ch in _BARE_VIETNAMESE):
        return True
    return any(unicodedata.combining(ch) for ch in unicodedata.normalize("NFD", text))


def comparable(question: str) -> bool:
    """May a kNN label be trusted to END this turn?

    ``False`` only for a question that HAS letters and NO diacritics — the one
    case where the embedding is compared against an accented example corpus. An
    empty/absent question (the pure-function call shape used by the router's unit
    tests) and any accented question are unchanged, so this can only ever move the
    new case.
    """
    text = (question or "").strip()
    if not text or not _LETTER.search(text):
        return True
    return has_diacritics(text)


__all__ = ["comparable", "has_diacritics"]
