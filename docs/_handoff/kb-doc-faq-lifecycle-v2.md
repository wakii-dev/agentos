# kb-doc-faq-lifecycle v2 — Execution Prompt
> Plan: `docs/specs/kb-doc-faq-lifecycle.html` §v2 (B duyệt v2 2026-10-27) · ADR-0097, ADR-0098 (Accepted) · Stages S6–S12 · Deliverables T-13…T-27

## TASK
Đưa yêu cầu v2 của team HR (`Workflow-VanBan-FAQ_v2.html` = nguồn chuẩn luật) vào KB trên nền commit `08ff800c`, một đợt, trước khi deploy CI.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos/tmp/wt-kb-lifecycle`, nhánh `feat/kb-doc-faq-lifecycle`. Không commit trong stage; orchestrator commit cuối (sau khi B test).

## CONTEXT
- v1 đã có: `serving_gate`, `doc_lifecycle`/`replacement`, `kb_events`, `faq_lifecycle_store`, `faq_quality_metrics`, `kb_notify`, `kb_claims` (ADR-0097), schedule `kb-lifecycle-daily`, lane e2e `kb-lifecycle.spec.ts`.
- Test PG CHỈ container :5434, `-n 0`, bọc mutex `/private/tmp/claude-501/pg5434-lock` (xem `kb-doc-faq-lifecycle.md` §CONTEXT). CẤM 5433, cấm `*agentops*`, kube `--context kind-agentos`, kind lock `/private/tmp/claude-501/kind-agentos-lock`. CẤM đọc `.env.ci/*` / secret.

## QUYẾT ĐỊNH B (bắt buộc)
OQ-13 một đợt đủ hết · OQ-9 kill switch theo tenant, mọi kênh, 1 điểm chặn ở gateway trả lời KB, fail-closed · OQ-12 QMS không đọc được ⇒ 422 khi tải lên · OQ-11 golden → phòng ban `eval`, connector tắt mọi tenant (giữ code) · OQ-10 từ điển v2 theo ADR-0098 · ADR-0097 không giữ dữ liệu phân quyền · OQ-14 theo tài liệu quy trình.

## STAGES (DAG)
| Stage | Agent | T | FILES TO WRITE (không trùng trong stage) |
|---|---|---|---|
| S6 | A | T-13 | `services/runtime/migrations/kb_lifecycle_v2.py` (mới) + đăng ký registry, `_kb_vocab.py`, test migration |
| S7 | B | T-14 | `knowledge/department_access.py`, approval/doc/faq routes + `_kb_docs_db.py`/`_kb_faq_db.py`, upload/QMS, lifecycle daily/schedule, connector sync off + test |
| S7 | C | T-15 | `knowledge/kb_chat_switch.py` (mới), `routes_kb_chat_switch.py` (mới), file chứa `run_kb_turn`, đường Teams/FPT Chat, `ai/eval/kb_golden_run.py` + test |
| S7 | D | T-16 | dictionary store/routes/import/suggest, `dictionary_access.py` (mới) + test |
| S7 | E | T-17 | `routes_kb_quality.py`, `routes_kb_feedback.py`, `routes_kb_unanswered.py`, `_kb_worklist_db.py` + test |
| S8 | F | T-18 | `contracts/` + gen, `services/ui-v2/src/lib/kb*` |
| S9 | G…K | T-19…T-23 | mỗi agent một nhóm `components/kb/<tab>*` riêng |
| S10 | L | T-24 | `pages/KbAdmin.tsx`, `docs/guide/*`, `e2e/kbDom.ts` |
| S11 | orch | T-25, T-26 | E2E kind + golden |
| S12 | orch | T-27 | review loop, scan, đồng bộ docs, MR |

Đăng ký router mới trong `services/api/app.py` (nếu cần) do orchestrator làm sau S7 — agent S7 KHÔNG sửa `app.py`, chỉ báo tên router trong handoff. File chạm ngoài danh sách ⇒ dừng, ghi vào handoff.

Exit gate mỗi stage: pytest file test của stage (mutex :5434) + `ruff check` + `bash scripts/lint-guardrails.sh --staged` (sau `git add -N`) sạch; FE thêm `npm run check:fe && npm run test`. Handoff `docs/_handoff/kb-doc-faq-lifecycle-v2-stage-<k>-<agent>-done.md`.

## ORCHESTRATOR · ERROR RECOVERY · FINAL EXIT
Như `kb-doc-faq-lifecycle.md`. Final: R-25…R-53 100% ✅ · E2E kind 2 lần xanh · golden không tụt so với T-10 · review 0 P0–P1 · scan CLEAN · MR vào `ci`.
