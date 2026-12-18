# kb-chat-answer-integrity — Stage 1 agent A done (T-1, T-2 · #3051)

> Spec: docs/specs/kb-chat-answer-integrity.html · Branch fix/3051-kb-faq-khi-pdf (tmp/wt-3051) · not committed

## Files changed
| File | Change |
|---|---|
| `services/runtime/knowledge/soft_wrap.py` (new, 55 LOC) | `is_soft_break(prev_line, next_line)`, `unwrap(text)` — the one definition of a soft break |
| `services/runtime/knowledge/faq_gen.py` (472 → 485) | `_is_boundary(text, m)`: a single `\n` that is a soft break is skipped by `expand_to_sentence`; punctuation+whitespace, blank lines and other hard newlines stay boundaries. Span stays a verbatim substring (newline kept). `MAX_WIDENED_CHARS` unchanged |
| `services/runtime/knowledge/faq_store.py` (495) | `answer_from_spans` unwraps each span before joining with `\n` |
| `services/runtime/ai/kb_answer_router.py` (468) | `_answer_text` unwraps each span before joining; stored-`answer` fallback unchanged |
| `services/tests/test_kb_faq_soft_wrap.py` | +11 cases: `is_soft_break` table (comma end, wrapped list item, sentence end, `a)` / `1.` items, table row, blank, upper-case), numbered items stay separate, widening across a comma-ended line. Nothing removed |

## Behaviour (soft break rule)
Soft ⇔ prev line (rstrip) ends with a lowercase letter (`str.islower`, Vietnamese diacritics ok) or `,`
AND next line (lstrip) starts with a lowercase letter AND neither line contains `|` AND the next line
does not open a list item (`-`, `*`, `•`, `+`, `1.`, `1)`, `a)`, `b.`) AND neither is blank.
Deviation from the brief, recorded: the PREVIOUS line may be a list item — required by the spec's own
cases (`- EHO … muộn nhất` ⏎ `là 30 phút …`, `- Dữ liệu … để` ⏎ `ghi nhận …`); only a NEXT line opening
an item makes the break hard. Heading-only gate (`faq_gate_text.is_heading_only`) is unaffected: a
`…:` lead-in never ends lowercase/comma, so it is never joined.

## Boundary
`answer_from_spans` ⇄ `_answer_text` still produce the same string (asserted in
`test_served_answer_joins_soft_breaks`). `answer_spans` stored verbatim; gate condition 1 still passes
(`test_widened_span_still_passes_the_verbatim_gate`). No schema/contract change.

## Tests (local, `--noconftest`, no PG)
- `pytest test_kb_faq_soft_wrap.py test_kb_sheet_markdown.py -q --noconftest -o addopts='' -p no:cacheprovider` → **31 passed**.
- Exit-gate command incl. `test_kb_faq_aspects.py` → 56 passed, 4 failed, 5 errors. The 9 are environment-only
  (`AGENTOS_DB_URL must be set` from importing `services/api/app.py`, and `fixture 'pg_conn' not found`) and
  are identical on the baseline (runtime changes stashed).
- Regression sweep, 40 files `test_kb_faq_*`, `test_kb_gate_*`, `test_kb_claim_prune`, `test_kb_t1*`, `test_kb_t18*`,
  run per file before vs after the change: pass/fail/error lists **IDENTICAL**. All reds there are PG/env.
- `ruff check` on the 5 files: clean. Sizes all ≤ 500 (test 122).

## Not verified locally (→ T-4 on EKS)
The PG-backed tests that call `answer_from_spans` / `_answer_text` through the store/router:
`test_kb_faq_gate.py` (row answer == answer_from_spans), `test_kb_faq_aspects.py` PG cases,
`test_kb_faq_rebind_by_span.py` PG cases, and the rest of the KB FAQ PG suite.
