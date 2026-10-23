# kb-faq-admin-restore — Senior review, pass 2 (2026-10-23)

> Reviewer: senior architect, run as a sub-agent (rules §8.2–8.8). HEAD 6c150a3. Focus: `aa02bbf..HEAD`
> (2ca75be R-4 span overlap, 6a0937e ADR-0084 faq tier, e58fcf0 docs, 6c150a3 R-4 v2 distinct subjects),
> with the pass-1 questions re-checked over `git diff origin/ci...HEAD`.
> Not edited, as instructed: `kb_faq_golden_run.py`, `test_kb_faq_golden_score.py`, the spec HTML,
> `TECHDEBT.md`, `tracker.md`. No commit, no stash, no kind, no CI.
> **Concurrency note:** the stage-2 FAQ agent has uncommitted edits in the same working tree
> (`faq_regen.py`, `faq_regen_cli.py`, `faq_gate_text.py`, the fixture, `test_kb_faq_regen.py`). My edits
> to `faq_regen.py` and `test_kb_faq_regen.py` were applied on top of theirs (string replace on the current
> file, no overwrite). The orchestrator should check that both sets survive before committing.

## Verdict

**0 open P0–P1.** I found and patched one **P1** (ADR-0084 route could be reached without the opt-in and
without redaction) and one **P2** (regen `--apply` could archive FAQ that a misconfigured re-derive could not
replace), and fixed two P3. Each fix has a test that went red with the fix reverted. T-14/T-15/T-16 are still
pending (not gaps), so the spec is not 100% ✅ yet.

## Findings

| # | Sev | file:line | Description | Action |
|---|---|---|---|---|
| F-8 | **P1** | `ai/llm_service.py:46` (`_resolve_tier`), `operations/llm_generate.py:202-203` | **The `faq` (Anthropic) tier was reachable outside ADR-0084.** (1) `"faq"` was added to `_VALID_TIERS`, so any caller naming `model_tier="faq"` got it, for any tenant. The workflow op `llm_generate` takes `model_tier` **and** `feature` straight from user-authored op params, so a taught workflow with `model_tier: faq` sent its data to Sonnet with no tenant opt-in. (2) `llm_generate` calls `LLMService.complete` directly, not through the redacting gateway; with `feature: kb_derive` on an opted-in tenant it reached Sonnet **unredacted**. (The tenant_config override is safe: `config_tunables._VALID_LLM_TIERS` is light/standard/heavy only.) | **Fixed at the single door.** `llm_feature_tier.check_opt_in_route(tier, model_tier, metadata)` (+ `OPT_IN_TIERS`, `OptInRouteError(ValueError)`): an opt-in tier is accepted only when it came from the per-tenant opt-in (`model_tier='auto'`) **and** the call carries `redaction_policy_key`, which only `gateway.call_tool` stamps (after the caller's metadata merge, so it cannot be forged by a caller's metadata). Called in `LLMService.complete` and `llm_streaming` right after tier resolution, before anything is sent. Tests: `test_naming_the_faq_tier_never_reaches_a_model`, `test_the_opt_in_route_needs_the_redacting_gateway` (both red when the call is removed). |
| F-9 | P2 | `knowledge/faq_regen.py` `run` | `--apply` archives the failing machine FAQ (`_supersede`) and only then dispatches the re-derive. For a tenant opted into `faq` whose env is missing on the deploy, every section fails with `LLMTierNotConfiguredError`, so the re-derive writes nothing and the archived FAQ are not replaced. Archived is soft (recoverable), but users lose answers until someone notices. | `_preflight_derive_route(selections)`: resolves the derive tier of every tenant that will be regenerated **before** any write. Uses the public `opt_in_tier` + `get_llm_tier_config`, the same resolution the derive makes. Test: `test_apply_refuses_before_archiving_when_the_tenant_derive_route_is_unconfigured` (red when the call is removed: rows were archived). |
| F-10 | P3 | `knowledge/faq_derived.py` `hold_batch_duplicates` | The R-4 fix added `SELECT content FROM kb_document WHERE id = %s`, with no tenant filter, and it repeated a read the caller had already done (`publish_derived` passes the doc loaded by `gate.load_document`). | Uses the caller's `doc["content"]`, and otherwise the tenant-scoped canonical `gate.load_document`. Covered by the existing `test_kb_faq_gate_quality` hold tests (they pass `{"id": …}` only, so they exercise the fallback). |
| F-11 | P3 | `knowledge/faq_span_overlap.py:28` vs `ai/eval/thresholds.yaml:342` | The gate's `SPAN_TOKEN_OVERLAP_MIN = 0.5` and the golden's `span_token_overlap_min: 0.5` are two copies of one number. Changing one alone would measure "same answer" one way and enforce it another. | Pin test `test_gate_and_golden_share_one_span_overlap_floor` (red when the constant is changed to 0.6). |
| F-12 | P3 | `ai/eval/kb_faq_golden_score.py` | The runner now records `settle` (`yielded`/`zero_yield`/`timeout`/`document_not_ready`/`truncated`), but no scorer or report reads it. A timed-out document counts as a genuine zero-yield document in coverage. That fails safe (coverage drops), but the cause is not attributed in `scores.json`. | Not fixed: the scorer is on the measurement path and its test is locked. Proposed TD. |
| F-13 | P3 | `faq_gate_text.distinct_subjects` (R-4 v2) | By design (as documented) it releases a reworded twin when one question uses a content-light word the other lacks and the document contains, e.g. "Số ngày nghỉ phép …" vs "Nhân viên được nghỉ phép bao nhiêu ngày?" (`số`). That costs one extra FAQ, not a wrong answer. The kind dry-run after the fix held 16 pairs, 15 of them genuine. | Accepted trade-off. Proposed TD: measure it on the golden `intra_doc_duplicate_rate` and move such words into the fixture if the rate rises. |
| F-14 | P3 | uncommitted stage-2 edit: fixture `question_number_words` | `năm` (five / year), `tư` (fourth / private, as in "tư vấn"), `đầu`/`cuối` (first/last, or beginning/end) are ambiguous syllables. They only matter when the word is **absent** from the document (a word in the document already counts), so the impact is small. | Reported to the orchestrator. I did not touch it (another agent's live file). |

### §8.2-5 must-answer questions

- **(a) Symptom patch or growing special case?** No.
  - F-8 is one data-driven rule at the gateway door, keyed on `FEATURE_OPT_IN_TIER`. It has no tier name or feature name hard-coded.
  - R-4 v1/v2 vocabularies are fixture data (`question_template_words`, plus the pending `question_number_words`).
  - Gate and golden share `select_batch_holds` / `spans_overlap` / `norm_text`.
- **(b) Drift?** No. Every file maps to R-4, R-5 (ADR-0084 tier), R-6, R-1 (golden) or R-7. My patches touch R-4/R-5/R-6 only.
- **(c) Unconfirmed symbols?** All grep-confirmed:
  - `gateway.call_tool` stamps `md["redaction_policy_key"]` after `md.update(metadata)` (gateway.py:162-168).
  - `opt_in_tier`, `get_llm_tier_config`, `LLMTierNotConfiguredError`.
  - `faq_gen.FEATURE == "kb_derive"`.
  - `gate.load_document` returns `content` (`_DOC_SQL`).
  - `llm_streaming` calls `svc._resolve_tier_config` and has `metadata` in scope.
- **(d) Template and canonical path?** Yes. The route check sits next to `_resolve_tier_config` in the single model door (blocking + streaming). The regen preflight reuses the derive's own resolution.

### Key questions from the brief

**(a) ADR-0084 safety** — after F-8:

| Question | Answer |
|---|---|
| Other features reaching Anthropic? | Only `kb_derive` has an opt-in tier. Naming `faq` is refused (any feature or tenant). `kb_derive` named without the gateway is refused. |
| Unlisted tenants? | `opt_in_tier` returns `None` unless the tenant is listed in the platform setting. That setting is editable only with `admin_flags.manage` (`routes_admin_kb_settings`), and every change is audited. |
| Fallback / auto-failover? | None. The `faq` tier has no defaults (`_LLM_EXPLICIT_TIERS`). A half-set config raises `LLMTierNotConfiguredError` before any call. `complete` resolves the tier once and never switches provider in the retry loop. `faq_gen` records the error per section and never falls back to H100. |
| Redaction fail-closed? | `Redactor.redact` runs before the call, and an exception propagates. Leftover sentinels drop the whole section (`faq_gen._llm_section`). F-8 makes the redacting gateway mandatory for this tier. |
| Key never logged? | The anthropic key is read from `Settings` inside `_invoke_anthropic`. `_explicit_tier_config` messages name env keys, not values. Audit metadata adds `provider` only. |
| Misconfig corrupts FAQs? | Derive: no. `publish_derived` retracts only on a source hash change, never on missing proposals, so a zero-yield derive leaves existing FAQs as they are. Regen `--apply`: was possible (F-9), now refused before any write. |
| Opt-in read when the DB is down | `kb_settings_store.effective` falls back to the seed (`""`), i.e. H100. That is the safe direction (never external), but the `opt_in_tier` docstring says "fail loud". Documented here, not changed. |

**(b) R-4 v2**

- It holds real twins: the dry-run on kind held 15 genuine rewordings or byte-identical questions. Tests: `_TWINS` plus `test_a_reworded_twin_with_the_same_answer_span_is_held`.
- It releases distinct subjects: `_DISTINCT` (products, roles, paid/unpaid, within/after, row numbers) and `_TRAVEL_PAIRS`.
- Gate and golden use ONE implementation: `kb_faq_golden_metrics.near_duplicates` calls `faq_derived.select_batch_holds`, `spans_overlap` is re-exported from the gate module (`test_gate_and_golden_share_one_overlap_definition`), and `norm_text` delegates. The one duplicated number is now pinned (F-11).
- There are no per-case constants: the vocabularies are fixture data and τ is the `kb.faq.near_dup_tau` setting, read by both sides.

**(c) Regen**

- Human-touched rows are protected byte for byte. This is unchanged since pass 1: `protected` rows are anchors only and are never written, and `test_apply_regenerates_without_touching_human_faqs_and_is_idempotent` passes.
- `--apply` is idempotent: archived, held and flagged rows are not re-selected, and the second run changes 0 rows.
- The new skip reporting writes nothing.

**(d) Temporal determinism**

- `kb_derive_workflow.py` and `kb_ingest_workflow.py` import only `temporalio` and stdlib at module level.
- `activities/kb_derive.py` imports only `from . import register` at module level; the knowledge modules load inside the activity body.
- New module-level imports in the branch:
  - `faq_publish → faq_derived, faq_regen`: no prometheus, no network.
  - `kb_faq_golden_metrics → faq_span_overlap`: eval only.
  - `faq_revise → metrics_extra`: already on origin/ci, and not reachable from a workflow module.
- `metrics_extra` is registered in `worker._start_metrics_endpoint`, outside the sandbox.
- Nothing new is rejected.

**(e) LOC (whole diff)**

- Every hand-written `.py`/`.ts`/`.tsx` file is within budget. Only `contracts/generated/*` is over budget, and it is exempt (`is_generated_file`).
- After this pass: `llm_service.py` 500/500, `llm_feature_tier.py` 93, `llm_streaming.py` 348, `faq_derived.py` 493, `faq_regen.py` 348.
- Tests: `test_kb_faq_gate_quality.py` 577, `test_kb_faq_regen.py` 344, `test_kb_derive_faq_tier.py` 274.

## Scope (R/T)

| R / T | Status |
|---|---|
| R-1 golden (T-1, T-2; runner settle/truncation; scorer near_dup via the gate policy) | ✅ code + tests. Measurement T-11 done per 6c150a3. F-12 is a TD. |
| R-2 context | ✅ (unchanged) |
| R-3 gate heading-only / missing qualifier | ✅ (unchanged) |
| R-4 v1 span overlap + v2 distinct subjects | ✅ gate + regen + golden on one policy. The kind dry-run shows 16 held (15 genuine; the 1 wrong one is addressed by the uncommitted number-words follow-up). |
| R-5 variants + ADR-0084 `faq` tier | ✅ after F-8. Code, settings, admin panel, values-local (api + worker). CI `env.ci` mirror is T-15. |
| R-6 regen | ✅ after F-9. The `--apply` on kind is T-14 ⬜. |
| R-7 URL stub / max_tokens metric | ✅ |
| R-8 … R-15 | ✅ as in pass 1 (unchanged since) |
| T-14 / T-15 / T-16 | ⬜ pending (planned, not gaps) |

## Boundaries (both sides, field by field) — new since pass 1

| Contract | Side A | Side B | Result |
|---|---|---|---|
| `kb.faq.faq_tier_tenants` setting ↔ panel ↔ router | `SettingDef(kind="str", pattern=FAQ_TIER_TENANTS_PATTERN, max_len=500, group="ingest", env_key="")`; `_check_cross_field` refuses a non-empty list while `get_llm_tier_config("faq")` raises (422) | `KbSettingsPanel.COPY` has the key; `KbSettingRow` renders `kind: str` (same as `kb.rerank.model`); `llm_feature_tier.opt_in_tier` → `tenant_list(effective(key))` | ✅ Same parser (`tenant_list`) on save and on read. Audited (`admin.kb_setting.set`). |
| `faq` tier env ↔ `get_llm_tier_config` ↔ `LLMService` | values-local api + worker: `LLM_PROVIDER_FAQ=anthropic`, `LLM_MODEL_FAQ=claude-sonnet-4-6`, no `EXTRA_BODY` | `_explicit_tier_config` → `{provider, base_url, model, api_key, image_mode, extra_body}`, the same keys as the shared tiers; `complete` dispatches on `provider` | ✅ The anthropic path ignores `extra_body`, and an `EXTRA_BODY_FAQ` value is refused at config time. The per-call `reasoning_effort` does not reach anthropic (test). |
| gateway metadata ↔ route check | `call_tool`: `md["redaction_policy_key"] = f"{domain}/{feature}"` stamped after the caller merge | `check_opt_in_route` reads `metadata["redaction_policy_key"]` | ✅ (F-8) |
| `ai_invocations` ↔ audit metadata | `LLMService._audit(metadata={…, "provider": provider})` | `ai_invocations.provider/model/input_tokens/output_tokens/cost_usd/redaction_applied` | ✅ `test_route_redacts_drops_extra_body_and_audits` asserts the row on PG. |
| golden `near_duplicates` ↔ gate `select_batch_holds` | rows `{id:int, question, answer, answer_spans}`, pairs `{a, b, sim}`, `document_text=run_norm` (already normalised; `norm_text` is idempotent), `token_overlap_min` from thresholds | `select_batch_holds(rows, pairs, tau, anchors=(), *, document_text, token_overlap_min)` | ✅ Note: `int(f["id"])` assumes numeric FAQ ids (true for `/kb/faq`). |
| regen report ↔ CLI | `run` → `skipped`, `skipped_by_document`, (+ uncommitted `skipped_by_reason`) | `faq_regen_cli._print` reads the same keys | ✅ |
| runner `settle` ↔ scorer/report | `results.jsonl: settle, derive_s, truncations` | not consumed | ⚠ F-12 (TD) |

## Tech freshness

| Dependency | Status |
|---|---|
| anthropic model id `claude-sonnet-4-6` | Config only (values-local); the code holds no model id. Pricing in `llm_cost` matches the test (3 / 15 USD per Mtok). The id itself was not re-verified against the provider in this pass: `unverified`, and the worker call on kind is the proof (T-14). |
| PyYAML (used by the new pin test) | Already a dependency (thresholds loader). No new library. |
| No new libraries in this pass | — |

## Patches (files changed by this pass)

- `services/runtime/ai/llm_feature_tier.py`: `OPT_IN_TIERS`, `OptInRouteError`, `check_opt_in_route` (F-8).
- `services/runtime/ai/llm_service.py`: imports `check_opt_in_route` and calls it in `complete` after tier resolution. The comment is compacted, so the file stays at 500/500 LOC (F-8).
- `services/runtime/ai/llm_streaming.py`: the same check on the streaming path (F-8).
- `services/runtime/knowledge/faq_regen.py`: `_preflight_derive_route`, called before the first write in `run` (F-9).
- `services/runtime/knowledge/faq_derived.py`: the source text for the hold comes from the doc dict or tenant-scoped `gate.load_document` (F-10).
- `services/tests/test_kb_derive_faq_tier.py`: +2 tests (F-8).
- `services/tests/test_kb_faq_regen.py`: +1 test (F-9).
- `services/tests/test_kb_faq_gate_quality.py`: +1 pin test (F-11).

**Red when reverted** (real run: each fix sed-reverted, then restored):

- `4 failed`: the 2 F-8 tests, the F-9 test and the F-11 test (constant changed to 0.6).
- After restoring: `4 passed`.

## Test results (real output, PG 5434, `-n 0`, after the patches)

- `test_kb_derive_faq_tier`, `test_kb_faq_regen`, `test_kb_faq_gate_quality`, `test_llm_service*`, `test_llm_generate_op`, `test_sot_closeout_a1_tenant_config`: **139 passed**.
- `test_kb_faq*.py` (23 files, 2 chunks): **385 passed · 95 passed**. This includes the stage-2 agent's uncommitted edits present in the tree at the time.
- `test_ai_gateway`, `test_kb_settings_*`, `test_llm_extra_body`, `test_llm_structured_fallback`, `test_kb_release_check*`, `test_kb_derive*`, `test_worker_metrics_endpoint`, `test_llm_cost`, guard engine: **236 passed**.
- Streaming and chat gateway (`test_gateway_stream_unredact`, `test_chat_gateway_routes`, every test file using `llm_streaming`/`complete_stream`): **307 passed**.
- `ruff check` on every file I changed: All checks passed.
- `scripts/secret-scan.sh` on the 8 files I changed: **BLOCK=0 WARN=0 INFO=2, CLEAN**.
- FE: not touched in this pass. The only FE change since pass 1 is one `COPY` entry in `KbSettingsPanel.tsx`, so `vitest`/`check:fe` were not re-run.

## Proposed TD (orchestrator assigns ids)

| Sev | Area | Description | Proposed fix |
|---|---|---|---|
| P3 | eval | The FAQ golden scorer ignores the runner's `settle` field, so a `timeout`/`truncated` document is scored as a genuine zero-yield one (F-12). | Report `settle` counts in `scores.json: overall` and make a `timeout` NOT_CHECKABLE in `kb_release_check_faq`. |
| P3 | worker | R-4 v2 releases reworded twins that differ by one content-light word the document contains (e.g. `số`) (F-13). | Track `intra_doc_duplicate_rate` per run, and grow `question_template_words` from the held/released pairs HR reviews. |
| P3 | worker | `question_number_words` (uncommitted) contains ambiguous syllables (`năm`, `tư`, `đầu`, `cuối`) (F-14). | Count a number word only next to a selector noun (`thứ`, `cấp`, `dòng`, `trường hợp`), or drop the ambiguous ones. |
| P3 | worker | `opt_in_tier` reads the setting through `effective`, which falls back to the seed on a store error. That is safe (H100), but the docstring promises fail-loud. | Align the docstring, or read the setting with a raising accessor. |
| P2 | worker | `llm_generate` (workflow op) calls `LLMService.complete` with user-chosen `feature`/`model_tier`, bypassing the redacting gateway for every tier. This predates the branch; F-8 closes only the external `faq` route. | Route `llm_generate` through `gateway` redaction (or a redacted `complete` wrapper) and validate `feature` against `FEATURE_TIER`. |

## Still pending (not gaps)

- T-14: regen `--apply` on kind, then measure the golden again.
- T-15: CI `env.ci` must carry `LLM_PROVIDER_FAQ`/`LLM_MODEL_FAQ` on **both** api (the save check) and worker (the call), with `ANTHROPIC_API_KEY` from Vault on the worker.
- T-16: docs, tracker, TECHDEBT, the final full E2E, then the security scan and commit.
