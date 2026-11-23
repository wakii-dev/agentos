# approvals-rejected-block-failed-runs — Stage 2 · T-4 (S4 API) — handoff

> Spec: `docs/specs/approvals-rejected-block-failed-runs.html` §Data model / API, D-3, D-4, R-2, R-4, R-5 (nút), R-6. Status trong spec: 🔶 (chờ gate).
> **Chưa chạy được lệnh nào** (shell bị từ chối ở chế độ non-interactive): không có kết quả pytest / ruff / `make contracts-check` / `wc -l`. Mọi "xanh" dưới đây là CHƯA KIỂM. Số dòng lấy từ kết quả tạo file / `grep -c '^'`.
> Không sửa code của T-1/T-2/T-3. Không sửa vùng cổng. Không chạy git.

## Files changed

| File | Thay đổi |
|---|---|
| `services/api/routes_approval_failed_runs.py` | **mới**, ~275 dòng. 5 route (bảng dưới), body `ResolveBody`/`ReleaseBody` |
| `services/api/_approval_scan_block.py` | **mới**, 107 dòng. `with_scan_blocks` (enrich `GET /approvals`), `block_of_approval`, `release_block` |
| `services/runtime/triggers/failed_run_rerun.py` | **mới**, 186 dòng. `rerun`, `resolve_manual`, `FailureNotOpen`, `RerunDispatchFailed`, `RerunOutcome` |
| `services/api/routes_approvals.py` | +6 dòng: include router mới (4 dòng) + enrich `scan_block` trong `list_approvals` (2 dòng). **391/400** |
| `services/tests/test_routes_approval_failed_runs.py` | **mới**, ~380 dòng, 30 case (đếm tay, có parametrize) |
| `services/tests/test_approval_scan_block_api.py` | **mới**, ~200 dòng, 21 case (đếm tay) |
| `docs/specs/approvals-rejected-block-failed-runs.html` | ô Status T-4 ⬜ → 🔶; sửa chữ nguồn Monitor ở D-4, B-7 (+ OQ-1, câu SQL của T-2 cho khớp), thêm 1 dòng Changelog |

`contracts/`: đã grep, không có `/approvals` trong `contracts/` (OpenAPI chưa khai nhóm này) ⇒ không đổi. `make contracts-check` không bị ảnh hưởng.

## Endpoint (không prefix `/api`; ingress strip — P3.3)

Mọi route cần đăng nhập (`current_principal`). Không thấy dòng ⇒ 404 (không lộ tồn tại); thấy nhưng không có quyền làm ⇒ 403.
Tenant là ranh giới cứng: không-admin chỉ chạm dòng của tenant mình; admin chạm mọi tenant.

| Route | Quyền | Thành công | Lỗi |
|---|---|---|---|
| `GET /approvals/failed-runs` | thấy dòng theo `_approval_scope.failed_run_visible` (admin · lead/auditor của domain · Monitor khớp `Principal.email`) | 200 `list[Item]`, chỉ `status='open'`, mới nhất trước | — |
| `GET /approvals/failed-runs/{id}` (`id` int) | như trên | 200 `Detail` (mọi status) | 404 |
| `POST /approvals/failed-runs/{id}/rerun` (không body) | thấy dòng **và** `can_act` | 202 `{id, status:"rerun_requested", rerun_run_id}` | 404 · 403 · 409 · 503 |
| `POST /approvals/failed-runs/{id}/resolve` `{note}` | như rerun | 200 `{id, status:"resolved_manual", closed_by, closed_at}` | 404 · 403 · 409 · 422 |
| `POST /approvals/{approval_id}/scan-block/release` `{note?}` (body tuỳ chọn) | thấy phiếu (`scope_decided`) **và** `can_release` | 200 `{status:"released", released_by, released_at}` | 404 · 403 · 409 · 422 |
| `GET /approvals` (sửa) | như cũ | mỗi phiếu `rejected` của ticket từng bị chặn có thêm `scan_block` | — |

### Shape

**`Item`** (list; cũng là phần đầu của `Detail`) — đúng 14 khoá, **không có** `monitor_email`, `tenant_id`, `faults`:
```
{ id:int, item_key:str, ticket_url:str|null, workflow_id:str, workflow_name:str|null,
  run_id:str, summary_code:str, summary_step:str|null, summary_tool:str|null,
  hint_code:"pat"|"sso"|null, hint_system:str|null, hint_person:str|null,
  can_act:bool, created_at:ISO-8601 }
```
- `summary_code` = `code` của lỗi đầu tiên, không có thì `reason`; run lỗi không do tool ⇒ `"run_failed"`. FE ghép câu từ bảng nhãn theo mã (không có chữ của upstream).
- `ticket_url` = `AGENTOS_TICKET_BROWSE_URL` thay `{key}` (key đã URL-encode); chưa cấu hình ⇒ `null` (FE chỉ hiện mã).
- `hint_code="pat"` ⇒ FE dựng link `connectionsPathFor(hint_system)`; `"sso"` ⇒ câu đăng nhập lại; `hint_person` = `identity_sub` của lời gọi lỗi (có thể null).

**`Detail`** = `Item` + `{status, run_status, faults, run_error, history}`:
```
status: "open"|"superseded"|"rerun_requested"|"resolved_rerun"|"resolved_manual"
run_status: str            -- trạng thái run lỗi lúc mở dòng (failed|partially_failed|degraded|…)
faults: [{step, server, tool, reason, code, kind, identity_sub, at}]   -- JSONB của T-2, nguyên văn
run_error: str|null        -- runs.error (đã redact ở mcp_call)
history: [{id, status, run_id, summary_code, created_at, closed_at, closed_by, close_note, rerun_run_id}]
         -- các dòng KHÔNG open cùng (tenant, item_key, source_ref), id giảm dần, tối đa 50, trừ chính dòng này
```
`can_act` trong `Detail` luôn `false` khi `status != "open"`. Dòng không còn `open` vẫn xem được (để mở lịch sử), nhưng nút không hiện.

**`scan_block`** (trên phiếu `rejected` của `GET /approvals`; vắng khi phiếu không `rejected`, run không do ticket sinh ra, hoặc ticket chưa từng bị chặn):
```
{ status:"active"|"released", item_key:str, blocked_at:ISO-8601, can_release:bool,
  released_by?:str, released_at?:ISO-8601 }        -- 2 khoá cuối chỉ có khi status="released"
```
- Trạng thái là của **ticket** (dòng `ticket_scan_blocks` mới nhất của (tenant, ticket)), không riêng phiếu: mọi phiếu bị từ chối của cùng ticket mang cùng nhãn.
- `can_release` = `status=="active"` và (admin · lead của domain · người đã từ chối). Auditor và người khác = `false`. Khi `released` luôn `false`.

**Lỗi** — 403/409/503/422-body do `workflow_problem` = `application/problem+json` (`code`, `title`, `detail`, `resolution`, `trace_id`, + khoá phụ `reason`…); 404 là `HTTPException` kiểu `{"detail": "..."}` như các route kế bên. Khoá phụ FE có thể rẽ nhánh:

| Route | Status | `code` | `reason` (+ khoá phụ) |
|---|---|---|---|
| rerun / resolve | 403 | `PERMISSION_DENIED` | `failed_run_act_forbidden` |
| rerun / resolve | 409 | `RESOURCE_CONFLICT` | `failed_run_not_open` (+ `status` hiện tại) |
| rerun | 409 | `RESOURCE_CONFLICT` | `rerun_refused` (+ `refusal` = mã `SpawnRefused`: `TargetNotReady`, `TargetForbidden`, `CredentialNotReady`, `TargetNotFound`, `RerunNotRecorded`…; `detail` có câu tiếng Việt nêu nguyên nhân) — dòng giữ `open` |
| rerun | 503 | `DEPENDENCY_UNAVAILABLE` | — (không có Temporal client, hoặc engine từ chối start) — dòng giữ `open`, bấm lại dùng đúng run đã mint |
| resolve | 422 | (validation chuẩn) | `note` thiếu / rỗng / toàn khoảng trắng / > 500 ký tự (sau `strip`) |
| release | 403 | `PERMISSION_DENIED` | `scan_block_release_forbidden`; hoặc 403 `NO_TENANT`/khác tenant từ cổng tenant của run |
| release | 409 | `RESOURCE_CONFLICT` | `approval_not_rejected` (+ `status`) |
| release | 422 | (validation chuẩn) | `note` > 500 ký tự |
| release | 404 | — | phiếu không có / không thấy / ticket không có chặn |

### Hành vi cần biết khi nối FE

- **rerun idempotent**: khoá spawn = `spawn_key(origin, tenant, source_ref, item_key, item_version, "rerun", <failure id>)`. Bấm lần 2 sau khi dòng đã `rerun_requested` ⇒ **409** (dòng ẩn khỏi tab; FE nên invalidate query list sau 202). Hai request song song ⇒ cùng một run, một request thắng ghi trạng thái, request còn lại cũng 202 cùng `rerun_run_id`.
- rerun chạy **quy trình của chính run lỗi** (OQ-10) với đúng inputs đã lưu; run mới giữ `parent_run_id` + origin của run lỗi, nên vẫn truy được gốc ticket. Run chạy dưới danh nghĩa người mà run lỗi chạy thay (`_on_behalf_of`, không thì chủ worker), **không** phải người bấm (giữ nguyên luật tách người tạo/người duyệt). Người bấm ghi ở `closed_by` + audit `trigger.ticket.failed_run_rerun`.
- Rerun xong: `succeeded` + 0 lỗi hệ thống ⇒ dòng `resolved_rerun` (T-2 `auto_run_failure._resolve`); lỗi lại ⇒ dòng mới `open`, dòng cũ giữ `rerun_requested`.
- `resolve` ⇒ audit `trigger.ticket.failed_run_resolved` (payload có `note`); metric `agentos_auto_run_failures_total{event="resolved_manual"|"rerun_requested"}`.
- release **không mint run** (OQ-5). Lần 2 trả 200 đúng dữ liệu của lần mở thật, không ghi audit thêm. Body `note` rỗng ⇒ lưu `NULL`.
- Tab Chờ duyệt không đổi; tab đã quyết/Tất cả + facets dùng quy tắc T-3 (`_visible_rows`) — không đổi ở T-4.

## Quyết định tự chọn (ghi cho §Design "Autonomous Decisions")

1. **Chạy lại không dùng người bấm làm `initiator`** của run mới (dùng `initiator` của run lỗi, vd `ticket_poll`/`handoff`). Lý do: người bấm là lead/Monitor có thể là người duyệt thẻ của chính run đó, mà route decide cấm người tạo run tự duyệt (TD-0465).
2. `rerun_requested` ghi `closed_at`/`closed_by`/`close_note="Đã yêu cầu chạy lại"` (người bấm). Khi chạy lại qua, T-2 ghi đè thành `resolved_rerun` + `system:auto_run_failure`; người bấm còn lại ở audit.
3. Lỗi `SpawnRefused` (đích chưa phát hành, thiếu credential…) = 409 `rerun_refused` chứ không 5xx: cần người xử lý nguyên nhân, không tự khỏi. Không mint run nào trong trường hợp này (kiểm sẵn sàng trước mint).
4. Thiếu Temporal client ⇒ 503, **không** có nhánh in-process như `POST /runs`: rerun cần engine bền (đúng exactly-once của spawn ledger).
5. 404 dùng `HTTPException` như `routes_approvals` (registry chưa có mã not-found chung cho phiếu/dòng lỗi); không thêm mã mới vào `error_registry.py` (ngoài FILES TO WRITE).
6. `with_scan_blocks` **không bắt lỗi** (fail-loud): bảng chặn đọc lỗi ⇒ `GET /approvals` lỗi, không im lặng thiếu nhãn.

## Test (chưa chạy)

`test_routes_approval_failed_runs.py` — dựng ticket run bằng poll thật (`_start` của `test_ticket_scan_block`), fail bằng `Store.set_run_status` (hook T-2 mở dòng thật), gọi route thật bằng dev token; engine là fake ghi lại `start_workflow`:
list theo 6 người xem (admin/lead/auditor/Monitor/người lạ/lead tenant khác) × `can_act`; chỉ dòng `open`; Monitor khác ⇒ rỗng; domain trống ⇒ chỉ admin; link khi chưa cấu hình ⇒ `null`; detail (14+5 khoá, `run_error`, `history` sau supersede bằng run con handoff, `can_act=false` cho dòng cũ); 404 cho người không thấy/tenant khác/id lạ; action 404 cho người lạ; 403 auditor (rerun + resolve), không mint gì; rerun mint đúng 1 run qua ledger (origin/source_ref/item_version giống run lỗi, khoá khác, `dispatched_at` set, `start_workflow` đúng id/queue/args), dòng ẩn, audit; bấm 2 lần ⇒ 409, 2 run tổng; hai lời gọi `rerun()` song song ⇒ cùng run, 1 start, 1 người ghi; đích `draft` ⇒ 409 `rerun_refused`/`TargetNotReady`, 0 run mới; không engine ⇒ 503; engine lỗi ⇒ 503, dòng `open`, lần sau cùng run, đúng 1 start; rerun `succeeded` ⇒ `resolved_rerun`; rerun lỗi lại ⇒ dòng mới `open` + dòng cũ `rerun_requested`; resolve ghi người/lúc/note (strip), audit, 409 lần 2 không ghi đè; note `{}`/`""`/`"   "`/501/`null` ⇒ 422, 500 ký tự ⇒ 200.

`test_approval_scan_block_api.py` — `scan_block` có trên phiếu rejected của ticket bị chặn (đúng 4 khoá), `can_release` theo 6 người xem (người lạ/lead tenant khác không thấy phiếu), không có khoá khi phiếu approved / run tay; nhãn đổi sau release; release: chỉ mở chặn (không run mới, `blocked_keys` rỗng, audit 1, `release_note` strip), lần 2 no-op (cùng nội dung, 1 audit, không ghi đè note), admin/lead/người từ chối được, auditor 403 (chặn còn `active`), người lạ 404 / tenant khác 403, id lạ 404, phiếu run tay 404, phiếu approved 409, note 501 ký tự ⇒ 422, note trắng ⇒ 200 + `NULL`.

**Đỏ khi hoàn tác**: ghi ở docstring đầu hai file test.

## Gate (spec T-4) — CHƯA CHẠY, cần chạy

```
bash scripts/test-eks.sh services/tests/test_routes_approval_failed_runs.py services/tests/test_approval_scan_block_api.py services/tests/test_approval_scope.py -o addopts=''
ruff check services/api/routes_approval_failed_runs.py services/api/_approval_scan_block.py services/api/routes_approvals.py services/runtime/triggers/failed_run_rerun.py services/tests/test_routes_approval_failed_runs.py services/tests/test_approval_scan_block_api.py
wc -l services/api/routes_approvals.py        # phải ≤ 400 (đo bằng grep: 391)
make contracts-check                           # không đổi contracts/; chạy để đủ gate spec
```
Nên chạy thêm vì T-4 đổi `list_approvals` và include router: `test_approval_filters.py`, `test_approval_run_ended.py`, `test_approval_assigned_sub.py`, `test_approval_preview_files.py`, `test_api_route_prefixes.py`, `test_kb_openapi_route_coverage.py`, `test_error_contract_foundation.py`.

## G3 freshness

Không thêm thư viện. Dùng API đã có trong repo: `temporalio` `client.start_workflow(..., id_reuse_policy=REJECT_DUPLICATE)` + `temporalio.exceptions.WorkflowAlreadyStartedError` (cùng cách `workflows.dispatch_spawned` / `resolution_outbox`), FastAPI `APIRouter`, Pydantic v2 `field_validator`. Không tra được bản mới nhất (shell/PyPI/Context7 bị từ chối) ⇒ **unverified**; bảng Technology verification của spec chưa cập nhật (task không giao).

## Điểm chưa chắc

1. **Chưa chạy gì.** Toàn bộ test + gate chưa có kết quả; có thể cần sửa vặt (tên cột `run_spawns.claimed_at`, hành vi `set_run_status` từ `pending` → `failed`, dev token có `email` từ `SEED_USERS`, `r.json()["reason"]` ở top-level của problem+json — đọc từ `error_handlers.build_problem_dict`, `setdefault` nên khoá phụ không đè khoá chuẩn; vì vậy khoá là `refusal` chứ không phải `code`).
2. **Không đọc được (không chạy được) thật** `assert_target_runnable` trên đích dùng ở test (`WF` của `test_dwf_trigger_ticket_poll`, `steps:[noop]`): suy từ việc poll gọi cùng hàm với `scope` khác. Nếu `assert_run_ready(scope="workflow", inputs=…)` từ chối đích này, test rerun đỏ ở 202 (không phải lỗi sản phẩm).
3. **Rerun cho dòng của run con (handoff)**: mint với `origin='handoff'`, `source_ref` = run cha, `parent_run_id` = cha của run lỗi. Có test cho ticket-root (origin `ticket`), **chưa có test rerun run con** (T-6 E2E nên phủ). Rủi ro: `handoff.latest_hand/live_handoff` sẽ coi run rerun là "hand mới nhất" của item và có thể gộp (reuse) một hand sau vào nó — chưa kiểm.
4. **`GET /approvals/failed-runs` không phân trang, lọc quyền bằng Python** trên mọi dòng `open` của tenant (đúng "ngoài phạm vi: phân trang" của spec). Số dòng `open` bị chặn bởi unique (tenant, ticket, trigger), nhưng một tenant nhiều ticket lỗi sẽ trả hết.
5. **`with_scan_blocks` chạy `ticket_root` (≤ ~8 truy vấn) cho từng run_id khác nhau của các phiếu rejected** trong một lần list; một lần list `status=rejected` nhiều trăm phiếu sẽ chậm. Chưa đo. Nếu cần: một CTE đệ quy, hoặc lưu `ticket` lên dòng chặn rồi join theo `approval_id` (đã có index).
6. **`can_release` trên phiếu của ticket chặn bởi phiếu khác**: nhãn + nút là cấp ticket; "người đã từ chối" tính theo `decided_by` của **phiếu đang xem**, nên người từ chối phiếu A thấy nút ở phiếu A nhưng không ở phiếu B của cùng ticket.
7. `release` route kiểm cổng tenant bằng `_assert_run_tenant` (404 run lạ / 403 khác tenant) rồi `scope_decided`; với người lạ cùng tenant ra 404, với tenant khác ra 403 (khác nhau có chủ ý, theo cổng sẵn có; test ghim cả hai).
8. **Test cũ chạm bởi T-4**: `GET /approvals` giờ có thể thêm khoá `scan_block` vào phiếu rejected; test nào so sánh dict phiếu đúng từng khoá (nếu có) sẽ lệch. Chưa tìm thấy; cần chạy `test_approval_filters.py` để biết.
9. Spec §Changelog đầu trang vẫn ghi "CHỜ APPROVE" (như handoff T-1) — không sửa (ngoài phạm vi); tôi chỉ thêm 1 dòng changelog cho việc sửa chữ nguồn Monitor.
10. Sửa chữ spec vượt D-4/B-7 hai chỗ: **OQ-1 "Kết luận"** và **câu SQL trong hàng T-2** (cùng khẳng định `run_steps.skill_id`/`inputs_json` là nguồn). Để tránh spec tự mâu thuẫn; nếu B chỉ muốn D-4/B-7 thì hoàn lại hai chỗ đó.
