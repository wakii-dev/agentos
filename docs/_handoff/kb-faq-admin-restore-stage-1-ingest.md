# kb-faq-admin-restore — Stage 1 · agent `ingest` (T-10 / R-7, RCA F-5 · F-8)

## Files changed (only these)
- `services/runtime/knowledge/doc_quality.py` (415 → 467 LOC, budget 500) — JS-stub gate.
- `services/runtime/knowledge/metrics_extra.py` (136 → 171) — new counter + recorder.
- `services/runtime/activities/kb_derive.py` (123 → 131) — module-level import of `metrics_extra` only (registers the series on worker boot). No behaviour change.
- `services/tests/test_kb_doc_quality_stub.py` (new, 138).

## Location / canonical path (§13.1)
- Harness component: **Validation** (ingest content gate) + **AgentOps/observability** (metric).
- Gate lives in the ONE writer of the terminal ingest status (`doc_quality.assess` ← `write_terminal_status` ← `doc_ingest.mark_ready`), so URL ingest, file upload of a saved page and the re-ingest CLI are all covered. Template: the existing hollow rule (signal lines + body floor, vocab + threshold as module DATA, spec D-3).
- Metric declared once in `metrics_extra` (the KB "declare once" home), same style as `record_infra_error`.

## Contract / shape
- New `kb_document.error_code` value: **`incomplete_empty_text`** (`dq.EMPTY_TEXT_ERROR_CODE`), status `incomplete` (existing `kb_document_incomplete_reason_chk` satisfied; retrieval already excludes non-`ready`).
- `quality_flags` gains `stub_lines` (int) and `empty_text` (bool). Additive.
- Rule: a line ≤ `STUB_LINE_MAX_CHARS` (200) containing any `STUB_MARKERS` substring is a stub (excluded from body, like framing). Held iff `stub_lines ≥ 1 AND body_chars < STUB_BODY_MIN_CHARS` (400, same calibration as `HOLLOW_BODY_MIN_CHARS`). Order: empty → hollow → broken. Non-`ready` base status passes through (flags still recorded).
- New exports: `EMPTY_TEXT_ERROR_CODE, STUB_MARKERS, STUB_LINE_MAX_CHARS, STUB_BODY_MIN_CHARS, stub_lines`.
- Metric: `agentos_kb_derive_max_tokens_hit_total{feature}` (Counter; child `feature="kb_derive"` pre-created ⇒ scrapes as 0 from worker start, R-7 target). Recorder: `metrics_extra.record_derive_max_tokens_hit(usage, *, max_tokens, feature="kb_derive") -> bool` — counts when `usage["output_tokens"] >= max_tokens`; garbled/None usage or cap ≤ 0 counts nothing, never raises.

## ORCHESTRATOR WIRING NEEDED (faq_gen.py is owned by another agent — not edited)
`finish_reason` is NOT visible in `kb_derive.py` (it only sees `DerivedProposals`) nor in `faq_gen` (gateway `call_tool` returns `ToolCallOutcome` without the raw response). The truncation is detectable from `outcome.usage["output_tokens"]` reaching the cap. `call_tool` passes no `max_tokens`, so the cap is `LLMService.complete_with_tool`'s default **4096** (= RCA F-5 `max_tokens=4096`). Add in `services/runtime/knowledge/faq_gen.py::_llm_section`, right after the `outcome = call_tool(...)` statement:

```python
    from .metrics_extra import record_derive_max_tokens_hit
    record_derive_max_tokens_hit(outcome.usage, max_tokens=4096, feature=FEATURE)
```
(Prefer naming the 4096 as a documented module constant in faq_gen if that agent already has one for F-5.)
Note: on openai_compat a truncated forced-tool turn triggers `recover_tool_input`'s retry; `LLMResponse.usage` is the FIRST call's usage, so the hit is still counted.

## Tests (real output)
```
AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test .venv/bin/python -m pytest \
  services/tests/test_kb_doc_quality_stub.py services/tests/test_kb_doc_quality.py -n 0 -q
43 passed in 16.44s

... test_kb_infra_outcome test_kb_v2_port_ingest_wiring test_kb_v2_port_config_metrics test_kb_ocr_wiring
    test_kb_ocr_faq_trigger test_worker_metrics_endpoint test_worker_graceful_shutdown test_kb_ingest_interrupted -n 0 -q
121 passed, 1 warning in 32.68s

... test_kb_ocr_review test_kb_ocr_per_page test_kb_ocr_supersede test_kb_reingest_no_scope test_kb_retrieval_bench
    test_kb_faq_lifecycle_invariant test_kb_gate_log_document test_kb_table_verify -n 0 -q
181 passed, 1 warning in 46.25s
```
(`test_kb_retrieval_bench` runs `doc_quality.assess` over the bench pack — no bench doc newly held.)
New file: 17 tests (stub held · 4 wording variants · SSR page + noscript stays ready · long JS paragraph is content · shortness/empty still ready · ocr_review passthrough · distinct codes · PG through `mark_ready` · metric at/below cap/garbled · series on default registry after importing `activities.kb_derive`). Red-when-removed: drop the stub rule ⇒ `test_a_javascript_stub_is_held` + PG test red.
`ruff check` on the 4 files: All checks passed. `scripts/secret-scan.sh` on the 4 files: BLOCK=0 WARN=0 INFO=0 CLEAN.

## Context7 / versions
No new dependency. `prometheus_client` already in use (same Counter/labels API as the rest of `metrics_extra`).

## Autonomous Decisions
1. **No universal "too short" floor.** The existing pinned rule (`test_a_document_with_no_delegation_is_never_hollow`, `test_an_empty_document_is_not_blamed_on_a_delegation`) says shortness alone never holds a document; and `Điều …` lines count as framing, so a raw body floor would falsely hold real decisions. The stub banner is the signal, the 400-char body floor is the proof (mirrors hollow). Truly empty extraction is already refused upstream by `source_parse` (`empty` / `DocumentHasNoText → parse_failed`).
2. Stub vocab + thresholds kept as module DATA in `doc_quality.py` (the module's established home for its vocabularies/thresholds, spec D-3), not settings — consistent with `HOLLOW_BODY_MIN_CHARS`.
3. Metric label set = `feature` only (bounded); tier not visible at the call site. Detection via usage vs cap instead of provider `finish_reason` (not surfaced by the gateway).

## Guide paragraphs (FE label needed — `services/ui-v2/src/lib/kbLabels.ts::DOC_HOLD_REASON` is not my file)
Proposed `DOC_HOLD_REASON` entry (orchestrator / FE agent):
```ts
incomplete_empty_text: {
  why: "Trang ở liên kết chỉ trả về dòng “cần bật JavaScript” — hệ thống không đọc được nội dung thật nên không trả lời được câu nào.",
  todo: "Tải lên bản PDF/DOCX của văn bản, hoặc dùng liên kết tải trực tiếp tệp thay vì liên kết tới trang web ứng dụng.",
},
```
- VN (user-guide): *Văn bản nạp từ liên kết mà trang chỉ hiện dòng "cần bật JavaScript" (trang ứng dụng web) sẽ bị giữ ở trạng thái "Chưa đầy đủ" với lý do "trang chỉ có lời nhắc bật JavaScript", thay vì được đưa vào trả lời. Hãy tải lên tệp PDF/DOCX hoặc dùng liên kết tải trực tiếp.*
- EN (agentops-user-guide): *A document ingested from a link whose page only says "enable JavaScript" (a client-rendered web app) is held as "Incomplete" with the reason "page is only a JavaScript placeholder" instead of being used for answers. Upload the PDF/DOCX or use a direct file-download link.*

## Proposed TD entries
- P3 · ai · `gateway.call_tool` / `ToolCallOutcome` does not surface the provider stop reason (`finish_reason`/`stop_reason`); truncation is inferred from usage ≥ cap. Fix: carry `stop_reason` on `LLMResponse`/`ToolCallOutcome` and count `length`/`max_tokens` directly.
- P3 · ui · `incomplete_empty_text` needs its `DOC_HOLD_REASON` copy (above) — until added the admin table shows the raw code (by design `docHoldNote` → null).

## Open issues
- faq_gen wiring line above must be applied for the counter to ever increment (currently registered and scrapes 0).

## Integration pass (orchestrator request, 2026-10-22)
**FE label (applied).** `services/ui-v2/src/lib/kbLabels.ts::DOC_HOLD_REASON` gains `incomplete_empty_text` (VN why/todo as proposed above); `services/ui-v2/src/lib/kbLabels.test.ts` adds `docHoldNote — trang chỉ có lời nhắc bật JavaScript (R-7)`. `kbFaqLabels.ts` untouched. The "FE label" TD proposal above is therefore withdrawn.
```
npx vitest run src/lib/kbLabels.test.ts src/components/kb/DocumentsTable.test.tsx src/components/kb/DocumentUploadForm.test.tsx
 Test Files  3 passed (3)   Tests  55 passed (55)
npm run check:fe   → exit 0 (lint + tsc + tsc e2e)
secret-scan on both files → CLEAN
```
**STUB_MARKERS / STUB_BODY_MIN_CHARS — kept as documented module constants (decision).** `doc_quality` reads NO settings today: every vocabulary and threshold it uses (`DELEGATION_SUBJECTS`, `ATTACHMENT_REFS`, `FRAMING_PREFIXES`, `HOLLOW_BODY_MIN_CHARS`, `DELEGATION_LINE_MAX_CHARS`, and `text_repair.BROKEN_RATIO_MAX`) is documented module DATA owned by the module (spec D-3; rules §13.1 Core allows "module sở hữu nó"). The only KB tunables mechanism is `runtime/kb_settings_store.effective(key)` (used by `source_parse`/`pdf_ocr`), but a new key must be registered in `kb_settings_store.py`, which is owned by agent "faq" this stage — so not touched. The new constants sit beside their siblings with calibration rationale, not scattered. Proposed TD (P3): if B wants the doc-quality gate admin-tunable, register `kb.doc_quality.stub_body_min_chars` (+ hollow floor, same pattern) in `kb_settings_store` and read via `effective()` in `doc_quality.assess` — one batch for all gate thresholds, not just the stub one.
