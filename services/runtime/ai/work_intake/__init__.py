"""The AI side of work intake — "Oshin số hỏi lại" (spec work-intake R-25..R-29, AD-8).

Phase 1 (this package today): :mod:`.question_bank`, the deterministic bank of closed
questions that is always shown. Phase 2 adds the LLM pass (``ask_back``) and the
duplicate note; both reuse the one question shape (contract
``contracts/schemas/work-intake-ask-back-question.schema.json``) and the field → lane
table of ``services/runtime/work_intake/six_ro.py``.
"""
