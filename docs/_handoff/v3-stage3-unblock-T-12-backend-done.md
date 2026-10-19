# v3-stage3-unblock — T-12 BACKEND (O-7) — DONE

> Spec: `docs/specs/v3-stage3-unblock.html` (B duyệt 2026-10-18, câu 6 = B) · Lát: T-12 phần **backend**
> Agent song song: **T-12-clients** (BFF · ui-v2 · Cowork · scripts/e2e) — bảng ánh xạ dưới là **hợp đồng chung**, không lệch.
> Ngày: 2026-10-18 · KHÔNG commit / KHÔNG push / KHÔNG deploy (đúng yêu cầu).

## 1. Việc đã làm

`/teams/*` → `/teach/*` **toàn tuyến backend**, đổi thẳng, **không alias** (chưa go-live — rules §13.1).
Chỉ định danh **trên URL** đổi. KHÔNG đổi: tên bảng/cột DB (`team_sessions`, `team_chat_messages`,
`workflows.activated_by_session`…), tên module Python (`routes_teams*.py`, `teams_session_store.py`,
`_teams_*.py`), nhãn metric, khoá JSON, quyền RBAC (`teams.list`).

**Thành phần harness (§0):** Orchestration (route table) + Governance (gộp cửa kích hoạt về cửa bắt buộc có chủ).
Không có logic nghiệp vụ nào bị sửa — đây là đổi tên bề mặt + xoá một cửa trùng.

## 2. Bảng ánh xạ old → new (65 route, sinh từ route table THẬT của `app`)

Nguồn: dump `services.api.app.app.routes` sau khi sửa (không phải grep tay).

| # | Method | Đường cũ | Đường mới | Module |
|---|--------|----------|-----------|--------|
| 1 | GET | `/setup/teams/{sid}/recordings/{rid}/params` | `/setup/teach/{sid}/recordings/{rid}/params` | `routes_recording_params` |
| 2 | POST | `/setup/teams/{sid}/recordings/{rid}/params` | `/setup/teach/{sid}/recordings/{rid}/params` | `routes_recording_params` |
| 3 | GET | `/teams` | `/teach` | `routes_teams_drafts` |
| 4 | GET | `/teams/fetch/live-capabilities` | `/teach/fetch/live-capabilities` | `routes_teams_specs` |
| 5 | POST | `/teams/from-requirement` | `/teach/from-requirement` | `routes_teams` |
| 6 | GET | `/teams/report/formats` | `/teach/report/formats` | `routes_teams_specs` |
| 7 | GET | `/teams/reuse/skills` | `/teach/reuse/skills` | `routes_teams_specs` |
| 8 | DELETE | `/teams/{session_id}` | `/teach/{session_id}` | `routes_teams_draft_delete` |
| 9 | GET | `/teams/{session_id}` | `/teach/{session_id}` | `routes_teams_drafts` |
| 10 | PATCH | `/teams/{session_id}` | `/teach/{session_id}` | `routes_teams_drafts` |
| 11 | POST | `/teams/{session_id}/activate` | `/teach/{session_id}/activate` | `routes_teach` |
| 12 | PATCH | `/teams/{session_id}/activities/{skill_id}/config` | `/teach/{session_id}/activities/{skill_id}/config` | `routes_teams_activity_config` |
| 13 | POST | `/teams/{session_id}/chat` | `/teach/{session_id}/chat` | `routes_teams_chat` |
| 14 | POST | `/teams/{session_id}/chat/undo` | `/teach/{session_id}/chat/undo` | `routes_teams_chat` |
| 15 | POST | `/teams/{session_id}/directive` | `/teach/{session_id}/directive` | `routes_teams_directives` |
| 16 | POST | `/teams/{session_id}/directive/approve` | `/teach/{session_id}/directive/approve` | `routes_teams_directives` |
| 17 | POST | `/teams/{session_id}/directive/undo` | `/teach/{session_id}/directive/undo` | `routes_teams_directives` |
| 18 | POST | `/teams/{session_id}/graph/operations` | `/teach/{session_id}/graph/operations` | `routes_teams_graph_operations` |
| 19 | GET | `/teams/{session_id}/intake` | `/teach/{session_id}/intake` | `_intake_routes_read` |
| 20 | POST | `/teams/{session_id}/intake` | `/teach/{session_id}/intake` | `routes_intake` |
| 21 | POST | `/teams/{session_id}/intake/confirm` | `/teach/{session_id}/intake/confirm` | `routes_intake` |
| 22 | POST | `/teams/{session_id}/intake/dry-run` | `/teach/{session_id}/intake/dry-run` | `_intake_routes_dry_run` |
| 23 | POST | `/teams/{session_id}/intake/infer-join` | `/teach/{session_id}/intake/infer-join` | `_intake_routes_read` |
| 24 | DELETE | `/teams/{session_id}/intake/sample-columns` | `/teach/{session_id}/intake/sample-columns` | `_intake_routes_read` |
| 25 | POST | `/teams/{session_id}/intake/sample-columns` | `/teach/{session_id}/intake/sample-columns` | `_intake_routes_read` |
| 26 | POST | `/teams/{session_id}/intake/sample-columns/sheet` | `/teach/{session_id}/intake/sample-columns/sheet` | `_intake_routes_read` |
| 27 | PUT | `/teams/{session_id}/intake/test-input` | `/teach/{session_id}/intake/test-input` | `_intake_test_inputs` |
| 28 | POST | `/teams/{session_id}/propose` | `/teach/{session_id}/propose` | `routes_teams_propose` |
| 29 | POST | `/teams/{session_id}/recordings/{recording_id}/columns` | `/teach/{session_id}/recordings/{recording_id}/columns` | `routes_recording_columns` |
| 30 | POST | `/teams/{session_id}/refine` | `/teach/{session_id}/refine` | `routes_teams` |
| 31 | POST | `/teams/{session_id}/skills/{skill_id}/operations/{op_id}/fetch-secret` | `/teach/{session_id}/skills/{skill_id}/operations/{op_id}/fetch-secret` | `routes_teams_specs` |
| 32 | PATCH | `/teams/{session_id}/skills/{skill_id}/operations/{op_id}/fetch-source` | `/teach/{session_id}/skills/{skill_id}/operations/{op_id}/fetch-source` | `routes_teams_specs` |
| 33 | GET | `/teams/{session_id}/skills/{skill_id}/spec` | `/teach/{session_id}/skills/{skill_id}/spec` | `routes_teams_specs` |
| 34 | PATCH | `/teams/{session_id}/skills/{skill_id}/spec` | `/teach/{session_id}/skills/{skill_id}/spec` | `routes_teams_specs` |
| 35 | GET | `/teams/{session_id}/stream` | `/teach/{session_id}/stream` | `routes_teams` |
| 36 | POST | `/teams/{session_id}/telemetry` | `/teach/{session_id}/telemetry` | `routes_teams_chat` |
| 37 | POST | `/teams/{session_id}/trial` | `/teach/{session_id}/trial` | `routes_teams_trial` |
| 38 | POST | `/teams/{session_id}/validate` | `/teach/{session_id}/validate` | `routes_teams_activate` |
| 39 | GET | `/v2/setup/teams` | `/v2/setup/teach` | `routes_v2_setup` |
| 40 | POST | `/v2/setup/teams/from-requirement` | `/v2/setup/teach/from-requirement` | `routes_v2_setup_build` |
| 41 | DELETE | `/v2/setup/teams/{session_id}` | `/v2/setup/teach/{session_id}` | `routes_v2_setup` |
| 42 | GET | `/v2/setup/teams/{session_id}` | `/v2/setup/teach/{session_id}` | `routes_v2_setup` |
| 43 | PATCH | `/v2/setup/teams/{session_id}` | `/v2/setup/teach/{session_id}` | `routes_v2_setup` |
| 44 | POST | `/v2/setup/teams/{session_id}/activate` | `/v2/setup/teach/{session_id}/activate` | `routes_v2_setup_build` |
| 45 | POST | `/v2/setup/teams/{session_id}/apply-fix` | `/v2/setup/teach/{session_id}/apply-fix` | `routes_v2_setup_build` |
| 46 | POST | `/v2/setup/teams/{session_id}/build-from-columns` | `/v2/setup/teach/{session_id}/build-from-columns` | `routes_v2_setup_build` |
| 47 | POST | `/v2/setup/teams/{session_id}/derive` | `/v2/setup/teach/{session_id}/derive` | `routes_v2_setup_build` |
| 48 | POST | `/v2/setup/teams/{session_id}/describe-columns` | `/v2/setup/teach/{session_id}/describe-columns` | `routes_v2_setup_build` |
| 49 | GET | `/v2/setup/teams/{session_id}/full-validate` | `/v2/setup/teach/{session_id}/full-validate` | `routes_v2_setup_validation` |
| 50 | POST | `/v2/setup/teams/{session_id}/full-validate` | `/v2/setup/teach/{session_id}/full-validate` | `routes_v2_setup_validation` |
| 51 | GET | `/v2/setup/teams/{session_id}/intake` | `/v2/setup/teach/{session_id}/intake` | `routes_v2_setup_build` |
| 52 | POST | `/v2/setup/teams/{session_id}/intake` | `/v2/setup/teach/{session_id}/intake` | `routes_v2_setup_build` |
| 53 | POST | `/v2/setup/teams/{session_id}/intake/confirm` | `/v2/setup/teach/{session_id}/intake/confirm` | `routes_v2_setup_build` |
| 54 | POST | `/v2/setup/teams/{session_id}/intake/dry-run` | `/v2/setup/teach/{session_id}/intake/dry-run` | `routes_v2_setup_build` |
| 55 | POST | `/v2/setup/teams/{session_id}/intake/infer-join` | `/v2/setup/teach/{session_id}/intake/infer-join` | `routes_v2_setup_build` |
| 56 | POST | `/v2/setup/teams/{session_id}/intake/sample-columns` | `/v2/setup/teach/{session_id}/intake/sample-columns` | `routes_v2_setup_build` |
| 57 | POST | `/v2/setup/teams/{session_id}/propose` | `/v2/setup/teach/{session_id}/propose` | `routes_v2_setup_build` |
| 58 | POST | `/v2/setup/teams/{session_id}/recordings/{recording_id}/columns` | `/v2/setup/teach/{session_id}/recordings/{recording_id}/columns` | `routes_v2_setup_recordings` |
| 59 | GET | `/v2/setup/teams/{session_id}/recordings/{recording_id}/params` | `/v2/setup/teach/{session_id}/recordings/{recording_id}/params` | `routes_v2_setup_recordings` |
| 60 | POST | `/v2/setup/teams/{session_id}/recordings/{recording_id}/params` | `/v2/setup/teach/{session_id}/recordings/{recording_id}/params` | `routes_v2_setup_recordings` |
| 61 | POST | `/v2/setup/teams/{session_id}/refine` | `/v2/setup/teach/{session_id}/refine` | `routes_v2_setup_build` |
| 62 | PATCH | `/v2/setup/teams/{session_id}/setup-state` | `/v2/setup/teach/{session_id}/setup-state` | `routes_v2_setup` |
| 63 | GET | `/v2/setup/teams/{session_id}/stream` | `/v2/setup/teach/{session_id}/stream` | `routes_v2_setup_build` |
| 64 | POST | `/v2/setup/teams/{session_id}/trial` | `/v2/setup/teach/{session_id}/trial` | `routes_v2_setup_build` |
| 65 | POST | `/v2/setup/teams/{session_id}/validate` | `/v2/setup/teach/{session_id}/validate` | `routes_v2_setup_build` |

### Quy tắc đã áp (khớp 7 điểm hợp đồng)

| # | Điểm hợp đồng | Đã làm |
|---|---------------|--------|
| 1 | `APIRouter(prefix="/teams")` → `prefix="/teach"`, đường con giữ nguyên | 11 router đổi prefix; `routes_recording_params` là `/setup/teams` → `/setup/teach` |
| 2 | `/v2/setup/teams…` → `/v2/setup/teach…` | 27 decorator trong `routes_v2_setup{,_build,_validation,_recordings}.py` |
| 3 | `POST /teams/{sid}/activate` không còn là route công khai | **Bỏ decorator** `@router.post("/{session_id}/activate")` khỏi `routes_teams_activate.activate`; hàm GIỮ NGUYÊN làm hiện thực dùng chung |
| 4 | `/v2/setup/teach/{id}/activate` có đi qua luật "published phải có chủ"? | **KHÔNG** — giữ hành vi hiện tại, xem §4 |
| 5 | Route decorator KHÔNG prefix `/api` | Đạt **trên bề mặt teach**: 65/65 route ở §2 không mang `/api`. ⚠️ Nhưng `services/api` còn **2 router khác** có `/api` — xem §9.6 (có sẵn, ngoài scope) |
| 6 | Tag OpenAPI `teams` → `teach` | `teams`→`teach`, `teams-chat`→`teach-chat`, `teams-intake`→`teach-intake` (15 router) |
| 7 | KHÔNG đổi DB / module / metric / JSON key | Đã kiểm, xem §5 |

## 3. Cửa kích hoạt: từ HAI xuống MỘT (điểm hợp đồng 3)

Trước T-12 có hai route cùng nghĩa, chỉ một cái bắt buộc chủ:

| Trước | Sau |
|---|---|
| `POST /teams/{sid}/activate` → `routes_teams_activate.activate` — **không** nhận `worker_id` ⇒ sinh quy trình `published` **vô chủ** | **XOÁ** (404). Hàm `activate` còn nguyên, nhưng **không còn route** |
| `POST /teach/{sid}/activate` → `routes_teach.activate_taught_workflow` — `worker_id` **bắt buộc** | **Cửa duy nhất**. Vẫn gọi lại `routes_teams_activate.activate` ⇒ không chép logic, không bỏ gate nào |

Vì sao phải bỏ decorator chứ không chỉ đổi prefix: `routes_teams_activate` đổi prefix thành `/teach`
thì `POST /teach/{sid}/activate` sẽ **trùng path** với `routes_teach` và mở lại cửa vô chủ (FastAPI
lấy route khớp đầu tiên) — đúng loại silent-wrong §0 cấm. Ghim bằng
`test_routes_teach.py::TestTeamsSurfaceIsGone::test_activate_has_exactly_one_door_and_it_requires_an_owner`
(assert đúng 1 route ở path đó **và** endpoint thuộc `routes_teach` **và** `worker_id` là required).

`POST /teach/{sid}/validate` (cùng file) VẪN công khai — nó chỉ đọc, không publish.

## 4. Điểm hợp đồng 4 — `/v2/setup/teach/{id}/activate` KHÔNG qua luật "có chủ" (giữ nguyên, không tự thiết kế mới)

**Đã kiểm trên code:**

* `routes_v2_setup_build.v2_activate` (`:383`) `import activate from .routes_teams_activate` rồi gọi trực tiếp
  với `ActivateBody` — **không có field `worker_id`**, không gọi `bind_workflow_owner`.
* Cổng "published phải có chủ" là `missing_owner_reason`, và nó chỉ được gọi ở **một** chỗ:
  `services/api/routes_workflows.py:513` (`POST /workflows/{id}/publish`).
* Đường activate **không đi qua** `/workflows/{id}/publish`: `activate_flow.activate_workflow`
  INSERT thẳng `status='published'` (`services/runtime/ai/activate_flow.py:480-490`).

⇒ `POST /v2/setup/teach/{sid}/activate` **có thể** tạo quy trình `published` vô chủ. Đây là **hành vi
có sẵn TRƯỚC T-12** (facade Portal-v2 luôn gọi hàm không-chủ đó); rename không làm nó tệ hơn và cũng
không sửa được nó mà không thiết kế mới. **Giữ nguyên + báo B.**

**Hệ quả nghiệp vụ:** O-3 (quyền chạy) / O-4 (duyệt theo người được giao) đọc `workflows.worker_id`,
nên quy trình sinh từ facade v2 vẫn là lỗ. Đề nghị (CHƯA làm, cần B quyết): cho `v2_activate` gọi
`routes_teach.activate_taught_workflow` và thêm `worker_id` vào body facade — đổi hợp đồng FE v2 nên
ngoài scope T-12.

## 5. Chỗ CỐ Ý giữ chữ `teams`

| Loại | Nơi | Lý do |
|---|---|---|
| Tên file spec | `docs/specs/teams-new-*.html`, `teams-unified-flow.html` — 6 chỗ `services/api`, 7 chỗ `services/runtime`, 6 chỗ `services/tests` | File THẬT đang tồn tại; đổi tên file spec ngoài scope T-12 |
| Tên module Python | `routes_teams*.py`, `teams_session_store.py`, `teams_telemetry.py`, `_teams_*.py`, `teams_draft_read_helpers.py` | Điểm hợp đồng 7 — chỉ đổi định danh trên URL |
| Bảng/cột DB | `team_sessions`, `team_chat_messages`, `team_session_id`, `workflow_session_bindings` | Điểm hợp đồng 7 |
| Quyền RBAC | `teams.list` (`test_rbac_open_to_all.py:216` — `/admin/rbac-permissions/teams.list`) | Là **permission id** (dữ liệu), không phải URL của việc dạy; `contracts/naming-map.json:461` chốt giữ |
| Path v1 lịch sử | `services/runtime/migrations/team_chat_messages.py:8` — `POST /v1/teams/{sid}/chat/undo` | Docstring migration mô tả thời v1; sửa sẽ làm sai lịch sử |
| Bề mặt FE đã rút | `services/runtime/issues/wizard.py:9-10` (comment của tôi) · `services/tests/test_routes_teach.py:281` (test O-7) | Nói VỀ việc `/teams/*` đã bị rút — nêu tên cũ là mục đích của câu |
| Ngoài scope ghi | `infra/helm/**` (8 comment "every /teams/* request 500s") · `scripts/deploy/preflight.sh:78` · `contracts/naming-map.json` | Không nằm trong FILES TO WRITE của lát này → **nợ TD nhỏ**, xem §9 |

**Exit gate 1:** `grep -rn '"/teams\|/teams/' services/api --include=*.py | grep -v __pycache__` ⇒ **0** (không cần carve-out).

## 6. Deep link FE trong runtime — sửa đúng tầng, không vá

`services/runtime/issues/wizard.py` sinh `wizard_path` cho "mở báo sai trong trình dạy việc".
Nó trỏ `/teams/{sid}` và `/teams/new` — đó là **route FE**, không phải API, nên **không** đổi thành `/teach`.

Đã đọc cả hai phía (§8.5 boundary): `services/ui-v2/src/App.tsx:81-84` nay chỉ còn
`/teams/*` dạng **redirect** (`<Navigate>` / `LegacyRedirect`), và `LegacyRedirect` (`App.tsx:43-45`)
dựng `Navigate to={to(params[param])}` — **KHÔNG mang `location.search` theo**. Nếu runtime cứ phát
`/teams/{sid}?issue=…&step=…` thì sau redirect toàn bộ query **mất** ⇒ chủ sở hữu rơi vào wizard trắng,
không thấy báo sai nào. Đó là silent-wrong.

⇒ Sửa ở runtime: phát **đường canonical** luôn, không đi qua hop redirect:

| Trước | Sau |
|---|---|
| `/teams/{session_id}?…` | `/workflows/new/{session_id}?…` |
| `/teams/new?…` | `/workflows/new?…` |

Test cập nhật theo: `test_issues_store.py:318`, `test_issues_api.py:343`.
Comment FE khác cũng trỏ về đường thật: `_store_base.py:78` (`/teams` → `/workflows/drafts`),
`migrations/teams_tenant_backfill.py:4`, `teams_session_store.py:59`, `routes_teams.py:336` (→ `/workflows/new`).

## 7. Số test trước / sau

Lệnh (đúng lệnh exit gate), PG-only, `-n 4`:

```bash
PW=$(docker inspect agentos-test-pg --format '{{range .Config.Env}}{{println .}}{{end}}' | sed -n 's/^POSTGRES_PASSWORD=//p')
AGENTOPS_TEST_PG_URL=postgresql://agentos:$PW@127.0.0.1:5434/agentos_test \
  .venv/bin/python -m pytest services -q -n 4 -p no:logging
```

| | failed | passed | skipped | errors | thời gian |
|---|---|---|---|---|---|
| **Baseline** (chạy TRƯỚC khi sửa → `tmp/t12-baseline.txt`) | **82** | 12864 | 69 | 44 | 735 s |
| **Sau khi sửa** (`tmp/t12-after.txt`) | **82** | **12870** | 69 | **42** | 698 s |

So **danh sách** (không chỉ con số) — 126 id baseline vs 124 id sau:

```
comm -13 tmp/t12-baseline.txt tmp/t12-after.txt   # NEW failures  ⇒ (rỗng)
comm -23 tmp/t12-baseline.txt tmp/t12-after.txt   # fixed:
  ERROR test_worker_sot_seed.py::TestParity::test_owner_role_and_risk_preserved
  ERROR test_worker_sot_seed.py::TestSeed::test_seed_populates_workers_and_capabilities
```

* **0 failed mới.** `failed` không tăng (82 = 82), `errors` giảm 44 → 42, `passed` +6
  (= 4 test mới của tôi + 2 error cũ thành pass).
* Hai cái "fixed" là **flaky có sẵn** của `test_worker_sot_seed.py`, không phải tôi sửa:
  chạy riêng file đó ⇒ **25 passed**, mà sau khi sửa vẫn còn 6 id của file đó trong danh sách
  (baseline 8) ⇒ cùng họ flaky song song.
* 124 id còn lại đều **có trong baseline** ⇒ branch này **không thêm net-new failure** (§10).

## 8. Exit gate — bằng chứng

| Gate | Kết quả |
|---|---|
| `grep -rn '"/teams\|/teams/' services/api --include=*.py` | **0** |
| `pytest services -q -n 4` — failed không tăng so baseline | **82 = 82, 0 failure mới** (§7) |
| Test mới: `GET /teams` ⇒ 404 · `GET /teach` ⇒ không 404 | `TestTeamsSurfaceIsGone` — **4 passed** |
| `make contracts-gen` idempotent | `IDEMPOTENT: contracts/ unchanged by gen` (3 ngôn ngữ sinh lại, `git status contracts/` không đổi) |
| `ruff` | **All checks passed!** trên 85 file đã đổi (17 lỗi repo còn lại nằm ở file tôi KHÔNG chạm: `config_flags.py`, `spec_workflow.py`, `_apply_guard.py`… — có sẵn) |
| `scripts/lint-guardrails.sh` — 0 BLOCKED | **PASSED WITH WARNINGS** (61 warning có sẵn, 0 BLOCKED) |
| `scripts/secret-scan.sh` | **CLEAN** (BLOCK=0 WARN=0) |

### Test mới (4), đỏ-khi-gỡ

`services/tests/test_routes_teach.py::TestTeamsSurfaceIsGone`

| Test | Gỡ bản sửa ⇒ |
|---|---|
| `test_old_teams_path_is_404` | thêm lại alias `/teams` ⇒ đỏ |
| `test_new_teach_path_exists` | rename hụt một router ⇒ đỏ |
| `test_no_route_is_registered_under_teams` | sót `prefix="/teams"` hoặc decorator `/teams` bất kỳ (kể cả `/v2/setup/teams`, `/setup/teams`) ⇒ đỏ |
| `test_activate_has_exactly_one_door_and_it_requires_an_owner` | trả decorator `@router.post("/{session_id}/activate")` về `routes_teams_activate` ⇒ 2 route cùng path ⇒ đỏ; bỏ `worker_id` required ⇒ đỏ |

## 9. Ghi chú cho orchestrator + nợ

1. **Cửa activate của facade v2 vẫn vô chủ** (§4) — cần B quyết, KHÔNG tự thiết kế. Đề nghị ghi
   `TECHDEBT.md` P1 nếu B không gộp trong Stage 3.
2. **`infra/helm/**` + `scripts/deploy/preflight.sh` + `contracts/naming-map.json`** còn chữ `/teams/*`
   trong **comment** (§5). Ngoài FILES TO WRITE của lát này ⇒ không sửa. Đề nghị TD P3.
3. **`test_routes_teams.py` đang ở ĐÚNG trần legacy 2111 LOC** (budget 800). Tôi đã phải chuyển helper
   `activate_owner` sang `services/tests/_workflow_owner_support.py` để không phình trần (§6.2 ratchet).
   File này cần tách — TD P2.
4. **Helper mới dùng chung:** `services/tests/_workflow_owner_support.py::activate_owner(tenant_id, owner_sub)`
   — seed nhân viên số THẬT qua `roster_store.create_worker` (đúng cổng mà `assert_worker_assignable`
   đọc lại). 22 chỗ gọi activate trong 4 file test nay truyền `worker_id`:
   `test_routes_teams.py` (6) · `test_teams_schedule_mode_e2e.py` (9) · `test_tenant_isolation.py` (5) ·
   `test_ai_team_e2e.py` (1). Hai test cross-tenant truyền nhân viên số **của chính tenant người gọi**
   (`long_chau`/`builder.longchau`) để 403 chứng minh **cổng phiên** chặn, không phải body sai khuôn.
   `test_routes_teach.py::_seed_worker` (có sẵn) là bản copy thứ 5 — để nguyên (ngoài scope), TD P3.
5. **Đã KHÔNG sửa** (thuộc T-12-clients): `services/bff/**`, `services/ui-v2/**`, `apps/**`, `scripts/e2e/**`.
   Kiểm chéo: `scripts/e2e/teach_byot_scenarios.py:613-631` và `bank_statement_reconciliation_e2e.py:324`
   của agent kia **đã khớp** bảng ánh xạ này (API đổi thẳng, `/teams/*` FE chỉ còn redirect, cửa activate
   không-chủ đã bỏ).
6. **Phát hiện ngoài lề (CÓ SẴN, không phải do lát này):** hai router đăng ký kèm tiền tố `/api/`,
   trái §5.6 (ingress strip `/api` ⇒ đường thật sau strip sẽ không khớp đăng ký):
   * `services/api/routes_marketplace.py:16` — `APIRouter(prefix="/api/marketplace")`
   * `services/api/routes_builder_v3.py:30` — `APIRouter(prefix="/api/ai")`

   `git diff HEAD` cho hai file này **rỗng** ⇒ có trước lát này, không nằm trong FILES TO WRITE ⇒ **không sửa**.
   **CHƯA kiểm qua ingress** (lát này không được deploy) nên chưa khẳng định chúng unreachable — chỉ nêu
   dấu hiệu vi phạm §5.6. Đề nghị TD P2 + verify bằng `curl` khi Stage 4 dựng cluster.

## 10. File đã sửa (62)

```
services/api/_intake_routes_read.py
services/api/_v2_full_validate.py
services/api/_v2_setup_derive.py
services/api/_workflow_lifecycle.py
services/api/_workflows_lifecycle_routes.py
services/api/config.py
services/api/routes_intake.py
services/api/routes_recording_columns.py
services/api/routes_recording_params.py
services/api/routes_teach.py
services/api/routes_teams_activate.py
services/api/routes_teams_activity_config.py
services/api/routes_teams_chat.py
services/api/routes_teams_directives.py
services/api/routes_teams_drafts.py
services/api/routes_teams_propose.py
services/api/routes_teams_specs.py
services/api/routes_teams_trial.py
services/api/routes_teams.py
services/api/routes_v2_setup_build.py
services/api/routes_v2_setup_recordings.py
services/api/routes_v2_setup_validation.py
services/api/routes_v2_setup.py
services/api/routes_workflows.py
services/api/teams_session_store.py
services/runtime/_store_base.py
services/runtime/ai/skill_reuse.py
services/runtime/issues/wizard.py
services/runtime/migrations/teams_tenant_backfill.py
services/tests/_workflow_owner_support.py
services/tests/test_ai_team_e2e.py
services/tests/test_api_fetch_routes.py
services/tests/test_auth_chain_roles.py
services/tests/test_coherence_p2a.py
services/tests/test_coherence_p2b.py
services/tests/test_delete_sample_file.py
services/tests/test_discrepancy_clusters.py
services/tests/test_error_contract_inventory.py
services/tests/test_helm_secret_placeholder_guard.py
services/tests/test_intake_sheet_pick_route.py
services/tests/test_intake_zip_upload.py
services/tests/test_issues_api.py
services/tests/test_issues_store.py
services/tests/test_pagination_routes.py
services/tests/test_rc6_recording_bind_trial.py
services/tests/test_routes_intake.py
services/tests/test_routes_teach.py
services/tests/test_routes_teams_chat.py
services/tests/test_routes_teams_graph_operations.py
services/tests/test_routes_teams_spec_directive.py
services/tests/test_routes_teams_trial_lifecycle_pg.py
services/tests/test_routes_teams_trial_readiness.py
services/tests/test_routes_teams.py
services/tests/test_sample_source_binding.py
services/tests/test_session_gate_no_dispatch_pg.py
services/tests/test_session_remediation_model.py
services/tests/test_teams_conversational_entry.py
services/tests/test_teams_schedule_mode_e2e.py
services/tests/test_teams_session_store_pg_compat.py
services/tests/test_teams_sse_stream.py
services/tests/test_tenant_isolation.py
services/tests/test_v2_setup_wrapper_form_forwarding.py
```

`services/api` 25 · `services/runtime` 4 (`issues/wizard.py`, `_store_base.py`,
`ai/skill_reuse.py`, `migrations/teams_tenant_backfill.py`) · `services/tests` 33.
`contracts/` KHÔNG đổi (openapi hand-written không chứa path `/teams`; `contracts-gen` xác nhận idempotent).

> Các file `apps/**`, `services/bff/**`, `services/ui-v2/**`, `scripts/e2e/**`, `services/edge-gateway/**`
> trong `git status` là của agent song song / lát khác — **không phải** thay đổi của lát này.
