# kb-platform-wave2 — Stage 1 · S1-rewrite — DONE

> Agent S1-rewrite · T-6 (cache spec R-6) · 2026-10-11 · branch `feat/khoipd-kb-policy-chatbot`
> Reads: `docs/_handoff/kb-platform-wave2.md`, spec `docs/specs/llm-cache-and-serving.html` (R-6/T-6), rules §13.

## Files changed (only my slice — no overlap with sibling agents)
| File | Kind | Note |
|---|---|---|
| `services/runtime/ai/kb_rewrite.py` | M | +deterministic gate `is_standalone_question`; +cache wiring; +outcome labels `gated`/`cache_hit`. 490 LOC (≤500 budget; was 397). |
| `services/runtime/ai/kb_rewrite_cache.py` | **NEW** | Fail-safe Redis rewrite cache (key/load/store/ttl/`REWRITE_CACHE`). 113 LOC. Mirrors `guard/engine.py` verdict-cache (canonical pattern). No import of `kb_rewrite` → no cycle. |
| `services/tests/test_kb_rewrite_gate.py` | **NEW** | 12 unit tests (gate + cache). Pure (model seam + in-mem Redis double), no DB. |
| `services/tests/test_kb_conversation.py` | M | 1-line input change in `test_rewrite_provider_failure_degrades…` → anaphoric follow-up so it still reaches the model under the new gate (coverage preserved; assertions unchanged). |
| `docs/specs/llm-cache-and-serving.html` | M | T-6 Status row + Reviewer Log **Pass 1** (append-only). Only my row touched. |
| `tmp/rewrite_bakeoff.py` | NEW (gitignored) | Report-only bake-off harness; not committed. |

**New file not in original FILES-TO-WRITE list:** `kb_rewrite_cache.py` — created only to satisfy the §6.2 ≤500-LOC BLOCK (gate+cache would push `kb_rewrite.py` to 571). Cohesive split, no sibling conflict. Flagging per §2.

## Contracts / shape (boundary)
- `rewrite_question(...) -> Rewrite` unchanged. New outcomes: `OUTCOME_GATED` (behaves like `SKIPPED` downstream — raw question, no `rewrite` frame, `needs_clarify=False`); a cache hit returns a `Rewrite` with its ORIGINAL `applied`/`unchanged` outcome (so `kb_answer_stages.rewrite_phase` is byte-for-byte unaffected — it only reads `.standalone_question` / `.needs_clarify`).
- Cache key = `kbrw:<tenant>:<sha256(role\x1fcontent … \x1fQ\x1fquestion)>` over the **redacted model-history window + question** (exactly what `_complete` sends). Stored payload: `{q,sa,o,d}` JSON. Only `applied`/`unchanged` are stored/served.
- Settings: `rewrite_cache_ttl_s` (exists, default 86400; `0` disables). Read via `getattr(settings, …)`. No `config*.py` edit.
- Metrics: `agentops_kb_rewrite_total{outcome=gated|cache_hit|…}` (existing counter, new labels) + `agentops_kb_rewrite_cache_total{event=hit|miss|store}` (new, in cache module). `ai/metrics.py` NOT edited.

## Exit gate — tests
`bash tmp/pgtest.sh test_kb_rewrite_gate.py test_kb_rewrite_switch.py test_kb_conversation.py test_kb_closing_turn.py test_kb_answer_cascade.py test_kb_guard_wiring.py -q` → **82 passed** (12 new + 70 existing). Diagnostics clean; guardrail lint: my 2 runtime files not flagged (2 pre-existing BLOCKs are in `spec_workflow.py` / `intake_from_columns.py` — untouched by me). secret-scan CLEAN.

## MEASURE FIRST (§13.3) — golden `20261011-guard-full-v6` (5,075 turns)
- Follow-ups (idx>0): 1,994; short-circuited at guard/smalltalk before rewrite: 362; **reached rewrite model: 1,632** → (b) real resolution APPLIED **1,318**, (c) unsure **6**, (a) model no-op UNCHANGED **308**.
- **Gate = 0% on golden, 0 regression.** 100% of golden follow-ups carry a templated opener ("Thế/Vậy/Còn … thì sao/thì thế nào"), so the no-marker gate fires on **0/1,632**; critically it skips **0/1,318 APPLIED** (never drops a real follow-up). APPLIED vs UNCHANGED are lexically inseparable (remainder-length median 7 both; 2 feature attempts failed → stopped per 2-attempt rule). Gate's value is production standalone-mid-thread questions, which the golden lacks by construction.
- **Cache: only the (history-window + question) key is correct.** Key-safety by collision test: question-only key hits 55% but **767 cross-context serves** (resolves an anaphor against the WRONG thread = silent-wrong, §0 inv-4); +user-turns 32.7% / 396 cross-context; full-window collisions are only model sampling-variance (identical input → both rewrites pass the same validator). Correct-key hit **~4.2%/pass** (last-1-turn window 5.6%) — low because golden is mostly unique chains; real value is prod repeat-traffic + nightly re-runs.
- **⇒ ≥30%/golden is NOT reachable with correctness-preserving mechanisms** (only the context-blind key reaches it, and it is measurably silent-wrong). Safe savings on golden ≈ cache 4–6% + gate 0%. **Not shipping the unsafe key.** → B decision needed (OQ below).
- **Bake-off** (report-only, 60 real follow-ups, temp 0, ollama localhost, `reasoning_effort=none`): `gemma4:e4b` & `gemma4:26b-a4b` both **validator-pass 100%**; token-overlap (Jaccard) **0.63** (med 0.66, "same question, reworded"); e4b latency mean **0.64s** vs 1.11s, p95 2.23s vs 2.95s (~1.5–1.7× faster). Config NOT changed.

## Open questions for B (T-6)
1. Accept the honest safe win (~5% on golden via cache; gate reserved for prod) instead of the spec's ≥30% — which is only reachable via a context-blind key that measurably mis-resolves anaphora?
2. Regenerate a golden slice with genuinely-standalone mid-thread questions so the gate's prod value is measurable?
3. e4b-for-rewrite looks attractive (validator-safe, ~1.6× faster) but needs a full golden A/B (rewrite→retrieval→verifier, `key_fact_recall` no-regression) before switching — a prompt-only bake-off can't prove retrieval-equivalence.

## Not done / out of scope
- No commit (per handoff). No config/model switch. No `ai/metrics.py` / `config*.py` edit.
