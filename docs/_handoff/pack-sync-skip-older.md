# pack-sync-skip-older — Execution Prompt
> Plan: docs/specs/pack-sync-skip-older.html (approved 2026-12-10) · Stages: 2 · Deliverables: T-1..T-6 · GitLab #3050

## TASK
Ở đường `pack_sync`, quy trình/bảng của pack không mới hơn DB được bỏ qua (ghi detail, log, metric, audit) thay vì làm cả pack `failed`. Đường cài tay giữ nguyên.

## WORKING DIR
Worktree `tmp/wt-3050`, nhánh `fix/3050-pack-sync-skip-older` (từ `ci`).

## CONTEXT
- Code: `services/runtime/workforce_seed/{loader,pack_tables,pack_sync,pack_sync_db}.py`, `services/runtime/factory_metrics.py`.
- `loader.py` đang đúng trần 500 dòng, `writers.py` 481, `pack_sync.py` 483: thêm code phải kèm tách module (chỉ di chuyển).
- Test PG chạy trên EKS (`scripts/test-eks.sh`), không chạy pytest `services/` trên máy dev. Có đỏ sẵn trên `ci`: so danh sách, không so số.

## OWNER DECISIONS
OQ-1 giữ `synced` + detail · OQ-2 detail + log + metric + audit, không gửi tin nhắn.

## CONSTRAINTS
G0 inv. 3–4, G4.3 (test đỏ khi bỏ bản sửa; không nới assertion cũ), G5 (trần dòng), P1.2 (không biết use case). Không commit, không push, không deploy trong stage.

## STAGES (DAG)
### Stage 1: T-1 → T-2 → T-3 → T-4 — một agent (tuần tự, chung chữ ký `seed_worker_pack`)
| Deliverables | FILES TO WRITE |
|---|---|
| T-1..T-4 | `services/runtime/workforce_seed/{loader,pack_tables,pack_sync,pack_sync_db}.py` (+ module tách nếu cần) · `services/runtime/factory_metrics.py` · `services/tests/test_pack_sync_skip_older_pg.py` · docstring/spec liên quan |
- Exit gate: test mới xanh và đỏ khi bỏ bản sửa · bộ `-k "pack or seed_worker"` không có đỏ mới so với baseline `origin/ci` · `ruff check` · `bash scripts/lint-guardrails.sh` không báo file đã sửa.
- Handoff: `docs/_handoff/pack-sync-skip-older-stage-1-done.md`

### Stage 2: T-6 (tài liệu, review, scan; commit sau khi người dùng xác nhận) → T-5 (kiểm trên CI sau khi merge và auto-deploy)

## ORCHESTRATOR
Kiểm exit gate bằng lệnh. FAIL ⇒ G4.3.
## FINAL EXIT
R/T 100% ✅ · review 0 P0–P1 · scan CLEAN · commit sau khi người dùng xác nhận.
