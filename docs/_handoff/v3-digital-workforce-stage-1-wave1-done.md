# v3 · Chặng 1 · Wave 1 — tổng hợp (orchestrator, 2026-10-16)

> Chi tiết từng slice: `docs/_handoff/v3-chang1-w1-{workforce-be,skills,pin,lifecycle,intent,metrics,etl,bff-auth,perf,integration,integration-infra,e2e,review}-done.md`.
> Trạng thái: code + test + tích hợp + E2E + review xong · **CHƯA commit** (spec: commit sau khi B test xác nhận) · không push.

## T đã làm
T-1 · T-2 · T-23 (code; seed `frt`→`ho` chờ B-7) · T-15 (strict 0,888 < 0,95 — chờ B-10) · T-26 · T-27 · T-28 · T-29 · T-31 · T-36 (refresh token chờ B-1) · T-39 (Must xong; 10,5 rps/pod < 15 — chờ B-5) · T-40 · T-41 (nhóm recording chặn bởi B-8). Status từng T ghi trong spec §Tasks + §Reviewer Log Pass 5.

## Bằng chứng (lệnh, số thật)
- Review: BE 967 passed · BFF 114 passed · FE `check:fe` exit 0 + vitest 165 passed · `lint-guardrails.sh` 0 BLOCK · `legacy_name_gate.py` exit 0 · `make contracts-check` exit 0 · migrate ×2 DB trắng exit 0.
- Full suite: 92 đỏ = đúng 92 đỏ sẵn trên HEAD `35e4362` (worktree) ⇒ 0 net-new (TD-0456).
- Scan: BLOCK=0 (WARN 1 = sentinel test tự mô tả).
- Sau 3 bản vá review đã redeploy `api bff ui-v2` lên kind-agentos và đo lại qua ingress: healthz 200 · BFF login 200 · `/bff/api/auth/me` 200 · `/bff/api/workers` 200 · `/bff/api/workforce/org-chart` 200 · `/bff/api/metrics` 404 (denylist, trước là 200 rò 136 series) · POST thiếu CSRF 403.

## Sự cố hạ tầng lúc redeploy (không phải code)
Init `seed-db` lỗi `Temporary failure in name resolution`: mọi pod có NetworkPolicy mất DNS, pod không policy (ui-v2) vẫn resolve. kindnet log `Failed to watch networkpolicies … client connection lost` — control-plane bị nghẽn khi cluster `ho-agentops` (không phải của mình, không chạm) ăn ~530% CPU. `kubectl rollout restart ds/kindnet` trên kind-agentos ⇒ DNS trở lại, rollout xanh. Nếu tái diễn: làm lại lệnh đó.

## CHỜ B (12 mục, chi tiết `v3-chang1-w1-review-done.md`)
B-1 tuổi phiên web (token 300 s, BFF không refresh) · B-2 seed `intent_example` · B-3 bề mặt mở phạm vi quy trình · B-4 `open_to_all` cho `workflow.create`/`issue.report` · B-5 mốc 15 rps/pod · B-6 `OrgChartWorker.worker_id` · B-7 gộp `frt`→`ho` + hazard dataset · B-8 archetype `governance` · B-9 tenant đích của workers/skills khi ETL · B-10 intent `tau_route` theo nhãn / near-miss · B-11 TTL gate 7 ngày · B-12 phê Autonomous Decisions.

## Chưa làm (không claim)
Playwright UI (FE chặng 1 = wave 2: T-3, T-4, T-32, T-37) · golden KB · T-16, T-30, T-38 · cluster tier LLM đang trỏ `llm-sim` (TD-0457).
