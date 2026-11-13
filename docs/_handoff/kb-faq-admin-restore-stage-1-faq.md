# kb-faq-admin-restore — Stage 1 · agent `faq` (T-3, T-8)

> Spec `docs/specs/kb-faq-admin-restore.html` R-2, R-3, R-4, R-5 (code part), OQ-4/OQ-8 · RCA F-2/F-3/F-6, §2.2.
> Harness components: **Validation** (gate R-3/R-4), **Context** (R-2), **Governance** (variants as audited data, R-5).

## 1. Files changed (all inside my FILES TO WRITE, plus one test outside — see §7)

| File | Change | LOC (budget) |
|---|---|---|
| `services/runtime/knowledge/faq_gate_text.py` | **new** — `is_heading_only`, `missing_qualifiers`, `qualifiers_of`, `load_vocabulary` | 187 (500) |
| `services/runtime/knowledge/faq_qualifier.fixture.json` | **new** — qualifier vocabulary (data) | — |
| `services/runtime/knowledge/faq_gate.py` | 2 reasons + `REVISABLE_REASONS`; `verify_answer_quality`, `verify_proposal`, `_qualifier_scopes` | 473 (500) |
| `services/runtime/knowledge/faq_derived.py` | R-4: `gate_score`, `select_batch_holds` (pure), `hold_batch_duplicates` | 442 (500) |
| `services/runtime/knowledge/faq_gen.py` | prompt/tool moved out; `_llm_section(context=, options=)`; `propose_for_sections(document_title=)` | 430 (was 499; 500) |
| `services/runtime/knowledge/faq_gen_context.py` | **new** — `SectionContext`, `build_context`, `span_lead_in`, `qualifier_context`, `heading_lines`, `DeriveOptions`, `derive_options`, `derive_payload` | 185 |
| `services/runtime/knowledge/faq_gen_prompts.py` | **new** — variant A (= v2 `a51e47ba`, byte-identical, verified by `diff`) and B (= v2 `6cf1bc79`, verbatim from `/Users/koi/Documents/workspaces/frt-aix-bo` `git show 6cf1bc79:services/runtime/knowledge/faq_gen.py`) | 196 |
| `services/runtime/kb_settings_store.py` | 5 keys (below) | 265 |
| `services/runtime/ai/gateway.py` | `call_tool(extra_body=, max_tokens=)` + `with_extra_body()` (OQ-4) | 330 |
| `services/tests/test_kb_faq_gate_quality.py` | **new** — 27 tests | 330 (800) |
| `services/tests/test_kb_faq_gen_context.py` | **new** — 17 tests | 254 (800) |
| `services/tests/test_kb_settings_admin.py` | `_EDITABLE` += 5 keys; new class `TestFaqVariantSettings` (8 tests) | 288 |
| `services/tests/test_kb_faq_aspects.py` | ⚠ outside my list: the pinned `REVISABLE_REASONS == (…)` tuple updated to the spec value (R-3 says both reasons enter it). 4-line change. | 520 |

No file is in `scripts/.code-health-size-baseline.tsv`; every file is under its budget.

## 2. Contracts as shipped

### `faq_gate_text` (imported by agent `golden`)
```python
is_heading_only(answer: str, *, context_lines: Sequence[str] = (), min_words: int | None = None) -> bool
missing_qualifiers(question: str, context: str, *, scopes: Sequence[ScopeRow] = ()) -> list[str]
qualifiers_of(text: str, *, scopes: Sequence[ScopeRow] = ()) -> dict[str, dict[str, str]]  # helper
```
- `is_heading_only`: True when **every** line of `answer` (spans joined by `\n`, as `faq_store.answer_from_spans`) ends with `:`/`：` or equals (folded, list furniture `## 1. a) - •` and edge punctuation stripped) a line of `context_lines`; or when the whole answer has fewer than `min_words` words (`None` ⇒ setting `kb.faq.answer_min_words`, default 2; pass `min_words=0` to skip the setting read). Empty answer ⇒ False (`answer_empty` owns it). `context_lines` should be heading-SHAPED lines only (`faq_gen_context.heading_lines`).
- `missing_qualifiers`: `context` = heading chain + lead-in(s), one per line (`faq_gen_context.qualifier_context`). Returns the sorted labels (e.g. `["level 2"]`) of every qualifier CATEGORY the context names that the question does not satisfy. A category is satisfied by any shared value, or — when the context names ≥2 values of it (enumeration/range) — by any value of that category. `scopes` (optional keyword, extension of the brief's 2-arg contract, 2-arg calls unchanged) adds business-unit needles via `kb_scope.match_explicit_scopes`.
- Vocabulary: `faq_qualifier.fixture.json` — `numbered` (rank: level/lv/lvl/cấp/bậc/grade/band + number; synonyms) and `terms` (employment / role / workplace / gender categories). Folding = `kb_scope.fold` (one authority). CBNV/nhân viên/"đối tượng"/"vai trò" are deliberately **not** qualifiers (they never make a question incomplete; the RCA v2-Sonnet "Nhân viên level 2 …" question must pass) — rationale in the fixture `_doc`.

### Gate (`faq_gate`)
- Reasons: `REASON_ANSWER_HEADING_ONLY = "answer_heading_only"`, `REASON_QUESTION_MISSING_QUALIFIER = "question_missing_qualifier"`, both in `REASONS` and `REVISABLE_REASONS` (now 4 entries).
- `verify_answer_quality(question, answer_spans, *, heading_lines, qualifier_context, scopes, min_words) -> GateOutcome` (pure).
- `verify_proposal(conn, tenant_id, sections, proposal, doc_scope_ids=()) -> GateOutcome` — the publish path's single call: `verify_spans` (against `section_text` only) → then 1b. Curated HR rows (`proposer='curated'`) skip 1b. Business units of the document's own scopes (+ ancestors, `kb_scope_tree.ancestor_chain`) are not required in the question.
- Boundary: reason string → `kb_gate_log.reason_code` (no CHECK on reason, verified in `_kb_vocab`) → FE `GateLogTab` via `gateReasonLabel` (`lib/kbFaqLabels.ts`, **not** `lib/labels.ts`; unknown codes render raw). `FaqFilters` filters by status only (server vocabulary) — no reason mapping there.

### R-4 (`faq_derived.hold_batch_duplicates(conn, tenant_id, doc, report, *, actor, version="") -> list[int]`)
- Over `report.published_faq_ids` of ONE document batch: pairwise question cosine (same SQL shape as `_NEAREST_SQL`), τ = `kb.faq.near_dup_tau`. Best-first by `gate_score = (not heading-only, answer word count)`, tie → older id. A row ≥ τ to a kept row is held **unless the two questions name different qualifiers** (`missing_qualifiers` either way — "level 2" vs "level 4": R-11's "same words, different entitlement").
- Held row: `status='candidate'`, `approval_stage_id=NULL` (out of the chain ⇒ neither `approve_document` nor T1 releases it), `needs_dup_review=TRUE`, `near_dup_of=<kept>`, `near_dup_score`, revision note, journal `decision='superseded'`, `reason_code='duplicate'`. Removed from `report.published_faq_ids`, appended to `report.needs_review_ids`. Cross-document pairs untouched (v2 flag-only path in `sync`).

### Settings keys (`kb_settings_store`, group `ingest` = panel "Nạp tài liệu và FAQ" on `/admin/settings`, audited by the existing `admin.kb_setting.set` path)
| key | kind | default | validation |
|---|---|---|---|
| `kb.faq.prompt_variant` | enum | `A` | `A`, `B` |
| `kb.faq.reasoning_effort` | enum | `none` | `none`, `low`, `medium` |
| `kb.faq.max_tokens` | int | 4096 | 256–16384 |
| `kb.faq.context` | bool | `true` | — (R-2 on/off for the V0/V1 matrix) |
| `kb.faq.answer_min_words` | int | 2 | 1–20 |

`env_key=""` — admin/DB-only knobs seeded by a code default (AD-faq-4).

### Gateway override shape (OQ-4)
```python
call_tool(llm, *, feature, system_prompt, payload, tool, policy, tenant_id="", locale=None,
          metadata=None, restore=True, extra_body: dict | None = None, max_tokens: int | None = None)
```
`faq_gen` sends `extra_body={"reasoning_effort": <kb.faq.reasoning_effort>}` and `max_tokens=<kb.faq.max_tokens>` for feature `kb_derive` only. `with_extra_body(llm, extra)` returns a per-call subclass instance of the caller's `LLMService` whose `_invoke_openai_compat` merges `extra` OVER `tier_cfg["extra_body"]` (so the TD-0310 recover retry keeps it); the tier dict / env are never mutated. Reserved keys (`config_llm._EXTRA_BODY_RESERVED`) raise `ValueError`. A non-LLMService double is returned unchanged (tests only). `faq_revise` (re-ask) still uses the tier default — not in scope.

### R-2 payload (`faq_gen._llm_section`)
`{document_title?, heading_chain?, lead_in?, section_path, section_text[:6000]}` — empty context fields omitted; `kb.faq.context=false` ⇒ exactly `{section_path, section_text}` (v2). Prompt rules unchanged.

## 3. Tests (real output, PG `127.0.0.1:5434/agentos_test`, `-n 0`)
```
pytest services/tests/test_kb_faq_gen_context.py              → 17 passed in 3.25s
pytest services/tests/test_kb_faq_gate_quality.py             → 27 passed in 4.15s
pytest services/tests/test_kb_faq*.py services/tests/test_kb_settings*.py
                                                              → 2 failed, 458 passed in 73.88s
```
The 2 reds are NOT from this slice (evidence in the working tree, other stage-1 agents' WIP):
- `test_kb_faq_derived.py::test_tau_is_not_in_the_release_gate_thresholds_file` — `thresholds.yaml` (agent `golden`) now contains `near_dup_tau_fallback` / `intra_doc_near_dup_rate_max`, which this R-26 test forbids. Orchestrator: golden must rename the keys or the test must be revisited with B (the test pins "τ never in the release gate").
- `test_kb_faq_lifecycle_doors.py::test_the_author_cannot_approve_their_own_faq_whatever_their_role` — four-eyes default OFF (agent `sod`, OQ-1 b) — expected consequence of T-7; that test must move to `no_self_edit`.
Wiring verification (scratch worktree `tmp/wt-faq-wiring`, patches of §7 applied): `test_kb_faq_gate_wiring.py` 2 passed; red (2 failed) with the original `faq_publish.py`. Same FAQ/settings suites + `test_faq_clean`, `test_kb_sheet_markdown`, `test_kb_tone_observe_only`, `test_kb_ocr_faq_trigger`, `test_kb_pack_seed`, `test_kb_silent_zero_metrics` with the patch: 2 failed (the same two above), 586 passed. Remaining 156 `test_kb_*.py` with the patch (4 chunks): 9 failed / 1187 passed · 802 passed, 4 skipped · 1174 passed · 934 passed, 1 skipped. The 9 reds (`test_kb_chat_intent_routes.py` ×7, `test_kb_doc_link.py::TestRoutes::test_requires_kb_admin`, `test_kb_approval_chain_category.py::test_the_stage_admin_surface_is_gated_by_kb_admin`) are **pre-existing**: the identical 9 fail on a clean `origin/ci` worktree (`9 failed, 68 passed`; worktree removed after). Branch adds no net-new failure.

Other gates: `ruff` clean on my files; all lines ≤ 100 chars; `scripts/secret-scan.sh <my files>` → CLEAN (BLOCK=0 WARN=0); `lint-guardrails.sh` — no finding on my files (its 1 BLOCK is `fixtures/kb_faq_golden/heldout_aspects.json`, agent golden: legacy name "agent").
FE: patches in §7 type-check (`tsc --noEmit` clean) and lint (`eslint --quiet` clean) in the scratch worktree.

## 4. Context7 / versions
No new library. vLLM `reasoning_effort` (`none` ⇒ thinking off; `low|medium` ⇒ on) taken from spec §Design-9 (Context7 `/websites/vllm_ai_en_stable`, verified by the spec author); H100 vLLM build `unverified`.

## 5. Autonomous Decisions
- **AD-faq-1** Gate wiring lives in `faq_gate.verify_proposal` (one call), so `faq_publish` changes by 2 identical lines; the detector itself is shared with the golden (`faq_gate_text`).
- **AD-faq-2** Qualifier context = heading chain + preceding-section lead-in + the nearest `…:` line above the span INSIDE the section (covers both PDF layouts: clause-as-Khoản and flat section with several "Đối với … level N:" blocks). The document title is excluded (a BU-named title would false-block every question; applicability carries it). Document's own scopes + ancestors are not qualifiers.
- **AD-faq-3** R-4 does not hold a pair whose questions name different qualifiers (level 2 vs level 4) — keeps R-11's "same words, different entitlement" guarantee and the RCA doc-308 level-2/level-4 FAQs both publishable once R-3 forces the level into the question.
- **AD-faq-4** New keys have no env seed (`env_key=""`); code default is the seed. Adding env seeds would need `config_tunables` (not in scope) — proposed TD.
- **AD-faq-5** Variant B is the WHOLE 6cf1bc79 contract (prompt + forced-tool schema with plain `paraphrases` array), because A's schema `minItems 3` + description is the other half of rule 2b; mixing would be an unmeasured third variant.
- **AD-faq-6** R-2 on/off is a setting (`kb.faq.context`, default on) — needed for V0 vs V1 of §Design-6; the alternative (a payload flag from the workflow) would touch `kb_derive.py`/workflow and not be switchable without a run parameter.
- **AD-faq-7** R-4 hold point = the gate run (`publish_derived`), not `approve_document`: every generated FAQ passes there, held rows leave the chain (stage NULL), so the per-document release can no longer carry them; no change to `faq_approval.py` (owned by `sod`).
- **AD-faq-8** `answer_min_words` default 2 (only a single bare token is refused) — the conservative end for OQ-8's 0-false-block condition; T-11 measures it.

## 6. Guide paragraphs (only if the orchestrator applies the FE patch of §7)
- **VN** (`docs/guide/user-guide.html`, mục Cài đặt → Kho văn bản): "Nhóm *Nạp tài liệu và FAQ* có thêm năm tham số sinh FAQ: *Mẫu câu lệnh sinh FAQ* (A hiện tại, B bản thời Sonnet), *Mức suy luận khi sinh FAQ* (none/low/medium, chỉ áp cho bước sinh FAQ), *Giới hạn token đầu ra*, *Gửi ngữ cảnh mục* (tên văn bản, chuỗi tiêu đề, câu dẫn) và *Số từ tối thiểu của đáp án*. Mọi thay đổi có hiệu lực ở lần sinh kế tiếp, không cần triển khai lại, và được ghi kiểm toán. Ở tab Nhật ký cổng, FAQ bị từ chối có thể mang hai lý do mới: *Đáp án chỉ là tiêu đề* và *Câu hỏi thiếu điều kiện (cấp bậc/đối tượng)*. FAQ trùng gần với một FAQ khác của cùng văn bản được giữ ở trạng thái chờ, gắn cờ cần xem trùng, không xuất bản."
- **EN** (`docs/guide/agentops-user-guide.html`, Settings → Knowledge base): "The *Ingest and FAQ* group has five FAQ-generation settings: *FAQ prompt variant* (A current, B Sonnet-era), *FAQ reasoning effort* (none/low/medium, FAQ generation only), *output token limit*, *send section context* (document title, heading chain, lead-in) and *minimum answer words*. Changes apply to the next generation run without a redeploy and are audited. In the gate log a rejected FAQ can carry two new reasons: *answer is only a heading* and *question lacks the section's qualifier (level/audience)*. An FAQ that nearly duplicates another FAQ of the same document is held as a candidate, flagged for duplicate review, and not published."

## 7. NEEDED OUTSIDE MY FILE LIST — STOP-and-report (patches ready, verified in a scratch worktree)
Patches: `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/patch/`
1. **`services/runtime/knowledge/faq_publish.py`** (`faq_publish.patch`, 498 → 499 LOC) — **required for R-3/R-4 to act in production**: import `faq_derived`; replace both `gate.verify_spans(section["text"], proposal.answer_spans)` in `_gate_one_faq` with `gate.verify_proposal(conn, tenant_id, sections, proposal, scope_ids)`; after the FAQ loop of `publish_derived` add `faq_derived.hold_batch_duplicates(conn, tenant_id, doc, report, actor=actor, version=version)`. Add the wiring test `test_kb_faq_gate_wiring.py` (same folder) to `services/tests/` — red without the patch, green with it.
2. **`services/runtime/activities/kb_derive.py`** (owner: agent `ingest`; `kb_derive.patch`) — pass `document_title=str(doc.get("title") or "")` to `faq_gen.propose_for_sections`; without it `document_title` is never sent (heading chain + lead-in still are).
3. **`services/ui-v2/src/lib/kbFaqLabels.ts`** (`kbFaqLabels.patch`) — the static reason map is HERE, not in `lib/labels.ts`: add `answer_heading_only`, `question_missing_qualifier` VN labels. Without it the gate log shows the raw code (documented fallback).
4. *(optional, cosmetic)* **`services/ui-v2/src/components/admin/KbSettingsPanel.tsx`** (`KbSettingsPanel.patch`, 107 LOC) — VN label/hint for the 5 keys. The panel IS data-driven (rows come from `/admin/kb-settings`), so the keys already appear; without the patch they show the raw key as label. Per brief ("prefer no FE change if data-driven") not applied.
5. `services/tests/test_kb_faq_aspects.py` — already edited by me (see §1) because it pins the exact `REVISABLE_REASONS` tuple the spec changes; flagging for the orchestrator's conflict check (no other stage-1 agent lists it).

## 8. Open issues / proposed TD entries
- TD (P2, worker): `faq_revise` re-ask still uses the tier default `extra_body`/`max_tokens` and its prompt is span-only; for `question_missing_qualifier` a re-ask cannot fix the question, so it costs ≤2 bounded calls and ends in the same reject. Fix: let revise also return a corrected question, or exclude that reason from the revise loop after measuring on golden.
- TD (P3, worker): `kb.faq.*` variant knobs have no env seed (AD-faq-4); add `config_tunables` accessors if DevOps needs `env.ci` seeding.
- TD (P3, worker): `verify_proposal` reads `list_visible_scopes` once per FAQ (one small SELECT each); cache per `publish_derived` run if a large document shows it.
- Not done here (per brief): T-11 measurement; golden T-1/T-2 consume `faq_gate_text` as above.

---

## 9. Integration round (2026-10-22, requested by the orchestrator)

Files now owned and changed: `knowledge/faq_publish.py` (499 LOC), `activities/kb_derive.py` (ingest's module-level `metrics_extra` import kept), `ui-v2/src/lib/kbFaqLabels.ts`, `ui-v2/src/components/admin/KbSettingsPanel.tsx` (107 LOC), `services/tests/test_kb_faq_gate_wiring.py` (new). **No splitter file changed** (see 9.3).

1. `faq_publish.patch` + `test_kb_faq_gate_wiring.py` applied (`verify_proposal` ×2, `hold_batch_duplicates` after the FAQ loop).
2. `kb_derive.patch` applied: `document_title=str(doc.get("title") or "")`.
3. `kbFaqLabels.patch` (2 reason labels) and `KbSettingsPanel.patch` (VN label + hint for the 5 keys) applied. The guide paragraphs in §6 now apply.
4. `faq_gen._llm_section` calls `metrics_extra.record_derive_max_tokens_hit(outcome.usage, max_tokens=opts.max_tokens, feature=FEATURE)`. `opts.max_tokens` is `kb.faq.max_tokens`, the same value passed to `call_tool(max_tokens=…)`. New end-to-end test (`test_cap_and_thinking_reach_the_endpoint_and_a_cap_hit_is_counted`) goes through the REAL gateway + `LLMService` with `invoke_openai_compat` captured: the request carries `max_tokens=6000` and `extra_body={"reasoning_effort": "low"}` from the settings, the counter `agentos_kb_derive_max_tokens_hit_total{feature="kb_derive"}` increments when output reaches the cap, and the tier's own `extra_body` is untouched.

### 9.1 OQ-8 blocker — §13.3

**Reproduce.** Scratch script `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/repro/sonnet_flags.py` uses golden's own loaders and scorer (`kb_faq_golden_data`, `kb_faq_golden_metrics.DocText/heading_only/missing`, `usable_references`), with the local data in `tmp/kb-faq-golden-data` and the 13 own-Sonnet docs. Before the fix: `flagged 16 / 219`, the exact ids golden reported.

**Groups, root cause by layer.**

| Group | FAQ | Count | Layer · file | Root cause | Why it was not caught |
|---|---|---|---|---|---|
| A | doc 8: 160–162, 164–172 · doc 92: 1672–1673 | 14 | Context/Validation · `faq_gen_context.qualifier_context` | Any qualifier above the answer was required, including an audience the WHOLE article or document is about: Điều 6 "…cán bộ quản lý…", a pharmacist-only salary table "Level dược sĩ". Such a qualifier separates nothing inside the document. Doc 8: role has 1 value document-wide. Doc 92: 1 role value. Doc 308: rank has level 2/3/4. | The synthetic fixtures only had contrasting blocks (level 2 + level 4). |
| B | 737 | 1 | Validation · `faq_gate_text` | Every line ending in `:` counted as a lead-in, including `"Đối tượng áp dụng: <content> … theo quy định:"`. | No `label: value …:` example. |
| C | 1047 | 1 | Validation · `faq_gate_text` | The word-minimum also judged a value listed under a lead-in (`"… bao gồm:"` → `"iPhone"`). | Min-words test used a stand-alone token only. |

**Fix, once per group, generic.**
- A: `SectionContext.document_text` (all section texts, never sent to the model). `qualifier_context(ctx, text, spans, *, scopes=())` keeps a category only when the document contrasts it (≥2 values of that category in the document) and returns the required qualifiers as labels, one per line. `missing_qualifiers` re-reads them; `test_every_fixture_label_reads_back_as_its_own_qualifier` pins that round trip. Golden's call (`qualifier_context(ctx, text, spans)` → `missing_qualifiers(q, ctx_str)`) is unchanged, so gate and golden still use ONE definition. `heading_lines` now builds from the raw lines and no longer goes through `qualifier_context`.
- B: a `…:` line is a lead-in only when it is BARE: no inner `label:` followed by ≥2 words.
- C: the word minimum is skipped when the heading context holds a bare lead-in (the answer is an enumerated value). On its own, `"iPhone"` with `min_words=2` is still heading-only.
- No threshold changed (`kb.faq.answer_min_words` still 2), no id or document special-cased.

**Re-measure.**
- After the fix: `flagged 0 / 219` (same script).
- Doc-308 v3-Gemma (`repro/doc308.py`): 3998 HEADING + `level 2`, 4003 HEADING + `level 4`, 3999 `['level 2']`, 4000 `['level 2']` — all still caught. 4001/4002 (questions that name level 3) pass.

**Tests red when reverted** (`test_kb_faq_gate_quality.py`):
- `test_an_audience_the_whole_article_is_about_is_not_a_missing_qualifier`: shown red with the contrast reverted.
- `test_an_audience_the_document_contrasts_is_still_required`
- `test_a_label_value_line_ending_in_a_colon_is_content`: shown red with the bare-lead-in rule reverted.
- `test_a_short_value_listed_under_a_lead_in_is_content`
- `test_every_fixture_label_reads_back_as_its_own_qualifier`
- The BU test now uses a document that names two units; a single-unit document no longer requires its unit (consistent with group A).

Known trade-off (for B): a document entirely about one audience no longer forces that audience into each question. The FAQ is still served only within the document's applicability, but within that scope an employee of another audience could read it. This matches v2-Sonnet behaviour and OQ-8.

### 9.2 Collateral: golden fixture — action for `golden` (outside my files)
`test_kb_faq_golden_score.py::test_any_threshold_miss_exits_non_zero[faqs1-self_contained_rate]` now fails. Its `_POLICY` names only "level 2", so under group A's rule nothing contrasts and the dropped level is no longer a miss. One-line fix, verified in a temporary copy (17 passed, copy deleted): change `"Điều 1. Chế độ hỗ trợ\n"` to `"Điều 1. Chế độ hỗ trợ cho CBNV level 2 và level 4\n"`. That keeps the section ords, and the `level 2` question in `GOOD` still passes.

### 9.3 Not changed: the splitter
Doc 8 attributes Điều-7 / "III. ĐIỀU KHOẢN THI HÀNH" content to `Điều 6 › Khoản n`. Two causes in `knowledge/structure.py`:
- a wrapped cross-reference line `"Điều 6 dưới đây."` opens a bogus `Điều 6`;
- the Roman part heading `III. …` is not a marker.

The OQ-8 fix does not depend on it. Changing the splitter re-hashes the sections of every stored document: `load_sections` would skip mismatching sections, and FAQs would need a rebind. That blast radius is outside T-3/T-8.
- **Proposed TD (P2, worker):** "splitter: heading-shape guard for Điều/Chương/Mục like `_PHU_LUC_RE`; Roman part headings; plan a rebind/backfill". Until then the R-2 heading chain can show a wrong article title for such PDFs, as `section_path` already did in v2.

### 9.4 Exit gate (real output, PG 5434, `-n 0`)
```
test_kb_faq_gate_quality.py + test_kb_faq_gen_context.py + test_kb_faq_gate_wiring.py → 52 passed
test_kb_faq*.py + test_kb_settings*.py (24 files, 2 chunks) → 1 failed, 225 passed · 271 passed
  red: test_kb_faq_golden_score.py::test_any_threshold_miss_exits_non_zero[faqs1-self_contained_rate] (§9.2)
  (the earlier tau-in-thresholds and lifecycle_doors reds now pass)
cd services/ui-v2 && npm run check:fe → rc=0
ruff (my files) → All checks passed · secret-scan (all touched files) → CLEAN
```
