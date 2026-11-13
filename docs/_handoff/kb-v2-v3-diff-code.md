# KB chatbot ("Tím"): code diff between v2 and v3, to plan the port to one version

> **Owner:** KhoiPD@fpt.com · **Written:** 2026-10-21 · **Mode:** read-only analysis. Neither repo was edited.
> **v2:** `frt-aix-bo` @ `origin/ci` `a51e47ba`, fork point `4588cb94` (2026-10-14). **v3:** `agentos` @ `origin/ci` `aa9f6bb`, init `54d9eed`.
> **Method:** both trees were checked out as temporary worktrees. Every KB-pattern path was compared under `services/`, `contracts/` and `infra/helm` (589 paths in v2, 363 in v3, 296 in both). For each shared file, the numstat since the fork was computed on each side. Routes, tables, env keys, metrics and dependencies were extracted by grep. The v2 handoff `docs/_handoff/port-to-agentos-v3-since-4588cb94.md` (v2 `d3c229b7`) was read and re-verified against the code. It is correct in substance, but it misses the cases where v3 diverged on its own (§c.0).
> **Legend:** **v2-only** = the file exists only in v2 HEAD · **diverged** = both sides edited after the fork · **v2-delta** = v3 has only the codemod rename (±1–5 lines), so v2's changes apply cleanly after renaming · **v3-only** = keep it, v2 has no equivalent.

---

## (a) Summary table

| # | Area | v2 state (HEAD) | v3 state (HEAD) | Gap | Size | Port risk |
|---|---|---|---|---|---|---|
| 1 | Ingest: parsers, PDF text, OCR, tables, Excel | `pdf_text` (positioned text → MD), `pdf_pages`, `text_repair`, `doc_quality` content gate, **OCR via vision tier** + HITL review, `table_grid/header/explode/verify/ingest` → `kb_table`, `sheet_markdown` +280, `sheet_relabel`, `kb_reingest(+cli)`, `doc_ingest` +307, `source_parse` +234 | Fork-era ingest (pypdf only). Scanned PDF ⇒ refused. No table layer. | Big | **L** | Med: needs PyMuPDF and a VL model on the vision tier. v3 `naming-map` maps `kb_document.status` `ocr_review→processing`, which reconciles with v2's OCR state. |
| 2 | Chunking | `chunk_pack.py` (section packing R-8), `structure.py` +71 | Fork-era | Med | S | Low. Needs a re-ingest after the port. |
| 3 | Embedding | Same model. Adds `kb_intent_example.embedding_folded` + `text_folded` (migration `kb_intent_folded`) | `intfloat/multilingual-e5-base`, 768-dim, in-process ST 6.1.0. v3 only changed codemod lines. | Small | S | Low. Needs a re-embed job (TD-0520). |
| 4 | Retrieval: hybrid, RRF, rerank | `hybrid` +142/−85 (tenant-scope widening, support rows, rerank as the last step), `lexical_leg` +276, **`rerank.py` + `rerank_adapters.py` (vLLM/TEI)**, `kb_formulations`, `kb_evidence_admit`, `kb_topic_closure`, `kb_followup_topic`, `kb_scope_tree` | **Diverged:** `kb_acl_predicates.py` (TD-0314, one ACL fragment), RRF **leg champions** (TD-0330), `merge_formulation_hits` in `kb_answer_stages` (TD-0341) | Big, plus a 3-way merge | **L** | **High.** Two independent fixes for the same symptoms (§c.4). |
| 5 | Answer: `kb_answer`, verify, persona, tone, Tím address | Router/stages rewritten (+152/−196, +113/−79). Adds `kb_display` (single display gate), `kb_number_grounding`, `kb_verify_salvage`, `kb_condition_audit`, `kb_turn_outcome`, `kb_anaphora`, `kb_rewrite_standalone`, `kb_contact`, `kb_citation_compact`, `kb_cell_coords`, `kb_table_detect/planner` + `tools/kb_table_tools`, **`kb_address` (R-9)**. `kb_persona_copy` +148, `kb_tone` +129. Cache schema 3→4. | Fork-era spine. v3 changes: T1 own-wording (TD-0342), conflict tier `T1_conflict` (TD-0292), new tiers `G_input/T1_clarify/S_ask_limit` in metrics | Big | **L** | High. These are the core serve-path files, and both sides changed them. |
| 6 | FAQ: T1, lifecycle, approval chain | `kb_faq_evidence`, `kb_faq_gate`, `kb_faq_grounding`, `kb_faq_sql`, `kb_faq_paraphrase`; `faq_approval`, **`approval_chain` (data, per category)**, `approval_consistency`, `faq_actions/delete/derived/rebind/revise/tone_unflag/unservable`, `supersede_cascade`; `faq_lifecycle` +286, `faq_store` +184 | Fork-era T1 + lifecycle (`/kb/faq/*` acknowledge/restore/retract) | Big | **L** | Med. The approval chain must line up with v3 RBAC (`approval_consistency`). |
| 7 | Dictionary / abbreviations | `kb_shorthand` table + `kb_shorthand_store`, synonym groups (`group_id`), `kb_synonym_mining`, CSV/XLSX import, admin tab | `SHORTHAND` **hardcoded dict** in `ai/kb_query_norm.py:20` | Full feature | M | Low. v2 seeds from the same dict, which stays as the fail-safe. |
| 8 | Intent re-ask (clarify) | `kb_clarify` +258 (`MIN_REAL_OPTIONS=2`), `kb_clarify_terms`, `kb_intent_guards`, `kb_intent_sql`, `kb_intent_distribution` | Fork-era `kb_clarify`. **Separate v3 concept:** the **Intent Gateway** `services/runtime/intent/*` in front of `/kb/chat` (routes `kb:*` vs `workflow:*`, teach, status) | Big | M | **Naming collision.** v2 "intent" = T0 kNN inside KB. v3 "intent" = chat-surface router. Both are needed. |
| 9 | Guard on `kb_chat` | `guard/engine.py`: **`policy_fingerprint` in the verdict cache key** (R-38/TD-0577); `prompt.py` +32; temperature pinned to 0 | v3 adds `SURFACE_INTENT`, `INPUT_ONLY_SURFACES`, the cowork surface, `specs/guard.py`, the jailbreak-framing test. **No fingerprint** (verified: `grep fingerprint` = 0). | Small, but a correctness bug | S | Low. **Port first:** stale verdicts after a policy edit. |
| 10 | Feedback | `routes_kb_feedback` (admin review list + summary), `kb_feedback_store`, `kb_message.feedback_reason`, FE `FeedbackTab`, feedback regression lane | `POST /kb/messages/{id}/feedback` (👍/👎) only; no admin review | Med | M | Low |
| 11 | Unanswered queue | `routes_kb_unanswered` (list + category filter + **xlsx/csv export with a formula-injection guard**) | `GET /kb/unanswered` in `routes_kb_admin` | Small–Med | S | Low |
| 12 | Document store + FRT parent store | Doc detail/content/dependents, retire dialog, `POST /kb/documents/link` (QMS link), `allow_download`/`external_url`, `doc_lifecycle_journal`, categories (`kb_category`, AI suggest), worklist/quarantine; **`tenant_scope.py`** (child reads parent `frt`, from `tenants.parent_slug`) | Doc list/upload/patch/source only. `tenants` table **has no `parent_slug`** (v3 has org units in `workers/org_seed.py`) | Big | **L** | **High** for FRT parent: the v3 tenancy model differs (§e). |
| 13 | API routes | 66 KB routes, 29 v2-only (§c.13) | 37 KB routes, 1 v3-only (`POST /kb/chat/confirm`) | 29 routes | M | Low (generic BFF proxy). No KB contract in `contracts/openapi/agentos-core.yaml` on either side. |
| 14 | FE screens | KbAdmin has **11 tabs** (documents, faq, approval-stages, categories, dictionary, feedback, unanswered, quarantine, gate, scopes, sources). Around 48 v2-only components/libs (6.3k LOC), plus `LeaveRequestCard` in chat | KbAdmin has **6 tabs** (documents, faq, gate, scopes, sources, unanswered). Adds `IntentCards`, `KbChatIntent`, `kbIngestRefresh` | Big | **L** | Med. Watch the v3 token ratchet (`check:tokens`) and the `/bff` base path. |
| 15 | Eval | `thresholds.yaml` (22 gates, 9 sections), `kb_release_check` +276, `kb_feedback_lane`, `kb_tool_calc`, `kb_golden_{followup,quota,tiers,synth_guard,synth_parse,synth_split}`, `kb_eval_auth/db`; fixtures `kb_feedback_regression`, `kb_tool_calc`, `kb_retrieval_bench`, `pii_heldout`; baselines: strict 0.960/0.949, multiturn 0.944/0.933 | Fork-era golden run/score/report/release_check. v3 adds `intent_golden_*` + fixtures | Big | M | Med. Every number must be re-measured through `https://agentos.test:8443`. |
| 16 | Metrics | 35 v2-only `agentops_kb_*` (OCR, rerank, salvage, turn_outcome, address, display, table, tool…) | 4 v3-only: `kb_chat_intent_route_total`, `kb_conflict_blocked_total`, `kb_derive_empty_sections_total`, `kb_doc_date_missing_total` | Union of both | S | Low (rename `agentops_`→`agentos_`) |
| 17 | Config / env keys | +17 KB keys (§d) | None of them, except `KB_EVIDENCE_GATE_TAU` (pre-fork) | 17 keys | S | Med. Your preference is an admin UI for config, with env only seeding (memory). |
| 18 | Migrations / tables | 11 KB migrations. New tables `kb_category`, `kb_approval_stage`, `kb_shorthand`, `kb_faq_variant`, `kb_table`, `kb_table_row`, category-suggestion; new columns on `kb_document`, `kb_faq`, `kb_faq_revision`, `kb_gate_log`, `kb_message`, `kb_intent_example`, `kb_applicability`; `knowledge_policy_kb` +61, `kb_entity_layer` +38 | Fork-era KB schema (`knowledge_policy_kb*`, `kb_entity_layer`). v3 rule: no RENAME, final shape created directly. | Big | M | Med. Create the widened `uq_kb_approval_stage_*` (with `category_id`) directly. |

**Totals:** the v2-only KB code is about 34k LOC of non-test code (api 4.2k · ai/kb 9.2k · eval 1.7k · knowledge 9.1k · migrations 3.1k · tools 0.5k · FE 6.3k). There are also about 8k changed lines in about 90 shared files, and about 49k LOC of v2-only tests (107 pytest files plus 28 vitest files). v3-only KB code is small: the Intent Gateway, `kb_pack`, `kb_acl_predicates`, `plan_knowledge*`, and the TD-0292/0314/0330/0341/0342 fixes.

---

## (b) v2 KB commits since `4588cb94` (non-merge, KB-relevant)

| sha | date | one line |
|---|---|---|
| `d3fa0b74` | 10-15 | OCR for scanned PDFs (PyMuPDF → vision tier); OCR text needs human review before it can serve as evidence (`routes_kb_ocr`, `pdf_ocr`). |
| `f0daa909` | 10-15 | Intent re-ask (clarify intent-first), FRT parent store (`tenant_scope`), FAQ as evidence, abbreviation dictionary as data (`kb_shorthand`). |
| `abde26ee` | 10-16 | 14 HR/AF feedback items: document store (detail/retire/link), FAQ approval, feedback review, dictionary admin, Excel export/import, clickable links. |
| `6e735cd1` | 10-17 | Quality wave 2: self-hosted rerank (TEI/vLLM), retrieval-core fixes from real logs, FAQ approval chain as data (`kb_approval_stage`). |
| `1da8cd3f` | 10-17 | Rerank adapter sends a Bearer key to OpenAI-compatible gateways (`AGENTOPS_RERANK_API_KEY`). |
| `20862458` | 10-17 | Harness hardening: silent-wrong fixes, release gate + `thresholds.yaml`, eval auth/DB, `pdf_text`, `chunk_pack`, condition audit. |
| `32716dcb` | 10-18 | Golden ≥ 90: FAQ lifecycle invariant (`faq_unservable`), tone observe-only, scope containment, T1 grounding pin, corpus rebuild (ADR-0075). |
| `50f90946` | 10-18 | docs: kb-golden-90 T-9/T-10 status. |
| `1c47b64a` | 10-18 | R-9: deterministic Tím address ("anh chị") for T1 FAQ + T2 answers (`kb_address`). |
| `41dcb3b8` / `4fd911fc` / `65b11597` | 10-19 | (KB-adjacent) leave request direct to Inside + `LeaveRequestCard` in the KB chat + list-response fix. |
| `566cad50` | 10-19 | FAQ edit opens as a modal. |
| `b00edbb3` | 10-20 | Harness wave 3: table knowledge (`kb_table`), approval chain per category, number grounding, claim prune (OFF), salvage, measured gates. |
| `aa5895b9` | 10-21 | Harness wave 4 + wave-3 debt (R-22..R-40): guard `policy_fingerprint`, labelled calc block, category AI-classify, FAQ soft-delete, synonym groups, lifecycle journal. |
| `7d80a256` | 10-21 | Wave-4 CI verification + promote feedback baselines. |
| `d3c229b7` / `5123ac5b` | 10-21 | docs: tracker/spec/ADR sync, **v2→v3 port handoff**, architecture + CI runbook. |

**Specs (v2-only, none in v3):** `kb-ocr-scanned-pdf`, `kb-clarify-intent-first`, `kb-frt-parent-tenant`, `kb-faq-as-evidence`, `kb-feedback-wave`, `kb-quality-wave-2`, `kb-harness-hardening`, `kb-golden-90`, `kb-harness-wave-3`, `kb-harness-wave-4` (all `docs/specs/*.html`).
**Handoffs (v2-only, 150 files):** `docs/_handoff/kb-{ocr-scanned-pdf,ux-wave,feedback-wave*,quality-wave-2*,harness-hardening*,golden-90*,harness-wave-3*,harness-wave-4*,harness-wave-5-backlog,session-handoff-*}.md`.
**ADRs (v2-only):** 0067–0068 and 0070–0075 for KB, plus 0069 for leave.

---

## (c) Per-area detail (v2 path → v3 path)

### c.0 Cross-cutting: where v3 diverged on its own (the v2 handoff does not list this)

| v3 commit | KB-relevant change | Overlaps v2 | Resolution |
|---|---|---|---|
| `8819e24` | `knowledge/kb_acl_predicates.py`: one visibility SQL fragment shared by `hybrid._FILTERS` and `answer_cache_acl` (TD-0314) | v2 `tenant_scope` widens `col.tenant_id = %(tenant)s` to the visible-tenant set in `hybrid` and the cache ACL | Keep the v3 fragment. Change its tenant predicate to `col.tenant_id = ANY(%(tenants)s)` and feed it from v2 `tenant_scope.visible_tenants`. Then one fragment serves both readers. |
| `8819e24` | `hybrid._fuse` leg champions (TD-0330) | v2 `hybrid` +142/−85 adds support rows, precedence and the rerank tail | Port v2 `hybrid`, then re-apply the champion rule before rerank. Keep `test_kb_fuse_leg_champion` red-when-reverted. |
| `8819e24` | `kb_answer_stages.retrieve` → `merge_formulation_hits` (TD-0341); T1 own wording (TD-0342) | v2 `kb_formulations.py` (one writer, `adopt`/`resolved_question`) covers the same fix more broadly | Take v2 `kb_formulations`, delete v3 `merge_formulation_hits`, and keep `test_kb_retrieve_both_wordings` + `test_kb_t1_own_wording` as acceptance tests. |
| `8819e24` | `metrics.ANSWER_TIERS` + `G_input/T1_clarify/S_ask_limit/T1_conflict`; `CONFLICT_BLOCKED_TOTAL`, `DERIVE_EMPTY_SECTIONS`, `DOC_DATE_MISSING`; `doc_dates` +18; `conflict_gate` +3; `faq_gen` +4 | v2 `metrics.py` +79 | Union of both. The pin test `test_s26f_kb_tier_labels` must cover v2's new tiers too. |
| `1fc34da` | `/kb/chat` goes through the **Intent Gateway** (`routes_kb_chat_intent.py`, `intent/*`). `kb:*` still runs `run_kb_turn`. FE `IntentCards`, `kbTypes` +98. | v2 `routes_kb_chat` +33, `_kb_chat_contract` +5, `useKbChat` +16 | Port v2 changes beneath the gateway. Do not bypass it. |
| `2bee369` | `knowledge/kb_pack.py` + `packs/hr-leave-2026.json` (seed pack), `kb_golden_run` +7 | v2 `kb_golden_run` +159 | Merge both. Keep the seed pack. |
| `6cb04cd` | FE `kbIngestRefresh`, KbAdmin −3 | v2 KbAdmin +91/−46 | Merge |

### c.1 Ingest (parsers, OCR, tables, Excel)
- **v2-only:** `services/runtime/knowledge/{pdf_ocr,pdf_pages,pdf_text,text_repair,doc_quality,doc_ingest_validate,ingest_job_status,kb_reingest,kb_reingest_cli,sheet_relabel,table_grid,table_header,table_explode,table_verify,table_ingest}.py`; `services/api/routes_kb_ocr.py` (`POST /kb/documents/{id}/ocr-review`); `services/runtime/kb_derive_workflow.py`.
- **v2-delta (v3 untouched since init):** `knowledge/doc_ingest.py` (+307/−85), `source_parse.py` (+234), `sheet_markdown.py` (+280), `ingest.py` (+87), `activities/kb_ingest.py` (+181), `activities/kb_derive.py` (+15), `kb_ingest_workflow.py` (+68), `api/_kb_upload.py` (+227).
- **Excel:** `sheet_markdown` / `sheet_relabel` (re-label ingested rows), dictionary import `api/_kb_shorthand_import.py` (CSV/XLSX), unanswered export. The `.xlsx` table writer is still open (TD-0539): table rows are PDF-only.

### c.2 Chunking
v2-only `knowledge/chunk_pack.py`; v2-delta `knowledge/structure.py` (+71). v3 is fork-era.

### c.3 Embedding
`knowledge/embedding.py` and `vector_backend.py` only have v3 codemod edits. Both sides use `multilingual-e5-base`, 768-dim (`AGENTOS_EMBEDDING_{BACKEND,MODEL,DIM,MODEL_REVISION}`, `services/api/config_flags.py`, `config_fallback.py`). v2 adds folded-text intent embeddings (`migrations/kb_intent_folded.py`, `ai/kb_intent_sql.py`). `reembed.py` changed +254/−28 in v2 (v3 has only the codemod).

### c.4 Retrieval
- **v2-only:** `knowledge/rerank.py`, `rerank_adapters.py`, `tenant_scope.py`; `ai/{kb_formulations,kb_evidence_admit,kb_topic_closure,kb_followup_topic,kb_scope_tree}.py`.
- **Diverged:** `knowledge/hybrid.py` (v2 +142/−85 · v3 +19/−22); `ai/kb_answer_stages.py` (v2 +113/−79 · v3 +39/−7).
- **v2-delta:** `knowledge/lexical_leg.py` +276, `retrieve.py` +57, `ai/kb_scope.py` +112, `ai/kb_query_norm.py` +368.
- **v3-only:** `knowledge/kb_acl_predicates.py`. See §c.0 for the merge recipe.

### c.5 Answer, verify, persona, tone, Tím address
- **v2-only:** `ai/{kb_display,kb_number_grounding,kb_verify_salvage,kb_condition_audit,kb_turn_outcome,kb_anaphora,kb_rewrite_standalone,kb_contact,kb_citation_compact,kb_cell_coords,kb_table_detect,kb_table_planner,kb_address}.py`, `tools/kb_table_tools.py`.
- **v2-delta:** `kb_answer_verify` ±90, `kb_answer_prompt` +85, `kb_persona` +60, `kb_persona_copy` +148, `kb_conversation_page` +52, `kb_answer_frames` +134, `kb_answer_progressive` +109, `kb_answer_cache` +82 (schema 3→4), `kb_tone` +129, `kb_rewrite` +57.
- **Diverged:** `kb_answer.py` (v2 ±88 · v3 +4/−5), `kb_answer_router.py` (v2 +152/−196 · v3 +3/−3, the gateway hook), `kb_answer_store.py`, `redactor.py` (v2 +77/−91 splits out **`redactor_ner.py`**, which is fail-closed when Presidio is missing; v3 keeps Presidio inline with +3/−14).
- **Shipped OFF in v2:** claim prune (`AGENTOPS_KB_CLAIM_PRUNE`, TD-0549: L3 sign-off needed).

### c.6 FAQ
- **v2-only:** `ai/{kb_faq_evidence,kb_faq_gate,kb_faq_grounding,kb_faq_sql,kb_faq_paraphrase}.py`; `knowledge/{faq_approval,approval_chain,approval_consistency,faq_actions,faq_aspects,faq_conflict_store,faq_delete,faq_derived,faq_rebind,faq_revise,faq_tone_unflag,faq_unservable,supersede_cascade}.py`; `api/{routes_kb_approval,_kb_approval_db,_kb_faq_http,_kb_faq_list}.py`.
- **v2-delta:** `knowledge/faq_lifecycle.py` +286, `faq_store` +184, `faq_publish` ±70, `faq_gate` +44, `faq_promote` +26, `supersede` +208, `fact_store` +39; `api/_kb_faq_db.py` +139, `routes_kb_faq.py` +166.
- **Diverged (trivially):** `faq_gen.py` (v3 +4 TD-0287), `faq_clean.py` (codemod).

### c.7 Dictionary
v2-only: `ai/kb_shorthand_store.py`, `ai/kb_synonym_mining.py`, `api/routes_kb_shorthand.py`, `api/_kb_shorthand_import.py`, migrations `kb_shorthand`, `kb_shorthand_group`. FE: `DictionaryTab`, `DictionaryFlatTable`, `DictionaryToolbar`, `DictionaryImportDialog`, `ShorthandForm`, `ShorthandRowActions`, `SynonymGroupList`, `lib/kbShorthand{Api,Types}.ts`. In v3, `kb_query_norm.SHORTHAND` becomes the seed and fallback (this is how v2 already does it).

### c.8 Intent re-ask
v2-only: `ai/kb_clarify_terms.py`, `kb_intent_guards.py`, `kb_intent_sql.py`, `kb_intent_distribution.py`, migration `kb_intent_folded`. v2-delta: `ai/kb_clarify.py` +258/−39, `knowledge/intent_seed.py` +49; FE `ClarifyOptions.tsx` +78. In v3 this all sits **behind** the `intent/gateway.py` `kb:*` branch. Rename v2's internal "intent" concept in docs to "KB topic intent (T0)" to avoid confusion with the v3 Intent Gateway (`ADR-0064`).

### c.9 Guard on `kb_chat`
v2 `ai/guard/engine.py` (+19/−14) and `prompt.py` (+32) add `policy_fingerprint` (sha256 of the built prompt, 16 hex) to the verdict cache key, plus `test_kb_guard_sampling`. v3 has `guard/__init__.py` (+29: `SURFACE_INTENT`, `INPUT_ONLY_SURFACES`), `specs/guard.py` +75 and `default_policy.json`. Merge both. They do not overlap at the function level.

### c.10 Feedback · c.11 Unanswered
- **Feedback.** v2-only: `api/routes_kb_feedback.py` (`GET /kb/feedback`, `/kb/feedback/summary`), `ai/kb_feedback_store.py`; FE `FeedbackTab`, `FeedbackSummaryCards`, `FeedbackDetailDialog`, `lib/kbFeedback{Api,Types}.ts`; `FeedbackButtons.tsx` +75 (reasons).
- **Unanswered.** v2-only: `api/routes_kb_unanswered.py` (list moved here, plus `GET /kb/unanswered/export` as xlsx/csv). v2-delta: FE `UnansweredTab.tsx` +214.

### c.12 Document store + FRT parent store
- **v2-only:** `api/{routes_kb_doc_detail,routes_kb_doc_link,routes_kb_categories,routes_kb_worklist,_kb_docs_db,_kb_jobs_db,_kb_categories_db,_kb_worklist_db}.py`, `ai/kb_category_classify.py`, `knowledge/{doc_lifecycle_journal,entity_seed_pham_vi,tenant_scope}.py`.
- **v2-only FE:** `Document{ContentView,DetailPanel,Filters,IngestOutcome,MetaForm,Picker,RetireDialog,SourceFields,SourcePreview}`, `DocumentsTab`, `Categories*`, `CategorySuggest`, `UploadCategoryPicker`, `QuarantineTab`, `OcrReviewActions`.
- **v2-delta:** `api/_kb_db.py` +163/−151, `routes_kb_admin.py` +120/−72, `migrations/tenants.py` (`parent_slug`).

### c.13 API routes (registered without the `/api` prefix on both sides)
- **v2-only (29):** approval `GET chain|queue|stages`, `PATCH|POST stages`, `POST documents/{id}/approve`, `POST faq/{id}/{approve,reject,submit}`; categories `GET|POST`, `PATCH {id}`, `POST suggest`; `GET documents/{id}/content|dependents`, `POST documents/link`, `POST documents/{id}/ocr-review`; `GET feedback|feedback/summary`; shorthand `GET|POST`, `PATCH {id}`, `POST import|mine|synonyms/mine`; `GET tables`; `GET unanswered/export`; `GET worklist/counts`; `POST faq/{id}/paraphrase-suggestions|request-changes`. All are under `/kb/`.
- **v3-only:** `POST /kb/chat/confirm`.

### c.14 FE (`services/ui-v2` on both sides; v2 `services/ui` has no KB screen in scope)
- **Pages.** v2 `KbAdmin.tsx` (+91/−46, 11 tabs) vs v3 (6 tabs). `KbChat.tsx`: v2 +8, v3 +4 (intent cards).
- **Libs.** v2-only: `kbApprovalTypes`, `kbCellCoords`, `kbDocTypes`, `kbFaqLabels`, `kbFeedback*`, `kbShorthand*`, `kbVerdict`, `kbWorklistApi`. v2-delta: `kbApi` +209, `kbFaqApi` +313, `kbFaqTypes` +220, `kbLabels` +217, `kbTypes` +216. These conflict with v3 `kbTypes` +98, `kbLabels` +23 and `kbApi` +14.
- **E2E.** v2-only `e2e/kb-admin-wave-4.spec.ts` and `kb-quality-wave-2.spec.ts`; `e2e/helpers/kb.ts` diverged.
- **Do not port** `LeaveRequestCard*` / `leaveRequestForm.ts`. v3 handles leave via Cowork, MCP and the Intent Gateway confirm card (Golden 2).

### c.15 Eval
- **v2-only:** `ai/eval/{kb_eval_auth,kb_eval_db,kb_feedback_lane,kb_tool_calc,kb_golden_followup,kb_golden_quota,kb_golden_tiers,kb_golden_synth_guard,kb_golden_synth_parse,kb_golden_synth_split}.py`, `thresholds.yaml`; fixtures `services/tests/fixtures/{kb_feedback_regression,kb_tool_calc,kb_retrieval_bench,pii_heldout}/`.
- **v2-delta:** `kb_golden_{build,dialog,dialog_rules,probes,report,score,sheets,synth,synth_pack}`, `kb_release_check` +276, `kb_release_check_steps` ±68.
- **Diverged:** `kb_golden_run` (v2 +159 · v3 +31).
- **v3-only:** `intent_golden_{generate,run,score}.py`.
- **Gates** (`thresholds.yaml` v1): single-turn strict ≥ 0.92, excl_qa ≥ 0.98, paraphrase ≥ 0.80, multiturn ≥ 0.88, leaks 0, citation 1.0, feedback ≥ 0.90, tool_calc 1.0. Measured: both seeds READY at strict 0.960/0.949 and multiturn 0.944/0.933.

### c.16 Metrics · c.17 Config · c.18 Migrations
See table rows 16–18 and §d.
- **v2 migration order** (from `migrations/__init__.py`): `kb_shorthand` → `kb_feedback_wave` → `kb_quality_wave2` → `kb_harness_hardening` → `kb_table` → `kb_intent_folded` → `kb_governance_wave3` → `kb_governance_wave4` → `kb_faq_delete_wave4` → `kb_shorthand_group` → `kb_category_wave4`. `kb_entity_layer` exists in both repos, so diff it (v2 +38/−13).
- **CHECK widening.** `kb_table` replaces the `kb_applicability_subject_kind` CHECK. `kb_harness_hardening` widens `kb_message_outcome_chk` (`infra_error`). `kb_governance_wave4` widens `kb_gate_log_decision_chk`. Each needs a single final writer in v3.

---

## (d) External dependencies and models

| Need | v2 choice | Where | v3 today |
|---|---|---|---|
| **Rerank** | Self-hosted cross-encoder. Local kind: HF **TEI** `text-embeddings-inference:cpu-arm64-1.9` serving **`BAAI/bge-reranker-base`** (278M) on the host at `:8081`, via `infra/kind/host-reranker.yaml`. Prod/CI target: **vLLM `/v1/rerank`** on the company GPU. Spec model `bge-reranker-v2-m3` measured p50 36 s on CPU, so it was rejected locally; the CI/prod model choice is the stage-5 bake-off. Degrades to RRF order on timeout (`kb_rerank_degraded_total`). | `knowledge/rerank*.py` | **None.** Needs a `host-reranker` manifest for ns `agentos` and a GPU Service for CI. |
| **OCR** | No OCR engine. **PyMuPDF `>=1.28.2,<2`** renders the page to JPEG, which goes to MinIO (tenant prefix) and then to a presigned URL → `LLMService` `model_tier="vision"`, `feature="kb.ocr"`. Needs a **VL model** on the vision tier (Gemma 4 / `qwen2.5vl:7b` fallback) and the image host in the image allowlist. Results go to human review. | `knowledge/pdf_ocr.py`, `services/requirements.txt`, `infra/docker/worker.Dockerfile` | `pymupdf` is **not** in `requirements.txt` |
| **NER redaction** | `presidio-analyzer/anonymizer>=2.2` + **spaCy `en_core_web_sm`** baked into the api **and worker** images (fail-closed) | `ai/redactor_ner.py`, worker Dockerfile | Presidio is present. Check the spaCy model in the worker image. |
| **Embedding** | `intfloat/multilingual-e5-base`, 768-dim, in-process `sentence-transformers==6.1.0`, CPU torch | `knowledge/embedding.py` | Same model and dim. Intent-folded column needs a re-embed. |
| **LLM tiers** | `light/standard` (compose, rewrite, classify, paraphrase), `vision` (OCR), `guard` (Gemma 4 E4B), temperature 0 on composer/rewrite/guard | `config_llm.py` | Same tiers. The local overlay currently points to FPT AI Marketplace (TD-0306). |
| **GPU / CPU** | Everything runs on CPU locally (TEI CPU, ST CPU). GPU is needed in CI/prod for vLLM rerank and VL OCR at usable latency. | — | — |
| **New env** (rename `AGENTOPS_`→`AGENTOS_`) | `RERANK_{BACKEND,BASE_URL,API_KEY*,MODEL,TOP_K,TIMEOUT_S,MAX_DOC_CHARS}` · `KB_OCR_{ENABLED,DPI,MAX_PAGES,JPEG_QUALITY}` (+ `*_MAX` ceilings) · `KB_INGEST_MAX_CONCURRENCY` · `KB_CLAIM_PRUNE` (default off) · `KB_CONDITION_AUDIT` · `KB_FAQ_MAX_PER_SECTION` · `KB_FAQ_NEAR_DUP_TAU`; eval `KB_CHECK_PASSWORD` (*secret, env/vault only). | `api/config_*.py` | Missing. Your preference: these need a Portal admin UI with DB + audit, with env only seeding. That is out of scope for a straight port, so it should be an Open Question. |

---

## (e) Conflicts with v3 architecture

1. **Single typed client + BFF.** v2 FE libs hard-wire the comment/assumption `<BASE=/api>`, while v3 `lib/http.ts` resolves to `/bff` (the generic proxy `services/bff/src/proxy.ts` streams SSE and multipart). Code ports cleanly only if every call goes through `lib/http.ts`. A v2 scan of KB FE found no raw `fetch()`. One new requirement: downloads such as the unanswered export and original documents need a cookie session through the BFF, so a raw link to the core will not work. Also, `/api/metrics` is denied by the BFF.
2. **No `/api` prefix.** Both sides comply. All 29 v2-only routes are bare `/kb/...`.
3. **Contracts.** v3 is contract-first (`contracts/openapi/agentos-core.yaml`), but it has **no** KB paths, and v2 never had any either. Porting about 66 routes without a contract widens a known gap. Two rules need checking per route: `tenant_id` must never appear in a response body, and fields must be snake_case.
4. **Skill types / one registry.** KB chat is a conversational surface, not a skill type, so there is no conflict there. However, v2 `tools/kb_table_tools.py` (four table tools) is invoked by `kb_table_planner` outside the v3 tool registry. Either register these tools in `tools/registry` / the catalog or record an ADR exception. v2 `persona_registry` is now `skill_labels` (naming-map), and `chat_agent_guard` is now `chat_worker_guard`. The codemod rule list covers both.
5. **Intent Gateway.** The v3 `/kb/chat` must stay behind `intent/gateway.py` (registered in `CONVERSATIONAL_SURFACES`). v2 `kb_answer_router` and clarify changes must land **inside** `run_kb_turn`.
6. **Tenancy / FRT parent.** v2 reads parent tenants from `tenants.parent_slug`. The v3 `tenants` table has no such column. v3 resolves a tenant only from `/chains` groups (`db4bfe7`) and models hierarchy as org units (`workers/org_seed.py`). The owner (B) must decide whether `parent_slug` goes on `tenants` or whether visibility derives from org units. The answer then feeds the `kb_acl_predicates` merge (§c.0).
7. **HR leave in KB chat.** v2 has `LeaveRequestCard` with direct Inside access under v2 ADR-0069. v3 uses Cowork, MCP and the plan_hash confirm path. **Do not port it.** Also, v3 ADR-0069 means something else.
8. **ADR numbering collision.** v2 ADR 0067–0075 clash with v3 0067–0071 and the local untracked 0072. Renumber them as v3 ADR ≥ 0073 when they are ported.
9. **PG-only.** v2 is compliant: all migrations are idempotent. The eval throwaway-DB guard (`kb_eval_db`) needs the v3 test-DB naming. Migrations must land in v3's registry with no RENAME (ADR-0069 §2). Create the widened `uq_kb_approval_stage_*` (with `category_id`) directly.
10. **English kebab-case slugs.** Routes are compliant. Check v2 data identifiers: the gazetteer entity type **`pham_vi`** (`entity_seed_pham_vi.py`) is a Vietnamese identifier. It is a DB enum value rather than a URL, but under §13.1 and the v3 T-20 legacy-name check it should become e.g. `admin_area`. v2 FE route `/kb-admin` tab ids are already English.
11. **Naming / legacy check.** v2 code uses `agentops_*` metrics, `AGENTOPS_*` env and `agents/` imports. Run a single-pass naming-map codemod, otherwise the T-20 pre-commit gate blocks the commit.
12. **FE token ratchet.** v3 now runs `check:tokens` inside `check:fe` (TD-0410). Every v2 component (6.3k LOC) must pass it. A grep of v2 KB FE found 0 raw-palette `bg-*` uses, but other classes are not checked yet.
13. **Config scatter vs admin UI.** The new env keys belong in v3 `config_*` modules (allowlist). Your standing preference for a DB plus an admin UI is a design question, not a port step.

---

## (f) Suggested port order

| Step | Content | Why this order | Accept (through `https://agentos.test:8443`) |
|---|---|---|---|
| P0 | Guard `policy_fingerprint` (§c.9) + `test_kb_guard_sampling` | Small, and a live correctness bug in v3 | 9 tests green, red when reverted |
| P1 | Schema: the 11 KB migrations in v2 order, reconciled with v3 `knowledge_policy_kb*` and `kb_entity_layer`; single final writer per widened CHECK; `_schema_assert` | Everything else depends on it | Migrate twice with no error; no `agentops_` names |
| P2 | Retrieval core merge (§c.0, §c.4): `tenant_scope` decision (B) → merge `kb_acl_predicates`, port `hybrid`/`lexical_leg`/`kb_formulations`, re-apply leg champions, then add rerank + manifest | The highest-risk merge. Do it before the answer path that reads it. | v3 tests `test_kb_fuse_leg_champion`, `test_kb_retrieve_both_wordings`, `test_kb_acl_predicates` + v2 retrieval bench green |
| P3 | Ingest: `pdf_text`, `chunk_pack`, `text_repair`, `doc_quality`, sheets, table layer; then OCR (PyMuPDF + VL tier); `kb_reingest` | Corpus quality feeds everything else. Run a re-ingest + re-embed after this step. | A scanned PDF round-trips through review; `kb_table` rows populated |
| P4 | Answer path: router/stages/frames/cache-v4, display gate, number grounding, salvage, condition audit, turn outcome, table planner/tools (registry decision), persona/tone/**`kb_address`**, clarify behind the Intent Gateway | The core of "Tím". Depends on P2 and P3. | Dialog gates: artefact labels 0, third-person voice 0; claim prune **OFF** |
| P5 | Governance + data: FAQ evidence/approval chain per category, categories + AI suggest, dictionary as data, feedback review, unanswered export, document store/lifecycle journal | Admin features. Depends on P1 and P4. | Approval worklist E2E; formula-injection test on export |
| P6 | API + FE: the 29 routes (add to `contracts/` if B agrees), KbAdmin 6 → 11 tabs, chat deltas; drop `LeaveRequestCard` | Last consumer | `npm run check:fe` + `e2e:kb` + the two v2 KB e2e specs green; user guides updated (VN + EN) |
| P7 | Eval: `thresholds.yaml` + `kb_release_check` + pin test, feedback lane, tool_calc (pending sign-off), golden deltas, `baseline_v1` | Gate for the version merge | `kb_release_check` PASS on both seeds, serial `--concurrency 3`, warm run, HTTP_ERROR 0, at or above strict 0.96/0.95 and multiturn 0.94/0.93 |
| P8 | Debt: TD-0518..0588 to the v3 ledger, renumbered ADRs, then retire v2 KB | Converge on one version | v3 ledger rows filed; v2 KB frozen |

**Open questions for B before P2/P6:** (1) FRT parent read model in v3 (`tenants.parent_slug` vs org units). (2) Whether to add KB to the OpenAPI contract now. (3) Whether the KB table tools register in the tool registry or get an ADR exception. (4) Whether rerank/OCR knobs stay as env or get an admin UI. (5) Which CI/prod rerank model to use (bge-reranker-v2-m3 on vLLM GPU vs base).
