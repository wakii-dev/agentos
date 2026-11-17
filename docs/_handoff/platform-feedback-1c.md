# platform-feedback 1c + 1d — Execution Prompt
> Plan: docs/specs/platform-feedback.html (1c + 1d approved 2026-11-17, chat "ok làm theo e đề xuất nha") · Stages: 2 + final · Deliverables: T-18…T-21, T-24, T-25

## TASK
1c: lead của mảng (`*.lead`) xem báo lỗi của mảng mình (chỉ xem). 1d: team AI xuất Excel/CSV + sheet "Tổng hợp".

## WORKING DIR
`tmp/wt-2168`, branch `feat/2168-feedback-lead-view` (từ `origin/ci` @ 9a219698). Một MR, Closes #2168 #2170.

## CONTEXT
- Báo lỗi giai đoạn 1/1b đã merge: `services/api/routes_feedback.py`, `services/runtime/feedback/{store,attachments,redaction,retention}.py`, migration `services/runtime/migrations/platform_feedback.py`, FE `services/ui-v2/src/pages/MyFeedback.tsx` + `src/components/feedback/*` + `src/lib/feedback{Api,Types}.ts`.
- Phạm vi mảng của một người hiện nằm trong `services/api/authz_evaluator.py::_parameterized_allow` (`legacy_role_map.virtual_assignments(p.roles)` ∪ `user_domain_assignments_store.assigned_pairs(username, tenant)`).
- Export mẫu: `services/api/routes_kb_unanswered.py` (+ chống công thức lặp ở `services/runtime/report_delivery/renderers.py`).
- Máy dev KHÔNG tới được EKS (memory: verify qua merge ci → ci-agentos). Test PG chạy được hay không: thử `scripts/test-eks.sh`, lỗi thì ghi nguyên văn, không giả xanh.

## OWNER DECISIONS
OQ-12 lead = role `<mảng>.lead` (skill_type `lead` trong `LEGACY_ROLE_MAP`) · OQ-13 báo cáo mảng rỗng ⇒ chỉ team AI · OQ-14 lead chỉ xem · AD-38 không sync Google Sheet · không index GIN.

## INVARIANTS (ROOT "một nguồn")
- Một nguồn phạm vi mảng: `authz_evaluator.principal_pairs(p)` (tách từ `_parameterized_allow`, hành vi không đổi). Không bảng/dict role→mảng thứ hai.
- Danh sách role mặc định của `feedback.view_domain` suy từ `LEGACY_ROLE_MAP`, không liệt kê tay.
- Một luật xem: `store._load` (đọc) — cổng ghi (`add_reply`, `patch`) không nhận `lead_domains`.
- Một luật lọc triage: export dùng lại bộ lọc của `list_triage`.
- Một hàm chống chèn công thức (không viết bản thứ ba).
- Không đụng: `redactor*.py`, `retention.py`, `attachments.py` (trừ khi bắt buộc — ghi lý do), `app.py`, `migrations/__init__.py` (500/500 LOC — đăng ký theo AD-3 như `platform_feedback`).
- Ngân sách dòng: `routes_*.py` ≤ 400, `*.tsx` ≤ 300, còn lại ≤ 500 (`feedback/store.py` đang 454 ⇒ tách module nếu vượt).

## STAGES (DAG)
### Stage 1: backend (một agent — contract yaml, store, routes dùng chung nên không tách song song)
| Agent | Deliverables | Files | Template |
|---|---|---|---|
| BE | T-18, T-19, T-20, T-24 | `services/api/authz_evaluator.py`, `services/api/permissions.py`, `services/runtime/migrations/platform_feedback.py`, `services/runtime/feedback/store.py` (+ module tách nếu cần), `services/api/routes_feedback.py`, `services/api/routes_feedback_export.py` (mới), nơi đăng ký router (`_v2_bootstrap.py`), hàm chống công thức dùng chung, `contracts/openapi/agentos-core.yaml` + `contracts/generated/*`, tests `services/tests/test_feedback_*.py`, `test_authz_evaluator.py`, `test_platform_feedback_migration.py`, `test_rbac_matrix.py` (nếu cần) | `routes_kb_unanswered.py`, `store.list_triage` |
- Exit gate: `ruff check` file đổi = 0; `bash scripts/lint-guardrails.sh --staged`-tương đương trên file đổi; `make contracts-check`; pytest thuần (`--noconftest`) xanh; `scripts/test-eks.sh <test liên quan>` xanh HOẶC lỗi hạ tầng ghi nguyên văn.
- Handoff: `docs/_handoff/platform-feedback-1c-stage-1-done.md`.

### Stage 2: FE + docs — Reads stage-1 handoff
| FE | T-21, T-25 | `services/ui-v2/src/pages/MyFeedback.tsx` (+ component con mới nếu vượt 300), `src/components/feedback/FeedbackDetailModal.tsx`/`FeedbackReplyForm.tsx` (cờ canReply), `src/lib/feedbackApi.ts`, `feedbackTypes.ts`, tests, `src/i18n/en/feedback.json`, `src/i18n/vi.json` (sinh), `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` |
- Exit gate: `cd services/ui-v2 && npm run check:fe && npx vitest run src/pages/MyFeedback.test.tsx src/lib/feedbackApi.test.ts src/components/feedback`.
- Handoff: `docs/_handoff/platform-feedback-1c-stage-2-done.md`.

### Final: test-eks / E2E (hoặc ghi rõ chưa chạy) → senior review (G8) → scan (G9) → chờ B test rồi mới commit.
