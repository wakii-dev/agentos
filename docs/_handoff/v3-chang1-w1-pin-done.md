# T-26 Ghim phiên bản Quy trình (agent `pin`) — DONE

> Repo `/Users/koi/Documents/workspaces/agentos` · origin `…aix-bo/agentos.git` ✅ · HEAD `35e4362` · nhánh `main`
> Spec `docs/specs/v3-digital-workforce.html` (B duyệt) · brief `docs/_handoff/v3-chang1-wave1-brief.md`
> Status: **DONE** — exit gate xanh · KHÔNG commit/push (đúng yêu cầu) · 2026-10-16 09:30 +07

## 1. Deliverables

| # | Deliverable | Trạng thái | Bằng chứng |
|---|---|---|---|
| D1 | Mọi run ghim `workflow_version_id` (SQL đo 0 run không ghim) | ✅ | `test_zero_unpinned_runs_is_measurable_by_sql`, `test_create_run_pins_a_real_version_row` |
| D2 | Worker nạp definition theo version | ✅ | `test_worker_loads_pinned_definition_even_after_owner_edits`, `test_definition_for_activity_prefers_pin_and_degrades_to_live` |
| D3 | Publish semver + chặn khi hash/signature lệch | ✅ | 6 test cổng gate (`hash_mismatch` · `expired` · `bad_signature` · `workflow_mismatch` · `gate_required` · `no_key`) |
| D4 | Activate = publish vN+1 bất biến | ⚠️ **module ✅ / wiring = IR-1** | `test_publish_increments_minor_so_activate_is_vn_plus_1`, `test_published_version_row_is_immutable` |
| D5 | Seed template không ghi đè version user | ⚠️ **module ✅ / wiring = IR-2** | `test_seed_never_overwrites_a_definition_the_user_edited` + 5 test seed |
| D6 | `pin_policy` cho lịch | ✅ | `test_schedule_pinned_policy_stays_on_its_version`, `test_scheduled_run_pins_per_policy` |

D4/D5: logic + test hoàn chỉnh trong module của tôi, nhưng **điểm gọi** nằm ở file NGOÀI
`FILES TO WRITE` (`routes_workflows.py` bị cấm tường minh; `ai/activate_flow.py`,
`ai/builtin_usecase_teams.py`, `_app_bootstrap.py` không thuộc file set của tôi) ⇒ chuyển
thành **INTEGRATION REQUESTS** §5 thay vì tự ý sửa (chống write-conflict, §2).

## 2. Files changed

**Mới (untracked) — `services/runtime/workflow_versions/` (8 file, tất cả < budget 500 LOC):**

| File | LOC | Vai trò (thành phần harness) |
|---|---|---|
| `__init__.py` | 71 | bề mặt import DUY NHẤT (canonical path) |
| `_common.py` | 65 | `definition_hash` (JSONB-stable) · `rowval` · `as_jsonb` · `coerce_definition` |
| `semver.py` | 103 | thứ tự **SỐ** (không phải chuỗi) · `bump_minor` · `next_version` |
| `gate.py` | 214 | **Validation** — chữ ký gate HMAC buộc vào `definition_hash`, fail-closed |
| `publish.py` | 122 | **Validation** — đường DUY NHẤT publish; `PublishRefused` |
| `seed.py` | 209 | **Context** — seed không ghi đè (5 nhánh quyết định) |
| `runtime_load.py` | 95 | **Context** — nạp bản ghim ở activity qua `activity.info().workflow_id` |
| `store.py` | 341 | **Context** — `ensure_pin` / `resolve_pin` / snapshot / pin cho lịch |

**Test mới:** `services/tests/test_version_pin_pg.py` (463 LOC, **27 test**) ·
`services/tests/test_version_pin_api_pg.py` (363 LOC, **12 test**)

**Tracked đã sửa (chỉ 3 file, đều trong FILES TO WRITE):**

| File | LOC / budget | Thay đổi |
|---|---|---|
| `services/api/routes_runs.py` | **400 / 400** ✅ | `RunRequest.workflow_version_id`; resolve pin TRƯỚC dispatch (404 fail-loud); trả `workflow_version_id` ở CẢ 2 lane |
| `services/runtime/store.py` | 956 / ceiling **956** ✅ | `create_run(..., workflow_version_id=None)` → ghim tại MỘT đường ghi; audit ghi id |
| `services/runtime/workflow.py` | 2546 / ceiling **2547** ✅ (giảm 1) | `load_workflow_def` đọc bản ghim; `create_scheduled_run` ghim theo `pin_policy` |

`services/runtime/worker_activities.py` — **KHÔNG sửa**: không có loader thứ hai ở đó
(grep: 0 hit `definition_json|load_workflow_def|FROM workflows`); activity đăng ký với
worker là `workflow.py::load_workflow_def` (`worker.py:224`, `:307`) ⇒ sửa 1 chỗ là đủ.

**KHÔNG chạm:** `migrations/**`, `routes_workflows.py`, `app.py`, `permissions.py`, `contracts/**`.
`test_phase3_crud.py` / `test_phase4a_registry.py` / `test_skill_work_routes.py` **do agent
`workforce` sửa (T-2 `WorkerPage`)** — tôi đã đọc diff để xác nhận và **không sửa dòng nào**.

## 3. API shape

`POST /runs` (decorator `@router.post("/runs")`, KHÔNG prefix `/api/` — ingress strip)

```jsonc
// request — thêm 1 field optional
{ "workflow_id": "finance.x", "inputs": {}, "execution_options": {},
  "workflow_version_id": "wfv_ab12…"   // optional; id lạ ⇒ 404, KHÔNG âm thầm "latest"
}
// response (CẢ 2 lane: durable Temporal + dev in-process)
{ "run_id": "run_…", "workflow_version_id": "wfv_…" }
// 404 — problem+json
{ "code": "WORKFLOW_NOT_FOUND", "scope": "workflow", "resource_id": "<workflow_id>", … }
```

**Hành vi đã chốt bằng test (không phải lời hứa):**
- Không nêu version ⇒ `latest_published` theo thứ tự **SỐ** (`10.0.0 > 9.0.0`), **bỏ qua** hàng snapshot.
- Quy trình nháp/chưa publish ⇒ vẫn ghim bằng **snapshot bất biến** (`published_by='system:snapshot'`, version `1.0.0+snapshot.<hash12>`), idempotent — 3 run cùng definition dùng CHUNG 1 hàng.
- Yêu cầu bị từ chối ⇒ **không ghi run, không dispatch** (assert cả hai).
- Lane dev (không Temporal) ghim theo **chính sách**, KHÔNG honour pin tường minh (`executor.start` chưa chuyển tiếp tham số) — đã chốt bằng `test_dev_in_process_lane_also_pins_latest_published` để không ai hiểu nhầm. → **IR-4**.

Hợp đồng nội bộ: `store.create_run(..., workflow_version_id: str | None = None)` — ghi **cả hai**
cột `runs.workflow_version` + `runs.workflow_version_id` **từ cùng một hàng version** (bug cũ:
`workflow_version="1.0.0"` hardcode ⇒ mọi run khai một version nó chưa từng chạy).

## 4. Test — số thật

**EXIT GATE (lệnh trong đề bài):**
```
AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test \
AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL .venv/bin/python -m pytest \
  services/tests/test_version_pin_*.py -n 2 -q --timeout 300
→ 39 passed, 16.55s     ✅   (27 + 12)
```

Chạy lại sau khi nén LOC + kèm 3 file treo phiên trước: **66 passed / 31.73s** ✅

| Batch | Files | Kết quả |
|---|---|---|
| Exit gate | `test_version_pin_*.py` | **39 passed** |
| 3 file **treo phiên trước** | `test_temporal_governance_gate` · `test_scheduled_run_dispatch` · `test_delete_workflow_unschedule` | **27 passed / 18.47s** — KHÔNG treo, không đỏ |
| store / runs / executor / replay | 8 file | **90 passed** |
| tenant / pagination / schedule | 9 file | 100 passed, **1 đỏ sẵn** (§6) |
| DAG / governance / rerun | 8 file | **68 passed**, 5 skipped |
| worker / temporal / cross-domain | 13 file | 130 passed, **10 đỏ + 2 error đỏ sẵn** (§6) |

**Tổng: 454 passed**, 0 net-new failure.

**Phiên trước treo ở đâu / vì sao:** 3 file đó **không đỏ và không treo** khi bọc
`perl -e 'alarm shift; exec @ARGV' 900` + `--timeout 300 -n 2`. Treo lần trước là do
**môi trường** (không timeout + song song cao trên PG `:5434` chỉ 1GB RAM → rớt kết nối rồi
chờ vô hạn), KHÔNG phải lỗi Temporal hay lỗi code.

### RED-khi-gỡ (bằng chứng cứng, không tự khai)

Dùng `git worktree add --detach /tmp/wt-pin HEAD` (**không `git stash`** — working tree dùng
chung), copy module + test của tôi lên `store.py`/`workflow.py`/`routes_runs.py` **bản HEAD
chưa wire**, chạy lại:

```
13 failed, 26 passed      ← gỡ wiring ⇒ ĐỎ đúng 13 bất biến
```

| Wiring bị gỡ | Test chuyển ĐỎ |
|---|---|
| `store.create_run` ghim | `test_create_run_pins_a_real_version_row`, `test_zero_unpinned_runs_is_measurable_by_sql`, `test_changed_definition_pins_a_different_version`, `test_published_workflow_pins_latest_published_not_a_snapshot` |
| `workflow.load_workflow_def` đọc bản ghim | `test_worker_loads_pinned_definition_even_after_owner_edits`, `test_definition_for_activity_prefers_pin_and_degrades_to_live` |
| `create_scheduled_run` + `pin_policy` | `test_scheduled_run_pins_per_policy` |
| `routes_runs` resolve pin | 6 test `test_start_run_*` / `test_dev_in_process_lane_*` |

26 test còn lại (semver, gate, publish, immutability, seed) vẫn xanh vì chúng kiểm **module**,
không kiểm wiring — đúng thiết kế. Worktree đã `git worktree remove --force` (đã verify sạch).

### Gate khác
- **§6.2 budget:** `routes_runs.py` **400/400** (ban đầu **402 = vi phạm thật**, đã nén comment của CHÍNH tôi, không đổi hành vi); `store.py` 956 = ceiling; `workflow.py` 2546 < ceiling 2547.
- **`legacy_name_gate.py --staged <13 file của tôi>` → exit 0** ✅
- **§6 inline:** 0 `os.environ`/`os.getenv`, 0 `sqlite`, 0 bare `except` không justify, 0 SQL f-string trong module của tôi (tất cả parameterized `psycopg`).
- **Drift (§13.4):** `git diff --stat` chỉ 3 file tracked — đều trong FILES TO WRITE; không file nào không trace được về T-26.

## 5. INTEGRATION REQUESTS

> Đều là **wiring**, không phải DDL. **Schema đã đủ — KHÔNG cần DDL mới.**
> Verify: `runs.workflow_version_id TEXT REFERENCES workflow_versions(id)`,
> `workflow_versions` (UNIQUE `(workflow_id, version)` + trigger `trg_workflow_versions_immutable`),
> `workflow_schedules.pin_policy` CHECK `('latest_published','pinned')` + `pinned_version_id`
> — tất cả ở `services/runtime/migrations/_core_ddl_lifecycle.py:88-146,165-182`.

**IR-1 — 3 chỗ còn tự `INSERT INTO workflow_versions` với version `'1.0.0'` cứng** (⇒ publish lần 2
không tăng số; "activate" không phải vN+1). Thay bằng `publish_version`:

| File:dòng | Ghi chú |
|---|---|
| `services/api/routes_workflows.py:529` | file bị cấm với tôi |
| `services/runtime/ai/activate_flow.py:507` | ngoài file set của tôi |
| `services/runtime/ai/builtin_usecase_teams.py:203` | ngoài file set của tôi |

```python
from services.runtime.workflow_versions import publish_version
out = publish_version(cur, workflow_id, definition,
                      published_by=actor, changelog=changelog, tenant_id=tenant_id,
                      gate_signature=gate_sig, require_gate=False)  # version=None ⇒ vN+1
# out = {"version_id","version","definition_hash"}; PublishRefused ⇒ 409/422
```

**IR-2 — seed bản mẫu vẫn dùng bản GHI ĐÈ.** `services/api/_app_bootstrap.py:99` gọi
`migrations_phase3.seed_workflow_templates` (còn `ON CONFLICT (id) DO UPDATE SET
definition_json = EXCLUDED.definition_json`) ⇒ **mỗi lần pod restart kéo định nghĩa về bản
baked, xoá bản sửa của người dùng**. Đổi 2 dòng:

```python
# services/api/_app_bootstrap.py:99  (thay import)
from ..runtime.workflow_versions import seed_workflow_templates as _seed_templates
_seed_templates(store)   # trả dict đếm {created, updated, unchanged, skipped_user_*}
```
(Giữ nguyên `try/except` quanh nó. Hàm mới cùng signature `(store) -> dict`, tự commit.)

**IR-3 — `runs.workflow_version_id` nên `SET NOT NULL`** (DDL, agent `schema`). Sau IR-1/IR-2,
mọi đường ghi đều ghim ⇒ ép bất biến ở tầng DB thay vì chỉ ở code. **Backfill trước**:
```sql
-- chỉ chạy khi: SELECT COUNT(*) FROM runs WHERE workflow_version_id IS NULL;  = 0
ALTER TABLE runs ALTER COLUMN workflow_version_id SET NOT NULL;
```
⚠️ Có **run cũ** (trước T-26) `NULL` ⇒ phải backfill/soft-delete trước, không thì migration nổ.
Đường `runtime_load` đã **degrade-to-resolvable** cho các run đó (nạp definition sống + WARNING).

**IR-4 — lane dev in-process không chuyển tiếp pin tường minh.**
`dispatch_service.start_in_process_run` → `executor.start` chưa nhận `workflow_version_id`
(nó tự gọi `create_run`). Lane durable (production) ĐÚNG. Thêm tham số truyền xuống khi agent
sở hữu `executor`/`dispatch_service` chạm tới. Hành vi hiện tại đã bị chốt bằng test.

**IR-5 — contract** `contracts/openapi/agentos-core.yaml`: `RunCreate` thêm
`workflow_version_id: string|null`; response `POST /runs` thêm `workflow_version_id`.
(Tôi không sửa `contracts/**`.)

**IR-6 — gate signature chưa có nơi CẤP.** `sign_gate()` đã sẵn; chỗ gọi đúng là nơi
trial/golden PASS (`draft → tested`, SDD §1.4) — thuộc agent `trial`. Tới khi đó
`publish_version(require_gate=False)` ⇒ gate là **opt-in**: có chữ ký thì LUÔN kiểm, không có
thì chưa bắt buộc. Khi `trial` xong ⇒ bật `require_gate=True` ở route publish.

## 6. Nợ / đỏ sẵn (orchestrator ghi ledger)

**Đỏ sẵn — đã chứng minh trên HEAD `35e4362` sạch** bằng `git worktree add --detach` (không
`git stash`), **cùng assertion, cùng dòng**. Branch này **không thêm net-new failure**:

| Test | Lý do (đã xem) |
|---|---|
| `test_run_step_io_log::test_step_io_log_persisted_and_handoff_chain` | `assert isinstance(handoff_rows, list)` nhưng thực tế là envelope `{columns, records, _envelope/v1, _column_lineage}` — test chưa cập nhật theo envelope mới |
| `test_worker_result_failure` (8 test) | đỏ y nguyên trên HEAD |
| `test_temporal_ai_generated` (2 test) | đỏ y nguyên trên HEAD |
| `test_gating_sse_approvals_tenant::test_handoff_events_fk_skips_on_orphans` | ERROR y nguyên trên HEAD |
| `test_worker_invocations_dynamic_fk_pg::test_dynamic_team_records_all_invocations_zero_fk_warnings` | ERROR y nguyên trên HEAD |

**Nợ do T-26 phát hiện:**

| Sev | Mô tả | Fix đề xuất |
|---|---|---|
| P1 | Seed ghi đè định nghĩa người dùng mỗi lần restart (gap đang mở cho tới khi IR-2 áp) | IR-2 |
| P1 | 3 chỗ publish hardcode `'1.0.0'` ⇒ activate không phải vN+1 | IR-1 |
| P2 | `runs.workflow_version_id` còn nullable ⇒ bất biến chỉ ở code | IR-3 |
| P2 | `workflow_versions` **thiếu cột `status`** (SDD §1.5 có `draft/tested/published`); tôi dùng `published_by='system:snapshot'` + build metadata `+snapshot.<hash>` làm dấu phân biệt | thêm cột `status` (agent `schema`) rồi đổi `resolve_pin` sang lọc `status='published'` |
| P2 | Lane dev không honour pin tường minh | IR-4 |
| P3 | `workflows.version` / `workflow_versions.version` không đồng dạng trong dữ liệu cũ (`"1"`, `"1.0"`, `"1.0.0"`) | `semver.try_parse` đã khoan dung khi đọc + nghiêm khi ghi; không cần migrate |
| P3 | `DEFAULT_GATE_TTL_SECONDS = 7 ngày` là **quyết định tự chọn** (SDD chỉ nói "gate còn hạn", không nêu số) | B xác nhận hoặc đưa vào policy |

**Môi trường:** PG test `:5434` (1GB RAM) rớt kết nối khi song song cao ⇒ **`-n 2` + `--timeout 300` +
bọc `perl -e 'alarm shift; exec @ARGV' <giây>`**. Mọi lệnh trong phiên này đều bọc; không treo lần nào.

## 7. Quyết định tự chọn (Autonomous Decisions)

1. **`workflow_version` (chuỗi) KHÔNG dùng để chọn bản ghim** — chỉ log khi lệch. Caller duy nhất truyền nó là `executor.start` với `wf.version` = metadata tác giả trong `definition_json` (template nào cũng `"1.0.0"`, không ai bảo trì); coi nó là "chạy bản vN" sẽ ghim một quy trình đã publish 1.1.0 **về 1.0.0 trong im lặng**. Ghim có chủ ý ⇒ dùng `workflow_version_id` (khoá thật, có FK).
2. **Worker đọc `run_id` qua `activity.info().workflow_id`** thay vì thêm tham số activity: workflow id của `RunWorkflow` LÀ `run_id` ở **cả hai** đường khởi động (`routes_runs.start_run` `id=run_id`; `ScheduledRunWorkflow` `start_child_workflow(id=run_id)`). Đổi tham số activity = đổi lệnh trong history ⇒ rủi ro replay cho 100% run đang chạy. Thân workflow **không đổi một ký tự**. (Context7 `temporalio/sdk-python` **1.30.0** đã cài: `activity.info()` trả `Info.workflow_id: str | None`, chỉ gọi được trong activity context; `activity.in_activity()` để kiểm an toàn.)
3. **Khoá ký gate là DẪN XUẤT, không mint env mới** — `HMAC(vault_key | dev_jwt_secret, b"agentos-workflow-gate-v1")`, theo đúng khuôn đã có `services/api/_ws_ticket.py` (§6.3 config tập trung, §13.1.3 canonical path).
4. **Snapshot cho quy trình chưa publish** thay vì để run không ghim — điều kiện để IR-3 `SET NOT NULL` khả thi; version dùng build metadata semver 2.0.0 §10 nên không đụng `UNIQUE (workflow_id, version)` và idempotent theo hash.
5. **Gate opt-in cho tới khi `trial` cấp chữ ký** (IR-6): có chữ ký ⇒ LUÔN kiểm và lệch là chặn; không có ⇒ chưa bắt buộc. Không bao giờ "có chữ ký nhưng sai mà vẫn publish".
