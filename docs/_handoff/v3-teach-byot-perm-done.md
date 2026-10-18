# v3-teach-byot — agent `perm` (O-3 + O-4) — handoff

> Spec: `docs/specs/v3-teach-byot.html` O-3 (nhân viên số có người được giao) + O-4 (duyệt theo người được giao)
> Nhánh `feat/v3-golden2-leave-cowork` · KHÔNG commit, KHÔNG push · Stage 1, agent `perm`
> Trạng thái: **đang chạy** — mục nào chưa có dấu ✅ là chưa xong.

## 1. Vị trí trong harness (rules §0)

| Component | Chạm gì |
|---|---|
| **5 · Governance** | `worker_members` + hàm quyền chạy dùng chung `may_run` / `may_decide` — một lớp policy, mọi cửa gọi vào |
| **3 · Validation** | mỗi cửa fail-loud bằng `workflow_problem("PERMISSION_DENIED")` / 403, không silent-allow |
| **6 · AgentOps** | mỗi lần cấp/thu quyền ghi `store.audit` |

Fix ở **tầng generic**: một hàm `may_run(conn_or_store, principal, workflow_row)`; mọi cửa (POST /runs, chat confirm, nhãn ý định, lịch chạy) gọi **cùng** hàm đó. Không `if` per-case ở từng route.

## 2. Files

### FILES TO WRITE (của agent `perm`)
| File | Trạng thái |
|---|---|
| `services/runtime/migrations/worker_members.py` | ✅ bảng `worker_members`, idempotent |
| `services/runtime/workers/membership.py` | ✅ `may_run`, `may_decide`, `approvers_for`, `assignment_predicate` |
| `services/api/routes_worker_members.py` | ✅ GET/POST/DELETE `/workers/{worker_id}/members` |
| `services/api/_run_start_service.py` | ✅ `assert_may_run` + `resolve_workflow_for_run(..., principal=…)` |
| `services/api/routes_approvals.py` | ✅ duyệt theo người được giao (decide + list) |
| `services/runtime/intent/dispatch.py` | ✅ cửa chat-confirm trong `start_run` |
| `services/runtime/intent/context.py` | ✅ lọc nhãn ứng viên `workflow:*` |
| `services/tests/test_tb_perm_*.py` | ✅ 5 file, đỏ-khi-gỡ từng cửa |

### File KHÔNG thuộc agent này ⇒ INTEGRATION REQUEST (§5 dưới)
`services/runtime/migrations/__init__.py` · `services/api/_app_bootstrap.py` · `services/api/routes_runs.py` · `services/runtime/workflow.py`

## 3. Luật quyền chạy (một chỗ duy nhất)

`services/runtime/workers/membership.py`

```
may_run(conn_or_store, principal, workflow_row) -> Decision
  = runs.trigger  ∧  ( thành viên của worker chủ
                     ∨ thuộc org_unit được giao
                     ∨ (workflow.visibility='tenant' ∧ worker chủ visibility ∈ {tenant,ho}) )
```

**Giữ hành vi cũ (không phá dữ liệu hiện có) — ghi rõ:**

| Trường hợp | Kết quả | `Decision.via` |
|---|---|---|
| `workflows.worker_id IS NULL` (quy trình chưa có chủ) | chỉ cần `runs.trigger` | `legacy_no_worker` |
| worker chủ **không có** bản ghi `worker_members` nào còn hiệu lực | chỉ cần `runs.trigger` | `legacy_no_roster` |
| `principal.is_admin` (`platform.admin`) | bypass toàn bộ | `admin` |
| có roster + người gọi là thành viên (`member_kind='user'`) | cho chạy | `member_user` |
| có roster + người gọi thuộc org_unit được giao (hoặc đơn vị con của nó) | cho chạy | `member_org_unit` |
| workflow `visibility='tenant'` + worker chủ `visibility ∈ (tenant,ho)` | cho chạy | `tenant_visibility` |
| còn lại | **403** | `not_assigned` |

Lý do giữ hành vi cũ: v3 vừa ETL từ v2, mọi `workflows.worker_id` cũ có thể NULL và chưa ai có `worker_members`. Nếu fail-closed ngay thì **mọi** quy trình hiện có hoá 403 (hồi quy toàn hệ). Khi TB-5 gán chủ + màn thành viên (agent `teach-fe`) có dữ liệu, các nhánh legacy tự tắt vì roster đã tồn tại. → fail-closed **theo dữ liệu**, không theo flag.

`org_unit` của người gọi suy ra từ: `principal.departments` (mã SSO) đối chiếu `org_units.slug / hrm_code / id`, cộng `org_units.head_sub = principal.username`, cộng **toàn bộ tổ tiên** (giao cho khối ⇒ mọi đơn vị con trong khối được). Một đệ quy đi LÊN theo `parent_id`, cùng một hàm cho mọi cửa.

## 4. Hợp đồng API cho FE (chính xác — dùng để viết `WorkerMembers*.tsx`)

Base: ingress strip `/api` ⇒ ngoài là `https://agentos.test:8443/api/workers/{worker_id}/members`.
Nhãn hiển thị tiếng Việt, định danh trên URL tiếng Anh kebab-case (rules §13.1).

### GET `/workers/{worker_id}/members`
Quyền: `workers.read`. Chỉ thấy worker trong phạm vi đọc của mình (404 nếu không thấy).

```jsonc
// 200
{
  "worker_id": "wk_1a2b",
  "members": [
    {
      "id": "wm_9f3c21d4",
      "worker_id": "wk_1a2b",
      "member_kind": "user",          // "user" | "org_unit"
      "member_ref": "finance.lead",   // user: sub/username · org_unit: org_units.id hoặc slug
      "member_label": "finance.lead", // nhãn hiển thị (tên đơn vị nếu org_unit, else member_ref)
      "role": "user",                 // "owner" | "user" | "approver"
      "granted_by": "finance.lead",
      "granted_at": "2026-10-17T11:24:05.123456+00:00",
      "revoked_at": null
    }
  ],
  "count": 1,
  "has_roster": true,     // false ⇒ worker CHƯA được giao cho ai ⇒ quy trình của nó giữ hành vi cũ
  "can_manage": true      // người đang xem có được sửa danh sách này không (ẩn nút nếu false)
}
```

`?include_revoked=true` ⇒ thêm cả dòng đã thu hồi (`revoked_at != null`), để xem lịch sử.

### POST `/workers/{worker_id}/members`
Quyền: `workers.write` **+** là owner (`workers.owner_sub` / `manager_sub` / dòng `role='owner'`) **hoặc** `workers.admin`.

```jsonc
// request — additionalProperties: false
{ "member_kind": "user", "member_ref": "finance.lead", "role": "user" }
```
```jsonc
// 201 — dòng vừa tạo (shape y như phần tử "members" ở trên)
{ "id": "wm_…", "worker_id": "wk_1a2b", "member_kind": "user", "member_ref": "finance.lead",
  "member_label": "finance.lead", "role": "user", "granted_by": "…", "granted_at": "…", "revoked_at": null }
```
Idempotent: POST lại đúng (kind, ref, role) đang hiệu lực ⇒ **200** + chính dòng cũ (không tạo trùng).

### DELETE `/workers/{worker_id}/members/{member_id}`
Quyền: như POST. **Soft-delete** — set `revoked_at = NOW()`, không xoá dòng.

```jsonc
// 200
{ "id": "wm_…", "worker_id": "wk_1a2b", "revoked": true, "revoked_at": "2026-10-17T11:40:00+00:00" }
```
Gọi lại trên dòng đã thu hồi ⇒ 200, `revoked_at` giữ nguyên giá trị cũ (idempotent).

### Lỗi (RFC 9457 `application/problem+json`, mã đã có trong `error_registry`)
| HTTP | code | khi nào |
|---|---|---|
| 404 | `WORKER_NOT_FOUND` | worker không tồn tại / ngoài phạm vi đọc |
| 403 | `WORKER_FORBIDDEN` | không phải owner và không có `workers.admin` |
| 422 | `WORKER_INVALID` | `member_kind` / `role` sai vocab, `member_ref` rỗng, `member_id` không thuộc worker |

### Cửa bị siết (FE cần biết để hiện thông báo)
| Cửa | Hành vi mới |
|---|---|
| `POST /runs` | 403 `PERMISSION_DENIED`, `extensions.reason = "worker_not_assigned"`, `extensions.worker_id` |
| chat confirm (`POST /chat`) | `DispatchError` ⇒ 503 `DEPENDENCY_UNAVAILABLE` *(xem IR-4: nên map 403)* |
| nhãn ý định | `workflow:<id>` của worker mình không được giao **không xuất hiện** trong `allowed_labels` ⇒ Cowork không gợi ý |
| `GET /approvals` | phiếu của run thuộc worker **có** người duyệt được giao ⇒ chỉ người đó (hoặc admin) thấy |
| `POST /approvals/{id}/decide` | người quyết định không phải approver được giao ⇒ 403 `PERMISSION_DENIED`, `reason = "approver_not_assigned"` (role chung KHÔNG đủ); luật tự duyệt 403 `APPROVAL_SELF_DECISION` giữ nguyên |

## 5. INTEGRATION REQUEST (orchestrator áp — đoạn code chính xác)

### IR-1 · `services/runtime/migrations/__init__.py` — đăng ký migration
Thêm import cạnh các import migration cùng wave (sau `from .mcp_hub import …`):
```python
from .worker_members import apply_postgres as _apply_worker_members_postgres
```
Trong `_apply_all`, đặt **sau** bước `_apply_mcp_hub_postgres` (cần `workers` + `org_units` đã có từ `agentos_core`):
```python
    apply_once(conn, "worker_members", _apply_worker_members_postgres)
```
*(dùng đúng khuôn các dòng kế bên; nếu khối đó gọi trực tiếp thì gọi `_apply_worker_members_postgres(conn)`.)*
Thêm vào `REQUIRED_TABLES`: `"worker_members",`

### IR-2 · `services/api/_app_bootstrap.py` — include router
Cạnh các `include_router` của workforce:
```python
from .routes_worker_members import router as worker_members_router
...
app.include_router(worker_members_router)
```

### IR-3 · `services/api/routes_runs.py` — **P0, cửa POST /runs chưa đóng tới khi áp**
Trong `start_run`, đổi đúng 1 dòng (thêm `principal=p`):
```python
    wf_data = start_service.resolve_workflow_for_run(store, req.workflow_id, _tid, principal=p)
```
Khuôn đã có sẵn ngay dưới đó (`assert_raw_dataset_access(p, _defn)` cũng nhận `p`). Không áp ⇒ `assert_may_run` tồn tại nhưng không ai gọi ⇒ POST /runs vẫn mở. Verify sau khi áp:
```bash
.venv/bin/python -m pytest services/tests/test_tb_perm_runs_door.py -q
```

### IR-4 · `services/api/_chat_dispatch.py` (nhỏ, tuỳ chọn) — map 403 cho chat confirm
`start_run` đã raise `PermissionError` khi không được giao (fail-loud). Hiện `_chat_dispatch` chỉ bắt `DispatchError` ⇒ `PermissionError` thoát ra thành 500. Thêm:
```python
    except PermissionError as exc:
        detail = "Việc này thuộc nhân viên số anh chị chưa được giao."
        raise workflow_problem(
            "PERMISSION_DENIED", detail=detail, detail_en=str(exc),
            scope="chat_gateway", phase="chat",
            extensions={"reason": "worker_not_assigned"}) from exc
```
*(đặt TRƯỚC `except DispatchError`.)* Không áp ⇒ vẫn bị chặn (an toàn), chỉ là HTTP 500 thay vì 403.

### IR-5 · `services/runtime/workflow.py` — lịch chạy dùng `created_by`
`create_scheduled_run` đã `SELECT tenant_id, definition_json, created_by, owner_role FROM workflows WHERE id=%s`. Sau khối `if row is not None:` (sau gate `datasets.raw_read`), thêm:
```python
        from services.runtime.workers.membership import may_run_as_subject

        decision = may_run_as_subject(
            store, subject_sub=str(rd.get("created_by") or ""),
            subject_roles=(str(rd.get("owner_role") or ""),),
            workflow_id=workflow_def_id)
        if not decision.allowed:
            raise ApplicationError(
                f"scheduled workflow {workflow_def_id}: {decision.reason}",
                type="WorkerNotAssigned", non_retryable=True)
```
Lịch chạy không có HTTP principal nên dùng **người đặt lịch** (`workflows.created_by` + `owner_role`) làm chủ thể — đúng O-5 ("lịch chạy dùng quyền người đặt lịch"). `may_run_as_subject` là wrapper cùng luật, không phải đường thứ hai. `created_by` rỗng (lịch legacy) ⇒ `Decision(allowed=True, via="legacy_no_subject")` để không chặn lịch đang chạy.

## 6. Exit gate

```bash
export AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test
export AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL
.venv/bin/python -m pytest services/tests/test_tb_perm_membership.py \
  services/tests/test_tb_perm_runs_door.py services/tests/test_tb_perm_intent_door.py \
  services/tests/test_tb_perm_approvals.py services/tests/test_tb_perm_members_api.py -n 2
# hồi quy
.venv/bin/python -m pytest services/tests/test_intent_events.py \
  services/tests/test_approvals_separation_of_duties.py \
  services/tests/test_run_start_not_runnable.py services/tests/test_run_start_binding.py \
  services/tests/test_intent_gateway.py services/tests/test_rbac_matrix.py -n 2
```

Kết quả: xem §8.

## 7. Số đo / Context7

- Không thêm dependency ⇒ không có mục Context7 mới. Mọi API dùng là nội bộ repo, đã grep xác nhận tồn tại: `roster_store.may_write`, `authz_evaluator.authorize`, `errors.workflow_problem`, `error_registry` (`WORKER_NOT_FOUND` / `WORKER_FORBIDDEN` / `WORKER_INVALID` / `PERMISSION_DENIED`), `store.audit`, `store._conn/_fetchone/_fetchall/_exec`.
- LOC: mọi file mới ≤ budget (route 400 / khác 500).

## 8. Kết quả chạy

*(cập nhật khi chạy xong — xem cuối file)*
