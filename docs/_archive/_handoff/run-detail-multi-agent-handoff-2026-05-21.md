# Session Handoff — UI Parity Pass-1 + RunDetail Multi-Agent

> **Created:** 2026-05-21 by Claude · vendor.01@frt.vn
> **Updated:** 2026-05-21 (expanded to 14-page scope after user chose option A)
> **Purpose:** Resume từ session mới mà không mất context. Đọc đầy đủ file này + plan HTML là đủ.

---

## 1. What just happened (1-paragraph context)

Phiên trước: hoàn thành **3 việc** trên repo `frt-aix-bo`:

1. **Merged + deployed** (commit `2887e97` trên main): feature "auto-redirect to /login on 401 + ?next preservation". Pod `agentops-ui-6db4768b8d-bw5pj` running.

2. **Audit hẹp 4 pages** (`/runs`, `/runs/:id`, `/approvals`, `/audit`) → PO interview cho RunDetail multi-agent → viết plan riêng `docs/plans/run-detail-multi-agent-ux-plan.html`.

3. **Expanded audit toàn bộ 14 pages user-facing** (Dashboard / Templates / Runs / RunDetail / RunNew / Approvals / Sessions / Settings / Audit / Builder + 4 admin) → viết mega-plan `docs/plans/ui-parity-pass-1-plan.html` gom RunDetail + 4 phase parity sweep + 1 P1 cross-cutting fix (Sonner Toaster chưa mount). **Đang chờ user approve mega-plan** để bắt đầu DAG implementation.

---

## 2. Required reading (theo thứ tự ưu tiên)

| # | File | Vai trò |
|---|---|---|
| 1 | `docs/plans/ui-parity-pass-1-plan.html` | **MEGA-PLAN chính.** Cover 14 pages, 5 phase A-E, 13 batched decisions. **Supersedes** plan #2. |
| 2 | `docs/plans/run-detail-multi-agent-ux-plan.html` | Sub-plan cho Phase A (RunDetail multi-agent). Folded into mega-plan §5. |
| 3 | `docs/ux/run-detail-multi-agent-ux-backlog.md` | UX backlog gốc + 4-page parity audit notes. |
| 4 | `services/runtime/agents/bootstrap_finance.py` | Source of truth cho 13 agent display names (An Quang/An Lan/An Tin/...). |
| 5 | `templates/finance.tax_reconciliation.v2.json` | DSL workflow mẫu, 11 steps. |
| 6 | `services/api/app.py:871` | BE endpoint `/api/runs/:id/agent-work` — có bug prefix. |
| 7 | `services/ui/src/pages-next/` | All 11 user-facing pages + admin/. |
| 8 | `services/ui/src/components/HandoffFeed.tsx` | TS errors pre-existing — fixed in Phase A. |
| 9 | `services/ui/src/components/ui/sonner.tsx` | Toaster component đã có, nhưng **chưa mount** anywhere (Phase B fix). |
| 10 | `docs/prototypes/*.html` | 11 prototype HTMLs, visual baseline. |
| 11 | `docs/conventions/frontend-architecture.md` | FE convention (semantic tokens, no raw palette, no `window.location` intra-app, i18n required, etc.). |
| 12 | `~/.claude/CLAUDE.md` | Global workflow rules — Plan First, sub-agent DAG, senior review Opus 4.7. |

---

## 3. Key state / artifacts đang nằm sẵn

- **2 Plan HTMLs + 1 backlog doc + this handoff:** chưa commit, đang trên working tree.
- **Audit screenshots:** `/tmp/ui-audit/*.png` (25 ảnh: 11 runtime+proto pairs + 4 admin runtime-only). Note: `/tmp` có thể bị clear after reboot — không rely.
- **Playwright scripts:** `/tmp/ui-audit.mjs` (4-page audit), `/tmp/ui-audit-all.mjs` (14-page audit). Consider moving to `scripts/audit/`.
- **Memory entries** (auto-loaded session mới):
  - `project-run-detail-multi-agent-ux` — feature context
  - `project-agent-personas-an-names` — 13 agents Vietnamese names + capability mapping
  - `feedback-local-infra` — Helm/k8s, no SQLite shortcut
  - `feedback-autonomous-execution` — sau approve, chạy whole DAG, không pause Yes/No
- **Tasks list:** đã clear; #1-11 đã completed/processed cho session này.

---

## 4. 14-Page Audit Severity Map

| # | Page | Severity | Key gap |
|---|---|---|---|
| 1 | App-wide (Toaster) | **P1** | `<Toaster />` chưa mount → 9 pages có toast calls đều silent |
| 2 | `/runs/:id` RunDetail | **P0** | Multi-agent identity missing (xem mega-plan Phase A) |
| 3 | BE `/api/*` prefix routes (6 endpoints) | **P0** | Đăng ký sai prefix → 404 qua ingress |
| 4 | `/dashboard` | P2 | Cards generic, thiếu risk badge + actor + time-ago Vietnamese |
| 5 | `/audit` | P2 | Search input thay date range; PDF "(sắp có)"; technical labels; thiếu pagination |
| 6 | `/builder/:id` | P2 | Action button mismatch + step palette categorized labels missing |
| 7 | 4× admin pages | P2 | Hardcoded Vietnamese text — violates FE convention §8 i18n requirement |
| 8 | `/runs` | P3 | Empty state ẩn cột headers; in-page search dup |
| 9 | `/approvals` | P3 | Row title generic; thiếu risk badge + actor avatar |
| 10 | `/templates/:id/run` RunNew | P3 | English title; step structure differs (by design) |
| 11 | `/settings` | P3 | 2-col vs prototype 4-col density |
| 12 | `/templates` | P3 | Runtime VƯỢT prototype — rebaseline prototype |
| 13 | `/sessions` | P3 | Runtime VƯỢT prototype — rebaseline prototype |

**Static gates đều CLEAN** (`npm run check:fe` pass). Đây là runtime/visual divergence, không phải code-level violation.

---

## 5. PO interview decisions (đã chốt cho Phase A)

| # | Decision | Choice |
|---|---|---|
| Vocab | "Agent" (giữ English) | ✅ |
| Naming | Vietnamese personal names "An [X]" từ registry | ✅ |
| Visual | DAG node + edge | ✅ |
| Layout | Group theo phase, collapsible (Phase 1-4) | ✅ |
| Drill-down | Side panel bên phải | ✅ |
| Live updates | Realtime SSE | ✅ |
| Failure action | Rerun chỉ agent fail đó | ✅ |
| Trust signals | Cả 4: số liệu / agent verified+time / input-output diff / rerun history | ✅ |

Mega-plan §10 batched thêm **D-A, D-Builder, D-Dashboard-time, D-Audit-pdf, D-Audit-context, D-Admin-i18n-scope, D-Runs-search, D-RunNew-title, D-Settings-grid, D-Prototype-update** — defaults sẵn, user có thể đổi.

---

## 6. Critical findings từ session trước

### 6.1 BE bug P0 — path prefix mismatch (6 routes)
- `agent-work`, `contributions`, `agents`, `agents/:id`, 2× `internal/agent-invocations/*` đăng ký decorator với `/api/` literal.
- Ingress `/api(/|$)(.*)` đã strip → BE expect path không match → 404.
- Fix trong mega-plan Phase A §5.

### 6.2 Toaster mount missing P1 (cross-cutting)
- `import { Toaster } from '@/components/ui/sonner'` — component đã có.
- `<Toaster />` không mount ở App.tsx hoặc main.tsx.
- Tất cả `toast.success/error()` trong 9 pages đều silent — user không thấy gì.
- Fix trong mega-plan Phase B (1 file edit, 30 min).

### 6.3 Agent registry đã có sẵn
- `services/runtime/agents/bootstrap_finance.py` — 13 finance agents + 1 human đăng ký.
- Mapping capability → display_name (`fetch.cqt` → "An Quang", `reconcile.bi_cqt` → "An Hoa", etc.).
- BE response `/runs/:id/agent-work` ĐÃ trả `display_name_at_decision`.
- DB có 201 invocations total; 10 cho run `run_f5793a3ec8c24f17`.

### 6.4 Admin i18n violation
- 4 admin pages (`Users.tsx`, `Runners.tsx`, `Policies.tsx`, `Departments.tsx`) có hardcoded Vietnamese text in `toast.success/error`, `h1`, button labels.
- Violates FE convention §8.
- Fix trong mega-plan Phase C §7.4.

### 6.5 Pre-existing TS errors (in mega-plan scope)
- `src/components/HandoffFeed.tsx`: `AgentWorkResponse` thiếu `edges`, `handoffs` — sẽ fix trong Phase A.
- `src/hooks/useBuilderRBAC.ts`: implicit `any` — out of scope.
- `src/__tests__/a11y-admin.test.tsx`: ts-ext import path — out of scope.

---

## 7. Tech stack (Context7 verified)

| Library | Version | API status |
|---|---|---|
| React | 19.2 | Stack pinned |
| Tailwind | 4.3 | Semantic tokens only |
| @xyflow/react | 12.10.2 | DAG library (đã install). v12 API current. |
| dagre | 0.8.5 | Auto-layout (đã install) |
| react-router-dom | 6.22 | `useSearchParams`, `useNavigate` — current v6 API |
| react-intl | 7.1 | `useIntl().formatMessage` |
| sonner | 2.0.7 | Toaster mount needed |
| TanStack Query | 5.60 | Server state |
| Vitest | 2.1 | Tests |

---

## 8. Cluster state

```
Cluster:      ho-agentops (kind, control-plane Ready 6d12h)
Namespace:    ho-agentops
Pods (healthy):
  agentops-api-57964955fb-{sm9dk,x99dp}     Running
  agentops-ui-6db4768b8d-bw5pj              Running (fresh image post 2887e97)
  agentops-worker-6996f66b48-{kl68d,rm9kv}  Running
  agentops-worker-browser-57fcc6b46-gz5wx   Running

Ingress:      agentops.test (rewrite /api(/|$)(.*) → /$2)
Login API:    POST /api/auth/login
  Test users:
    finance.lead / demo  (roles: finance.tax_lead, finance.operator)
    admin.platform / demo (roles: platform.admin)
Test run ID:  run_f5793a3ec8c24f17 (10 agent invocations, status=awaiting_approval)
```

---

## 9. Resume protocol cho session mới

**Bước 1:** Đọc handoff này hết.
**Bước 2:** Đọc mega-plan `docs/plans/ui-parity-pass-1-plan.html` đầy đủ.
**Bước 3:** Đọc sub-plan `docs/plans/run-detail-multi-agent-ux-plan.html` cho Phase A.
**Bước 4:** Confirm với user: "Đã đọc handoff + 2 plan. Approve để bắt đầu DAG implementation cho 14 pages?" — đợi user reply approve/đổi.
**Bước 5:** Sau approve, theo §12 mega-plan, chạy DAG:
1. Tech validation Context7 (10 min).
2. Spawn 4 parallel sub-agents: A1 BE / A2 FE-DAG / A3 FE-Panel / B Toaster.
3. Sau A1 BE xong → A4 FE-Wiring (cần response shape).
4. Sau B Toaster xong → C1+C2+C3+C4+D parallel (5 streams).
5. Sau A-D consolidate → E Prototype rebaseline + re-audit.
6. Consolidate: full `check:fe` + `pytest services` + Playwright re-audit + verify scope.
7. Senior review Opus 4.7 loop until 0 [P0-P2].

**Bước 6:** Commit + push (theo style `feat(scope): subject` matching repo).
**Bước 7:** Rollout local k8s:
```
docker build -t agentops-ui:dev -f infra/docker/ui.Dockerfile .
docker build -t agentops-api:dev -f infra/docker/api.Dockerfile .
kind load docker-image agentops-ui:dev --name ho-agentops
kind load docker-image agentops-api:dev --name ho-agentops
kubectl rollout restart deployment/agentops-ui deployment/agentops-api -n ho-agentops
kubectl rollout status deployment/agentops-ui deployment/agentops-api -n ho-agentops --timeout=180s
```
**Bước 8:** Manual smoke trên `http://agentops.test`:
- `/runs/run_f5793a3ec8c24f17` — DAG 13 agents tên vi, 4 phase collapsible, click → side panel.
- Any page có action — toast hiển thị top-right.
- `/dashboard` — Việc chờ cards show workflow display name + risk badge + actor.
- `/audit` — date range filter + "Tải thêm 50" pagination.
- 4 admin pages — change role / create dept / save policy → toast visible.

---

## 10. Gotchas / lessons từ session trước

1. **Docker build hang** — nếu treo 0% CPU, check `ps aux | grep "docker build"` xem có process cũ từ trước hung không. Kill, rerun. Build bình thường ~60s với UI Vite.
2. **Lint rule `no-restricted-syntax` cấm raw Tailwind palette** — không dùng `bg-amber-50`, `border-amber-700`. Phải dùng `bg-status-warn-bg`, `text-status-warn`. Xem `docs/conventions/frontend-architecture.md` §2.
3. **Open-redirect via backslash** — `?next=/\evil.com` qua được `startsWith('/') && !startsWith('//')` nhưng WHATWG URL parser normalize `\` → `/`. Whitelist phải là `rawNext === '/' || /^\/[^/\\]/.test(rawNext)`. Đã fix.
4. **Pre-commit hook chạy `npm run check:fe`** — sẽ block commit nếu lint/tokens/proto fail. Đừng `--no-verify` trừ khi user yêu cầu.
5. **Memory write protocol** — Save vào `~/.claude/projects/-Users-koi-Documents-workspaces-frt-aix-bo/memory/<name>.md` rồi update `MEMORY.md` index 1 dòng. Đừng nhét nội dung vào MEMORY.md trực tiếp.
6. **Screenshot reading limit** — Claude API reject many large images per request. Khi audit nhiều page, chunk ra hoặc downscale &lt;1400px. Hoặc đọc source code thay vì screenshot khi feasible.
7. **`docker build` requires real prod build** — `npm install` 47s, `vite build` 3s, layer copy + nginx 0.1s. Tổng ~60s. Đừng dự đoán thời gian build dựa trên local cached node_modules.
8. **Admin pages need `admin.platform` user** — `finance.lead` không có `platform.admin` role; gọi admin/* endpoints sẽ 404 (RBAC, not route missing).

---

## 11. Open questions có thể phát sinh trong DAG

- **D-Builder** action button choice — strip vs add: default ADD missing, không strip existing.
- **D-Audit-pdf** — wire real hay giữ "(sắp có)": tuỳ BE có hỗ trợ; check `services/api/app.py` cho audit export endpoint.
- **D-RunNew-title** — BE workflow display_name_vi hay FE hardcode lookup table: default FE hardcode `lib/workflowLabels.ts`, BE expand defer.
- **D-Admin-i18n-scope** — chỉ i18n hay tạo prototype luôn: default i18n only this plan; prototype defer.
- **Workflow phase mapping** — hiện hardcode FE per workflow_id; nếu BE infer từ depends_on graph thì cần BE work — defer to followup.

---

## 12. End-state checklist (để biết toàn bộ pass-1 done)

### Phase A — RunDetail Multi-Agent
- [ ] BE 6 routes return 200, integration tests green.
- [ ] FE 8 new components + 1 hook + 2 lib helpers + types + tests.
- [ ] `RunDetail.tsx` rewrite, không còn "Tổng quan / Multi-agent" tabs cũ.
- [ ] `/runs/:id` runtime visually match prototype updated.
- [ ] DAG show 13 agents với tên vi, group 4 phase, click → side panel.
- [ ] SSE realtime update DAG status khi run đang chạy.
- [ ] Trust signals banner visible khi `awaiting_approval`.
- [ ] Rerun agent modal hoạt động (hoặc fallback toast nếu FF off).

### Phase B — Toaster
- [ ] `<Toaster />` mounted in App.tsx.
- [ ] Trigger 1 success + 1 error trên 9 pages → both visible.

### Phase C — P2 Fixes
- [ ] Dashboard: workflow display name + risk badge + actor + time-ago.
- [ ] Audit: date range filter + pagination + event context.
- [ ] Builder: 6 action buttons all functional; step palette icons.
- [ ] 4 admin pages: zero hardcoded Vietnamese in JSX.

### Phase D — P3 Sweep
- [ ] Runs empty state shows column headers.
- [ ] Approvals row enriched.
- [ ] RunNew Vietnamese title.
- [ ] Settings responsive 1/2/4 col grid.

### Phase E — Rebaseline
- [ ] Templates prototype updated + SHA regenerated.
- [ ] Sessions prototype updated + SHA regenerated.
- [ ] Playwright re-audit screenshots saved to `e2e/screenshots/baseline-post-pass-1/`.

### Final
- [ ] `npm run check:fe` clean; `pytest services` green; type-check 0 new errors.
- [ ] Full test suite ~110+ tests pass.
- [ ] Senior review Opus 4.7 verdict APPROVED.
- [ ] Commit pushed; pods rolled out; manual smoke E2E pass on all 14 pages.
