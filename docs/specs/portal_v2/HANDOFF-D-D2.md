# HANDOFF — Tầng D (BFF) ‖ D2 (Engine) · chạy song song

> Mục đích: 2 agent chạy **song song**. Agent-D làm BFF compose-only rồi **DỪNG chờ** D2 xong mới làm D-wrap. Agent-D2 làm engine read/action-model (3 GAP).
> Cập nhật: 2026-09-09 · Người bàn giao: M (dieppnn@fpt.com) · Approver: B (KhoiPD).
> Nguồn chân lý: **spec con tầng C** `docs/specs/portal_v2/portal-v2-bff-facade.html` (đã approve 3 gate).

---

## 0. Bối cảnh chung (đọc trước — cả 2 agent)

- **v2 = lớp trải nghiệm outcome-first** trên engine AgentOps giữ nguyên, thêm **BFF mỏng `/v2/*`** + UI mới. Beachhead ZaloPay chỉ là **template/test-case**, route qua engine **generic** — CẤM hardcode `zalopay_*` trong composition/production.
- Tầng C đã chốt hợp đồng: mapping màn UI → endpoint engine (spec con §(b)), 3 GAP trust được đặc tả bàn giao (§(c)+§(e)).
- Tầng D = **BFF compose-only** (ráp API sẵn có). Tầng D2 = **engine** (dựng read/action-model còn thiếu). Hai tầng **độc lập, song song**; chỉ **D-wrap** (đuôi của D) phụ thuộc D2.

### 0.1 Canonical references (đọc thật, KHÔNG tin trí nhớ)
| Thứ | Đường dẫn |
|-----|-----------|
| Spec con tầng C (hợp đồng) | `docs/specs/portal_v2/portal-v2-bff-facade.html` — §(b) mapping ✅, §(c) gap, §(d) facade endpoints, §(e) đặc tả ER-1/2/3 |
| Hợp đồng UX | `docs/specs/portal_v2/ui-portal-v2.html` |
| Spec cha (KHÔNG sửa) | `docs/specs/portal_v2/v2-experience-layer.html` |
| README (bảng tầng + mục "làm sau") | `docs/specs/portal_v2/README.md` |
| Engine routes đã đọc ở C | `services/api/routes_{workflows,workflows_schedule,runs,runs_reports,runs_views,intake,teams_propose,teams_trial,teams_activate,teams_drafts,sessions,recording,uploads}.py`, `_intake_golden.py`, `_runs_step_io.py`, `app.py` (mount order) |

### 0.2 Guardrail BẮT BUỘC (cả 2 agent — vi phạm = BLOCK)
- **Steering:** đọc & tuân `.kiro/steering/*` trước khi code (harness-first, architecture-conformance, infrastructure, deploy, review-quality, security-precommit, techdebt, frontend, teams-wizard-architecture).
- **Harness-first:** mỗi việc map vào 1 trong 7 component; fix ở **generic tier**, KHÔNG per-case; độ tin cậy từ harness (grounding+validation+HITL), KHÔNG từ "làm LLM đúng hơn".
- **No per-case:** CẤM `zalopay_*` / `<usecase>_*` trong composition/production. ZaloPay = manifest/config/test.
- **Infra:** PostgreSQL-only (không SQLite/mock/in-memory fallback); connect infra thật. **E2E qua kind cluster** (`deploy.md §11`), TUYỆT ĐỐI KHÔNG `uvicorn`/`pytest` đơn lẻ coi là E2E (false-pass).
- **Routing:** route đăng ký **KHÔNG** prefix `/api/` (ingress strip `/api(/|$)`, `deploy.md §4`); FE gọi BASE `/api`. Test qua ingress: `curl -sk https://agentops.test/api/<path>`.
- **Security:** auth default **DENY** mọi route mới; no-leak (PII/unverified/secret không vào body/response/log); user input → path/SQL phải sanitize/parameterized.
- **Code health:** file ≤ **500 LOC** (route/controller ≤ **400 LOC**) → tách trước khi commit; env var chỉ qua `config.py`/Settings; DRY (grep trước khi viết mới); no bare `except Exception: pass`.
- **Review:** sau implement (tests pass) chạy **senior review loop** (`review-quality.md`): correctness + scope-completeness + **boundary-shape (đọc 2 phía)** + technology-freshness (Context7). Tag `[P0]–[P3]`, patch, rerun tới sạch.
- **Git:** TUYỆT ĐỐI KHÔNG commit / push / tạo MR. Chỉ đề xuất branch/message/MR để user tự chạy.

### 0.3 Điểm giao (contract) & tránh write-conflict
- **Contract D↔D2** = shape ER-1/2/3 ở **spec con §(e)**. D2 phải giao **đúng shape đó**; nếu buộc đổi → cập nhật §(e) + ghi vào §5 handoff này + báo agent-D.
- **File dùng chung:** cả 2 đều thêm dòng `app.include_router(...)` vào `services/api/app.py`. Phối hợp: mỗi agent chỉ thêm dòng include của mình, KHÔNG chạm router khác. Nếu conflict → agent sau rebase thủ công (chỉ 1 dòng).
- **KHÔNG** đụng file của nhau: D làm `routes_v2_*.py`; D2 làm `_intake_golden.py` + route reconciliation/questions mới. Không sửa chéo.

---

## PHẦN A — Agent D (BFF `/v2/*`) + D-wrap

> **Nhiệm vụ:** dựng lớp BFF mỏng compose-only. Làm phần compose TRƯỚC (độc lập). Xong → **DỪNG, chờ D2** (xem §5 completion log) → mới làm **D-wrap**.

### A.1 Nguyên tắc BFF (bắt buộc)
- **Compose-only:** chỉ gọi endpoint engine đã có + reshape. **KHÔNG** logic nghiệp vụ mới, **KHÔNG** sửa `services/runtime/*`, **KHÔNG** dep runtime mới, **KHÔNG** parse artifact/tính toán số liệu trong BFF.
- Prefix router đề xuất `/v2`, đăng ký KHÔNG `/api/`. Auth dependency (Keycloak) trên **mọi** route → default DENY.
- Reshape outcome-first, ẩn jargon (agent/op-chain/DAG/persona) khỏi response Tier-0/1.
- File: `services/api/routes_v2_*.py` (tách theo nhóm nếu chạm trần 400 LOC: vd `routes_v2_workflows.py`, `routes_v2_runs.py`, `routes_v2_sessions.py`, `routes_v2_setup.py`). Include vào `app.py`.

### A.2 Endpoint compose-only (làm NGAY — không chờ D2)
Bám §(b)+§(d) spec con. Mỗi `/v2/*` compose từ engine path THẬT (verify lại shape trước khi map):

| Facade `/v2/*` | Compose từ engine | Ghi chú |
|----------------|-------------------|---------|
| `GET /v2/workflows` | `GET /workflows` (+ join last-run từ `GET /runs`) | list quy trình RIÊNG user; envelope engine `{items,page,page_size,total}` → reshape |
| `GET /v2/workflows/{id}` | `GET /workflows/{id}` + `GET /workflows/{id}/schedule` | chi tiết + lịch + mô tả bước + cột output |
| `POST /v2/workflows/{id}/run` | `POST /runs` | chạy ngay |
| `GET /v2/runs` | `GET /runs` | lịch sử (envelope items) |
| `GET /v2/runs/{id}` | `GET /runs/{id}` (+ `/artifacts` + `/source-files`) | khung kết quả + link tải; **số liệu trust KHÔNG ở đây** (chờ D-wrap) |
| `GET /v2/sessions` (+ start/capture/revoke) | `/sessions*` | tab Phiên (dùng lại v1) |
| `POST /v2/setup/*` (wizard 5 bước) | `/uploads*` · `/v1/agents/*/recordings/*` · `/v1/teams/{sid}/intake*` · `/propose` · `/trial` · `/validate` · `/activate` · `/workflows/{id}/schedule*` · `preview-dates` | orchestrate; giữ `session_id` xuyên bước (INV-1); wizard "hỏi trước" (OQ-3 đã chốt) |

**Boundary-shape (đọc 2 phía trước khi code):** engine list trả `{items[],page,page_size,total}` (không phải mảng thô); `GET /runs/{id}` trả `run` + `steps[]/artifacts[]/audit[]/approvals[]`, timestamp GMT+7 string. Verify từng field FE cần có ở response engine.

**KHÔNG map:** `/v2/templates` (kho template dùng chung = defer D-2, ngoài scope). Marketplace không dùng.

### A.3 Test phần compose (Definition of Done phần 1)
- Redeploy `./scripts/deploy-fast.sh api` → pod chạy image mới.
- Mọi `/v2/*` reachable qua ingress: `curl -sk https://agentops.test/api/v2/...` → 401/403 (route tồn tại + auth) chứ không 404.
- Auth: dev-token bị từ chối khi `AGENTOPS_DEV_AUTH=0`; test authed qua Keycloak realm user (hoặc bật dev-auth debug rồi **REVERT** — `deploy.md §11.3`).
- Boundary-shape verify E2E: trace 1 giá trị xuyên BFF→engine→BFF.
- Senior review loop.

### A.4 ⛔ SYNC POINT — dừng chờ D2
Làm xong A.2/A.3 → **DỪNG**. Kiểm tra §5 (D2 completion log) đã `DONE` chưa. Chưa xong → không làm D-wrap.

### A.5 D-wrap (CHỈ khi D2 = DONE)
Wrap 3 endpoint engine D2 vừa giao (shape ở §(e), verify lại theo §5 completion log):

| Facade `/v2/*` | Compose từ (D2 giao) |
|----------------|----------------------|
| `GET /v2/runs/{id}/reconciliation` | `GET /runs/{id}/reconciliation` (ER-2): totals/allocated/unallocated/unexplained_diff/coverage/rows[].provenance |
| `GET /v2/runs/{id}/questions` · `POST /v2/runs/{id}/answers` | ER-3: unverified list + assign→re-reconcile |
| Wizard B3 "nhóm lệch" | đọc `clusters[]` (ER-1) trong response dry-run `/v1/teams/{sid}/intake/dry-run` |

- Vẫn compose-only (không tính lại số ở BFF). Boundary-shape verify với shape D2 giao thật. Test E2E qua kind. Senior review.
- Xong → cập nhật README tầng D → ✅, ghi §6.

---

## PHẦN B — Agent D2 (Engine · ER-1/2/3, generic tier)

> **Nhiệm vụ:** dựng read/action-model còn thiếu ở **generic tier** engine để đóng 3 GAP trust. Chạy **song song D**, KHÔNG phụ thuộc D.

### B.1 Plan-first
- Trước khi code: viết **spec engine riêng** `docs/specs/<slug>.html` (theo `docs/specs/_template.html`) dùng §(e) spec con làm đầu vào; có §Design + §Tasks; 3 gate chờ B approve. (Đây là "spec riêng" B đã chốt ở OQ-1.)
- Context7 verify version/API của lib đụng tới (pandas/psycopg/FastAPI) trước khi chọn pattern.

### B.2 ER-1 — clusters phân-cụm-lệch + gợi ý fix (Validation)
- Mở rộng output golden/dry-run: từ `missing[]/extra[]/value_differs[]` suy `clusters[]{reason_code, rows, suggested_fix{op, params}}`.
- `reason_code` **generic**, suy từ dữ liệu (KHÔNG hardcode 1,1%/tên shop): `systematic_ratio` (mọi dòng lệch cùng tỉ lệ → gợi op `derive` trừ tỉ lệ) · `unmatched_key` (gợi `crosswalk`) · `tolerance`.
- File: `services/api/_intake_golden.py` (+ đường dry-run). Giữ trần LOC → tách helper nếu cần.
- Test: golden trên **≥2 dataset khác nhau** (chứng minh generic, không hardcode).

### B.3 ER-2 — read-model đối soát/provenance/coverage (Validation + AgentOps)
- Endpoint MỚI `GET /runs/{id}/reconciliation` (đăng ký KHÔNG `/api/`, auth default-deny, tenant-scoped fail-closed như các route runs khác).
- Trả shape: `totals · allocated · unallocated · unexplained_diff · coverage{expected_periods, present_periods} · rows[]{key, values, provenance{source_file, matched_count, date_range}}`.
- Nguồn: `grounding_verifier` output + `audit` + artifact index. **KHÔNG parse Excel** — đọc dữ liệu có cấu trúc engine đã sinh; nếu chưa có → sinh ở generic tier (không per-case). **No-leak:** redact PII trước khi trả.
- File: route mới `services/api/routes_runs_reconciliation.py` (đừng nhồi vào `routes_runs_reports.py` — trần 400 LOC). Include `app.py`.
- Test: unit shape + E2E qua kind (run thật → gọi endpoint → field khớp).

### B.4 ER-3 — unverified-resolve (Governance/HITL + Orchestration)
- `GET /runs/{id}/questions` = danh sách trường/entity unverified (fail-loud từ grounding, KHÔNG tự đoán).
- `POST /runs/{id}/answers` = gán giá trị (crosswalk/entity) → trigger **re-reconcile scoped**, `audit` ghi actor.
- Tái dùng cơ chế `approvals`/`rerun` sẵn có làm nền; generic, KHÔNG hardcode use-case.
- File: route mới (auth default-deny, tenant-scoped). Test: resolve → coverage/unexplained_diff cập nhật đúng.

### B.5 Definition of Done (D2)
- 3 endpoint/enrichment reachable qua ingress; auth; tenant-isolation fail-closed; generic (grep 0 `zalopay_*`).
- Test unit + **E2E qua kind** (không pytest đơn lẻ). Metrics/observability cho endpoint mới.
- Senior review loop (boundary-shape với shape §(e) — vì agent-D sẽ consume).
- **Giao đúng shape §(e)**; nếu đổi → update §(e) + ghi §5 + báo agent-D.
- Cập nhật §5 completion log = `DONE` + dán shape thật đã giao. Cập nhật README tầng D2 → ✅.

---

## 5. D2 → D completion log (sync signal)

> Agent-D2 điền khi xong. Agent-D đọc mục này trước khi làm D-wrap (A.5).

**Trạng thái D2:** ✅ DONE

**Shape thật đã giao (cập nhật từng ER; chỉ chuyển D2 DONE khi đủ ER-1/2/3):**
- ER-1 `data.preview.golden`: opt-in `include_clusters=true` bổ sung `clusters[]` với `{cluster_id, reason_code, rows, evidence, suggested_fix:{op,params,requires_user_input}, message_key}`, cùng `unclassified_count` và `classification_complete`; default false giữ nguyên shape/execution cũ. Reasons: `systematic_ratio`, `unmatched_key`, `tolerance`. ✅ **DONE** — implemented, senior-review sạch, post-rebuild PG tests 16/16 + regression HTTP 12/12, rollout healthy và deployed OpenAPI/ingress smoke pass. UI render/interaction thuộc tầng E.
- ER-2 `GET /runs/{id}/reconciliation`: `{run_id,schema_version,projection_status,reason?,reconciliations:[{step_id,summary:{totals,allocated,unallocated,unexplained_diff},coverage:{status,expected_periods,present_periods,missing_periods}}],rows:[{row_id,step_id,key,status,values,provenance:{sources:[{source_id,source_file?,sheet?,row_number?}],matched_count,date_range?,truncated}}],next_cursor?}`. Opt-in write-time projection, masked keys, cursor pagination, PG summary/status + Parquet detail. ✅ **DONE** — focused PG/regression tests, authenticated ingress, unauth 401, cross-tenant 403, large-Parquet 1,205 rows/7 pages/0 duplicate/no object-ref leak và post-T8 senior review đều pass.
- ER-3 `GET /runs/{id}/questions`: `{run_id,status,items:[{question_id,version,kind,step_id,field?,entity?,offered_value?,candidates[],reason_code,allowed_actions[],state}],counts,next_cursor?}`; `POST /runs/{id}/answers`: typed atomic batch `{idempotency_key,answers[]}` → HTTP 202 `{resolution_id,status,accepted_question_ids[]}`. Opt-in requires both `reconciliation_projection=true` + `unverified_resolution=true`; protected payload, transactional outbox, scoped canonical rerun and atomic latest-ready ER-2 revision. ✅ **DONE** — PostgreSQL regression 4/4; authenticated kind ingress produced 2 masked questions, accepted map with 202, idempotent replay returned the same resolution, resolution/revision reached `resolved`/2, revision 1+2 both ready, output changed from 3 rows (`match`,`missing_left`,`missing_right`) to 2 `match` rows; audit used opaque actor id. Temporary users/workflows/runs were deleted.

**Ghi chú lệch contract (nếu có):** _(none / mô tả)_

---

## 6. Nhật ký bàn giao (append-only)
- 2026-09-09 · M · tạo handoff, tách D+D-wrap ‖ D2. Chờ 2 agent nhận việc.
- 2026-09-10 · D2 · ER-1 implemented opt-in tại dry-run; contract thật ghi ở §5. 16 test ER-1 + 12 regression HTTP pass trên PostgreSQL local-kind; senior review sạch. D2 vẫn IN-PROGRESS vì ER-2/3 chưa thuộc lượt này; B/Driver còn build + E2E ingress theo OQ-8.
- 2026-09-10 · B + D2 · post-rebuild verify ER-1: rollout API thành công (pod 1/1, 0 restart), rerun PG 16/16 + HTTP regression 12/12, ingress health 200, deployed OpenAPI có `include_clusters:boolean=false`. Chốt ER-1 DONE; chuyển tiếp ER-2. Tổng D2 vẫn IN-PROGRESS cho tới khi ER-2/3 hoàn tất.
- 2026-09-10 · D2 · ER-2 code-ready: opt-in projection + row provenance + PG/Parquet persistence + authenticated paginated read route; 63 focused PostgreSQL tests pass, regression batch 205 pass sau một index-alignment fix; senior pre-E2E review sửa 2 P1 + 2 P2 và còn 0 P0/P1. Chờ B/Driver T-8 qua kind ingress, nên ER-2 và tổng D2 vẫn IN-PROGRESS.
- 2026-09-10 · B + D2 · ER-2 post-rebuild partial T-8: API/worker rollout 1/1 (0 restart), ingress health 200, deployed OpenAPI có route/schema. Run thật <code>run_bfe5f2c31ff943ee</code> ghi projection ready; authenticated GET 200, cursor page 1→2, masked key và unauth 401 pass. Run tổng thể fail ở legacy downstream <code>db_bulk_insert</code> (rows dict), không phải projection. Cluster chưa có foreign-tenant run và chưa có large-Parquet run nên cross-tenant/large-row E2E còn pending; ER-2/D2 chưa DONE.
- 2026-09-10 · B + D2 · ER-2 T-8/T-9 closeout: fixture foreign tenant trả 403; projection Parquet 1,205 rows đọc đủ 7 pages, 1,205 unique IDs, 0 duplicate, không leak storage ref. Hai fixture + một object đã cleanup. Senior post-T8 APPROVED, chốt ER-2 DONE; tổng D2 vẫn IN-PROGRESS chờ ER-3.
- 2026-09-11 · D (Agent-D) · **D-wrap done (code)**: đọc shape thật §5 + code engine D2 (reconciliation/questions/models/dry-run-clusters) trước khi wrap. Thêm BFF: `GET /v2/runs/{id}/reconciliation` (ER-2), `GET /v2/runs/{id}/questions` + `POST /v2/runs/{id}/answers` (ER-3, 202), forward `include_clusters` ở `v2_intake_dry_run` (ER-1). Compose-only, auth mirror engine (`runs.read_details`/`runs.resolve_unverified`), gate `require_run_access`, Query param truyền tường minh. Sửa import dry-run sau split của D2. Static verify pass (import/route/LOC). **E2E-qua-kind chờ redeploy** (build tại agent bị chặn harbor). Xem spec Reviewer Log Pass 7.
- 2026-09-11 · D (Agent-D) · **D-wrap E2E + self-patch (Pass 8)**: post-redeploy ingress bắt [P1] `ResponseValidationError` 500 — BFF khai `-> dict` cho handler engine trả Pydantic model; fix bằng reuse đúng `ReconciliationResponse`/`QuestionsResponse`/`AnswersAcceptedResponse` làm `response_model`. Re-verify: reconciliation 200 (ready, masked keys, totals/coverage/provenance, cursor page 2 khác page 1), questions 200, unauth 401, bogus 404. Answers → 403 đúng RBAC (principal local chưa có `runs.resolve_unverified`).
- 2026-09-11 · D (Agent-D) · **Pass 9 — scope-completeness bắt [P1] ER-3 opt-in gap ở facade**: `v2_run_workflow` chỉ bật `reconciliation_projection` ⇒ run khởi từ `/v2` không bao giờ thoả gate ER-3 (`_authoritative_tenant` đòi cả `unverified_resolution`) → questions/answers là surface chết dù code/auth/shape đúng. Fix generic-tier: facade opt-in CẢ HAI cờ (engine default vẫn false, v1 zero-impact); test contract cập nhật (11 passed real PG). Ghi nợ TD-0173 (rbac matrix) + TD-0174 (keycloak seed principal); finding test-double ER-2 `get_run` đã fix in-scope (không ghi nợ).
- 2026-09-14 · D (Agent-D) · **Post-rebuild verify Pass 9**: B rebuild api (image `local-20260914-082713`). Fix ĐÃ LIVE — `kubectl exec … inspect.getsource(v2_run_workflow)` xác nhận cả `reconciliation_projection=True` + `unverified_resolution=True`. Route default-deny 401 / bogus 404 qua ingress; deployed OpenAPI đúng model (reconciliation/questions/answers) + answers 202 + dry-run `include_clusters`. **Authenticated read E2E PASS** (principal `finance.lead`, `e2e.platadmin`): start run qua `POST /v2/workflows/{id}/run` → 200; `GET /v2/runs/{id}/questions` → 200 `status=available` (hết `not_requested` ⇒ cờ `unverified_resolution` vào snapshot, surface ER-3 sống); `GET /v2/runs/{id}/reconciliation` → 200 `projection_status=ready` (ER-2). **Bug surface-chết Pass 9 đóng E2E.**
- 2026-09-14 · D (Agent-D) + B · **Tầng D DONE (B chấp nhận)**: tạo test principal `e2e.platadmin` (đóng TD-0174, phải khai attribute `chain` vào realm user-profile); authenticated E2E qua ingress: run khởi từ v2 → questions `status=available` + reconciliation `ready` + RBAC verified (admin `can_resolve=True`, `finance.lead`→403). Smoke `POST answers`→202 **defer có căn cứ**: stock workflow khớp sạch (`items=0`) nên không có question để answer; engine D2 đã E2E 202/idempotency/resolution đầy đủ; facade compose-only forward. T-9 = ✅. **Kế tiếp:** mở rộng scope tầng D — bọc recording live-view/review/test-run vào `/v2/*` (plan-first, chờ B approve §Design).
- 2026-09-11 · B + D2 · ER-3 closeout: API/worker rollout healthy; authenticated ingress full-flow pass (questions masked → POST 202 → transactional outbox/Temporal → resolution 2 resolved → ER-2 revision 2 ready/latest, idempotent replay cùng resolution id). E2E phát hiện và đã sửa collision giữa ER-2 revision 1 với resolution đầu tiên; PostgreSQL regression mới pass. Audit actor opaque; mọi Keycloak/workflow/run fixture tạm đã cleanup. Chốt ER-3 và tổng D2 DONE; Agent-D có thể bắt đầu D-wrap.
- 2026-09-14 · D (Agent-D) + B · **Mở rộng §(f) "Dạy Portal" DONE** (B approve OQ-5 Option A): thêm `routes_v2_recording.py` (compose-only, 5 HTTP wrapper + 1 WS delegation → `recording_stream_ws`) + reshape /v1→/v2 (`_v2_shapes`: stream-ticket ws_url, start ws_url, poll_url, download_url, detail-embedded test_result). E2E qua kind PASS: routes 401/404, get/test-run/status reshape /v2 (0 leak /v1), WS live-view no-auth→4001 + có ticket→stream frame JPEG thật. Senior review (Pass 12) bắt+fix [P0] leak `v2_get_recording` (test_result.downloads[].download_url /v1 nhúng trong recording đã lưu) + [P1] `v2_recording_start` ws_url; +6 unit test `test_v2_recording_shapes.py` (pass real PG). Verdict APPROVED. Fix `recording_detail` cần rebuild kế để E2E live (unit-locked). Tầng D §(f): code + E2E + review ✅.
