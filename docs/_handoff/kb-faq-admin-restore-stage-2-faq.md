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
