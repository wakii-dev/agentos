# kb-faq-admin-restore — Stage 2 · agent `faq` (T-9: R-6, OQ-6)

> Harness components: **Governance** (who may be touched), **Orchestration** (re-derivation runs through the one
> derive path, `KbDeriveKnowledgeWorkflow`), **Validation** (selection = the stage-1 gate, re-applied).

## 1. Files

| File | Change | LOC |
|---|---|---|
| `services/runtime/knowledge/faq_regen.py` | **new**: selection, protection predicate, apply | 315 |
| `services/runtime/knowledge/faq_regen_cli.py` | **new**: `python -m services.runtime.knowledge.faq_regen_cli` | 125 |
| `services/tests/test_kb_faq_regen.py` | **new**: 7 tests | 299 |
| `services/runtime/knowledge/faq_publish.py` | `_gate_one_faq`: the "manual edit is authoritative" rule now asks `faq_regen.is_protected` (ownership approved by the orchestrator) | 500 (budget 500) |

No workflow/activity registration needed. The CLI starts the EXISTING `KbDeriveKnowledgeWorkflow` (`services/runtime/kb_derive_workflow.py`, registered in `worker.py:241`) exactly like `routes_kb_ocr._start_background_derive`: id `kb-derive-<tenant>-<doc>` (already-running ⇒ skipped), task queue `services.api._kb_upload.TASK_QUEUE`, client = `config.get_temporal_host/namespace` + `perf.payload_codec.build_data_converter` (the API's own settings).

## 2. Contract

**Selection** (`faq_regen.select`, read-only), per document holding a live generated FAQ:
- **live**: `status ∈ {published, candidate, changes_requested}`;
- **untouched machine FAQ** (all of these must hold):
  - `origin='generated'`;
  - `edited_by` empty;
  - `published_by` empty or `gate:*`. Any other stamp (`approval:<user>`, `manual:<user>`, `cache-promote`) counts as human.
  - no human decision in `kb_gate_log` for the row: `actor_role <> ''` (every chain act journals the acting role), OR `reason_code='manual'` (edit, retract, restore, delete, submit), OR `decision ∈ {stage_approved, changes_requested}`. Verified against all `log_gate` writers (`_kb_faq_db.py`, `faq_approval._journal`, `faq_delete`, `faq_lifecycle`, `faq_tone_unflag`, …): gate runs write none of the three.
- **already parked rows are skipped**:
  - R-4 held = candidate, `approval_stage_id` NULL, `needs_dup_review`;
  - flagged by an earlier run = `needs_review` with an R-3 reason.
- **failing the new gate**:
  - `faq_gate.verify_proposal` on the stored question/spans/section ⇒ `answer_heading_only` or `question_missing_qualifier`;
  - or R-4: a same-document near-duplicate (τ = `kb.faq.near_dup_tau`, same qualifier exception as stage 1). A machine row is first compared with the human-owned rows (the human row is always the one kept), then with the other machine rows (`faq_derived.select_batch_holds`).
  - A row whose section cannot be re-verified (hash mismatch) is never selected.

**Actions** (`--apply`; all writes committed BEFORE any dispatch):

| action | when | write |
|---|---|---|
| `regenerate` | R-3 failure, source live | revision snapshot → `status='archived'`, `retract_reason='regen:<reason>'` → journal `superseded`/`<reason>` (actor `faq-regen`). One derivation per document is then started. `archived` is ignored by `faq_store.find_existing`, so the regenerated FAQ is a NEW row and enters the chain via `faq_approval.entry_state` (OQ-6). |
| `flag` | R-3 failure, source not live (cannot be re-derived) | `needs_review=TRUE`, `needs_review_reason=<reason>` (out of T1) + journal `retracted`/`<reason>` |
| `hold_duplicate` | R-4 | as stage-1 R-4: `candidate`, stage NULL, `needs_dup_review`, `near_dup_of=<kept>`, score, journal `superseded`/`duplicate` |

Nothing is hard-deleted. Idempotent: archived, held and flagged rows are no longer selectable, and regenerated rows passed the gate ⇒ a second `--apply` selects 0 and writes 0 rows (tested on the whole tenant table + `kb_gate_log` count).

**Protection** (`faq_regen.is_protected(conn, tenant, row)`, used by `faq_publish._gate_one_faq`): `origin <> 'generated'` (the old rule, unchanged) OR (live AND human-touched). Before this change a re-derivation that re-proposed a human-approved generated FAQ's question in the same section either overwrote it (a passing answer: reset into stage 1) or quarantined it (a failing answer: `_reject_faq` → `rejected`, embedding dropped). Shown red without the change (`2 failed`), green with it.

## 3. Commands

- **kind (T-14)**: run inside the API pod, where the app's DB URL and Temporal host are configured. Not executed in this stage (no kind in my brief).
  ```bash
  kubectl --context kind-agentos -n agentos exec deploy/agentos-api -- \
    python -m services.runtime.knowledge.faq_regen_cli --dry-run [--tenant <t>] [--document-id N …]
  kubectl --context kind-agentos -n agentos exec deploy/agentos-api -- \
    python -m services.runtime.knowledge.faq_regen_cli --apply [--tenant <t>] [--document-id N …]
  # add --json for the raw report; run --apply a second time: must print "… 0"
  ```
- **CI (OQ-6)**: only after the FAQ golden passes on kind with the chosen variant (T-11/T-14). Same two commands, run by DevOps in the CI app namespace against `deploy/agentos-api`. The namespace and kubeconfig come from DevOps' env/runbook; I have not verified them (I did not read `.env.ci`). Send the `--dry-run` output (counts per reason and tenant) to the main session, wait for "go", then `--apply`.
- Exit codes:
  - `0` = ok;
  - `2` = a derivation dispatch failed (the rows stay superseded; re-run the derivation for the listed documents);
  - `3` = Temporal unreachable, checked BEFORE any write (nothing written).

## 4. Tests (real output, PG 5434, `-n 0`)
```
pytest services/tests/test_kb_faq_regen.py → 7 passed in 3.18s
  same file with the faq_publish change reverted → 2 failed, 5 passed (protection is load-bearing)
```
Suites (`test_kb_faq*.py` in 2 chunks + 21 re-ingest/publish test files: every test file mentioning reingest / KbIngestWorkflow / publish_derived): see §7.
`ruff` on all 4 files: clean · `secret-scan` → CLEAN · `lint-guardrails`: no finding on these files.

Tests:
1. Only untouched machine FAQs that fail are selected (qualifier, heading, duplicate); counts per reason and per tenant.
2. Human touch is recognised from the row AND the journal.
3. The dry run writes nothing (full `to_jsonb` snapshot of both tenants + gate-log count).
4. Apply:
   - human-released, human-decided, human-edited and passing FAQs stay byte-identical, even though the re-derivation re-proposes a human question;
   - the bad FAQs are archived;
   - the duplicate is held, keeping the older passing one;
   - the regenerated FAQ is a NEW row;
   - the other tenant is untouched;
   - a second apply changes 0 rows.
5. A source that is not live ⇒ flag, never derive; not re-selected afterwards.
6. CLI: dry-run is the default and writes nothing; `--apply` with no Temporal host exits 3 and writes nothing.
7. A re-derivation never rewrites a live human-approved generated FAQ (passing and failing re-proposals).

## 5. Autonomous Decisions
- **AD-regen-1 (re-ingest side effect, approved by the orchestrator):** `faq_publish` now leaves any LIVE generated FAQ that a human released, edited or decided on byte-identical on ANY re-derivation, including a normal re-ingest of an unchanged document. Before, such a row was rewritten (and sent back to stage 1) or quarantined when the model re-proposed its question with other spans. Rows retracted by a source change are not live and are re-derived exactly as before, so a changed policy still reaches HR as a new candidate. A human-approved FAQ whose section text is unchanged can no longer be replaced by the model; HR edits it instead.
- **AD-regen-2:** "superseded" = `status='archived'` + `retract_reason='regen:<reason>'` + journal decision `superseded`. FAQ statuses have no `superseded` value; `archived` is the existing soft-retire status, is ignored by the dedupe probe (so the new version is a new row) and is not restored by `faq_lifecycle.restore_for_document` (that only touches `retracted` rows with the lifecycle reason).
- **AD-regen-3:** a row that cannot be regenerated is flagged with `needs_review` (out of T1) rather than archived, so it stays visible and editable.
- **AD-regen-4:** R-4 duplicates are held, not regenerated (re-deriving would re-propose the same near-duplicate); a human-owned partner is always the one kept.

## 6. Proposed TD
- P3 worker: `faq_regen` journals with the fixed actor `faq-regen`; if B wants the CLI operator's identity in the journal, add `--actor` (not in the spec).

## 7. Suite results (PG 5434, `-n 0`, with the faq_publish change in place)
```
test_kb_faq*.py chunk 1 (12 files, incl. test_kb_faq_gate_wiring.py, test_kb_faq_regen.py) → 235 passed
test_kb_faq*.py chunk 2 (11 files)                                                        → 213 passed
re-ingest / KbIngestWorkflow / publish_derived test files (21, non-test_kb_faq*)           → 553 passed, 1 skipped
```
0 red.

---

## R-4 fix (rules §13.3, on HEAD aa02bbf)

**Failure.** Golden T-11 V0 on kind/H100: R-4 held 73 of 135 FAQs, and 42 of those answered something their kept partner did not (doc-012: "…có hiệu lực từ ngày nào?" vs "…áp dụng cho đối tượng nào?", "chi phí ở" vs "chi phí đi lại", "ngắn hạn" vs "dài hạn", "phụ cấp chuyển vùng" vs "điều kiện chuyển vùng").

**Root cause (Validation · `faq_derived.select_batch_holds`).** A pair was a duplicate on question↔question e5 cosine ≥ τ alone. e5 scores different Vietnamese template questions ≥ 0.9 (R-26: median nearest-neighbour 0.937). OQ-25 / TD-0580 had already asked for a second signal; stage 1 shipped without it.

**Fix (generic, once).** A same-document pair is a duplicate only if ALL hold: cosine ≥ τ, no qualifier difference (unchanged), AND the two answers overlap on the source.
- The overlap check lives in the new shared helper `knowledge/faq_span_overlap.py` (`spans_overlap`, `norm_text`, `answer_spans`, `SPAN_TOKEN_OVERLAP_MIN = 0.5`, mirrored from `thresholds.yaml span_token_overlap_min`). It is golden's coverage overlap, moved there rather than copied: `kb_faq_golden_metrics` now imports it, and a test pins `gm.spans_overlap is faq_span_overlap.spans_overlap`.
- Spans are located in the normalised document text as character intervals; when a span cannot be located, the check falls back to token containment.
- Anchors and the qualifier rule are kept. Cross-document flagging (`flag_near_duplicate`) is unchanged.

**Signature change** (keyword-only, backward compatible): `select_batch_holds(rows, pairs, tau, anchors=(), *, document_text="", token_overlap_min=None)`; rows may carry `answer_spans` (otherwise `answer` is the one span).
- `hold_batch_duplicates` now reads `answer_spans` (both SQLs) plus `kb_document.content`.
- `faq_regen` passes the document content.
- `kb_faq_golden_metrics.near_duplicates(faqs, cache, *, tau, doc_norm="", token_overlap_min=None)` forwards `answer_spans`, `doc_norm` and `token_overlap_min`.
- **Open for golden / orchestrator:** `kb_faq_golden_score.py:112` still calls `gm.near_duplicates(served, cache, tau=tau)`. It should pass `doc_norm=doc_text.norm, token_overlap_min=float(matching["span_token_overlap_min"])`; without them the scorer decides by token containment only and can still count "ngắn hạn/dài hạn"-style clause pairs as duplicates. That file is outside this task's list. Optional: `kb_faq_golden_data.norm_text` can delegate to `faq_span_overlap.norm_text` (identical definition) to drop the last one-line duplicate.

**Re-measure (offline replay of the stored runs, partner = `near_dup_of`).**

| Run | FAQ | Held before | Still held after |
|---|---|---|---|
| v0-1022 | — | 33 | 2 |
| v0b | 235 | 79 | 6 |
| v1b | 24 | 3 | 0 |

One pair still held is "Thủ tục đặt vé máy bay…" vs "Thời hạn tạo yêu cầu đặt vé…": both answer from the same clause. The full golden rerun on kind is T-11's job.

**Tests** (`test_kb_faq_gate_quality.py`, red when reverted: the 4/4 doc-012-shaped pairs are held once overlap is forced to True):
- 4 doc-012-shaped pairs are not held;
- a reworded twin with the same span is held;
- partially overlapping spans count as the same answer;
- the level-2/3 family with the same span stays kept;
- one shared overlap definition.

Golden's `test_scorer_and_r4_gate_agree_on_which_pairs_are_duplicates` passes unchanged.

**Exit gate (PG 5434, `-n 0`).** `test_kb_faq*.py` in 2 chunks: 248 passed · 213 passed (`gate_quality`, `golden_score`, `regen`, `gate_wiring` included). `ruff` clean · `secret-scan` CLEAN.

---

## R-4 v2 (§13.3 step 6: second fix in the same region, so the analysis is rewritten; HEAD e58fcf0)

**Failure (kind dry-run 2026-10-23, `/private/tmp/claude-501/regen-dry.txt`).** 339 of 366 selections were `hold_duplicate` (fptshop 108, long_chau 258). I exported the 339 pairs read-only from kind (questions, spans, document contents; scratchpad only, not committed). Most held pairs ask about DIFFERENT things that one passage answers:
- doc#253: one return-policy clause lists "thuốc nhỏ mắt", "siro kháng sinh", "dầu gội trị gàu", "dung dịch súc miệng" — every product question was held against one kept FAQ;
- doc#118: "nhận lương qua ngân hàng khác" vs "đổi số tài khoản nhận lương";
- doc#12: "Phó giám đốc" vs "Giám đốc" allowance.

Correction on the cited "true twins": doc#275 3197/3196 (0.991) is "…khi đơn **chưa** thanh toán" vs "…khi đơn **đã** thanh toán", and doc#266 (0.998) is "**sau** 3 ngày" vs "**trong** 3 ngày". These are opposite conditions, i.e. DIFFERENT questions. They should NOT be held, and the new rule releases them.

**Analysis rewritten — what each signal measures.**
- e5 question cosine measures *same topic*.
- Answer-span overlap measures *same passage*.
- Neither measures *same question*: a list clause answers one question per list item. The missing signal is the **subject** of the question.
- Why v1 did not catch it: the golden fixtures and my stage-1 tests had one passage per question, so "same passage ⇒ same question" was never contradicted.

**Fix (generic, data only for the template words).** `faq_gate_text.distinct_subjects(q_a, q_b, document_words)` returns the words that make two questions different. A word counts when ALL hold:
1. it is not a question-template word (fixture `faq_qualifier.fixture.json → question_template_words`: interrogatives, particles, address pronouns, connectives, "định nghĩa / được hiểu là" scaffolding);
2. it occurs in the source document, or it contains a digit (a row or level number is a selector even when the text never spells it: "dòng 17" vs "dòng 13");
3. it is missing from the other question.

Words are lower-cased NFC **with** diacritics: folding would merge "thuốc" (medicine) and "thuộc" (belongs to).

`select_batch_holds` now holds a pair only when ALL hold:
- cosine ≥ τ;
- no qualifier difference;
- `distinct_subjects == []`;
- the answer spans overlap.

**Deviation from the proposal (EACH side → EITHER side):** one distinct subject word on either side is enough to release the pair.
- With "each side", "Phó giám đốc … bao nhiêu?" vs "Giám đốc … bao nhiêu?" (0.990) stays held, because only one side has an extra word.
- The asymmetry follows the costs. A wrong hold withdraws a correct, specific FAQ from chat (the regression B fears). A wrong release serves one FAQ twice, which is v2 behaviour and is still flagged by the cross-row `needs_dup_review`.

**Qualifier rule:** kept as an independent rule, not subsumed. Every value it separates ("level 2"/"level 4", "nhân viên shop"/"nhà thuốc") is also separated by the word rule when the qualifier words appear in the document. It still matters in two cases:
- a business-unit needle (from `kb_scope`) not spelled in the document text;
- one-sided qualifiers whose word is absent from the document.

**Re-measure (offline replay of the 339 kind pairs against their recorded kept partner):** 339 held → **15 still held**, all genuine rewordings:
- 2 × "Hệ số thưởng … trên 100% đến dưới 130%" (word order);
- "Định nghĩa công tác ngắn hạn" / "Công tác ngắn hạn là gì?";
- "Ai phê duyệt các trường hợp ngoại lệ…" (order);
- "Mức hưởng CSKH dòng 29" / "CSKH dòng 29 mức hưởng";
- "CS INC ECOM dòng 15 cột 4" (order);
- "Bao ve dòng 13" (wording);
- "Khoảng từ 80% đến 90% có hệ số…" / "Hệ số tương ứng với mức từ 80% đến 90%…";
- 7 byte-identical questions (doc 108 Cấp 2/3/4, doc 22, doc 101 ×3).

The real `--dry-run` on kind after the redeploy is pending (§R-4 v2-d below).

**Section-hash skips (docs 12, 107, 108).** Not TD-1316. Comparing stored `kb_section` hashes with today's split of the stored content:
- doc 12: 3 of 23 stored sections mismatch (ords 20–22: today's splitter opens "Phụ lục 01/02" where the stored rows say "Điều 5 › Khoản 1/2");
- doc 107: 1 of 25 mismatches;
- doc 108 (xlsx): 57 of 57 mismatch, from the extra "Phụ lục 1" section, which shifts every later ord.

These documents' sections were stored by an older splitter (before the "Phụ lục" annex rule; ETL'd v2 data). The remedy already exists: `python -m services.runtime.knowledge.kb_reingest --apply --document-id N` (re-split + FAQ rebind).

Regen **did** skip those FAQs silently (a `continue`). Now fixed fail-loud:
- `faq_regen.select_with_skips` returns them;
- the report carries `skipped` (`reason='section_unverifiable'`) and `skipped_by_document`, plus a WARNING log;
- the CLI prints "KHÔNG kiểm được … chạy kb_reingest --apply trước".

Proposed TD (P2 worker): "documents whose stored sections predate the current splitter (Phụ lục rule) — kind docs 12/107/108; run `kb_reingest --apply` for every document where `load_sections` reports a hash mismatch, then re-run `faq_regen`."

**Tests (red when reverted: all 7 `_DISTINCT` pairs are held once `distinct_subjects` is forced to `[]`).**
- `test_kb_faq_gate_quality.py`:
  - 7 distinct pairs are not held even with the same answer span: products, bank vs account, Phó/Giám đốc, chưa/đã, sau/trong, row 17/13;
  - 4 reworded twins are held;
  - diacritics keep "thuốc"/"thuộc" apart.
- `test_kb_faq_regen.py`: the unverifiable section is reported, not silently skipped.
- Fixtures that used "(cách {i})" numbering for twins now use template-only rewordings (a differing number is now correctly a distinct subject).
- Golden's `test_scorer_and_r4_gate_agree…` passes unchanged. The scorer already passes `doc_norm` (`kb_faq_golden_score.py:112`), so golden and gate use one definition.

**Exit gate (PG 5434, `-n 0`).** `test_kb_faq*.py` (golden tests included) in 2 chunks: 262 passed · 214 passed. `ruff` clean · `secret-scan` CLEAN.
- LOC: `faq_derived` 491, `faq_gate_text` 260, `faq_regen` 322, `faq_regen_cli` 128 (all under the 500 budget).
- Test files: `gate_quality` 561, `regen` 315 (under the 800 test budget).
