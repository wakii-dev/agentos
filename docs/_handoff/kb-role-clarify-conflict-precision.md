# kb-role-clarify-conflict-precision — Execution Prompt
> Plan: docs/specs/kb-role-clarify-conflict-precision.html (B duyệt 2026-10-29) · Stages: 3 · Deliverables: T-1..T-8

## TASK
KB chat: thu hẹp nguồn theo nhánh câu hỏi đã nêu (R-1), hỏi lại khi các nhánh nằm ở nhiều văn bản (R-2), chặn trả lời lệch đối tượng (R-3), cổng mâu thuẫn chỉ theo tập bằng chứng (R-4), cờ fact chính xác hơn (R-5), đo được (R-6).

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos/tmp/wt-kb-roleclar`, nhánh `fix/kb-role-clarify-conflict-precision` (tách từ `ci` 5f9ae312).

## CONTEXT
- Code map: spec §Context (G-1..G-5) — kb_clarify.py:298, kb_answer.py:337-379, kb_answer_verify.py:300-355, conflict_gate.py:52-156, faq_publish.py:367-432, fact_store.py:83-107.
- kb_clarify.py / kb_answer.py / kb_answer_verify.py / faq_publish.py ở 499–500/500 dòng ⇒ logic mới ở module mới.
- Test PG: `AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test`, mutex `/private/tmp/claude-501/pg5434-lock`.

## QUYẾT ĐỊNH B
OQ-1 có (đóng cờ giả sau deploy, dry run trước) · OQ-2 có (khôi phục fact bị gỡ vì cờ giả) · OQ-3 vẫn chặn khi một bản doc_date ở trong tập bằng chứng · OQ-4 ghi nợ riêng.

## STAGES (DAG)
### Stage 1 (song song, file không trùng)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| ctx | R-1, R-2, R-4 (T-2, T-4) | `services/runtime/ai/kb_branch.py` (mới), `services/runtime/ai/kb_clarify.py`, `services/runtime/ai/kb_answer.py`, `services/runtime/knowledge/conflict_gate.py`, `services/tests/test_kb_branch.py` (mới), `services/tests/test_kb_conflict_gate_evidence.py` (mới) |
| facts | R-5 (T-5) | `services/runtime/knowledge/fact_conflict_rules.py` (mới), `services/runtime/knowledge/faq_publish.py`, `services/runtime/knowledge/fact_normalize.py`, `services/tests/test_kb_fact_conflict_rules.py` (mới) |
| heldout | R-6 ca bench (độc lập, không đọc code mới) | `services/tests/fixtures/kb_retrieval_bench/cases.yaml`, `heldout.yaml`, `documents.yaml` (chỉ thêm ca/doc tổng hợp) |
- Exit gate: pytest các file test mới + `test_kb_clarify*.py test_kb_answer_cascade.py test_kb_faq_gate.py test_kb_golden_synth.py test_kb_entity_normalize.py test_kb_supersede_dates.py` xanh; ruff; LOC ≤ budget.
- Handoff: `docs/_handoff/kb-role-clarify-conflict-precision-stage-1-done.md`

### Stage 2
| Agent | Deliverables | FILES |
|---|---|---|
| verify | R-3 (T-3) + metrics R-6 | `services/runtime/ai/kb_verify_subject.py` (mới), `services/runtime/ai/kb_answer_verify.py`, `services/runtime/ai/kb_verify_salvage.py` (nếu cần), metric module KB hiện có, `services/tests/test_kb_verify_subject.py` (mới) |
- Exit gate: pytest + bench `kb_retrieval_bench` đạt ngưỡng R-6.

### Stage 3: E2E kind (lane kb + ca T-1) → senior review → scan → docs sync → hỏi B commit/MR; T-8 sau deploy CI.
