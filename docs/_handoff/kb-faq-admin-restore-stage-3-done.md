# kb-faq-admin-restore — Stage 3 done (T-11, T-13, T-14 dry-run, T-15 CI parts, ADR-0084)

> Spec `docs/specs/kb-faq-admin-restore.html` · branch `fix/v3-kb-faq-admin-restore` · 2026-10-23 · Owner KhoiPD@fpt.com
> Reads `-stage-2-done.md`. Per-agent handoffs (detail, real output, decisions):
> [golden T-11](kb-faq-admin-restore-stage-3-golden.md) · [sonnet ADR-0084](kb-faq-admin-restore-stage-3-sonnet.md) ·
> [uat T-13](kb-faq-admin-restore-stage-3-uat.md) · [faq R-4 v2 + kind dry-run](kb-faq-admin-restore-stage-2-faq.md) (§R-4 v2, §R-4 v2-d) ·
> [review pass 2](kb-faq-admin-restore-review-pass-2.md)

Scope:
- T-11 ✅ (measured; no variant passes R-1 coverage; defaults unchanged).
- T-13 ✅ (lane `kb-uat` 15/15 on kind).
- T-14 🔄 (dry-run done on kind; `--apply` blocked by OQ-6 until the FAQ golden passes).
- T-15 🔄 (OCR ✅, U-4 ✅; `kb-uat-ready.sh` written in stage 4, CI green blocked by TD-1327).

## 1. Commits in this stage

| Commit | What |
|---|---|
| `2ca75be` | R-4 holds a same-document pair only when the answer spans overlap (`knowledge/faq_span_overlap.py`, shared with the golden). |
| `6a0937e` | ADR-0084: per-tenant Sonnet route (`faq` tier) for `kb_derive` only, setting `kb.faq.faq_tier_tenants` (default empty = H100). |
| `e58fcf0` | Guides, ledger and spec sync for the R-4 fix, ADR-0084 and the U-4 result. |
| `6c150a3` | R-4 v2: questions with distinct subjects are kept (`faq_gate_text.distinct_subjects`, fixture vocabularies); T-11 runner/scorer harness changes. |
| `6178829` | Review pass 2: `faq` tier only via the opted-in, redacted route (F-8), regen preflight (F-9), tenant-scoped R-4 read (F-10), span-overlap pin (F-11); number/ordinal words count as subjects (fixture `question_number_words`). |
| `54c5b17` | Merge `origin/ci` into the branch. |

## 2. T-11 — variant matrix (kind, ingress, H100 Gemma 4 26B-A4B, 20 golden documents)

| Run | Image | Prompt · context · thinking · max_tokens | Cov v2 (≥0.90) | max_tok hits (=0) | Section cov | FAQ/section | s/section | Verdict |
|---|---|---|---|---|---|---|---|---|
| V0 `v0b` | pre-fix | A · off · none · 4096 | 0.377 | 0 | 0.571 | 0.98 | 2.2 | FAIL |
| V1 `v1b` | pre-fix | A · on · none · 4096 | 0.370 | 0 | 0.536 | 0.91 | 2.05 | FAIL |
| V2 `v2b` | pre-fix | B · on · none · 4096 | 0.360 | 0 | 0.593 | 0.80 | 1.19 | FAIL |
| V3 `v3b` (10/20) | pre-fix | A · on · low · 4096 | 0.223 | not checkable (40 truncated calls in the log) | 0.338 | 0.44 | 9.84 | FAIL |
| V4f `v4f` | 6a0937e | A · on · low · 12000 | **0.644** | 2 | 0.821 | 1.61 | 10.92 | FAIL |
| V1-R4 `v1r4` | 6a0937e | A · on · none · 4096 | 0.575 | 1 | 0.814 | 1.38 | 2.35 | FAIL |
| **V1-R4b (final)** `v1r4b` | 6c150a3 | A · on · none · 4096 | **0.589** | 1 (doc-012) | 0.807 | 1.49 | 2.17 | FAIL |
| V5 Sonnet | — | — | BLOCKED: empty `ANTHROPIC_API_KEY` in the kind secret; post-merge | | | | | — |
| V6 Muse Glimmer 30B | 6a0937e + faq env | A · on · model reasons · 12000 | BLOCKED at smoke: llama-server ~14 tok/s, gateway read timeout, 0 FAQ | | | | | — |

Heading-only 0.0, self-contained 1.0, intra-doc duplicates 0.0, grounded 1.0 and the negative case pass in every complete run.
Run dirs: `/Users/koi/Documents/workspaces/agentos/tmp/kb-faq-golden-runs/{v0b,v1b,v2b,v3b,v4f,v1r4,v1r4b,v6-smoke}/`
(`results.jsonl`, `variant.json`, `run.json`, `scores.json`, `report.html`; compares in `v1r4/`, `v4f/`, `v1r4b/`).

**Decision:** code defaults unchanged (A, context on, `none`, 4096). The KB settings on kind equal the defaults;
`kb.faq.faq_tier_tenants=""`. No gate was lowered (§13.3). Three decisions are open for B (spec §Open Questions,
"Quyết định còn chờ B"): R-1 coverage gate (Sonnet tier per ADR-0084 — inferred from the v2-Sonnet baseline, not measured
on v3; or recalibrate against Sonnet run-to-run variance), thinking `low` + 12000 (+7 points, ~5× latency), and the
`max_tokens = 0` gate (1 truncation on doc-012).

**R-1 before/after (V0 → V1-R4b):** coverage 0.377 → 0.589 (FAIL), max_tokens 0 → 1 (FAIL), section coverage 0.571 → 0.807
(meets the Sonnet floor 0.786), held-out 0.929 → 0.943, FAQ/section 0.98 → 1.49 (below the 1.914 floor). Duplicate holds
71 (V1) → 1 (V1-R4b).

**Chat golden on kind (no regression):** image `6178829`, corpus `baseline_v1`, seed 23, 266 turns. Strict 0.8797 → **0.9474**,
`excl_qa_sheet` 0.9310 → **0.9770**, lenient 0.8872 → 0.9474, citation 0.9871 → 0.9882, 0 leaks, dialog gate pass.
Run dir `/Users/koi/Documents/workspaces/agentos/tmp/kb-faq-golden-runs/chat-golden-baseline_v1-s23-6178829-r2/`.

## 3. T-14 — regen dry-run on kind (read-only; `--apply` NOT run, OQ-6)

`kubectl --context kind-agentos -n agentos exec deploy/agentos-api -c api -- python -m services.runtime.knowledge.faq_regen_cli --dry-run --json` on image `6c150a3`, rc 0.
- Selected 43 (366 before R-4 v2): `regenerate` 25 · `flag` 2 · `hold_duplicate` 16 (15 genuine; the doc#31 ordinal pair is fixed in `6178829` by the number-word selectors).
- By reason: `answer_heading_only` 11 · `question_missing_qualifier` 16 · `duplicate` 16. By tenant: fptshop 22 · long_chau 21.
- 97 machine FAQ reported as skipped (`section_unverifiable` / `no_section_binding`; docs 108, 12, 4, 107, 5 of fptshop and 6, 73 of long_chau). Root: sections stored by the old splitter (TD-1336). Fix path: `kb_reingest --apply` for those documents first.

## 4. T-15 — CI parts

- **OCR ✅** (coordinator, OQ-2 "go"): documents 236, 280–289, 291, 292, 294 (`long_chau`) `processing→ocr_review`, 14 `kb_gate_log` rows `restored`, re-run dry-run 0.
- **U-4 ✅** chat golden on CI (coordinator, BFF/ingress CI, corpus A seed 11, 200 conversations / 275 turns): strict 0.9564 · `excl_qa` 0.9888 · lenient 0.9564 · key-fact 0.9216 · citation 1.0 · 0 leaks; the same 12 wrong turns as the morning run. Run dir `/Users/koi/Documents/workspaces/agentos/tmp/wt-etl-ci/tmp/kb-golden-ci/r12-warm-s11`, compare `r12-compare-vs-warm-s11.html`. Caveat: `evidence_gate_decision` was effectively OFF in both runs (no tenant override, env seed unset in the 10-21 `env.ci` copy, live pod env not re-read).
- **Not done (post-merge, B/DevOps):** image tags carrying the commit (TD-1327), then `kb-uat-ready.sh --target ci`; CI regen per OQ-6.

## 5. ADR-0084 (Sonnet route for `kb_derive` only)

Contract and decisions: [sonnet handoff](kb-faq-admin-restore-stage-3-sonnet.md) §2, §5. After review pass 2 (F-8) the
`faq` tier is reachable only through the per-tenant opt-in **and** the redacting gateway (`check_opt_in_route` in
`LLMService.complete` and `llm_streaming`). `values-local.yaml` (api + worker) carries `LLM_PROVIDER_FAQ=anthropic`,
`LLM_MODEL_FAQ=claude-sonnet-4-6`; no default in code; empty opt-in list = H100 everywhere.

## 6. Exit gate (orchestrator, after the `origin/ci` merge; PG 5434, `-n 0`)

`test_kb_faq*` 480 · `test_etl_v2*` 121 · release_check 78 · faq tier 14 · settings 56 · approval 55 (+1 pre-existing
TD-1313) · uat_ready 8; vitest 1222; `check:fe` 0; BFF check 0; contracts-check OK. E2E: see `-stage-4-done.md`.

## 7. Next

Stage 4: final E2E on kind, docs, review pass 2 closure, security scan, MR (`-stage-4-done.md`).
