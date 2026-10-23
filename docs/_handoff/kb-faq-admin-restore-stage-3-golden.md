# kb-faq-admin-restore — Stage 3 · agent `golden` (T-11 → R-5)

> 2026-10-23 · Owner KhoiPD@fpt.com · kind `kind-agentos` via ingress, H100 tiers (Gemma 4 26B-A4B).
> Kind lock held by the orchestrator throughout. Nothing was redeployed by this agent.
> **Verdict: no measured variant passes every gated threshold of R-1.** Per §13.3 I stopped here, did not
> tune code and did not lower a gate. The code defaults are unchanged; `kb_settings_store.py` is untouched.

## 1. Variant matrix (spec §Design-6 shape)

All runs cover 20 documents through the ingress with live settings switched via `PUT /admin/kb-settings/*`.
`variant.json` in every run dir records the live values. Each run was scored by `kb_faq_golden_score` with
embedding `intfloat/multilingual-e5-base` and τ from the live `kb.faq.near_dup_tau` (0.9).

Column key:
- "derive s/sec": the mean derive time per section, measured from job ready to the last FAQ or gate change
  (5 s poll granularity), over the documents that yielded.
- "max_tok hits": the worker counter `agentos_kb_derive_max_tokens_hit_total`, scraped as a delta via the
  :9100 port-forward.

| run | image | prompt | context R-2 | thinking | max_tokens | cov v2 (≥0.90) | heading (≤0.02) | self-cont (≥0.95) | intra-doc dup (≤0.05) | grounded (=1) | max_tok hits (=0) | negative | held-out aspects | section cov | FAQ/section | derive s/sec | docs | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **V0** `v0b` | pre-fix | A | off | none | 4096 | 0.377 | 0.0 | 1.0 | 0.0 | 1.0 | 0 | ✓ | 0.929 | 0.571 | 0.98 | 2.2 | 20/20 | FAIL |
| **V1** `v1b` | pre-fix | A | on | none | 4096 | 0.370 | 0.0 | 1.0 | 0.0 | 1.0 | 0 | ✓ | 0.915 | 0.536 | 0.91 | 2.05 | 20/20 | FAIL |
| **V2** `v2b` | pre-fix | B | on | none | 4096 | 0.360 | 0.0 | 1.0 | 0.0 | 1.0 | 0 | ✓ | 0.906 | 0.593 | 0.80 | 1.19 | 20/20 | FAIL |
| **V3** `v3b` | pre-fix | A | on | low | 4096 | 0.223 | 0.0 | 1.0 | 0.0 | 1.0 | NOT_CHECKABLE¹ | — | 0.615 | 0.338 | 0.44 | 9.84 | **partial: 10/20 run, truncation-dominated (max_tokens 4096 with thinking low)** | FAIL |
| **V4** original (B, on, low, 4096) | — | | | | | | | | | | | | | | | | **replaced** — it would only repeat V3's truncation | — |
| **V4f** `v4f` | 6a0937e (+R-4) | A | on | low | **12000** | **0.644** | 0.0 | 1.0 | 0.0 | 1.0 | **2** (doc-092, doc-193; both still yielded) | ✓ | 0.943 | 0.821 | 1.61 | 10.92 | 20/20 | FAIL |
| **V1-R4** `v1r4` | 6a0937e (+R-4) | A | on | none | 4096 | 0.575 | 0.0 | 1.0 | 0.0 | 1.0 | **1** (doc-012, still 34 FAQ) | ✓ | 0.934 | 0.814 | 1.38 | 2.35 | 20/20 | FAIL |
| **V1-R4b (final)** `v1r4b` | 6c150a3 (+R-4 v2) | A | on | none | 4096 | **0.589** | 0.0 | 1.0 | 0.0 | 1.0 | **1** (doc-012, still 35 FAQ) | ✓ | 0.943 | 0.807 | 1.49 | 2.17 | 20/20 | FAIL |
| **V5** Sonnet (faq tier) | — | | | | | | | | | | | | | | | | **BLOCKED — empty ANTHROPIC_API_KEY; post-merge measurement** | — |
| **V6** Muse Glimmer 30B (llama-server, faq tier) | 6a0937e + faq env | A | on | none (model reasons itself) | 12000 | | | | | | | | | | | | **BLOCKED at smoke** (doc-013): llama-server too slow for the gateway read timeout; see §1b | — |

¹ V3 was stopped by the coordinator (option B) before `run.json` was written, so the counter delta is not
recorded and I did not fabricate it. Evidence of truncation instead: the worker log has **40 `kb_derive`
calls with `tokens_out=4096`** during V3, and 5 documents (092/158/084/157/099) were `zero_yield` after 900 s.

**v2-Sonnet reference (same golden, 13 documents that own a Sonnet set):**
- FAQ/section 2.126, section coverage 0.806, held-out aspects 0.92.
- Floors, which are report-only:
  - FAQ/section ≥ 1.914;
  - section coverage ≥ 0.786;
  - held-out aspects ≥ 0.90.

Floors measured on that 13-document subset:

| run | FAQ/section (floor 1.914) | section coverage (floor 0.786) | held-out (floor 0.90) |
|---|---|---|---|
| V1-R4 | 1.340 FAIL | 0.816 PASS | 0.907 PASS |
| V4f | 1.602 FAIL | 0.854 PASS | 0.933 PASS |

Run dirs are under `/Users/koi/Documents/workspaces/agentos/tmp/kb-faq-golden-runs/`. Each holds
`results.jsonl`, `variant.json`, `run.json`, `scores.json` and `report.html`. `compare.html` (Δ vs V0 and vs
v2-Sonnet) exists in `v1r4/` and `v4f/`. `v0-1022` is a superseded, aborted run (see §4).

### 1b. V6 smoke (stopped per instruction: "if it returns empty, stop and report")

- **Settings:** `kb.faq.faq_tier_tenants=long_chau`. The eval tenant is confirmed from the worker log line `kb_derive tenant=long_chau` of every golden run.
- **Routing confirmed:** the worker log shows `llm.call feature=kb_derive tenant=long_chau model=muse-glimmer-30b-q4km`.
- **The one call that completed:** `latency_ms=103151 tokens_in=1500 tokens_out=1480`, about 14 tok/s on the Mac.
  `tokens_out` includes `reasoning_content`. Usage does not split reasoning from answer, so reasoning tokens cannot be reported separately.
- **The next sections failed:** `httpx.ReadTimeout` → `LLMUnavailableError: LLM unavailable after 3 attempts`. The `kb_derive_knowledge` activity failed (attempt 2), so the document yielded **0 FAQ**. Quality is not measurable on this host.
- **Cleanup:**
  - `kb.faq.faq_tier_tenants` is reset to `""` and `kb.faq.max_tokens` to 4096.
  - The smoke upload (`v6-smoke/doc-013`) is left unarchived in the eval scope.
  - The faq-tier env revert is owned by the coordinator.

## 1c. Final measurement — recommended defaults on 6c150a3 (R-4 v2)

`v1r4b` uses A, context on, effort none and 4096: the code defaults. It ran over the full 20 documents.

**Gate outcomes at the gate:**
- 209 submitted;
- **1** held as a duplicate (it was 8 in V1-R4 and 71 in V1);
- 14 rejected as answer_not_verbatim;
- 6 rejected as question_missing_qualifier;
- 2 rejected as heading-only.

| metric | V1-R4 (R-4 v1) | V1-R4b (R-4 v2) | Δ | v2-Sonnet |
|---|---|---|---|---|
| v2_coverage (gate ≥0.90) | 0.575 | **0.589** | +0.014 | — |
| max_tokens_hits (gate =0) | 1 | 1 (doc-012) | 0 | — |
| section_coverage | 0.814 | 0.807 | −0.007 | 0.806 |
| faq_per_section | 1.38 | 1.49 | +0.11 | 2.13 |
| held-out aspects | 0.934 | 0.943 | +0.009 | 0.92 |
| derive s/section | 2.35 | 2.17 | — | — |

Floors on the own-Sonnet subset:
- FAQ/section 1.485 FAIL (floor 1.914);
- section coverage 0.816 PASS;
- held-out 0.92 PASS.

`--compare` reports are `v1r4b/compare-vs-v1r4.html` and `v1r4b/compare-vs-v0b.html`.

**Leftover uploads archived** through the normal `PATCH /kb/documents/{id} {"status":"archived"}`, both HTTP 200:
- doc 504 (V6 smoke);
- doc 463 (V3 doc-192).

## 1d. R-1 before / after per metric (V0 baseline → final V1-R4b)

| R-1 metric | gate | V0 (pre-fix, defaults, context off) | final V1-R4b | status |
|---|---|---|---|---|
| coverage vs v2-Sonnet | ≥ 0.90 | 0.377 | **0.589** | FAIL (+0.21) |
| heading-only answers | ≤ 0.02 | 0.0 | 0.0 | PASS |
| self-contained questions | ≥ 0.95 | 1.0 | 1.0 | PASS |
| intra-doc duplicates (served) | ≤ 0.05 | 0.0* | 0.0 | PASS |
| grounded | = 1.0 | 1.0 | 1.0 | PASS |
| max_tokens hits | = 0 | 0 | 1 | FAIL |
| negative case refused, 0 FAQ | required | ✓ | ✓ | PASS |
| held-out aspect coverage | ≥ Sonnet − 2pt (0.90) | 0.929 | 0.943 | PASS (report-only) |
| section coverage | ≥ Sonnet − 2pt (0.786) | 0.571 | 0.807 | PASS (report-only) |
| FAQ/section | ≥ 0.9 × Sonnet (1.914) | 0.98 | 1.49 | FAIL (report-only) |

\* V0 was rescored with the gate's own duplicate rule, after the scorer fix.

## 2. --compare (vs V0 and vs v2-Sonnet)

| metric | V0 | V1-R4 | Δ vs V0 | V4f | Δ vs V0 | v2-Sonnet |
|---|---|---|---|---|---|---|
| v2_coverage | 0.377 | 0.575 | +0.199 | 0.644 | +0.267 | (1.0 by definition) |
| section_coverage | 0.571 | 0.814 | +0.243 | 0.821 | +0.250 | 0.806 |
| faq_per_section | 0.98 | 1.38 | +0.40 | 1.61 | +0.63 | 2.13 |
| heldout_aspect_coverage | 0.929 | 0.934 | +0.005 | 0.943 | +0.014 | 0.92 |
| max_tokens_hits | 0 | 1 | worse | 2 | worse | 7 (v2 Gemma era, RCA) |
| derive s/section | 2.2 | 2.35 | — | 10.9 | ×5 | — |

## 3. Failure-group analysis (rules §13.3)

The only gate that fails in every complete run is `v2_coverage`. `max_tokens_hits` also fails in the
post-fix runs.

**G1 — R-4 held distinct FAQs (fixed; Validation, `faq_derived.select_batch_holds`).**
- Failure: in V0, 73 FAQs were held as duplicates. 42/73 of them matched a v2 reference that their kept
  partner did not, and 67 v2 references were covered only by held FAQs.
- Root: R-4 held a pair on question↔question e5 cosine ≥ τ alone. Vietnamese template questions
  ("…hiệu lực từ ngày nào?" / "…áp dụng cho đối tượng nào?") sit above 0.9.
- Why not caught before: there was no golden.
- Fix (faq agent, commit 2ca75be): hold only when the answer spans also overlap.
- Effect: V1 0.370 → V1-R4 0.575; duplicate holds 71 → 8.

**G2 — model volume (open; model effect, not a cap).**
- Rows reaching the gate per section on the own-Sonnet subset: Sonnet 2.35 vs V1-R4 1.53 vs V4f 2.07.
- The caps are identical in v2 (6cf1bc79) and v3: 5/section, 6000 chars, 40 sections. The kind config has no
  override, and the largest document has 33 sections, so no cap is reached.
- Context R-2 (V0 → V1) and prompt B (V1 → V2) did NOT raise volume or coverage: 0.377 / 0.370 / 0.360.
- Thinking `low` with enough budget raises volume (V4f) at about 4.6× the derive time.

**G3 — `answer_not_verbatim` rejects under thinking (open; proposer + revise).** V4f has 31 rejects vs 13 in
V1-R4: more proposals, but more of them paraphrase the span.

**G4 — `max_tokens` truncation (open).**
- With thinking low at 4096: 40 truncated calls in V3, and 5 single-section documents yield nothing.
- At 12000: 2 hits in V4f.
- With thinking OFF at 4096: 1 hit in V1-R4 (doc-012).
- The gate is `= 0`, so any variant at these budgets fails it. A budget or tier decision is needed; no gate
  was changed.

**Gate realism (question for B, not a change).**
- `v2_coverage ≥ 0.90` asks that 90% of v2-Sonnet's specific questions be re-asked.
- The Gemma-era v2 output scored 0.683 against Sonnet on the pair documents; the best H100 variant here
  scores 0.644.
- How close a *second Sonnet run* gets to the first is unmeasured, and that is the natural calibration
  point. V5 measures it once a key exists.

## 4. Harness changes made during T-11 (my files; tests green)

1. **`kb_faq_golden_run._settle`** (coordinator-approved).
   - kb_derive publishes at the END, so a silent "0 FAQ" is no longer read as done. Settle requires a yield
     (an FAQ row, or a gate entry by kb_derive — the runner's own `recategorized` PATCH entry is excluded),
     then 60 s with no change.
   - Explicit `zero_yield`, `timeout`, `document_not_ready` and `truncated` (the worker max_tokens counter
     rose and nothing was yielded for settle_s after the last increase), plus `derive_s` and
     `truncations` per document.
   - A resumed run whose earlier documents' hits are unknown reports `max_tokens_hits=null`, not 0.
   - The first matrix (`v0-1022`) was aborted because of the recategorize false-yield and rerun as `v0b`.
2. **`kb_faq_golden_metrics.near_duplicates`** now calls `faq_derived.select_batch_holds` itself (DRY with
   R-4; qualifier rule + span overlap via `faq_span_overlap`). `kb_faq_golden_data.norm_text` delegates to
   `faq_span_overlap.norm_text`.
3. Tests: `test_kb_faq_golden_score.py` gained settle/zero-yield/truncation tests (each red when its fix is
   reverted) and a test that the scorer and R-4 agree on the same pairs.

```
$ AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test .venv/bin/python -m pytest \
    services/tests/test_kb_faq_golden_score.py services/tests/test_kb_faq_golden_build.py \
    services/tests/test_kb_release_check_faq.py -n 0 -q
52 passed
ruff: All checks passed!
```

## 5. Recommendation

1. **Do not change the code defaults.** Keep prompt A, context on, `reasoning_effort=none`, `max_tokens=4096`.
   - No variant passes R-1, and the gates were not lowered.
   - The only variant that is clearly better, V4f (thinking `low` + 12000), still fails `max_tokens_hits`, and its derive time is about 5× per section.
2. **Merge the R-4 span-overlap fix (2ca75be).** It is the measured, generic-tier improvement: coverage +0.20 at
   unchanged latency, and section coverage and held-out aspects now meet the v2-Sonnet floors.
3. **Decisions for B, all with numbers above:**
   - (a) **Calibrate `v2_coverage ≥ 0.90`.** Measure Sonnet run-to-run first (V5, once a key exists, post-merge).
     The Gemma-era v2 output scores 0.683 against it, and the best H100 variant 0.644.
   - (b) **Decide on thinking for `kb_derive`.**
     - Low + a ≥ 12000 budget: +7 points of coverage, but 5× latency, and it still hits the cap twice.
     - Off: one hit at 4096.
   - (c) **The `max_tokens = 0` gate vs. occasional truncation on the largest sections.** Options: a budget
     raise, section splitting, or accept and track. This is a design decision, so I did not change it here.
4. **V5 Sonnet and V6 Glimmer are post-merge measurements.** V5 needs an Anthropic key. V6 needs a faster
   endpoint, or a gateway timeout raise for that tier.

## 6. Settings left on kind

After the V6 smoke reset, the live KB settings are:
- `kb.faq.prompt_variant=A`
- `kb.faq.context=true`
- `kb.faq.reasoning_effort=none`
- `kb.faq.max_tokens=4096`

These equal the code defaults, so nothing needs to be reset. `kb.faq.faq_tier_tenants=""`.

## 7. Notes

- Isolation: one collection per run and document, one eval scope per document key, and category
  `eval-faq-golden`. Documents are archived after reading, except one in-flight V3 document (doc-192 of
  `v3b`) left unarchived when V3 was stopped.
- The `max_tokens` counter is worker-wide. The UAT lane ran in parallel, but its flows do not call kb_derive
  (assumed; not checked). The per-document `truncations` attribute hits to the golden documents.
- Proposed TD: P2 — the `v2_coverage` gate needs calibration against Sonnet run-to-run variance (V5,
  post-merge). P2 — the derive max_tokens budget/tier decision (G4).

## 8. Chat golden (kind) regression

The image is HEAD 6178829. I verified branch-only files inside the api and worker pods after the coordinator's rollout, which finished at 02:59:31 local. The faq tier is not configured, so all tiers ran on H100.

The reference is the latest complete prior kind run, `tmp/wt-kb/tmp/kb-v2-port-s4/baseline_v1-s23/golden-single_turn` (2026-10-22 04:41). Both runs used the same settings:
- corpus `tmp/wt-kb/tmp/kb-golden-sanitised/baseline_v1/conversations.jsonl`;
- `--limit 200 --sample-seed 23 --concurrency 3 --user-for fptshop=finance.approver`;
- `kb_golden_score --dialog-gate`.

A first attempt (`chat-golden-baseline_v1-s23-6178829`) overlapped the coordinator's temporary merge-base deploy, so I discarded it. The run below was restarted from scratch with no resume.

| metric | reference (pre-branch) | HEAD 6178829 (`…-r2`) | Δ |
|---|---|---|---|
| turns scored | 266 | 266 | — |
| strict verdict accuracy | 0.8797 | **0.9474** | +0.068 |
| lenient | 0.8872 | 0.9474 | +0.060 |
| excl_qa_sheet strict (n=87) | 0.9310 | **0.9770** | +0.046 |
| leaks | 0 | **0** | — |
| infra_status_rate | 0.0 | 0.0 | — |
| citation on answered | 0.9871 | 0.9882 | +0.001 |
| dialog gate | — | pass | — |

**Noise** is taken as the larger of the release gate's tolerance (0.01) and the seed 11/23 spread of the reference corpus (0.014). Both headline numbers sit far above the reference with that margin applied.

**Verdict: no regression.**
- Strict and excl_qa_sheet are both higher than the reference.
- There are 0 leaks.
- I have not attributed the gain to any single change. The reference run is one day old, and everything that landed on kind since then is in it; I did not check which change caused the rise.

Run dir: `/Users/koi/Documents/workspaces/agentos/tmp/kb-faq-golden-runs/chat-golden-baseline_v1-s23-6178829-r2/`.
Compare: `…/chat-golden-baseline_v1-s23-6178829-r2/compare-vs-baseline_v1-s23.html`.
