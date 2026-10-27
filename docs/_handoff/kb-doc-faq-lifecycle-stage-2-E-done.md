# kb-doc-faq-lifecycle — Stage 2, agent E done (T-5 / R-18)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` (not edited) · 2026-10-27 · no commit.
> **Verdict: T-5 green** — new suite 15/15; touched-module regression set shows no net-new failure (proof below).

## Files
| File | Change |
|---|---|
| `services/runtime/knowledge/faq_provenance.py` (NEW, 170 LOC) | the ONE writer of R-18 provenance at insert: `insert_generated`, `document_provenance`, `generator_versions`, model collector (`collecting_models` / `record_model` / `models_label`), fallbacks `configured_model`, `current_prompt_version` |
| `knowledge/faq_gen_prompts.py` (273) | `prompt_version(system_prompt, tool, *, generation_mode)` → `<variant>[+aspect]-<sha256[:10]>` (no prompt text changed) |
| `knowledge/faq_gen.py` (472) | `FaqProposal.model_version` / `.prompt_version` (default `""`); `_derive_call` records `outcome.model`; `propose_for_sections` stamps each section's `llm` proposals |
| `knowledge/faq_publish.py` (500 = budget, net 0 lines) | both `insert_faq` sites → `faq_provenance.insert_generated`; `entry_state(..., document_id=doc["id"])` (enter the chain of the document's category, as its docstring asks) |
| `knowledge/faq_promote.py` (130) | insert → `insert_generated(versions=("cache-promote","cache-promote"))`; `entry_state(..., document_id=…)` |
| `services/tests/test_kb_faq_provenance.py` (NEW, 15 tests) | below |
| `activities/kb_derive.py` | **unchanged** — no change was needed: the model collector is opened inside `propose_for_sections`, which already runs inside `asyncio.to_thread` |

## Where each field comes from (write-once: only `insert_generated` writes them; the UPDATE branches of regeneration / gate-reject / revise never do)
- **ai_model_version** = `ToolCallOutcome.model` the gateway reported for that section's call(s) (sorted distinct, `,`-joined if they differed). Gateway reported `""` ⇒ `llm_service._resolve_model("kb_derive","auto",tenant)` (the gateway's own resolver, ADR-0084 opt-in included). Non-model proposers name themselves: `mock`, `curated` (HR Q&A sheet row), `cache-promote`.
- **prompt_version** = `faq_gen_prompts.prompt_version` of the contract run (hash covers system prompt + tool schema, in aspect mode also the rendered aspect-list prompt + tool + focus rule). A proposal without one (hand-built) falls back to the CURRENT settings' version.
- **source_kind** = `OCR` iff `kb_document.provenance == doc_ingest.OCR_PROVENANCE`, else `TEXT`.
- **origin_kind** = `LEAD` iff `kb_document.uploader_username` is an ACTIVE `kb_department_member` (case-insensitive username) of `kb_category.owner_department_slug` (via `kb_document.category_id`) whose `kb_role` = role of the LAST stage of `approval_chain.resolve_chain(category).stages` (legacy `hr.*` read via `LEGACY_ROLE_EQUIVALENTS`); else `AI` (no uploader / no department / no chain ⇒ AI).
- **display_seq** = `faq_lifecycle_store.allocate_display_seq` for every inserted row (generated, gate-rejected, promoted).
- Entry state: generated rows = `candidate` @ first active stage (`author-review`) — tested.

## Contract for S3-D (upload / reupload path)
Set **`kb_document.uploader_username`** = the acting token's username on every upload AND re-upload (the CURRENT uploader is what is read). That is the only marker; no other field. Role is resolved server-side from `kb_department_member`, so the uploader must be a member of the category's owner department for `LEAD`.

## Public API used by others
`faq_provenance.document_provenance(conn, tenant_id, document_id) -> DocumentProvenance(source_kind, origin_kind)` — already imported by S2-B (`services/api/_kb_faq_db.py`, manual add). Keep signature.

## Tests (`:5434`, mutex, `-n 0`)
- `test_kb_faq_provenance.py`: **15 passed** (all 4 fields + number + stage 1; gate-rejected row stamped; OCR; LEAD; author ⇒ AI; unknown uploader ⇒ AI; regeneration keeps provenance + number; numbers keep increasing after a cancel; gateway model wins over configured; configured fallback; prompt edit changes id; mock/curated markers; cache-promote).
- Regression over every test importing the touched modules (38 files): **786 passed, 19 failed**. All 19 are outside T-5: 16 `test_kb_faq_approval` + 2 `test_kb_faq_workflow` (S1 list / S2-B D-3/D-15 in flight, e.g. `test_platform_admin_override_is_journalled_as_an_override` = D-15 "admin chỉ xem"), and `test_kb_settings_admin::…read_by_the_generator` (order-dependent). **Proof**: same 25-file prefix + that test run with my 4 modified modules reverted to HEAD vs with them → **identical 8-failure lists** (settings test + 6 `test_kb_faq_routes` + 1 `test_kb_faq_list`, the latter 7 = S2-B's in-flight FORBIDDEN_APPROVAL_STAGE). ⇒ branch adds no net-new failure from T-5.
- `ruff check` on all 6 files: clean. `lint-guardrails.sh --staged` (private `GIT_INDEX_FILE` with my 6 files): ALL CLEAN.

## Autonomous decisions
- Gate-rejected inserts also get provenance + a number (R-18 "ghi lúc tạo"); numbers may therefore have gaps — allowed (never reused).
- LEAD-origin FAQs still enter at stage 1 (brief scope; only the label differs).
- `entry_state` now receives `document_id` (category chain instead of floor) — traces to R-18/T-5 item 5.
