# kb-faq-admin-restore — Stage 5 · agent `golden` (T-18 → R-16: aspect-driven generation)

> 2026-10-23 · Owner KhoiPD@fpt.com · kind HEAD 80684388 (calls/section double count still deployed; fix e99bb225 not deployed)
> Kind lock held by the orchestrator. No redeploys by this agent. Temporal leftovers were drained and schedules
> paused by the orchestrator for the window 10:27–13:29.
> **Verdict: no variant passes R-1** (`v2_coverage ≥ 0.90`). No gate was lowered. Settings are reset to the
> code defaults. Chat golden on the defaults shows no regression.

## 1. Variant table (same shape as stage 3 §1)

Runs: 20 documents through the ingress, prompt A, context on, settings via `PUT /admin/kb-settings/*`, recorded
in `variant.json`. Scorer: e5-base, τ from the live setting, duplicate rule = `faq_derived.select_batch_holds`.

| run | mode | K / N / cap | thinking | max_tokens | cov v2 (≥0.90) | heading | self-cont | dup | grounded | max_tok hits | negative | held-out | section cov | FAQ/section | derive s/sec | calls/section (corrected) | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| v1r4b (stage-3 final, defaults) | single | — | none | 4096 | 0.589 | 0.0 | 1.0 | 0.0 | 1.0 | 1 | ✓ | 0.943 | 0.807 | 1.49 | 2.17 | 1 | FAIL |
| **V7** `v7` | aspect | 8 / 2 / 16 | none | 4096 | **0.743** | 0.0 | 1.0 | 0.0 | 1.0 | 0 | ✓ | 0.972 | 0.886 | 2.86 | 5.98 | 3.69 | FAIL |
| V8 `v8`, `v8b` | aspect | 8 / 2 / 16 | low | 16000 | — | | | | | | | | | | | | **INVALID** — `v8`: cluster host restart at 09:53 (2/20 done); `v8b`: Temporal leftovers starved the queue. Kept for reference only |
| **V8c** `v8c` | aspect | 8 / 2 / 16 | low | 16000 | **0.753** | 0.0 | 1.0 | 0.0 | 1.0 | 0² | ✓ | 0.981 | 0.850 | 3.28 | 38.4 | ~3.63 (possibly shared³) | FAIL |
| **V9** `v9` | aspect | 16 / 2 / 32 | none | 4096 | 0.730 | 0.0 | 1.0 | 0.0 | 1.0 | 0 | ✓ | 0.967 | 0.871 | 3.10 | 6.23 | 3.94 | FAIL |

Floors vs v2-Sonnet (own-Sonnet subset, report-only) — V7, V8c and V9 pass all three:

| run | FAQ/section (≥1.914) | section coverage (≥0.786) | held-out (≥0.90) |
|---|---|---|---|
| V7 | 2.738 | 0.874 | 0.960 |
| V8c | 3.194 | 0.854 | 0.973 |
| V9 | 2.825 | 0.854 | 0.953 |

Gate outcomes (rows reaching the gate):

| run | rows/section | submitted | held dup | not_verbatim | missing_qualifier | heading_only | conflict | sections with 0 proposals |
|---|---|---|---|---|---|---|---|---|
| V7 | 3.22 | 401 | 24 | 17 | 4 | 5 | 0 | 7 |
| V8c | 3.91 | 459 | 23 | 52 | 6 | 6 | 1 | 10 |
| V9 | 3.58 | 434 | 30 | 25 | 7 | 5 | 0 | 6 |

Aspect outcomes (`agentos_kb_faq_aspects_total`, delta over the run):

| run | kept | over_k | unverified | invalid | duplicate |
|---|---|---|---|---|---|
| V7 | 365 | 97 | 51 | 0 | 1 |
| V8c (main + doc-193 rerun) | 410 | 111 | 92 | 41 | 6 |
| V9 | 398 | **2** | 63 | 0 | 1 |

² `v8c/run.json` was overwritten by the `--only doc-193` rerun, so its `max_tokens_hits=0` covers only that
document. The worker counter snapshot around the main pass (`metrics-before/after.json`) shows a delta of 0
as well, so the V8c total is 0. Runner defect noted in §5.

³ doc-193 was derived twice in V8c: once abandoned by the 900 s zero-wait, then rerun with 2700 s.

**Calls/section correction.** The deployed `faq_aspect_gen.propose_section_by_aspect` records
`agentos_kb_derive_calls_per_section` twice on its success path. The fix is e99bb225, not deployed. Corrected:
`true_calls = sum/2 + n_fallback` with `n_fallback = 2S − count`.
- V7: S=140, count 269, sum 1012 → 517 calls = 3.69/section.
- V9: count 268, sum 1078 → 551 calls = 3.94/section.
- V8c: count 307, sum 1152, S=165 because doc-193 was derived twice → 599 calls ≈ 3.63/section.

Infrastructure reruns:
- **V8c doc-193.** Thinking derive of a 25-section document takes ~820 s, longer than the 900 s zero-wait
  allows (doc-012: 807 s). The main pass recorded doc-193 as `zero_yield`. It was rerun alone with the same
  settings and `--zero-wait-s 2700`: 81 FAQ, derive 822 s.
- **V8 doc-059.** The ingest queue was starved by Temporal leftovers. This is the run made invalid; it was
  superseded by V8c.

## 2. --compare

`v7`, `v8c` and `v9` each have `compare-vs-v1r4b.html` and `compare-vs-v4f.html` under
`/Users/koi/Documents/workspaces/agentos/tmp/kb-faq-golden-runs/<run>/`.

| metric | v1r4b (defaults) | V7 | Δ | V8c | Δ | V9 | Δ |
|---|---|---|---|---|---|---|---|
| v2_coverage | 0.589 | 0.743 | +0.154 | 0.753 | +0.164 | 0.730 | +0.141 |
| faq_per_section | 1.49 | 2.86 | +1.37 | 3.28 | +1.79 | 3.10 | +1.61 |
| section_coverage | 0.807 | 0.886 | +0.079 | 0.850 | +0.043 | 0.871 | +0.064 |
| held-out aspects | 0.943 | 0.972 | +0.029 | 0.981 | +0.038 | 0.967 | +0.024 |
| max_tokens hits | 1 | 0 | ✓ | 0 | ✓ | 0 | ✓ |
| derive s/section | 2.17 | 5.98 | ×2.8 | 38.4 | ×17.7 | 6.23 | ×2.9 |

## 3. Findings

1. **Aspect mode is the largest single gain so far**, and the only change that clears every report-only floor
   while fixing the `max_tokens` gate.
   - V7 against the defaults: +15 points of v2 coverage, FAQ/section 1.49 → 2.86, 0 truncations.
   - Cost: about 2.8× derive time and 3.7 LLM calls per section.
2. **The K=8 cap is not what limits coverage.** V9 (K=16) removes almost all `over_k` drops (97 → 2), but
   coverage falls slightly (0.743 → 0.730). The extra aspects add near-duplicates (held 24 → 30) and
   non-verbatim answers (17 → 25), not new v2 questions. **V9 is not a CI candidate.**
3. **Thinking `low` adds about 1 point** (0.753) at about 6.4× V7's derive time (38 s/section; 13–15 min on
   the 25–33-section documents). Non-verbatim rejects also triple (17 → 52). Not worth it at this cost.
4. **Remaining gap to 0.90 (about 15 points).** Measured groups:
   - non-verbatim answers rejected by the gate;
   - 6–10 sections with no proposals at all;
   - held duplicates.

   The unmeasured question is still the calibration of the gate itself. Sonnet run-to-run variance (stage-3
   §5.3a) has not been measured, because the ANTHROPIC key is empty on kind.

## 4. Recommendation

- **No variant passes, so nothing stays live.** Settings are reset to the code defaults:
  - `generation_mode=single`, `reasoning_effort=none`, `max_tokens=4096`;
  - `aspect_k=8`, `faqs_per_aspect=2`, `max_per_section_aspect=16`;
  - prompt A, context on, `faq_tier_tenants=""`.
  The admin API PUT returned 200 for every key; verified in the chain log.
- **For B, the best H100 candidate is V7:** `generation_mode=aspect`, K=8, N=2, cap 16, thinking none,
  max_tokens 4096.
  - It fails only the v2-coverage gate, at 0.743, and passes every other gate and floor.
  - If B accepts the coverage calibration question (§3.4) or re-states the gate, V7 is the setting to ship
    as the CI default.
  - Without B's decision the shipped default stays `single`.

## 5. Chat golden (kind) on the shipped defaults

- **Settings:** chat golden ran AFTER the settings reset, so it measures the shipped defaults, single mode.
- **Run parameters:** the same as stage-3 §8 r2:
  - corpus `baseline_v1`;
  - `--limit 200 --sample-seed 23 --concurrency 3 --user-for fptshop=finance.approver`;
  - `kb_golden_score --dialog-gate`.
- **Run dir:** a fresh `chat-golden-baseline_v1-s23-80684388`.

| metric | r2 (HEAD 6178829) | HEAD 80684388 (defaults) | Δ |
|---|---|---|---|
| turns scored | 266 | 266 | — |
| strict | 0.9474 | **0.9511** | +0.004 |
| lenient | 0.9474 | 0.9511 | +0.004 |
| excl_qa_sheet (n=87) | 0.9770 | **0.9770** | 0 |
| leaks | 0 | **0** | — |
| infra_status_rate | 0.0 | 0.0 | — |
| citation on answered | 0.9882 | 0.9882 | 0 |
| dialog gate | pass | pass | — |

**No regression.** Compare: `…/chat-golden-baseline_v1-s23-80684388/compare-vs-r2.html`.

## 6. Housekeeping

- **Stray eval documents archived** through the normal `PATCH status=archived`, all HTTP 200:
  - doc 556, `eval-faq-golden-v8-doc-308` (the leftover V8 upload);
  - doc 392, `eval-faq-golden-v0-1022-doc-008` (from the aborted v0-1022).
- **Proposed TD entries:**
  - **P3, runner:** `kb_faq_golden_run` rewrites `run.json` on a `--only` rerun, which drops the earlier
    documents' `max_tokens_hits`. The fix is to merge with the previous `run.json` whenever the run dir
    already holds other documents.
  - **P3, runner:** the 900 s zero-wait is shorter than a thinking derive on 25+ section documents. Make it
    scale with section count, or document it per variant.
  - **P2, kb:** derive/ingest queue fairness. Leftover RunWorkflow/edge_dispatch workflows starved
    kb_ingest/kb_derive (V8, v8b).
- **Open issues for the orchestrator:**
  - unpause the 42 Temporal schedules;
  - deploy e99bb225 (the calls/section metric fix).
