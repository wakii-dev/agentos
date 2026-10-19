# v3 · Chặng 1 · Wave 1 — agent `lifecycle` (T-28 · T-29) — **XONG**

> Repo `/Users/koi/Documents/workspaces/agentos` · remote `…/aix-bo/agentos.git` (đã verify) · HEAD `35e4362` · branch `main`
> Spec `docs/specs/v3-digital-workforce.html` (B duyệt) · brief `docs/_handoff/v3-chang1-wave1-brief.md`
> Luật: `.kiro/steering/rules.md` §0 §3 §5 §6 §13 · **KHÔNG commit, KHÔNG push** (đã tuân)

## Trạng thái

| Bước | Trạng thái |
|---|---|
| 0 · Đọc nền (§13.1) | ✅ (bảng §0 + §0b) |
| 1 · T-28 `require_permission` + route vòng đời | ✅ **15/15 route `/workflows` có gate** (§2) |
| 2 · T-29 issues + human task + deep-link + golden + thông báo | ✅ (§3) |
| 3 · Test PG | ✅ **134 test của tôi xanh**; 64 test có sẵn của `routes_workflows` xanh (§4) |
| 4 · Exit gate | ✅ (§5) — grep 0 ungated · budget · legacy_name_gate exit 0 · RED-khi-gỡ 28 |

---

## 0 · Sự thật nền đã verify (§13.1 — grep/đọc, không giả định)

| Thứ | Verify bằng | Kết luận |
|---|---|---|
| Bảng `issues` | `migrations/_core_ddl_lifecycle.py:221-248` | **ĐÃ CÓ** — 0 DDL mới. Cột: `id·tenant_id·reporter_sub·kind·workflow_id·workflow_version_id·skill_id·skill_version_id·run_id·step_id·description·expected·evidence_refs·status·assignee_sub·human_task_id·fixed_in_version_id·created_at·updated_at` |
| `issues` ĐÃ được áp | `migrations/agentos_core.py:61,84` (`*ISSUES`) | nằm trong registry migration duy nhất ⇒ **không cần IR DDL** |
| Vocab `issues` | `migrations/_status_vocab.py:125` | `kind ∈ wrong_output·wrong_skill·outdated·other` · `status ∈ open·triaged·fixing·fixed·rejected·closed` |
| Bảng `upgrade_proposals` | `_core_ddl_lifecycle.py:251` | ĐÃ CÓ (`target_kind·target_id·dep_kind·dep_id·from_version·to_version·status`) |
| `workflow_versions` + trigger immutable | `_core_ddl_lifecycle.py:88-146` | ĐÃ CÓ (`definition_hash·gate_signature·changelog·skill_refs`, UNIQUE `(workflow_id,version)`, `trg_workflow_versions_immutable`) |
| **T-28 lỗ hổng gốc** | `routes_workflows.py` (583 LOC) | **0/8 route có `require_permission`** — tất cả chỉ `Depends(current_principal)` ⇒ mọi role đã đăng nhập (kể cả `finance.auditor` chỉ-đọc) tạo/sửa/publish/xoá được quy trình |
| `workflows.manage` đã tồn tại | `permissions.py:216` | dùng ở `routes_workflows_schedule.py:185,437,628` + `routes_v2_setup.py:272,284` ⇒ **route chính thì không** |
| `require_permission` | `auth.py:450` | canonical; key phải có trong `PERMISSIONS` lúc import nếu không **ValueError sập boot** |
| `archive_workflow` | `services/api/_workflow_lifecycle.py:38` | canonical soft-delete (đã có) — tái dùng, không viết đường thứ hai |
| Module T-26 | `services/runtime/workflow_versions/__init__.py` | `publish_version · resolve_pin · latest · next_version · definition_hash · assert_gate …` — dùng của họ |

## 0b · Sự thật nền verify THÊM trong phiên resume (2026-10-16)

| Thứ | Verify bằng | Kết luận |
|---|---|---|
| `workflows.status` vocab v3 | `_status_vocab.py:100-106` | `draft·tested·published·deprecated·archived` + `visibility ∈ personal·department·tenant·ho`. ⇒ **IR-3/IR-4 của bản viết-nhầm-tên-v2 KHÔNG còn áp dụng** (constraint `workflows_status_check` sai tên, alias `active`): agent `schema` đã làm đúng ngay từ `CREATE TABLE`. `'active'` KHÔNG hợp lệ ở v3. |
| Cột lineage trên `workflows` | `_core_ddl_lifecycle.py:34-59` | ĐÃ CÓ `owner_sub·visibility·current_version_id·replaced_by·forked_from_version·based_on·worker_id·org_unit_id`. **KHÔNG có `deprecation_reason`** ⇒ lý do deprecate ghi `audit_events.payload_json` (không mint cột, không IR DDL). |
| Contract `/issues` ĐÃ có | `contracts/openapi/agentos-core.yaml:710-800,1448-1520` | `GET/POST /issues`, `GET/PATCH /issues/{issue_id}`; schema `Issue·IssueCreate·IssuePatch·IssuePage·IssueKind·IssueStatus·EvidenceRef·PageMeta` — **tất cả `additionalProperties:false`** ⇒ khớp field-by-field, không tự nghĩ shape. |
| Contract KHÔNG có `/workflows/*` | cùng file, `grep '^  /'` → `/catalog /workers /skills /runs /devices /issues` | ⇒ route vòng đời quy trình là **IR-L4** (ghi §6), không đoán vào file contract. |
| Paging canonical | `runtime/workers/roster_store.py:88-226` | `encode/decode_cursor` base64 `(created_at,id)` + `(rows, next_cursor, has_more)` ⇒ tái dùng khuôn cho `/issues`. |
| Audit canonical | `runtime/store.py:817` | `store.audit(event_type=, payload=, run_id=, actor=, tenant_id=)` — đúng 1 đường; `skills/lifecycle.py:112…310` là ví dụ cùng loại. |
| Human task catalog | `runtime/human_inbox.py:17` | `TASK_TYPES = ("otp_input","captcha_solve","manual_data_entry","confirmation")` — **chưa có `"issue"`** ⇒ IR-L3. `human_tasks.task_type` TEXT **không CHECK**, `skill_id` **NOT NULL** (`migrations/human_tasks.py:31`). |
| **`human_inbox.create_task` HỎNG ở v3** | `human_inbox.py:43-47` (INSERT thiếu `skill_id`) + reproduce trên worktree HEAD | `NotNullViolation: null value in column "skill_id"` — **mọi** lời gọi, kể cả đường OTP/manual-entry của `replay_engine.py:452`. **P1 có sẵn**, không phải do tôi (§7). |
| Khuôn gate quyền cùng wave | `services/api/_skills_access.py:40` `require_skill_permission` | **tiền lệ trong wave này**: declare quyền ở `_skill_permissions.py`, gate qua `require_*_permission` (delegate `require_permission` khi key đã vào registry; chưa thì enforce ĐÚNG code-default) ⇒ `require_lifecycle_permission` đi theo khuôn, **không mở đường thứ hai**. |
| Budget `routes_workflows.py` | `scripts/.code-health-size-baseline.tsv:17` | `400 / ceiling 584`, file đang **583** ⇒ còn 1 dòng. Ratchet §6.2 = giữ-hoặc-giảm ⇒ kế hoạch dời 3 handler vòng đời ra module mới. |
| Mount router không sửa `app.py` | `routes_workflows.py` (re-export schedule) + `app.py:420-421` | `routes_workflows.router` ĐÃ `include_router` ⇒ sub-router vòng đời `include_router` **vào chính router đó** ⇒ **0 dòng `app.py`** cho `/workflows`. `/issues` là router mới ⇒ IR-L2 (1 dòng). |
| Test gọi handler TRỰC TIẾP | `test_delete_workflow_unschedule.py:77`, `runtime_proof/test_proof_orphan_schedule.py:71` | `rw.delete_workflow(...)`, `from …routes_workflows import create_workflow, publish_workflow, delete_workflow` ⇒ **phải re-export** symbol sau khi dời (đã làm; 2 file đó xanh). |
| `PUT /workflows/{id}` chặn sửa definition khi đã publish | `_dataset_read_access.py:66-77` | `assert_workflow_definition_mutable` → 409 "tạo/sao chép bản nháp rồi publish bản mới" ⇒ đường sinh definition thứ 2 cho cùng id là wizard/activate, **không phải PUT** (ảnh hưởng cách viết test versions/diff/restore). |
| IR của agent `pin` nhắm file của tôi | `v3-chang1-w1-pin-done.md` §5 IR-1 | `routes_workflows.py:529` còn `INSERT INTO workflow_versions … '1.0.0'` cứng ⇒ publish lần 2 không tăng số. **Tôi đã áp** (file của tôi): thay bằng `workflow_versions.publish_version`. |
| PG test | `docker ps` + psycopg | container `agentos-test-pg` `127.0.0.1:5434` sống; DB `agentos_test` **đã bị xoá** ⇒ `CREATE DATABASE agentos_test` lại (harness tự tạo template/clone). |

---

## 1 · Files changed

**Tracked đã sửa — CHỈ 1 file (nằm trong FILES TO WRITE):**

| File | LOC / ceiling | Thay đổi |
|---|---|---|
| `services/api/routes_workflows.py` | **583 / 584** ✅ (`git diff` 82+/82− ⇒ **net 0**, không phình) | 5 route còn lại được gate (`workflow.read/create/edit/publish`); `create` stamp `owner_sub`+`visibility`; `publish` đi qua `publish_version` + gate `workflow.publish_wide` khi scope ≥ department + audit; 3 handler vòng đời (`clone`/`versions`/`delete`) **dời** sang module mới rồi **re-export**; `include_router(_lifecycle_router)` |

**Mới (untracked) — tất cả dưới budget:**

| File | LOC / budget | Vai trò (thành phần harness) |
|---|---|---|
| `services/api/_lifecycle_permissions.py` | 209 / 500 | **Governance** — catalog 13 quyền `workflow.*` / `issue.*` (data, KHÔNG mutate registry lúc import) + `require_lifecycle_permission` / `has_lifecycle_permission` |
| `services/api/_workflows_lifecycle_state.py` | 496 / 500 | **Validation** — state machine `draft→tested→published→deprecated→archived` + unarchive; ownership; grace 30 ngày đọc từ audit; `diff_definitions` thuần |
| `services/api/_workflows_lifecycle_routes.py` | 439 / 500 | **Orchestration** — 10 route vòng đời, mount vào `routes_workflows.router` |
| `services/api/routes_issues.py` | 288 / 400 | **Orchestration** — 7 route `/issues` |
| `services/runtime/issues/__init__.py` | 124 / 500 | vocab mirror từ DB CHECK + 4 exception typed + `TRANSITIONS` DAG + metric seam |
| `services/runtime/issues/store.py` | 474 / 500 | **Context** — create/read/list(keyset)/patch; scope reporter∨assignee∨owner∨admin; serialize ĐÚNG contract `Issue` |
| `services/runtime/issues/notify.py` | 190 / 500 | **Governance** — `open_owner_task` (human task catalog "issue") + `notify_reporter` (đóng vòng, audit durable) + `reporter_notifications` |
| `services/runtime/issues/wizard.py` | 162 / 500 | **Context** — deep-link đúng bước wizard + evidence (chỉ pointer) |
| `services/runtime/issues/golden.py` | 181 / 500 | **Validation** — issue → regression case; `regression_suite` (golden cũ + case mới); `unresolved_summary` verdict |

**Test mới:** `test_workflow_lifecycle_api.py` (519 LOC, **39 test**) · `test_workflow_lifecycle_state.py` (175, **23**) · `test_issues_store.py` (387, **39**) · `test_issues_api.py` (381, **33**) → **134 test**

**KHÔNG chạm:** `app.py` · `permissions.py` · `contracts/**` · `migrations/**` · `human_inbox.py` · `services/ui-v2/**` · `docs/architecture/**` · `_workflow_lifecycle.py` (chỉ GỌI) · test của agent khác.

---

## 2 · T-28 — API shape (verify bằng chính route table của FastAPI, `UNGATED: []`)

| Method | Path | Quyền | File |
|---|---|---|---|
| GET | `/workflows` | `workflow.read` | `routes_workflows.py` |
| GET | `/workflows/{wf_id}` | `workflow.read` | `routes_workflows.py` |
| POST | `/workflows` | `workflow.create` | `routes_workflows.py` |
| PUT | `/workflows/{wf_id}` | `workflow.edit` | `routes_workflows.py` |
| POST | `/workflows/{wf_id}/publish` | `workflow.publish` (+ `workflow.publish_wide` khi `visibility ≥ department`) | `routes_workflows.py` |
| GET | `/workflows/{wf_id}/versions` | `workflow.read` | lifecycle (**dời**) |
| GET | `/workflows/{wf_id}/versions/diff?from=&to=` | `workflow.read` | lifecycle (mới) |
| GET | `/workflows/{wf_id}/versions/{version_ref}` | `workflow.read` | lifecycle (mới) |
| POST | `/workflows/{wf_id}/versions/{version_ref}/restore` | `workflow.edit` | lifecycle (mới) |
| POST | `/workflows/{wf_id}/deprecate` | `workflow.deprecate` | lifecycle (mới) |
| POST | `/workflows/{wf_id}/archive` | `workflow.deprecate` | lifecycle (mới) |
| POST | `/workflows/{wf_id}/unarchive` | `workflow.unarchive` (admin floor) | lifecycle (mới) |
| POST | `/workflows/{wf_id}/transfer` | `workflow.transfer` (+ `workflow.transfer_any` cho quy trình người khác) | lifecycle (mới) |
| POST | `/workflows/{wf_id}/clone` | `workflow.clone` | lifecycle (**dời** + lineage) |
| DELETE | `/workflows/{wf_id}` | `workflow.delete` | lifecycle (**dời**) |

```jsonc
// POST /workflows/{id}/publish   (đổi: +version, version_id nay là bản vN+1 thật)
{ "id": "finance.x", "status": "published", "version_id": "wfv_…", "version": "1.1.0" }

// GET /workflows/{id}/versions/diff?from=wfv_a&to=wfv_b
{ "workflow_id": "finance.x",
  "from": {"version_id": "wfv_a", "version": "1.0.0"},
  "to":   {"version_id": "wfv_b", "version": "1.1.0"},
  "diff": { "steps_added": ["step_3"], "steps_removed": [],
            "steps_changed": [{"step_id": "step_2", "changed_keys": ["params"]}],
            "inputs_added": ["cutoff"], "inputs_removed": [], "identical": false } }

// POST /workflows/{id}/versions/{ref}/restore   body {changelog?}
{ "workflow_id": "finance.x", "status": "published",
  "restored_from": {"version_id": "wfv_a", "version": "1.0.0"},
  "version_id": "wfv_c", "version": "1.2.0", "definition_hash": "<sha256>" }

// POST /workflows/{id}/deprecate   body {reason!, replaced_by?}
{ "workflow_id": "…", "status": "deprecated", "replaced_by": null, "grace_until": "2026-11-15T…" }
// POST /workflows/{id}/archive     body {reason?, force?}   (force: admin-only)
{ "workflow_id": "…", "status": "archived", "already_archived": false,
  "schedules_cancelled": 0, "forced": false }
// POST /workflows/{id}/unarchive   body {reason!}            (admin-only)
{ "workflow_id": "…", "status": "published" }   // "draft" nếu chưa từng publish
// POST /workflows/{id}/transfer    body {new_owner_sub!, reason?}
{ "workflow_id": "…", "owner_sub": "finance.approver", "previous_owner_sub": "finance.lead" }
// POST /workflows/{id}/clone       body {name?}              (+2 field lineage MỚI)
{ "id": "finance.y", "name": "…", "based_on": "finance.x",
  "forked_from_version": "1.0.0", "owner_sub": "finance.lead" }
```

**Audit đủ (`audit_events.event_type`, tenant-scoped, `payload_json.workflow_id`):**
`workflow.published` · `workflow.version_restored` · `workflow.deprecated` · `workflow.archived` ·
`workflow.unarchived` · `workflow.transferred` · `workflow.cloned` · `workflow.deleted`.

**Quyết định kiến trúc (Autonomous Decisions):**
1. Router vòng đời `include_router` vào **chính** `routes_workflows.router` ⇒ **0 dòng `app.py`**; 3 handler dời đi được **re-export** nên `rw.delete_workflow(...)` / `from …routes_workflows import clone_workflow` của test cũ vẫn chạy.
2. `publish` qua `publish_version` (**đóng IR-1 của `pin`**): hết hardcode `'1.0.0'`, publish lần 2 ra **1.1.0**, ghi `current_version_id` + `definition_hash` + audit. `require_gate=False` tới khi agent `trial` cấp được chữ ký (pin IR-6).
3. `restore` **không UPDATE** hàng version cũ (trigger `trg_workflow_versions_immutable` cấm, và run đã ghim v1 phải chạy đúng v1) ⇒ restore = **publish bản mới có definition = bản cũ** + audit.
4. `create_workflow` stamp `owner_sub` + `visibility='personal'`. Hàng cũ `owner_sub=''` fallback `created_by`; **cả hai rỗng ⇒ chỉ admin** (fail-closed CÓ đường thoát: `POST /transfer`).
5. `DELETE /workflows/{id}` **giữ hành vi cũ** (archive ngay, KHÔNG áp grace 30 ngày) vì UI đang gọi để xoá bản nháp; grace + chặn tham chiếu nằm ở `POST /archive`. Ownership thì **nay có** (trước không).
6. `deprecate` với `replaced_by` lạ ⇒ **422 nêu field** (không 404 — quy trình đang deprecate CÓ tồn tại).

---

## 3 · T-29 — API shape (`/issues`, khớp contract field-by-field)

| Method | Path | Quyền | Trong contract? |
|---|---|---|---|
| GET | `/issues` | `issue.report` | ✅ `list_issues` → `IssuePage` |
| POST | `/issues` | `issue.report` | ✅ `create_issue` → `Issue` (201) |
| GET | `/issues/{issue_id}` | `issue.report` | ✅ `get_issue` → `Issue` |
| PATCH | `/issues/{issue_id}` | `issue.triage` | ✅ `update_issue` → `Issue` |
| GET | `/issues/{issue_id}/open-in-wizard` | `issue.triage` | ❌ → **IR-L4** |
| GET | `/issues/{issue_id}/timeline` | `issue.report` | ❌ → **IR-L4** |
| GET | `/issues/regressions?workflow_id=` | `workflow.read` | ❌ → **IR-L4** |

```jsonc
// POST /issues  (IssueCreate, additionalProperties:false)
{ "kind": "wrong_output", "description": "Số khớp chỉ 7/10", "expected": "phải khớp 10/10",
  "run_id": "run_1", "step_id": "step_2", "workflow_id": "finance.recon",
  "workflow_version_id": "wfv_one", "skill_id": null, "skill_version_id": null,
  "evidence_refs": [{"object_key": "ev/x.xlsx", "sha256": null, "bytes": 12, "label": "kq sai"}] }
// → 201 Issue (18 key ĐÚNG contract, không thêm key nào)
{ "issue_id": "iss_…", "kind": "wrong_output", "reporter_sub": "…", "workflow_id": "…",
  "workflow_version_id": "…", "skill_id": null, "skill_version_id": null, "run_id": "…",
  "step_id": "…", "description": "…", "expected": "…", "evidence_refs": [...],
  "status": "open", "assignee_sub": "finance.lead", "human_task_id": null,
  "fixed_in_version_id": null, "created_at": "…", "updated_at": "…" }

// GET /issues?mine|owner|status|run_id|workflow_id|open_only|cursor|limit  → IssuePage
{ "items": [Issue…], "next_cursor": null, "has_more": false }

// PATCH /issues/{id}  (IssuePatch) {status?, assignee_sub?, expected?, fixed_in_version_id?, note?}
//   status="fixed" BẮT BUỘC fixed_in_version_id, và version đó phải thuộc workflow của issue

// GET /issues/{id}/open-in-wizard   (R-23 deep-link đúng bước + evidence)
{ "issue_id": "iss_…", "workflow_id": "finance.recon", "workflow_version_id": "wfv_one",
  "run_id": "run_1", "step_id": "step_2", "skill_id": null, "session_id": "sess_abc",
  "step": 3, "phase": "orchestrate",
  "wizard_path": "/teams/sess_abc?issue=iss_…&step_id=step_2&step=3",
  "evidence": { "run": {…}, "step": {"inputs_json": {...}, "outputs_json": {...}},
                "refs": [{"object_key": "ev/x.xlsx"}] } }

// GET /issues/regressions?workflow_id=…   (R-23 "case báo sai → golden")
{ "workflow_id": "finance.recon", "total": 2, "proven_count": 1, "pending_count": 1,
  "replayable_pending_count": 1, "cases": [GoldenCase…], "proven": […], "pending": […],
  "verdict": { "ok": false, "pending_count": 1, "open_count": 1,
               "open_statuses": ["open","triaged","fixing"], "pending_case_ids": ["iss_…"] } }
// GoldenCase = {case_id(=issue_id), source:"issue", kind, workflow_id, skill_id, step_id,
//   observed_on_version_id, run_id, inputs(từ runs.inputs_json), expected, description,
//   evidence_refs, reported_by, reported_at, proven_on_version_id, proven, replayable}
```

**Vòng thông báo người báo (R-23):** `POST /issues` → audit `issue.reported` → `open_owner_task` → `notify_reporter(event="received")`; mỗi lần `PATCH` đổi status → `notify_reporter(triaged|fixing|fixed|rejected|closed)`. Thông báo là **hàng `audit_events` durable** (`issue.reporter_notified`, `channel:"in_app"`), đọc lại qua `GET /issues/{id}/timeline` ⇒ "đã đóng vòng" có bằng chứng, không phải fire-and-forget. Kênh ngoài (FPT Chat/Cowork) chỉ cần **thay thân** `notify_reporter` (IR-L5), không đổi call-site.

**Metric (`agentos_*`):** `agentos_issues_reported_total{kind}` · `agentos_issues_unassigned_total` · `agentos_issue_status_total{to_status}` · `agentos_issue_task_opened_total` · `agentos_issue_task_skipped_total{reason}` · `agentos_issue_task_failed_total{reason}` · `agentos_issue_reporter_notified_total{event}` · `agentos_issue_reporter_notify_failed_total`.

**Quyết định (Autonomous Decisions):**
7. **Không mint bảng `golden_cases`.** Case regression là **phép chiếu thuần** từ `issues` (đã mang inputs/step/version/expected/evidence) — `case_id = issue_id`. Bảng thứ hai sẽ lệch ngay khi ai sửa `expected`.
8. `unresolved_summary` **chưa cắm thành refusal cứng** trong `POST /publish`: mọi quy trình có 1 báo sai mở sẽ lập tức không publish được — đổi hành vi một route UI đang gọi, trên dữ liệu đang có. Biến thành refusal là việc của agent `trial` khi chạy được case (**IR-L6**). Hiện owner thấy ở `GET /issues/regressions`.
9. `status="fixed"` **bắt buộc** `fixed_in_version_id` ⇒ "đã sửa" là **bằng chứng** (bản nào) chứ không phải lời khai; đây chính là điều `golden.proven` dựa vào.
10. Issue cấp quy trình (không `skill_id`) **không** ghi human task: `human_tasks.skill_id` NOT NULL và bảng không có `workflow_id` ⇒ nhét workflow id vào `skill_id` là **silent-wrong** (không FK nào báo, mọi consumer join `skill_id→skills.id` đọc sai). Bỏ qua + đếm metric, owner vẫn thấy ở `GET /issues?owner=true` (**IR-L3**).
11. `create_task` lỗi ⇒ **contain** (log WARNING + `agentos_issue_task_failed_total`, `human_task_id` null), KHÔNG để 500 sau khi hàng issue đã commit. Mất báo sai vì inbox hỏng là lỗi tệ hơn (degrade-to-resolvable).

---

## 4 · Test — số thật (PG `:5434`, `-n 2`, mọi lệnh bọc `perl -e 'alarm shift; exec @ARGV'`)

```
AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test \
AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL .venv/bin/python -m pytest \
  services/tests/test_workflow_lifecycle_api.py services/tests/test_workflow_lifecycle_state.py \
  services/tests/test_issues_store.py services/tests/test_issues_api.py -n 2 -q --timeout 400
→ 134 passed, 48.44s     ✅   (39 + 23 + 39 + 33)
```

| Batch | Files | Kết quả |
|---|---|---|
| **Của tôi** | 4 file | **134 passed** |
| `routes_workflows` có sẵn | `test_workflows_tenant_scope` · `test_phase3_crud` · `test_delete_workflow_unschedule` · `test_dataset_read_access` · `runtime_proof/test_proof_orphan_schedule` | **64 passed** |
| version-pin (T-26) + schedule + runs | `test_version_pin_pg` · `test_version_pin_api_pg` · `test_schedule_api` · `test_er2_run_execution_options` + 4 file trên | **109 passed** |
| skills (T-27) + error contract | `test_skills_routes` · `test_skills_lifecycle` · `test_error_contract_foundation` | **passed** (error-contract 48 passed cùng rbac) |
| rbac + proof lifecycle | `test_rbac_matrix` · `runtime_proof/test_proof_lifecycle_e2e` | **2 đỏ sẵn** (§7, đã chứng minh trên HEAD) |

### RED-khi-gỡ (bằng chứng cứng, không tự khai)

`git worktree add --detach /tmp/wt-lifecycle HEAD` (**không `git stash`**), copy module + test của tôi lên, **để nguyên `routes_workflows.py` bản HEAD** (chưa gate, 3 handler còn inline → `grep -c require_lifecycle_permission` = **0**):

```
28 failed, 44 passed      ← gỡ wiring ⇒ ĐỎ đúng 28
```

| Wiring bị gỡ | Test chuyển ĐỎ |
|---|---|
| Gate trên route `routes_workflows` | `test_no_route_lacks_a_permission_dependency`, `test_the_route_surface_is_complete` |
| Mount router vòng đời | 8 × `test_every_route_denies_an_anonymous_caller[…/versions/diff, /deprecate, /archive, /unarchive, /transfer, /versions/wfv_1, /versions/wfv_1/restore]`, `test_the_diff_path_is_not_swallowed…` |
| `publish` qua `publish_version` | `test_publish_increments_the_version_instead_of_reusing_1_0_0` |
| Ownership trên delete/deprecate/restore | `test_a_stranger_cannot_delete`, `test_a_stranger_in_the_same_tenant_cannot_deprecate`, `test_restore_is_denied_to_a_stranger` |
| `owner_sub` lúc create | `test_create_stamps_the_owner` |
| versions/diff/restore/transitions/clone-lineage | 13 test còn lại |

44 test `/issues` vẫn xanh trong worktree — đúng thiết kế: package `issues` tự chứa, không phụ thuộc wiring của `routes_workflows`. Worktree đã `git worktree remove --force` (verify `git worktree list` còn 1 dòng, `/tmp/wt-lifecycle` không tồn tại).

---

## 5 · Exit gate

| Gate | Lệnh | Kết quả |
|---|---|---|
| 0 route thiếu quyền | route table FastAPI (`rw.router.routes` + `inspect.getsource`) | `UNGATED: []` · **15/15** ✅ |
| grep đối chiếu | `grep -c '^@router\.'` vs `grep -c 'require_lifecycle_permission('` | `routes_workflows.py` **5/5**; `_workflows_lifecycle_routes.py` **10/10**; `Depends(current_principal)` còn **0** ✅ |
| Budget §6.2 | `wc -l` + `.code-health-size-baseline.tsv` | `routes_workflows.py` **583 ≤ 584** (net 0, không phình); mọi file mới ≤ budget (496/500 là cao nhất) ✅ |
| `legacy_name_gate` | `python scripts/legacy_name_gate.py --staged <14 file>` | **EXIT=0** ✅ (đã sửa 3 comment lọt token `agent`/`agent_id`) |
| `lint-guardrails` (whole-repo) | `bash scripts/lint-guardrails.sh` | 6 BLOCKED — **cả 6 thuộc file agent `intent`** (`intent_golden_generate.py`, `intent/labels.py`, `intent/metrics.py`, `intent/schema_ddl.py`, `test_intent_plan.py`); **0 của tôi** ✅ |
| ruff | `ruff check <14 file>` | **All checks passed** ✅ |
| §6 inline | grep | 0 `os.environ`/`os.getenv`, 0 `sqlite`, 0 SQL f-string (toàn bộ parameterized psycopg), 0 bare `except` không justify (3 chỗ `# noqa: BLE001` đều có lý do viết rõ) ✅ |
| Drift §13.4 | `git diff --name-only services/api/` | tracked tôi sửa **chỉ** `routes_workflows.py`; 10 path untracked đều trong FILES TO WRITE ✅ |

---

## 6 · INTEGRATION REQUESTS

> Đều là **wiring / contract / 1 cột**. **KHÔNG cần bảng mới** — `issues` + `upgrade_proposals` + `workflow_versions` đã đủ (verify §0).

### IR-L1 — `services/api/permissions.py`: nối 13 quyền vòng đời (→ **T-25**)

```python
from ._lifecycle_permissions import lifecycle_permissions      # đầu file
...
_PERMISSION_LIST: tuple[Permission, ...] = (
    ...
    *lifecycle_permissions(Permission, _ALL_ROLES),            # cuối tuple
)
```

13 key: `workflow.read/create/edit/clone/publish/publish_wide/deprecate/delete/transfer/transfer_any/unarchive` + `issue.report/triage`.
Mặc định: 9 key authoring là `open_to_all` (self-service, giống `teams.list`/`recording.manage`/`skill.*`; biên thật là **ownership + tenant**); `workflow.publish_wide` = approver+admin; `workflow.transfer_any` + `workflow.unarchive` = admin (`admin_floor=True`).
`lifecycle_permissions(...)` đã khớp dataclass `Permission(key, default_roles, label, admin_floor, open_to_all)` và luật `_assert_defaults_valid` (`open_to_all ⇒ default_roles == _ALL_ROLES`).
**Chưa áp vẫn chạy đúng:** `require_lifecycle_permission` enforce ĐÚNG code-default đã khai (khuôn `_skills_access`), và tự chuyển sang `auth.require_permission` ngay khi key có trong registry — **không đổi hành vi lúc IR áp**.
T-25 làm tiếp: seed 13 key vào **ma trận RBAC DB**.
⚠️ **KHÔNG** mutate `PERMISSIONS` lúc import như `_workforce_permissions.register_rows()` — đó chính là thứ đang làm `test_rbac_matrix` đỏ (§7).

### IR-L2 — `services/api/app.py`: mount router `/issues` (→ **integration**)

```python
from . import routes_issues                                   # khối import route
...
app.include_router(routes_issues.router)                      # cạnh include_router khác
```
Router `/workflows` **KHÔNG cần** gì ở `app.py` (sub-router đã `include_router` vào `routes_workflows.router`).

### IR-L3 — human task cho issue (→ **T-26/T-27** + agent `schema`), **P1**

**(a) `services/runtime/human_inbox.py` — 2 việc:**
```python
TASK_TYPES = ("otp_input", "captcha_solve", "manual_data_entry", "confirmation", "issue")
# và: create_task(...) THÊM tham số skill_id + ghi nó vào INSERT
```
⚠️ **Bug P1 có sẵn, không phải do tôi:** `create_task` INSERT **không có** `skill_id`, nhưng v3 đặt cột đó **NOT NULL** ⇒ **mọi** lời gọi raise `NotNullViolation`, kể cả đường OTP/manual-entry của `replay_engine.py:452`. Đã reproduce trên worktree HEAD **không có file nào của tôi** (§7).

**(b) `migrations/**` (agent `schema`):** `human_tasks` thêm `workflow_id TEXT` + cho `skill_id` nullable, để issue **cấp quy trình** (không skill) cũng mint được task.
Sau (a)+(b), `issues/notify.open_owner_task` phủ mọi issue **không đổi call-site** (chỉ bỏ nhánh skip). Test `test_issues_api.py::test_the_owner_task_uses_the_carried_inbox_and_survives_its_v3_bug` sẽ **đỏ** — đó là tín hiệu đổi assert sang kiểm hàng `human_tasks`.

### IR-L4 — `contracts/openapi/agentos-core.yaml` (→ owner contract)

1. **`/workflows/*` chưa có path nào** ⇒ thêm 15 operation ở §2 (shape đã chốt bằng test).
2. `POST /workflows/{id}/publish` response thêm `version`.
3. 3 path `/issues` ngoài contract: `GET /issues/{id}/open-in-wizard`, `GET /issues/{id}/timeline`, `GET /issues/regressions` (shape ở §3).
4. `GET /issues` thêm 2 query carry-over: `workflow_id`, `open_only`.
5. Schema mới `GoldenCase` (field ở §3).
*(Tôi không sửa `contracts/**`.)*

### IR-L5 — thông báo ngoài app (→ **T-27**)
Thay **thân** `services/runtime/issues/notify.py::notify_reporter` bằng lời gọi gateway FPT Chat / Cowork. **Không** đổi chữ ký, **không** đổi call-site, và **giữ** hàng audit `issue.reporter_notified` (đổi `channel` từ `"in_app"` sang kênh thật) để `GET /issues/{id}/timeline` vẫn là một nguồn.

### IR-L6 — bật golden-gate thành refusal lúc publish (→ agent `trial`)
Khi trial chạy được case: trong `POST /workflows/{id}/publish`, trước `publish_version`:
```python
from services.runtime.issues.golden import unresolved_summary
verdict = unresolved_summary(store, tenant_id, wf_id)
if not verdict["ok"]:
    raise HTTPException(409, {"code": "REGRESSION_PENDING", **verdict})
```
Kèm `require_gate=True` (pin IR-6) ⇒ "golden cũ + case mới PASS trước publish" thành gate cứng.

### IR-L7 — ownership cho `PUT /workflows/{id}` (→ **integration**, **P1**)
`PUT` đã có `require_permission` + tenant scope nhưng **chưa** kiểm ownership ⇒ đồng nghiệp cùng tenant vẫn sửa được quy trình của người khác. Fix 1 chỗ:
```python
# routes_workflows.py::update_workflow — thay block SELECT id + workflow_problem(404) bằng:
from ._workflows_lifecycle_state import load_for_write
row = load_for_write(store, tenant_of(p), wf_id, actor_sub=p.username, is_admin=p.is_admin)
# WorkflowNotFound → workflow_problem("WORKFLOW_NOT_FOUND"); PermissionError → 403 PERMISSION_DENIED
```
**Vì sao tôi không tự áp:** cần sửa stub `_WorkflowStore` trong `services/tests/test_dataset_read_access.py` (thêm `owner_sub`/`created_by`) — file **ngoài FILES TO WRITE** của tôi, và §13.2 cấm sửa lệch scope. Hành vi hiện tại đã **chốt bằng test** `test_put_is_gated_but_not_yet_owner_scoped` (đỏ khi IR áp ⇒ xoá test đó).

---

## 7 · Nợ / đỏ sẵn (orchestrator ghi ledger §10)

**Đỏ sẵn — đã chứng minh trên HEAD `35e4362` bằng `git worktree add --detach` (KHÔNG `git stash`), worktree đã xoá. Branch này KHÔNG thêm net-new failure.**

| Test | Nguyên nhân (đã xem) | Bằng chứng |
|---|---|---|
| `test_rbac_matrix.py::TestCatalogCompleteness::test_every_migrated_tuple_has_a_permission` | thừa đúng 3 key **`workers.read`/`workers.write`/`workers.publish`** (0 key của tôi). `services/api/_workforce_permissions.py:110,169` **mutate `perms.PERMISSIONS[...]` lúc import**, bị kéo vào qua `routes_org_chart.py:31` + `routes_workers.py:36` (file agent `workforce`) | worktree HEAD + copy **chỉ** 4 file của `workforce` (0 file của tôi, `ls \| grep -c` = 0) ⇒ **1 failed**; chưa copy ⇒ **1 passed** |
| `runtime_proof/test_proof_lifecycle_e2e.py::test_proof_create_then_run_reaches_succeeded_with_output` | test còn assert vocab **v2**: `assert published["status"] == "active"` (dòng 141, 148) nhưng code HEAD đã trả `"published"` (`routes_workflows.py:532` bản HEAD) và vocab v3 không có `active` | worktree HEAD nguyên bản ⇒ **1 failed, 1 passed** (y nguyên) |

**Nợ do T-28/T-29 phát hiện:**

| Sev | Mô tả | Fix đề xuất |
|---|---|---|
| **P1** | `human_inbox.create_task` INSERT thiếu `skill_id` (NOT NULL ở v3) ⇒ **mọi** human task raise `NotNullViolation`, gồm OTP/captcha/manual-entry của `replay_engine.py:452`. Inbox HITL **đang hỏng toàn bộ** ở v3 | IR-L3(a) |
| **P1** | `PUT /workflows/{id}` chưa kiểm ownership (đồng nghiệp cùng tenant sửa được quy trình người khác) | IR-L7 |
| **P1** | `_workforce_permissions.register_rows()` mutate registry RBAC lúc import ⇒ `test_rbac_matrix` đỏ; cũng làm `PERMISSIONS` khác nhau giữa 2 nơi import | đổi sang khuôn data-only như `_lifecycle_permissions`/`_skill_permissions` + nối ở `permissions.py` (IR-L1 cùng chỗ) |
| **P2** | `workflow_versions` **thiếu cột `status`** (SDD §1.5 có `draft/tested/published`) — `restore` phải suy "đã publish" từ sự tồn tại của hàng (pin cũng ghi nợ này) | agent `schema` thêm `status`, rồi `unarchive`/`restore` lọc `status='published'` |
| **P2** | `unresolved_summary` chưa là gate cứng lúc publish ⇒ "golden PASS trước publish" hiện là **báo cáo**, chưa **chặn** | IR-L6 (agent `trial`) |
| **P2** | `GoldenCase.inputs` lấy từ `runs.inputs_json` ⇒ case của issue **không có run** (báo sai cấp skill) **không replay được** (`replayable=false`, đã đo bằng `replayable_pending_count`) | khi trial chạy case: cho owner nhập inputs thủ công hoặc gắn 1 run mẫu |
| **P2** | `issues.evidence_refs` không được verify tồn tại trên object store (chỉ validate có `object_key`) ⇒ pointer chết vẫn nhận | thêm HEAD check qua gateway MinIO khi T-17 presign xong |
| **P3** | `GRACE_DAYS = 30` lặp ở 2 chỗ (`runtime/skills/lifecycle.py` và `_workflows_lifecycle_state.py`) — cùng con số spec R-25 nhưng 2 hằng | gom về 1 module policy khi có chỗ chung (hiện 2 package độc lập, DRY sẽ tạo phụ thuộc chéo) |
| **P3** | `issues` không có index trên `reporter_sub` (chỉ `assignee_sub`, `tenant_status`, `target`) ⇒ `GET /issues?mine=true` quét theo tenant | agent `schema`: `CREATE INDEX … ON issues(reporter_sub, status)` |
| **P3** | `test_proof_lifecycle_e2e.py` còn assert `"active"` (vocab v2) | owner file đó sửa sang `"published"` |

**Môi trường:** DB `agentos_test` trên PG `:5434` **đã bị xoá trước phiên này** ⇒ đã `CREATE DATABASE agentos_test` lại (harness tự tạo template/clone). Mọi lệnh bọc `perl -e 'alarm shift; exec @ARGV' <giây>`, pytest `-n 2 --timeout 300..400`; **không treo lần nào**.
**Lưu ý cho người chạy lại:** đừng dùng `-p no:logging` khi chạy `test_error_contract_foundation.py` — nó cần fixture `caplog` (không phải lỗi code; file đó **48 passed** khi chạy bình thường).
