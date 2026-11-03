# platform-feedback — Stage 1 done (orchestrator)

Spec `docs/specs/platform-feedback.html` (APPROVED) · GitLab #1809 · nhánh `feat/1809-platform-feedback` · chưa commit.

## Kết quả
| Agent | Tasks | Handoff chi tiết | Trạng thái |
|---|---|---|---|
| A — backend | T-1…T-5 | `platform-feedback-stage-1-a.md` (API thật, mã lỗi, schema yaml) | ✅ code + kiểm tĩnh · ❌ pytest chưa chạy (EKS không tới được: `kube context eks-agentos-dev not found`) |
| B — FE modules | T-6 | `platform-feedback-stage-1-b.md` (chữ ký export, mã lỗi, shape `collectContext`) | ✅ 73/73 vitest, tsc, eslint |

## Orchestrator verify (lệnh, 2026-11-03)
- `ruff check` file backend mới + test → `All checks passed!`
- import smoke `services.api.routes_feedback`, `services.runtime.feedback.store`, `services.runtime.migrations.platform_feedback` → ok
- `wc -l`: `migrations/__init__.py` 500 · `config_flags_extra.py` 499 · `routes_feedback.py` 231
- `npx vitest run src/components/feedback` → 73 passed
- Sửa nhỏ: `services/tests/test_migration_registry_split.py` thêm `_apply_platform_feedback_postgres` sau `_apply_guard_tables_postgres` (đề nghị #10 của A).

## Quyết định tự chủ mới (ghi §Design)
Xem "Lệch spec" trong stage-1-a (FeedbackDetail lồng; dạng lỗi `{"detail":{"error","detail"}}`; kind tệp suy theo loại; 413 hai mã; presign 300 s) và stage-1-b (`startRecording` async + `done`).

## Cho Stage 2 (C)
Đọc nguyên văn mục "API thật" của stage-1-a và "Exported API" + "collectContext shape" của stage-1-b.
