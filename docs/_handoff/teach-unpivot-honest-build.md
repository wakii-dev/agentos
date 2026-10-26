# teach-unpivot-honest-build — Execution Prompt
> Plan: docs/specs/teach-unpivot-honest-build.html (B duyệt 2026-10-25, OQ theo đề xuất mặc định) · Stages: 3 · Deliverables: R-1…R-4

## TASK
Lane Dạy việc classic dựng được bước unpivot; chat tóm tắt đúng đội thật; chạy thử so cột đầu ra + xem trước; câu hỏi không chặn hiện như ghi chú (Cowork + Portal).

## WORKING DIR
repo root, nhánh `feat/dieppnn/teach-unpivot-honest-build` (tách từ `origin/ci` 26295191).

## CONTEXT
- Test PG: kind local ns `agentos-infra`, DSN qua port 5433 (superuser — template cần `CREATE EXTENSION vector`).
- `.venv/Scripts/python.exe -m pytest <files> -q -p no:cacheprovider`.
- FE: `apps/cowork` (`npm run test`, `npm run typecheck`), `services/ui-v2` (`npm run test`, `npm run check:fe`).

## QUYẾT ĐỊNH B
- OQ-1: `clarification_needed` → ghi chú (không cảnh báo, không chặn).
- OQ-2: tóm tắt server THAY phần chữ model viết sau lượt dựng đội.
- OQ-3: không biết cột mong muốn → `unknown`, chỉ báo, không chặn.
- OQ-4: lưu xem trước cùng verdict, ≤ 5 dòng.
- OQ-5: chưa có session_id → T-0 hoãn (ghi Changelog).
- OQ-6: lane v3 ngoài phạm vi.

## CONSTRAINTS
§0 (generic, không per-case) · §3.3 (một đường op→skill) · §4.5 (guard đầu ra vẫn chạy) · §6 (budget LOC: `chat_worker_tools.py` đang 500/500) · §13. Không commit trong stage.

## STAGES (DAG)
### Stage 1 (song song)
| Agent | T | FILES TO WRITE |
|---|---|---|
| A | T-1 (R-1) | `_rule_evidence.py`, `_job_analyzer_schema_parts.py`, `_rule_compilers.py`, `_op_columns.py`, `services/tests/test_rule_unpivot.py` |
| B | T-2 (R-3) | `chat_build_summary.py` (mới), `chat_worker.py`, `chat_worker_tools.py`, `chat_worker_v2.py`, `chat_worker_contract.py`, `services/tests/test_chat_build_summary.py` |
| C | T-3 (R-4 BE) | `trial_output_check.py` (mới), `trial_runner.py`, `services/tests/test_trial_output_check.py` |
| D | T-4 (R-2 Cowork) | `apps/cowork/src/teachDraftModel.ts`, `teachLive.ts` + test tương ứng |
- Exit gate: pytest các file test mới + test cũ của module; vitest/typecheck Cowork.

### Stage 2 (song song) — Reads: stage-1-done
| E | T-5 (R-4 Cowork) | `teachTrialModel.ts`, `ui/TrialResultView.tsx`, `teachDraftModel.ts` (KIND_LABELS) + test |
| F | T-6 (R-2 + R-4 Portal) | `ui-v2/src/components/teach/teachDraftModel.ts`, `TeachDraftPanel.tsx` (+ con), `lib/teachApi.ts`, `docs/guide/*.html` + test |

### Stage 3
Test tổng · review · scan · đồng bộ tracker/spec · rebase lên `origin/ci` · commit.
