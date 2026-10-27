# kb-doc-faq-lifecycle — Execution Prompt
> Plan: `docs/specs/kb-doc-faq-lifecycle.html` (B cho làm 2026-10-27, kèm 4 góp ý team HR đã vào spec) · Stages: 5 · Deliverables: T-1…T-11

## TASK
Đưa vòng đời Văn bản & FAQ (UC1–UC13, BR-01..BR-19, M1–M9) vào KB hiện có, với chuỗi 2 cấp (Nhân viên soạn → Trưởng bộ phận) cho MỌI phòng ban, theo spec.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos/tmp/wt-kb-lifecycle`, nhánh `feat/kb-doc-faq-lifecycle` (tách từ `origin/ci`). Không commit trong stage; orchestrator commit ở cuối.

## CONTEXT
- KB đã có: `kb_document` (status, effective_from/to, supersedes_id), `kb_faq` + `kb_faq_revision`, chuỗi duyệt `kb_approval_stage` theo danh mục (ADR-0077, seed 3 cấp HR), `faq_gate` (5 điều kiện), OCR review, T1 FAQ / tầng tìm trong văn bản.
- Test PG-only, CHỈ dùng container :5434, `-n 0`, bọc mutex:
  `until mkdir /private/tmp/claude-501/pg5434-lock 2>/dev/null; do sleep 20; done; echo "kb-lifecycle $(date)" > /private/tmp/claude-501/pg5434-lock/owner` … pytest … `rm -rf /private/tmp/claude-501/pg5434-lock`
  DSN: `AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test .venv/bin/python -m pytest <files> -n 0 -q -p no:cacheprovider` (venv ở checkout chính: `/Users/koi/Documents/workspaces/agentos/.venv`).
- **CẤM** port 5433, cấm mọi thứ tên `*agentops*`, kube luôn `--context kind-agentos`; kind lock `/private/tmp/claude-501/kind-agentos-lock`.
- **CẤM** đọc `.env.ci/*` hay bất kỳ file secret nào; không thử endpoint bằng secret.

## QUYẾT ĐỊNH B (bắt buộc phản ánh)
OQ-1 giữ tầng tìm trong văn bản, chỉ trên văn bản đang tra cứu · OQ-2 2 cấp cho mọi phòng ban · OQ-3 bỏ tự thay thế, Cấp 2 xác nhận · OQ-4 chuyển dữ liệu theo bảng ánh xạ · OQ-5 Portal là kênh chắc chắn · OQ-6 Cấp 2 vượt cổng có lý do · OQ-7 admin chỉ xem + cấu hình.

## CONSTRAINTS
rules §0 (harness, generic tier), §3, §5.3 (migration idempotent, soft-delete), §6 (size budget/ratchet — `scripts/lint-guardrails.sh --staged` phải sạch), §13 (đọc trước khi viết, không bịa, canonical path, hợp đồng biên). Tên cột / route / slug tiếng Anh; nhãn tiếng Việt chỉ ở UI.

## STAGES (DAG)
| Stage | Agent | T | FILES TO WRITE (không trùng trong stage) |
|---|---|---|---|
| S1 | A | T-1 | `services/runtime/migrations/kb_doc_faq_lifecycle.py` (mới) + đăng ký registry, `_kb_vocab.py`, `_kb_rbac_converge.py`, `services/api/auth.py` (vai mới), realm kind (`infra/keycloak/*`), test migration |
| S2 | B | T-2 | `knowledge/approval_chain.py`, `faq_approval.py`, `knowledge/department_access.py` (mới), `_kb_faq_db.py`, `routes_kb_approval.py`, `routes_kb_faq.py` + test |
| S2 | C | T-3 | `knowledge/serving_gate.py` (mới), `kb_acl_predicates.py`, `ai/kb_faq_sql.py`, `knowledge/_hybrid_sql.py` + test |
| S2 | E | T-5 | `knowledge/faq_gen*.py`, `activities/kb_derive.py` + test |
| S3 | D | T-4 | `knowledge/replacement.py` (mới), `supersede.py`, `doc_lifecycle_journal.py`, `supersede_cascade.py`, `routes_kb_ocr.py`, `_kb_docs_db.py`, `routes_kb_lifecycle.py` (mới) + test |
| S3 | F | T-6 | `kb_lifecycle_daily_workflow.py` + `activities/kb_lifecycle.py` (mới), `worker.py`, `knowledge/kb_notify.py` (mới) + test |
| S3 | G | T-7 | `knowledge/faq_quality_metrics.py` (mới), `routes_kb_quality.py` (mới), `knowledge/metrics.py` + test |
| S3 | H | T-8 | `contracts/` + `make contracts-gen`, gỡ `faq_delete` đường xoá |
| S4 | I | T-9 | `services/ui-v2/src/{pages/KbAdmin.tsx,components/kb/*,lib/kbFaqApi.ts,lib/kbApi.ts,lib/kbWorklistApi.ts}`, `docs/guide/*` |
| S5 | orch | T-10, T-11 | E2E kind + golden, senior review, scan, tracker/TECHDEBT, MR |

Mỗi stage: exit gate = pytest các file test của stage (mutex :5434) + `ruff check` + `bash scripts/lint-guardrails.sh --staged` (sau `git add -N`) sạch; handoff `docs/_handoff/kb-doc-faq-lifecycle-stage-N-done.md` (file đổi · hợp đồng/shape · số test · version · quyết định tự chọn).

## ORCHESTRATOR
Đọc lại spec mỗi stage · phát stage bằng sub-agent · tự chạy exit gate bằng lệnh · FAIL ⇒ quy trình §13.3 trong stage đó · ghi handoff · stage kế. Cập nhật spec §Tasks + tracker trong commit cuối.

## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại phần thiếu với scope hẹp · hạ tầng chết ⇒ khởi động lại, không mock · việc lâu ⇒ chạy nền · Context7 không có ⇒ ghi `unverified`.

## FINAL EXIT
R/T 100% ✅ · E2E kind + golden đạt ngưỡng spec · review 0 P0–P1 · scan CLEAN · MR vào `ci`.
