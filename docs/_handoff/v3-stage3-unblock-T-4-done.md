# v3-stage3-unblock — T-4 (O-3) done

> Plan: `docs/specs/v3-stage3-unblock.html` (B duyệt 2026-10-18 18:02, câu 3 = A) · Stage 1 · 1 agent
> Việc: **một động từ gán nhân viên số phụ trách, dùng chung** — `/teach/*/activate` và `/workflows/{id}` cùng một writer.
> KHÔNG commit, KHÔNG push, KHÔNG deploy (theo yêu cầu). Index sạch: `git diff --cached` rỗng.

---

## 1. Files changed (đúng 5 file được phép — không có file nào khác)

| File | Δ | LOC sau | Vai trò |
|---|---|---|---|
| `services/api/_workflow_owner.py` | **MỚI** | 212 | Chủ duy nhất của luật gán chủ (budget 500 ✓) |
| `services/api/routes_teach.py` | +17 / −85 | **141** (từ 217) | Gọi module dùng chung, bỏ 3 bản copy |
| `services/api/routes_workflows.py` | +15 / −14 | **584** (net **−0**, ceiling 584 ✓) | `worker_id` tuỳ chọn trên route sẵn có |
| `services/tests/test_workflow_owner_assign.py` | **MỚI** | 359 | 16 test (budget test 800 ✓) |
| `services/tests/_workflow_owner_support.py` | +13 / −8 | 79 | Sửa docstring đã thành SAI (xem §5) |

`git status --porcelain` cho 5 file này = đúng `M M M ?? ??`; `contracts/` **không** bị chạm (T-3 sở hữu — xem §IR).

## 2. Hợp đồng / shape

### Động từ dùng chung — `services/api/_workflow_owner.py`

```python
WORKER_FIELD = "worker_id"
OwnerSurface(scope, phase, phase_label[_en], step_name[_en], step_task[_en])   # frozen dataclass
TEACH_SURFACE      # scope="team_creation", phase="activate", "Bước 5 · Kích hoạt"
WORKFLOW_SURFACE   # scope="workflow" (không wizard ⇒ không nhãn bước)

invalid_worker(resource_id, detail, detail_en, resolution, resolution_en, *, surface) -> AppException
require_worker_id(raw, resource_id, *, surface) -> str            # strip; rỗng ⇒ 422
assert_worker_assignable(worker_id, p, resource_id, *, surface)    # tồn tại · thấy được · chưa archived
bind_workflow_owner(workflow_id, worker_id, tenant_id)             # WRITER DUY NHẤT; rowcount != 1 ⇒ raise
assign_workflow_owner(workflow_id, raw, p, tenant_id, *, surface) -> str   # cả ba, một nhịp
```

Tách ba việc vì **hai bề mặt cần chúng ở hai thời điểm khác nhau**: `/teach` phải xác thực TRƯỚC khi kích hoạt (kiểm sau ⇒ để lại bản published vô chủ) rồi mới gắn chủ khi đã có `workflow_id`; `/workflows` đã có `workflow_id` từ đầu nên gọi `assign_workflow_owner` một nhịp. SQL được **move nguyên văn** (vẫn `?`-placeholder, `store._exec` dịch `?`→`%s` tại `services/runtime/store.py:272`), không viết lại.

### `PUT /workflows/{wf_id}` — body

```jsonc
{ "name": "str?", "description": "str?", "definition": {}, "worker_id": "str?" }   // worker_id: min 1, max 64
```

* `worker_id` **tuỳ chọn**; thân chỉ có `worker_id` là ca dùng chính ⇒ cổng "không có trường nào để cập nhật" đổi thành `if not sets and body.worker_id is None` (nếu không, ca chính sẽ 422 — đã ghim bằng test).
* Gán chủ chạy **TRƯỚC** mọi lệnh ghi field khác ⇒ `worker_id` bị từ chối thì request không để lại thay đổi nào.
* Lỗi: `workflow_problem` RFC 9457, `code=VALIDATION_ERROR`, `location.field="worker_id"`, `location.scope="workflow"` — **cùng presenter** với `/teach/*/activate` (đã ghim field-by-field trong test).
* Quyền: không thêm permission mới — vẫn `workflow.edit` + `load_for_write` (chủ + tenant) của route sẵn có.

### ⚠️ Method: route là **PUT**, không phải PATCH

Spec §Design O-3 viết "PATCH /workflows/{id} (route đã có, :424)". Route tại `:424` **thật ra là `@router.put("/{wf_id}")`** (`update_workflow`), và OpenAPI công bố `put:` (`agentos-core.yaml:744`). Đã verify bằng `grep '@router\.' services/api/routes_workflows.py`. Vì yêu cầu là "**không endpoint mới**" (§13.1.6) và "route đã có", tôi mở rộng **PUT** sẵn có — thêm một `PATCH` song song sẽ là đường ghi thứ hai cho cùng tài nguyên. Ghim bằng `test_the_update_route_is_the_only_write_verb_on_the_path` (`{GET, PUT, DELETE}`). **Spec nên sửa chữ "PATCH" → "PUT" ở §Design O-3 + §Tasks T-4.**

## 3. Tests

```
services/tests/test_workflow_owner_assign.py                       16 passed
EXIT GATE (5 file, -n 2)                                          102 passed
services/tests/runtime_proof/{orphan_schedule,lifecycle_e2e}        3 passed, 1 failed (PRE-EXISTING — §6)
```

Exit gate chạy đúng lệnh được giao:

```bash
PW=$(docker inspect agentos-test-pg --format '{{range .Config.Env}}{{println .}}{{end}}' | sed -n 's/^POSTGRES_PASSWORD=//p')
AGENTOPS_TEST_PG_URL=postgresql://agentos:$PW@127.0.0.1:5434/agentos_test .venv/bin/python -m pytest \
  services/tests/test_workflow_owner_assign.py services/tests/test_routes_teach.py \
  services/tests/test_tb_owner_backfill.py services/tests/test_workflow_lifecycle_api.py \
  services/tests/test_phase3_crud.py -q -n 2 -p no:logging
# → 102 passed in 23.99s
```

### Đỏ-khi-gỡ (đã CHẠY, không suy luận)

| Gỡ gì | Kết quả |
|---|---|
| nhánh `if body.worker_id is not None: assign_workflow_owner(...)` | **7 failed** (publish 422 trở lại, 4 ca validate, rename+owner, shape lỗi) |
| `assert_worker_assignable` trong `assign_workflow_owner` | **4 failed** (cross-tenant · unknown · archived · shape lỗi) |
| `and body.worker_id is None` ở cổng "không có trường nào" | **2 failed** (ca worker_id-only, create→assign→publish) |
| thêm file thứ hai có `UPDATE workflows SET worker_id` | **1 failed** — `['_tmp_second_writer.py', '_workflow_owner.py']` (file tạm đã xoá) |
| contract công bố 1 query param không ai đọc (`bogus_param`) | **1 failed** — contract đã restore, `shasum -a 256` giống hệt trước/sau |

### Phủ gì (16 test)

`TestAssignThenPublish` — publish bị chặn khi chưa có chủ (tiền đề: **cổng O-7 không bị nới**) · create→assign→publish ⇒ 200 + `worker_id IS NOT NULL` · body chỉ `worker_id` ⇒ 200 · body rỗng vẫn 422 · gán chủ cùng lúc với đổi tên.
`TestOwnerIsValidated` — **cross-tenant ⇒ 422** + quy trình **vẫn vô chủ** + publish vẫn 422 · unknown ⇒ 422 · archived ⇒ 422 · `""`/`"   "` ⇒ 422 · shape RFC 9457 khớp `/teach` · người lạ (`finance.auditor`) ⇒ 403/404.
`TestOneOwnerVerb` — chỉ **một** chỗ trong `services/api` ghi `workflows.worker_id` (quét nguồn) · hai bề mặt trỏ **cùng** object hàm · mọi body field công bố đều được handler đọc · mọi query param công bố cho `/workflows*` đều được handler đọc · `/workflows/{wf_id}` chỉ có `{GET, PUT, DELETE}`.

## 4. Gate khác

* `wc -l services/api/routes_workflows.py` = **584** = ceiling trong `scripts/.code-health-size-baseline.tsv` (dòng 16: `400  584`). **Không nâng baseline.** Net-zero đạt được bằng: rút 3 helper sang module mới, gộp 2 `from .errors import workflow_problem` cục bộ vào import top-level sẵn có, và gói lại signature + block raise *của chính hàm đang sửa* (không format file ngoài vùng sửa).
* `ruff check` 4 file (+ `_workflow_owner_support.py`): **All checks passed**. (`services/api/config_flags.py` có 10 lỗi ruff **pre-existing**, không thuộc T-4.)
* `bash scripts/lint-guardrails.sh --staged` (stage 5 file rồi `git reset` — **không commit**): **0 BLOCKED**, 1 WARNING = `except Exception` ở `routes_teach.py:120` — đó là `_revert_to_draft`, best-effort có `# noqa: BLE001`, **pre-existing, không bị tôi chạm**.
* `bash scripts/secret-scan.sh --staged`: **CLEAN** (BLOCK=0 WARN=0 INFO=0).

## 5. Autonomous decisions

1. **Mở rộng `PUT`, không thêm `PATCH`** — xem §2. Lý do: "không endpoint mới" + không mở đường ghi thứ hai.
2. **`OwnerSurface` frozen dataclass** thay vì truyền 8 chuỗi rời ở mỗi chỗ gọi: copy lỗi của `/teach` phải giữ nguyên văn ("Bước 5 · Kích hoạt") trong khi `/workflows` không có bước nào. Hai hằng = *toàn bộ* bề mặt có động từ này; thêm bề mặt thứ ba ⇒ thêm hằng, không rải chuỗi.
3. **`_workflow_owner_support.py` GIỮ ghi thẳng DB, chỉ sửa docstring.** Docstring cũ khẳng định *"The `/workflows` lifecycle surface (T-28) has **no** owner verb"* — T-4 làm câu đó SAI ⇒ phải sửa (§13.4). Nhưng **không** chuyển nó sang gọi API: (a) API đòi dòng `workers` tồn tại trước (`workflows.worker_id` là FK) — đó đúng là nửa mà helper này cung cấp; (b) 2/4 caller (`runtime_proof/test_proof_orphan_schedule`, `runtime_proof/test_proof_lifecycle_e2e`) **không có TestClient** (verified: `grep -l TestClient` = 0 hit), chuyển đường sẽ phá chúng. Docstring mới trỏ sang `test_workflow_owner_assign.py` là nơi kiểm động từ thật.
4. **`bind_workflow_owner` vẫn raise `RuntimeError`** khi `rowcount != 1` (giữ nguyên hành vi đã có). Ở `/workflows` nó nổi lên thành 500 — fail-loud, đúng §0 invariant 4; không nuốt. Chỉ xảy ra khi có race xoá quy trình/nhân viên số *giữa* `load_for_write` và lệnh ghi.
5. **Bỏ 2 import không dùng** trong `routes_teach.py`: `tenant_of` (do chính tôi làm thành unused khi rút hàm — bắt buộc sửa) và `BaseModel` (**pre-existing unused trên HEAD**, verified bằng `ruff --stdin-filename` trên `git show HEAD:...`). Sửa luôn vì exit gate yêu cầu ruff sạch trên file tôi đang sửa.
6. **Không thêm audit** cho nhánh gán chủ ở `/workflows`: route `PUT` hiện không ghi audit cho bất kỳ field nào; thêm riêng cho `worker_id` sẽ là hành vi lệch + ngoài §Tasks. Nếu B muốn audit cho động từ này ⇒ Open Question, không tự làm (§13.1.6).

## 6. Pre-existing failures (KHÔNG do T-4 — đã chứng minh, chưa sửa)

| Test | Bằng chứng | Đề nghị |
|---|---|---|
| `runtime_proof/test_proof_lifecycle_e2e.py::test_proof_create_then_run_reaches_succeeded_with_output` | `assert published["status"] == "active"` nhưng nhận `"published"`. Đã `git checkout --` **3 file tracked của tôi về HEAD** rồi chạy lại ⇒ **đỏ y nguyên**; restore lại, `shasum -a 256 -c` = OK cả 3. Chủ đề (publish trả `status`) không nằm trong diff T-4. | ledger P2 `test`/`api` — hợp đồng `publish` trả `published` còn test ghim `active` |
| `test_phase3_crud.py::TestWorkersCRUD::test_create_worker` | Đỏ ở **baseline trước khi tôi sửa dòng nào** (tree chỉ có thay đổi của agent khác; 1 failed / 85 passed, 506s). **Không tái hiện** ở mọi lần chạy sau (102 passed, 24s), kể cả cùng lệnh `-n 2`. Lần đỏ trùng thời điểm máy quá tải (`FATAL: sorry, too many clients already` khi 2 pytest chạy song song). | ledger P3 `test` — flake nghi do cạn connection PG khi chạy song song, không phải logic |

Tôi **không** sửa cả hai (ngoài scope, §10). Orchestrator ghi `docs/techdebt/TECHDEBT.md` — tôi không chạm file đó (không trong FILES TO WRITE).

## 7. Doc-drift còn lại (file ngoài quyền ghi của T-4)

| File | Dòng | Nội dung đã lệch |
|---|---|---|
| `services/tests/test_routes_teach.py` | 11, 13 | Docstring nhắc `_assert_worker_assignable` / `_bind_workflow_owner` — cơ chế **vẫn còn**, chỉ chuyển sang `_workflow_owner.{assert_worker_assignable,bind_workflow_owner}`. 25 test của file **vẫn xanh**. |
| `services/tests/test_workflow_lifecycle_api.py` | ~113–118 | Comment trong `make_workflow` nói *"this surface has no owner verb"* — nay đã có (`PUT /workflows/{id}`). |
| `contracts/openapi/agentos-core.yaml` | `/workflows` GET | Handler đọc 7 query param (`page, page_size, q, domains, created_after, trigger, sort`) mà contract **không công bố cái nào**. Đây là chiều **ngược** với cổng T-4 ("công bố ⇒ phải đọc") nên test mới không bắt; là drift thật, ngoài scope T-4. |

Đề nghị: 2 dòng đầu sửa kèm T-12 (đã chạm 2 file test này) hoặc 1 MR doc riêng; dòng 3 ⇒ ledger P2 `contracts`.

---

## §IR — Delta OpenAPI orchestrator cần áp (T-4 KHÔNG sửa `contracts/`)

Lý do tách: `scripts/contracts/gen.sh` của **T-3** sinh lại toàn bộ `contracts/generated/{rust,ts,python}` ⇒ nếu T-4 cũng sửa `contracts/` thì hai agent trùng file. Theo Autonomous Decision của orchestrator: T-4 ghi delta, orchestrator áp **rồi sinh lại một lần** ở cổng Stage 1.

**File:** `contracts/openapi/agentos-core.yaml` · **Anchor:** `components.schemas.WorkflowUpdate` (hiện ở **dòng 2953–2962**).

### Delta 1 (bắt buộc) — thêm `worker_id` vào schema `WorkflowUpdate`

Hiện tại:

```yaml
    WorkflowUpdate:
      type: object
      description: Every field optional — only what is sent is changed.
      properties:
        name: { type: [string, 'null'], minLength: 1 }
        description: { type: [string, 'null'] }
        definition:
          type: [object, 'null']
          additionalProperties: true
      additionalProperties: true
```

Sau khi áp (chèn `worker_id` **sau** block `definition:`, trước `additionalProperties: true`, thụt **8 space** cho tên property):

```yaml
    WorkflowUpdate:
      type: object
      description: Every field optional — only what is sent is changed.
      properties:
        name: { type: [string, 'null'], minLength: 1 }
        description: { type: [string, 'null'] }
        definition:
          type: [object, 'null']
          additionalProperties: true
        worker_id: { oneOf: [{ $ref: '#/components/schemas/WorkerId' }, { type: 'null' }] }
      additionalProperties: true
```

* Dùng đúng idiom nullable-worker_id đã có trong chính file này (`Run.worker_id` dòng **2309**, và dòng **2350**) — không mint shape mới.
* `WorkerId` = `^wk_[0-9a-f]{8,32}$` (dòng **1923–1926**); khớp id thật do `roster_store.new_worker_id()` sinh (`wk_` + 12 hex, `roster_store.py:81-83`).
* **Lưu ý parity có chủ ý:** model pydantic chỉ ép `min_length=1, max_length=64` (**không** ép pattern `wk_`), nên một id sai khuôn bị 422 từ *động từ gán chủ* ("không tìm thấy nhân viên số") chứ không từ schema — **cùng status, cùng `location.field`**, nên không có lời nói dối về kết quả với client. Nếu orchestrator muốn parity byte-đúng với handler thì thay bằng:
  `worker_id: { type: [string, 'null'], minLength: 1, maxLength: 64 }` — test hợp đồng của T-4 xanh với **cả hai** (nó so tên field, không so constraint).

### Delta 2 (nên có) — nói rõ động từ trong `description` của `put:`

**Anchor:** `paths./workflows/{wf_id}.put.description` (dòng **747–751**). Thêm đoạn vào cuối description đang có:

```yaml
    put:
      operationId: update_workflow
      summary: Edit a draft you own.
      description: |
        Requires `workflow.edit` AND ownership. The definition of a published or
        actively scheduled process cannot be mutated in place — publish a new
        version instead, so a shift that pinned the old one keeps running it.

        `worker_id` assigns the digital employee that OWNS the process
        (`workflows.worker_id`). Publishing refuses an unowned process (O-7), so
        this is how a process created through `POST /workflows` becomes
        publishable — the same verb `POST /teach/{session_id}/activate` uses. An
        unknown, archived or cross-tenant worker is a 422 `VALIDATION_ERROR` with
        `location.field = worker_id`, and nothing is written.
```

`responses` **không đổi**: `422` đã được công bố cho operation này (dòng ~770).

### Sau khi áp

```bash
bash scripts/contracts/gen.sh                       # T-3 regen rust/ts/python
PW=$(docker inspect agentos-test-pg --format '{{range .Config.Env}}{{println .}}{{end}}' | sed -n 's/^POSTGRES_PASSWORD=//p')
AGENTOPS_TEST_PG_URL=postgresql://agentos:$PW@127.0.0.1:5434/agentos_test \
  .venv/bin/python -m pytest services/tests/test_workflow_owner_assign.py -q -p no:logging
# cổng hợp đồng (body + query) phải vẫn 16 passed
```

## 8. Chưa làm (ngoài scope T-4, cần cho O-3 "Must")

* **E2E API qua ingress** (`https://agentos.test:8443`): `POST /workflows` → gán chủ → `POST /{id}/publish` ⇒ 200 + `worker_id IS NOT NULL`, và `workflows.worker_id IS NULL = 0` cho published. T-4 chứng minh qua router production + PG thật, **chưa** qua ingress/Keycloak thật (cần `deploy-fast.sh` — tôi bị cấm deploy). Đây là cổng Stage cuối của spec.
* **FE**: chưa có bề mặt người dùng nào gọi `worker_id` trên `PUT /workflows/{id}` (ngoài scope; wizard "Dạy việc" = T-4 của roadmap FE khác, không phải T-4 này).
