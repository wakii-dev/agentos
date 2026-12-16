# portal-topbar-dashboard-overview — Stage 1 B done (T-B1 + T-B2)

Spec: `docs/specs/portal-topbar-dashboard-overview.html` (R-3, R-4, R-5, R-6). Worktree `tmp/wt-3262`, nhánh `feat/3262-portal-topbar-dashboard-overview`. Chưa commit, chưa push.

## Files changed

Backend (mới): `services/api/routes_insights_overview.py`, `services/api/_insights_overview.py`, `services/runtime/_runs_overview.py`
Backend (sửa): `services/runtime/_runs_list_filter.py` (+`scope_clauses`), `services/runtime/store.py` (`list_runs` dùng `scope_clauses`), `services/api/routes_tasks.py` (tách `pending_task_rows`), `services/api/_v2_bootstrap.py` (đăng ký router; `app.py` đã đủ 500 dòng nên không sửa)
Test (mới): `services/tests/test_insights_overview.py`, `services/tests/test_insights_overview_pg.py`
FE (mới): `components/insights/OverviewPanel.tsx`, `OverviewCells.tsx`, `OverviewPanel.messages.ts`, `OverviewPanel.test.tsx`, `lib/overviewLinks.ts`, `lib/useRunsUrlState.ts`, `pages/Runs.url.test.tsx`, `components/approvals/FailedRunsPanel.kind.test.tsx`
FE (sửa): `pages/Insights.tsx` (tab `overview` đầu + mặc định), `lib/insightsApi.ts` (`InsightsOverview`, `insightsApi.overview(days)`), `pages/Runs.tsx` (URL state + lựa chọn 90 ngày), `components/approvals/FailedRunsPanel.tsx` (`?kind=` là nguồn), `FailedRunsPanel.messages.ts` (+`failedReasonLabel`), `components/insights/Insights.test.tsx` (tab Giá trị giờ ở `/insights/value`, + mock `overview`, + 3 test Tổng quan)
i18n EN: `i18n/en/misc.json` (+33 khoá `misc.insights.page.tab.overview`, `misc.insights.overview.*`), `i18n/en/work.json` (+`work.runs.list.range-90d`). KHÔNG đụng `vi.json` — orchestrator chạy `npm run i18n:extract`.
Spec: §Tasks T-B1/T-B2 ✅, §Design "Autonomous Decisions" đã điền.

## Hợp đồng JSON thật — `GET /insights/overview?days=7|30|90` (mặc định 30; giá trị khác ⇒ 422 `INVALID_WINDOW`; thiếu `metrics.read` ⇒ 403)

```
{ "window_days": 30,
  "attention": {"approvals_pending", "approvals_pending_over_24h", "needs_review", "system_errors",
                "my_tasks": int | null},          // null = không có tasks.manage ⇒ FE ẩn ô
  "runs": {"succeeded", "failed", "waiting", "success_rate": float|null,
           "daily": [{"day": "YYYY-MM-DD", "succeeded", "failed"}]},   // days+1 ngày (giờ tenant), đủ ngày, cộng lại = tổng
  "approvals": {"approved", "rejected", "cancelled", "avg_decide_seconds": int|null},
  "top_failing_workflows": [{"workflow_id", "name": str|null, "failed"}],   // ≤5
  "top_failure_reasons": [{"code", "count"}] }                                // ≤5
```

## Hàm luật xem đã dùng (không SQL luật xem thứ hai)

- Phiếu chờ / quá 24h / đã duyệt·từ chối·huỷ: `routes_approvals._visible_rows(store, p, "pending" | None)`.
- AI chưa chắc / Lỗi hệ thống / top nguyên nhân: `routes_approval_failed_runs._failure_rows(…, "f.status = 'open'")` + `_approval_scope.failed_run_visible` (cùng `view_domains`/`member_domains` như `list_failed_runs`), đếm theo `kind`.
- Ca làm: `Store.list_runs(page=1, page_size=1, tenant_id, initiator, since, statuses)[1]` (cùng lời gọi `GET /runs`); GROUP BY theo ngày/quy trình ở `runtime/_runs_overview.py` dùng `_runs_list_filter.scope_clauses` + `filter_clauses` (cùng mệnh đề với `list_runs`).
- Việc chờ tôi: `routes_tasks.pending_task_rows` (nay `GET /tasks/pending` cũng gọi hàm này), cổng `authz_evaluator.authorize(p, "tasks.manage")`.
- Hằng số: `PENDING_OVERDUE_HOURS = 24` (OQ-1), `RUN_FAILED = ("failed",)`, `RUN_SUCCEEDED`, waiting = `("pending", *RUN_PARKED_STATUSES)`, `TOP_N = 5`.

## Quyết định cần B biết

1. **OQ-2 đã kiểm code:** tab Lỗi của Ca làm hỏi `status=["failed"]`, KHÔNG gồm `partially_failed` ⇒ ô "Lỗi" dùng đúng `["failed"]` (khác đề xuất ban đầu của OQ-2). Test `test_run_status_sets_follow_the_ca_lam_tabs` chốt.
2. **Ô "Thành công" / "Tỉ lệ thành công" chưa mở được danh sách đúng số:** trang Ca làm không có lọc trạng thái thành công; hai ô này mở `/runs?tab=team&range=Nd` (mọi trạng thái). Theo bảng R-6 (chỉ ghi `tab/range`). Cần B quyết có thêm `?status=` không.
3. Thêm `range=90d` vào trang Ca làm (ô Khoảng thời gian có thêm "90 ngày") để link 90 ngày khớp.
4. "AI chưa chắc / Lỗi hệ thống" là các dòng `open` hiện có, không theo cửa sổ ngày (cùng danh sách tab Cần xử lý). Đã duyệt/từ chối/huỷ tính theo `decided_at` trong cửa sổ, còn tab Đã duyệt… không giới hạn cửa sổ.
5. Số liệu "Đã quyết" TB chỉ tính duyệt + từ chối (huỷ tự động không phải quyết định).

## Test + kết quả (đã chạy)

- `python -m pytest services/tests/test_insights_overview.py --noconftest -o addopts='' -q` → **21 passed**. Hợp đồng "số = độ dài danh sách" cho 5 người xem (admin, lead AMS, operator AMS, lead lĩnh vực khác, nhân viên thường) so với `_visible_rows`, `list_failed_runs`, `routes_runs.list_runs` (handler thật) trên các seam `World` của `test_approval_scope`; + 403/422/shape/không rò nội dung.
- `ruff check` các file py đổi/mới → All checks passed.
- vitest (12 file: Insights, OverviewPanel, Runs ×5, FailedRunsPanel ×3, insightsApi…) → **110 passed**.
- `npm run lint` → sạch; `npm run check:tokens` → OK; `npx tsc --noEmit` → chỉ lỗi `@xyflow/react` (môi trường).
- `npm run check:i18n` → duy nhất `vi.json is stale` (cần `npm run i18n:extract`; đã gồm cả khoá của agent T-A/T-C).

## CHƯA chạy (cần PG — orchestrator chạy trên EKS)

`bash scripts/test-eks.sh services/tests/test_insights_overview_pg.py` (và nên kèm `services/tests/test_routes_tasks_pending.py`, `services/tests/test_approval_scope.py` vì `routes_tasks.py`/`store.list_runs` được refactor). `test_insights_overview_pg.py` viết theo fixture `pg_store`, chưa chạy được trên máy này: kiểm GROUP BY thật (`daily_counts`, `top_workflows`) cộng lại bằng `list_runs` total ở 4 phạm vi (admin / tenant / owner / tenant khác), bucket ngày theo múi giờ, và `build_overview` trên store thật. Rủi ro cần để mắt: SQL `to_char(r.started_at AT TIME ZONE ?, 'YYYY-MM-DD')` với tham số múi giờ, và `set_run_status("running" → status)` trong `_make_run` của test.

## Việc còn lại cho orchestrator

`npm run i18n:extract` (vi.json), hướng dẫn `docs/guide/*` (T-D), chạy test PG ở trên, `scripts/check-fe-tokens`/`check-fe-i18n` sau extract, scan + commit qua hook.
