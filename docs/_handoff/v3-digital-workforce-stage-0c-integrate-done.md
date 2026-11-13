# v3-digital-workforce — Chặng 0c / `integrate` — tích hợp sau codemod song song

> Ngày **2026-10-15** · Repo `/Users/koi/Documents/workspaces/agentos` · nhánh `main` · base `a398a3f` · **chưa commit**
> Vào: 10 handoff chặng 0a/0b · `contracts/naming-map.json` · rules §5 / §6 / §10 / §13.3
> **Đọc trước khi làm chặng 1: §2 (số đo cổng), §4 (quyết định tự chọn — có 3 cái đổi hành vi), §6 (việc bắt buộc của chặng sau).**

---

## 1. Việc chặng này đã làm (tóm tắt 1 trang)

Chặng 0b có **7 agent codemod chạy song song**, mỗi agent bị khoá vào một cây file và **cố ý không sửa lỗi của tầng khác**. Kết quả là ~1.210 file đã đổi tên đúng, nhưng **mọi mặt tiếp giáp giữa các cây thì chưa ai nối** — và T-33 schema đồng thời **xoá 11 bước migration v2 + 1 cột** (`agents.archetype`) nên lớp code kế thừa không còn khớp DB. Chặng 0c là chặng nối: dựng môi trường chạy thật (venv 3.12 + Postgres), chạy toàn bộ bộ test, **phân nhóm lỗi theo nguyên nhân**, và sửa **ở tầng gốc theo nhóm** (§3), rồi dựng **gate T-20** để lớp lỗi "còn tên v2" không quay lại.

| Hạng mục | Số đo |
|---|---|
| File tôi ghi ở chặng này | **166** (gồm 2 file MỚI — `scripts/legacy_name_gate.py`, `services/api/_worker_skill_type.py`; 1 XOÁ — `services/tests/test_migration_archetype_rename.py`; 17 `templates/*.json` chỉ re-brand `$schema`; 4 `contracts/generated/**` regenerate **byte-identical**) |
| Nhóm lỗi tích hợp đã đóng | **14 nhóm** (§3) — pytest từ **596 → 96** fail, **net-new chỉ còn 2** (§2.3) |
| Lỗi silent-wrong bắt được ngoài mọi handoff | **7** (§3.10 — đáng chú ý: template thông báo `skill_type_proposal_*` render rỗng; hydrator recording không bao giờ resolve; `User-agent:` của robots.txt bị đổi thành `User-worker:` ⇒ luật robots không parse được) |
| Dòng ledger mới | **41** (`TD-0369`…`TD-0409`) |

---

## 2. EXIT GATE — số thật

### 2.1 Môi trường (bước 1–3)

```
$ /opt/homebrew/bin/python3.12 -m venv .venv && pip install -r services/requirements.txt (+ pytest-xdist/timeout)
Python 3.12.13 · pytest 9.1.1 · 396 package

$ kubectl port-forward -n ho-agentops-infra pod/postgres-postgresql-0 5455:5432     # cổng rảnh
pf 5455 LISTENING
# creds lấy từ Secret postgres-postgresql (.data.postgres-password), ghi vào tmp/pg.env (chmod 600,
# tmp/ gitignored) — KHÔNG in ra bất kỳ output nào.
# DB TRẮNG RIÊNG: agentos_test (mới tạo). DB v2 (agentos + 60 DB agentops_*) KHÔNG bị chạm:
#   conftest v3 chỉ tạo agentos_flip_* / agentos_tmpl_* (tên mới), v2 dùng agentops_flip_*.

$ migrate ×2 trên DB trắng TẠM agentos_mig_c0
--- run 1 ---  INFO agentos.migrate migrate: OK — schema up to date (version=unknown)   exit=0
--- run 2 ---  INFO agentos.migrate migrate: OK — schema up to date (version=unknown)   exit=0
public tables = 117 · columns LIKE '%agent%' = 0 · bảng agent*/departments = 0
$ DROP DATABASE agentos_mig_c0     # đã drop
```

### 2.2 Import sweep (bước 4)

```
IMPORT SWEEP total=1808 ok=1805 fail=3
FAIL services.tests.contract                 | Skipped | AGENTOS_TEST_DB_URL not set  ← pytest.skip ở module level
FAIL services.tests.contract.test_phase4_postgres | Skipped | AGENTOS_TEST_DB_URL not set
FAIL services.tests.test_fptchat_client      | Skipped | hypothesis not installed     ← dep không có trong requirements
```
⇒ **0 lỗi import thật.** 3 ca là `pytest.skip` theo thiết kế (lane opt-in), ledger `TD-0403`.
Lúc bắt đầu chặng: 6 fail, trong đó **3 lỗi import thật** (`_SKILL` undefined, `migrations.status_checks`, `migrations.agent_recordings`) — đã đóng ở §3.1.

### 2.3 pytest toàn bộ (bước 5)

| Lần chạy | Kết quả | Ghi chú |
|---|---|---|
| **run 1** — cây như chặng 0b để lại | **596 failed · 10.873 passed · 69 skipped · 81 errors** (26′34″) | nguyên nhân chi phối: `column "skill_type" of relation "workers" does not exist` |
| **run cuối** (`tmp/pytest-FINAL2.log`) | **96 failed · 11.447 passed · 69 skipped · 4 errors** (35′01″) | − **500 fail**, + **574 pass** |
| sau run cuối | 1 fix nữa đã land + verify riêng (`test_rc6_recording_bind_trial::test_mode_b_trial_fail_loud_when_unbound` → `1 failed, 1 passed`, fail còn lại là ca **đỏ sẵn ở baseline**) ⇒ lần chạy kế tiếp dự kiến **95 failed · 11.448 passed** | ghi rõ để không ai phải đoán con số nào là đo được |

### Đỏ còn lại ⊆ đỏ sẵn — chứng minh bằng BASELINE CHẠY THẬT, không bằng suy luận

Không dùng "run 1 cũng đỏ" làm bằng chứng (run 1 là trạng thái **sau** codemod, không phải baseline). Dựng
`git worktree add --detach tmp/wt-base a398a3f` rồi **chạy pytest thật trên baseline** cho đúng tập file còn
đỏ, map tên file đã rename (24 cặp) + chuẩn hoá tên test (14 cặp token) để so được 1-1:

```
$ cd tmp/wt-base && pytest <84 file tương ứng>            # 2 lần chạy: 68 file + 16 file
baseline đỏ (chuẩn hoá) = 100
v3 đỏ (toàn bộ suite)   =  99
NET-NEW                 =   2        ← sau fix cuối; đo được ở run cuối là 3
```

**2 ca net-new còn lại, cả hai đã giải thích + ledger:**

| Ca | Vì sao | Ledger |
|---|---|---|
| `test_llm_concurrency::test_stream_rejects_when_pool_full_before_first_event` | **flake**, không phải regression: `7 passed` ×**3 lần** chạy riêng (`-n0`) ngay sau khi nó đỏ dưới xdist. SUT + test đều **ngoài** diff chặng này | `TD-0409` (trùng `TD-0353`) |
| `test_session_contract_ui_parity[OWNER_KINDS]` | **đỏ ĐÚNG, có chủ ý**: producer phát `owner_kind="worker"` còn `services/ui/src/lib/sessionContracts.ts:59` khai `[...,'agent']`; `services/ui/**` ở `exclude_paths` nên KHÔNG được codemod. Cố ý **không** uốn test (sửa nó sang `'agent'` = cổng xanh trong khi hợp đồng thật vỡ) | `TD-0408` → chờ `TD-0407` (B quyết `services/ui`) |

**Nhóm đỏ sẵn lớn nhất đã chứng minh tại `a398a3f`** (không sửa — §10):

| Nhóm | Số ca | Bằng chứng baseline |
|---|---|---|
| `test_worker_result_failure` (v2: `test_worker_agent_failure`) + `test_worker_memory_activation` | 7 + 7 | `services.runtime.worker` **chưa bao giờ** export `_finalize_*`/`_connect_memory` (chúng sống ở `worker_activities`): `hasattr` trên worktree `a398a3f` → `False/False`, còn `worker_activities` → `True` |
| `test_routes_intake` + `test_intake_fetch_columns` + `test_temporal_ai_generated` | 6 + 6 + 2 | chạy pytest trên `tmp/wt-base`: **đúng 14 fail, cùng tên test** |
| `test_admin_users` | 7 | `TD-0364` (đã ledger sẵn: seam `_admin_users_roles.py` sau khi `ci` tách file) |
| `test_sot_closeout_a1::TestBuilderKinds` | 1 | `TD-0363`: `operation_kinds.schema.json` enum nay **12** kind, test hardcode 11 — signature khớp chính xác `Left contains one more item: 'extract'` |
| `test_v2_setup_recording_contracts` | 1 | call site **byte-identical** ở baseline: đối số thứ 3 positional rơi vào `source_key` ⇒ `SimpleNamespace.strip` |
| `ruff --select F` (2× F821 `activities/recording_fetch.py`) | — | `ruff F` baseline = **15** = hiện tại = **15** (khác biệt duy nhất: đường dẫn file đã rename) ⇒ `TD-0389` |

**Đỏ sẵn khác (đã chứng minh bằng cùng lần chạy baseline, không sửa):** `test_worker_sot_seed` 4 · `test_intake_builder` 4 · `test_intake_sheet_pick_route` 4 · `test_marketing_personas` 4 · `test_recording_fetch` 4 · `test_diagnosis_goals_api` 3 · `test_dataset_store_coverage` 2 · `test_dynamic_formula_excel_export` 2 · `test_jwks_cache` 2 · `test_provision_ain_realm` 2 · `test_platform_context` 2 · `test_report_output_validation` 2 · `test_run_corpus_gate` 2 · `test_skill_types_registry` 2 (registry nay **17** loại, test hardcode 14) · + ~20 file 1 ca.

Log đầy đủ: `tmp/pytest-run1.log` (trước), `tmp/pytest-FINAL2.log` (sau), `tmp/pytest-base-subset.log` + `tmp/base-nn.log` (baseline `a398a3f`).

FE: `vitest` ui-v2 **17 fail / 5 file trên Node 26** vs **125/125 pass trên Node 20.20.2** (Node 24 = 11 fail) — cùng 5 file trước và sau thay đổi ⇒ môi trường, không phải code (`TD-0379` / TD-0352).

### 2.4 FE ui-v2 (bước 6)

```
$ cd services/ui-v2 && node -v                     → v26.0.0 (toolchain khai báo)
$ npx tsc --noEmit                                 → exit 0
$ npx vitest run                                   → 17 failed | 108 passed (5 file đỏ) ← MÔI TRƯỜNG

$ export PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" && node -v   → v20.20.2
$ npx vitest run     → Test Files 18 passed (18) · Tests 125 passed (125)
$ npx tsc --noEmit   → exit 0
```

**Quyết định tự chọn: chạy cổng FE trên Node 20, KHÔNG pin `engines`.** Lý do (đã verify, không phán đoán): `.gitlab-ci.yml:253,379,547` đã dùng `image: node:20`, nên lane CI vốn xanh; thêm `engines` chỉ làm `npm ci` trên máy Node 26 đỏ mà **không** chạm hai nguyên nhân gốc (global `localStorage` của Node ≥24 che jsdom; `AbortSignal` khác realm giữa undici `fetch` và jsdom). Ghi ledger `TD-0379` kèm cách đóng khi CI nâng Node.

### 2.5 contracts-check (bước 7)

```
$ make contracts-check
[contracts/bundle] 5 schema file(s) -> 41 type(s)
[contracts/gen] ts/py/rs ... typecheck ok · import ok · rustfmt ok
[contracts/check] OK — contracts and generated clients are in sync.
EXIT=0
$ git diff --stat -- contracts/generated   → (rỗng: regenerate ra byte-identical)
```

### 2.6 lint-guardrails whole-repo (bước 8)

```
TRƯỚC (đầu chặng):  FAILED: 198 error(s), 63 warning(s)
SAU:                FAILED: 2 error(s), 63 warning(s)
```
2 error còn lại **== baseline TD-0368** (`ai/spec_workflow.py` 1103 > ceiling 1098; `ai/intake_from_columns.py` 514 > 500, không baseline) ⇒ **0 net-new**.
196 error đã đóng được là **cổng chính nó bị hỏng**, không phải code mới: `contracts/generated/**` (4 file máy sinh) + `scripts/contracts/.venv/**` (~150 file third-party). Xử ở tầng generic (§3.12), không ghi baseline từng file.

Ratchet §6.2 được tôn trọng tuyệt đối — mọi file legacy tôi chạm đều **≤ ceiling cũ**, không nới một dòng:
`routes_workers.py` 409/409 · `browser_worker.py` 568/568 · `contract_validator.py` 634/634 · `skill_types/__init__.py` 623/623 · `replay_engine.py` 732/732 · `ai/activate_flow.py` 678/678 · `test_d4_workflow_scoped_bindings.py` 800/800.

### 2.7 Gate T-20 (bước 8, deliverable chính)

```
$ python3 scripts/legacy_name_gate.py ; echo $?
0
$ bash scripts/lint-guardrails.sh         → "PASS: No v2 identifiers in services/ + apps/; no SQL rename in migrations"
$ bash scripts/lint-guardrails.sh --staged → cùng PASS (gate tự giải tập staged ACMR)
```

**Negative test (xanh là bằng chứng, không phải im lặng):**

| Thử | Kết quả |
|---|---|
| thêm `# probe: agent_id = "x"` vào `services/api/routes_workers.py` | `routes_workers.py:411: [agent_id] # probe: agent_id = "x"` → exit 1 ✅ |
| thêm `_PROBE = "ALTER INDEX x RENAME TO y"` vào `migrations/index_hygiene.py` | `index_hygiene.py:40: [RENAME] …` → exit 1 ✅ |
| thêm `_PROBE2 = "alter table t rename column a to b"` (chữ thường) | bắt được ✅ (regex khớp **cấu trúc SQL**, không khớp từ tiếng Anh "rename") |
| gỡ probe | exit 0 ✅ |

Số file gate thực sự quét: `services/` + `apps/` (apps chưa tồn tại → bỏ qua gọn), 11 phần mở rộng code/config; RENAME check phủ **84 file** dưới `services/runtime/migrations*`.

### 2.8 secret-scan (bước 9)

```
$ bash scripts/secret-scan.sh --selftest   → selftest: 30 passed, 0 failed
$ bash scripts/secret-scan.sh --all        → BLOCK=0  WARN=3  INFO=325   (exit 0)
```
3 WARN đều là fixture/placeholder **có sẵn** (một DSN mẫu dạng `<driver>://<user>:<pass>@<host>/<db>` trong test — chính scanner cũng chặn dòng này nếu viết nguyên văn, nên ở đây viết dạng mô tả — và `temporary_password: form…trim()` ở `services/ui/**` legacy). Whitelist dev-cred **giữ cả hai brand** (`agentos:agentos` + `agentops:agentops`) — **không nới lỏng pattern nào**, lý do + đường đóng ở `TD-0381`.

---

## 3. 14 nhóm lỗi tích hợp đã đóng (sửa ở tầng gốc, không vá mẫu)

> Mỗi nhóm: nguyên nhân gốc → tầng sửa → bằng chứng. Thứ tự theo §13.3 (tái hiện → thu đủ mẫu → root cause theo tầng → sửa một lần → đo lại).

### 3.1 [P0] 4 module migration v2 bị xoá nhưng test vẫn import (tests-b1 B1-2, tests-a A-3)

`status_checks` · `agent_recordings` · `runs_workflow_fk` · `departments_longchau_cleanup` bị T-33 xoá có chủ ý. **6/12 importer không chứa token `agent`** ⇒ chứng minh đây là lớp lỗi **schema**, không phải đổi tên. Không "sửa import cho hết đỏ" mà **viết lại từng test theo cơ chế v3 đã thay thế nó**:

| Test | v2 kiểm cái gì | v3 kiểm cái gì (sau khi viết lại) |
|---|---|---|
| `test_migration_index_status_logic.py` | nhánh dedup/rename index + `status_checks` widen `NOT VALID` | `index_hygiene` **không phát DROP/RENAME nào** (giữ bất biến R-2b) + `_status_vocab` ≡ DDL render + **mọi DEFAULT nằm trong CHECK set của chính nó** (chính kiểm tra bắt được D-1 `visibility='shared'`) |
| `test_migration_pg_integration.py` | `status_checks` trên DB thật (5 ca) | CHECK inline trên DB thật: vocab ≡ `pg_get_constraintdef`, **reject giá trị ngoài vocab ngay** (không có cửa sổ NOT VALID), re-apply idempotent |
| `test_provisional_recording_binding.py` · `test_recording_params.py` | DDL từ `migrations/agent_recordings` | DDL từ chủ mới `_core_ddl_workforce.RECORDINGS`; **cùng 2 bảo đảm, tên v3**: `chk_skill_recordings_owner` (was `agent_recordings_owner_check`), `idx_skill_recordings_draft_source_version` |
| `test_phase1_tenant_schema_invariant.py` | module FK có điều kiện `runs_workflow_fk` | FK khai **inline** trong `_core_ddl_lifecycle.RUNS` |
| `test_sot_closeout_a1.py::TestLongchauDepartmentCleanup` | DELETE một hàng v2 | **bất biến thay thế**: seed fail-safe v3 **không tái tạo** hàng `longchau`, và module cleanup **không tồn tại** (`pytest.raises(ModuleNotFoundError)`) |
| `test_migration_registry_split.py` | snapshot 59+11 bước v2 | snapshot **59 bước v3**; `agentos_core` chạy **đầu tiên**; vòng lặp khẳng định **7 bước v2 đã retire không quay lại** |
| `test_migration_archetype_rename.py` | migration RENAME `kind→archetype` | **XOÁ file**: chủ đề của nó không tồn tại trong v3 (gate `grep RENAME = 0` thay thế) |

Ngoài ra `test_d4_workflow_scoped_bindings.py:108` `NameError: _SKILL` — artifact codemod (hằng `_AGENT` thành `_WORKER` nhưng default arg node-scope thành `_SKILL`); sửa về `_WORKER` (một id, hai vai, đúng v2).

### 3.2 [P0] `workers` không có cột skill-type — 9 site production + ~40 seed test

Gốc: `columns_dropped` của map + ADR-0058 §6 + OQ-22 + `contracts/openapi` `Worker` (đọc hai phía: contract **không có** field này). Nhưng 9 site production còn `SELECT/INSERT/UPDATE skill_type` trên `workers`.

**Khuôn đã có trong repo quyết định cách sửa, không phải tôi:** `migrations_run._WORKER_UPSERT_PG` (do chính T-33 viết) đã bỏ cột với ghi chú *"a worker's skill types come from job_roles.default_skill_types … so the registry's skill type is deliberately NOT written here"*, và `Worker._derive_skill_type` + `skill_type_for_worker(capabilities)` đã tồn tại **đúng cho ca này** ("legacy bootstrap workers carry capabilities but no skill_type").

Sửa: **skill type của một nhân viên số là giá trị SUY RA từ `worker_capabilities` (đã persist), qua MỘT phép dẫn xuất canonical.** Không thêm cột, không mở đường thứ hai.

- `workers/registry.py`: `save_to_db` bỏ cột (khớp writer canonical); `load_from_db` để trống field cho validator suy; **xoá** `_normalize_to_skill_type` + `_RETIRED_KIND_NORMALIZE` (dead — input của nó là cột vừa bị xoá); `worker_capabilities.capability_name` → **`capability`** (4 chỗ, DDL là `capability`).
- `api/_worker_skill_type.py` (**file mới**, 47 dòng): `skill_types_by_worker` (MỘT query, không N+1) + `with_derived_skill_type`. Tách khỏi `routes_workers.py` vì router đó đã ở trần 400 LOC và đây là read-shaping, không phải routing.
- `routes_workers.py` / `routes_workers_admin.py`: shape response **không đổi** (field `skill_type` vẫn có, giá trị suy ra); write path bỏ cột nhưng **vẫn validate** `skill_type` của request (không silent-accept).
- `ai/platform_context.py`: bỏ projection cột, suy `kind` từ capability mà **chính query đó đã join** ⇒ đường DB-first và đường registry-fallback không thể lệch (trước đây D-3 để BEST-EFFORT + degrade; nay hết bất định).
- `routes_recording.py` / `_provisional_recording_binding.py` / `scripts/seed_db.py` / `scripts/seed_browser_download_demo.py`: bỏ cột khỏi INSERT.
- ~40 seed test: bỏ cột + **cân lại tuple tham số** (transformer tự viết; verify **53/53** câu `INSERT INTO workers` có placeholder == số param và 0 câu còn `skill_type`).

**Phép dẫn xuất phải KHÔNG mất thông tin** — test parity DB↔code (`test_worker_sot_seed.py::TestParity`) bắt ngay 4 singleton `AgentKind` cũ suy ra `''`: capability của chúng có từ trước convention `<family>.<thing>` (`policy_check` không có dấu chấm) và 2 cái **cố ý khác** với prefix (`fetch_tax_data` là `action`, `map_columns` là `narrative`). Thêm bảng exact-capability **chép 1:1 từ chính khai báo `skill_type=` trong `_BOOTSTRAP`** (ghi rõ trong comment: đây là ghi lại khai báo đã có, không phải quyết định taxonomy mới). Verify: `bootstrap parity mismatches: []`.

> Nợ: `TD-0372` — đây là **bridge**, không phải thiết kế cuối. T-2 thay bề mặt `/workers` theo contract (job_role) rồi bỏ field.

### 3.3 [P0] `worker_invocations`: `worker_id` NOT NULL + `tenant_id` NOT NULL gặp writer kế thừa

Tái hiện: `psycopg.errors.NotNullViolation: null value in column "tenant_id"`. Thu đủ mẫu: **5 writer** (`workers/runtime.py:561`, `specs/worker_invocation_writes.py`, `replay_engine.py:314` — chỗ này truyền **`tenant_id or None`**, tức NULL tường minh, `activities/governance.py`, `api/_run_lifecycle_service.py`). Root cause theo tầng: T-33 thêm `tenant_id TEXT NOT NULL DEFAULT ''` (default **chỉ** áp khi cột bị **bỏ khỏi** INSERT) và giữ `worker_id NOT NULL + FK` (TD-0154 **không** port).

Sửa một lần ở tầng writer, dùng chính khuôn T-33 prescribe (§5.3 handoff migrations: *"hoặc dùng sentinel đã seed như `__governance__`"*):
- mọi writer bind `tenant_id or ""` ('' = untagged, khuôn repo-wide của `sessions.tenant_id`/`audit_events.tenant_id`) — **không bao giờ NULL tường minh**;
- `_UNATTRIBUTED_WORKER_ID` (hằng MỚI, một chỗ) thay cho `worker_id=NULL`: node động vẫn **ghi được** invocation (v2 từng mất im lặng — chính lỗi TD-0154 sinh ra), danh tính node vẫn ở `task_id` + `display_name_at_decision` + `skill_id`;
- `api/_run_lifecycle_service.py` (rerun) trước đây **bỏ hẳn `worker_id`** khỏi INSERT ⇒ nay bind qua **cùng resolver** (`_is_registered_worker`), không nhân bản logic.

Bằng chứng: `test_ma0_runtime.py` + `test_ma2_contributions.py` **27 passed** (trước: 13 + 10 đỏ).
> Nợ `TD-0373`: dồn node vô-chủ vào sentinel governance làm **nhoè telemetry per-worker** — T-26 seed `__unattributed__` riêng hoặc mở lại nullable kèm ADR.

### 3.4 [P0] `workflows.status`: `'active'` không còn trong từ vựng v3

`chk_workflows_status` = `('draft','tested','published','deprecated','archived')`. `enum_values.workflows.status` của map nói `active → published`, nhưng **mọi agent 0b cố ý không áp** (runtime-ai D-5, tests-a A-6: "đổi giá trị dữ liệu, không phải đổi tên") và T-33 chỉ áp cho seed template của chính nó (D-8). Hệ quả thấy được: `Usecase team seeding failed (non-fatal): … violates check constraint "chk_workflows_status"` lặp ở mọi lần boot app trong test.

Áp đủ cho **7 site production** (`ai/builtin_usecase_teams` ×2, `ai/activate_flow` ×2 — gồm cả câu **ĐỌC** `WHERE status='active'`, `api/routes_workflows` ×2, `api/_dataset_read_access`, `cross_domain/enterprise_service` ×2) + **6 file test**. Đọc và ghi đổi **cùng lúc** (nếu chỉ đổi writer thì activate sẽ không tìm thấy workflow nào). Nợ `TD-0376` cho T-41 ETL.

### 3.5 [P0] FK recording đổi đích: `skill_recordings.skill_id → skills(id)`

v2 trỏ `agents(agent_id)`. **Không writer production nào ghi `skills`** (factory thật là proposal/compose — T-2/T-31), nên lane dạy-recording v1 tạo hàng `workers` rồi INSERT recording ⇒ `ForeignKeyViolation`.

Chính comment sẵn có trong `routes_recording.py` chỉ ra phía đúng: *"Legacy v1 remains skill-owned. The v2 provisional lane deliberately does not manufacture a placeholder skill: proposal is the sole skill factory"* ⇒ lane v1 **là** chủ của parent. Thêm `_recording_shared.ensure_skill_row` (một helper, dùng ở `routes_recording` + `_provisional_recording_binding`) tạo **cả hai** parent: hàng `workers` (cho `session_worker_binding`/vault) và hàng `skills` (cho recording). 4 seeder test cũng seed parent mới. Nợ `TD-0375`.

### 3.6 [P0] `_V2_WORKERS_PREFIX` trỏ route không tồn tại (fe-infra P0-2)

`_v2_shapes.py:250` sinh `ws_url`/`poll_url` dưới `/v2/setup/workers/` còn router đăng ký ở `/v2/setup/skills/` (verify cả hai phía: `routes_v2_recording.py:37+`, `routes_v2_setup.py:177+`, prefix `/v2/setup`). FE **không hardcode** URL này (nhận từ response, chỉ validate tiền tố `/v2/`) nên sẽ chấp nhận rồi 404 ⇒ live-view không mở được. Đổi 2 hằng (`_ENGINE_SKILLS_PREFIX`, `_V2_SKILLS_PREFIX`) + 4 docstring nói sai về `/v1` (prefix đó đã bị strip theo ADR-0069 §3).
**fe-infra P0-1 (11 route lệch path-param ↔ signature) đã được agent khác đóng trước khi tôi đo**: scan AST toàn `services/api/*.py` → **0 mismatch**.

### 3.7 [P1] B1–B7: 7 cặp producer/consumer lệch khoá (tests-a §5, tests-b2 §B7)

| # | Lệch | Phía chọn + lý do |
|---|---|---|
| B1 | producer `flow_execution_summary` trả `llm_workers`, consumer `activate_flow:442` đọc `llm_skills` ⇒ KeyError | **`llm_skills`**: tham số truyền vào là `skill_specs` (node), nên nó đếm **skill**. Đổi key + param + docstring + 4 assert test |
| B2 | `trial_recording:101` ghi `_session_skill_map`, mọi consumer (`live_fetch._resolve_session_worker_map`, `recording_fetch`) đọc `_session_worker_map` ⇒ lane trial mất binding | **`_session_worker_map`**: giá trị map là **worker id hàng sổ** (`browser_recording_bindings` đọc `session_worker_binding`). Đổi **cả chuỗi** 22 chỗ / 6 file: `routes_teams_trial` → `trial_runner` → `trial_recording`, + `_build_session_skill_map` → `_build_session_worker_map` |
| B3 | 4 call site gọi `vault.bind_skill`/`unbind_skill`, vault định nghĩa `bind_worker`/`unbind_worker` ⇒ AttributeError | tên **theo nơi định nghĩa** (hàng sổ, bảng `session_worker_binding.worker_id`); giá trị truyền vẫn là id trên path (một id hai vai, đúng v2) + comment đặt tên seam để không ai "sửa lại" |
| B4 | `_runs_dag_builders:175` đọc `spec.get("worker_id")` trên một `skill_spec` ⇒ `skill_spec_id` luôn rỗng | **`skill_id`** (schema `required:["skill_id"]` + `additionalProperties:false` ở cả 2 schema) |
| B5 | `browser_worker:282` `WHERE id=%s AND worker_id=%s` trên `skill_recordings` (DDL: `skill_id`) | cột theo **DDL** |
| B6 | route `/runs/{id}/skill-work` ↔ handler `get_run_worker_work` | đổi handler → `get_run_skill_work` + sửa docstring test trỏ sai file |
| B7 | `operations/base.py` set `exc.worker_id`, `trial_recording:120` đọc `getattr(exc,"skill_id")` ⇒ id bị bỏ im lặng | id mà exception mang là **worker hàng sổ** bound với session (verify 3 raise site); failure dict cần **skill của node** ⇒ dùng biến local `skill_id` (hàm replay **đúng một** spec) + comment giải thích v2 đã trộn hai vai |

### 3.8 [P1] `departments_store` đọc bảng đã không tồn tại (migrations §5.1)

4 câu SQL trỏ `departments`; v3 là `org_units` (tenant-scoped, PK `id`, `UNIQUE(tenant_id, slug)`). Store này là **catalog cấp nền tảng** và API của nó không có tenant ⇒ dùng tenant untagged `''` (khuôn `''` của repo). Vì v3 **cố ý không seed** `org_units` từ migration, store **tự seed-on-first-use** (`_ensure_seeded`, idempotent) — nếu chỉ vá phía đọc thì mọi **ghi** của admin sẽ 404 trên bảng rỗng (nửa-hoạt-động âm thầm). Nợ `TD-0374` cho T-1.

### 3.9 [P1] `services/iso42001` không nằm trong scope agent nào (runtime-core §6.3)

2 probe tồn-tại-file trỏ đường dẫn đã bị `git mv`: `clause_b_metadata.py:14` (`services/runtime/agent_types`) và `self_assess.py:22` (`services/runtime/agents/patterns/...`). Hệ quả: tự đánh giá ISO 42001 báo **"gap"** giả và hạ điểm maturity — silent-wrong. Bắt bằng verifier chung (quét **mọi** string literal dạng đường dẫn repo trong `services/`+`scripts/`, so với đĩa): 53 hit, chỉ **2** là thật, phần còn lại là placeholder selftest / path tổng hợp trong test.

### 3.10 [P0/P1] 5 lỗi silent-wrong KHÔNG có trong handoff nào — gate T-20 tự tìm ra

Khi dựng gate và chạy codemod `--dry-run` lên cây **đã codemod** (dùng idempotency như **máy phát hiện**, không phải cổng — map không thể biểu đạt "đừng đổi URL bên thứ ba"), 35 file được báo. Triage từng chỗ ⇒ 4 lỗi thật + 1 từ hydrator:

1. **[P0]** `services/notifications/templates/defaults.yaml:44,50` — key template còn `agent_type_proposal_{approved,rejected}` còn producer đã phát `event_type="skill_type_proposal_{approved,rejected}"` (`routes_skill_type_proposals.py:404,472`) ⇒ **tra template MISS ⇒ thông báo duyệt/từ chối loại kỹ năng render rỗng**. Sửa key + copy hướng người dùng ("agent-type" → "loại kỹ năng", R-1 cấm chữ "agent" trong copy).
2. **[P1]** `routes_teams_drafts.py:161` — `cfg_by_id[r.get("skill_id")]` trong khi `SELECT worker_id, config_json FROM workers` ⇒ key luôn `None` ⇒ **fallback global của hydrate-recording không bao giờ resolve** (wizard resume hiện "cần dạy lại" dù binding có thật). Rule node-scope áp lên một hàng roster.
3. `services/notifications/recipients.py:18` — docstring còn `AGENTOPS_DB_URL` (env đã đổi).
4. `test_kb_ingest_retrieve.py:570` — docstring `GET /v1/tools` (route nay `/tools`).
5. `test_recording_discard.py` `_put_active` — double chỉ mang `worker_id` còn route discard scope theo `rec["route_key"] or rec["skill_id"]` (producer `routes_recording.py:438-447`) ⇒ **mọi discard 404**.

### 3.11 [P1] 3 test double / fixture lệch hợp đồng với production

`test_d4_*`: `{"workers": [...]}` làm team proposal (consumer `_hydrate_recording_bindings` đọc **`"skills"`** — producer `ai/team_compose.py:392`; tests-b1 §6.3 đã chốt); `test_helm_secret_placeholder_guard`: `CHARTS` trỏ `agentos-*` mà `infra/helm` còn chart dir v2 (toạ độ triển khai của T-35 — `naming-ignore` + nợ `TD-0380`); `test_phase1_*`: URL `/runs/{id}/worker-work` (route là `/skill-work`).

### 3.12 [P2] Cổng code-health tự đỏ 198 error ⇒ mất tác dụng (contracts O-1, api F6)

Sửa ở tầng predicate, không ghi baseline từng file: `is_generated_file()` (`contracts/generated/**`, `*.gen.ts`, `*_gen.py` — kích thước do generator quyết, drift đã có cổng riêng `make contracts-check`) + `is_vendor_path()` (`node_modules`, `.venv`, `dist`, cache) + loại vendored tree khỏi `find` của whole-repo mode. **KHÔNG** ghi 4 file generated vào `.code-health-size-baseline.tsv`: baseline là ratchet cho nợ legacy, còn output generated **được phép lớn thêm** khi hợp đồng lớn thêm ⇒ baseline sẽ tạo gate đỏ giả mỗi lần thêm endpoint.

### 3.13 [P1] `contracts/naming-map.json` — vá lỗ hổng mà 3 agent độc lập đã báo

3 agent (runtime-core §6.2, runtime-ai D-1/OQ-6, tests-a §7 / tests-b1 B1-3) **đều** phải tự vá bản copy trong `/tmp` vì map thiếu cùng một thứ ⇒ §13.3 luật 2 lần: fix ở tầng map.

| Thêm | Số | Vì sao (bằng chứng trên code thật) |
|---|---|---|
| rule **HOA** trước 3 rule rộng `AGENTS`/`AGENT`/`Agent` | **14** | `_SKILL_TYPES` (registry loại kỹ năng), `USECASE{1..5}_SKILL_SPECS`, `_SKILL_SCHEMA_FILE`, `SKILL_TYPE_PROPOSALS_PATH`, `WORKER_INVOCATION*`, `AGENT_ID` node/roster. Thiếu chúng thì rơi xuống `AGENT→WORKER` và sinh `_WORKER_TYPES` (production đã từng bị đúng lỗi này) |
| rule **camel node-scope** `Agent(s)→Skill(s)` (có `paths`) | **2** | file `.json`/`.yaml` **chỉ** nhận rule `scope:"all"`, mà `AgentSpec→SkillSpec` là `scope:"ts"` ⇒ `"title": "Agent spec"` trong `specs/schemas/*.json` rơi xuống `Agent→Worker` ra `"Worker spec"` (runtime-core §5.6) |
| **fragment** `api_paths` (không mang tham số) | **10** | path trong mã nguồn hầu hết là f-string: pass node-scope chạy trước đã đổi `{agent_id}`→`{skill_id}` nên entry dạng **template đầy đủ** không còn khớp. Engine sắp DÀI NHẤT trước nên fragment ngắn không thắng entry cụ thể |
| glob `node_scope_paths` cho `services/api` | **19** (thay cho liệt kê 31 tên) | runtime-ai OQ-6 + api D1: 31 file ngoài `routes_teams*`/`routes_builder*` mang token node-semantic; để roster scope sinh cặp tự mâu thuẫn `skill_spec` + `worker_id` |
| `node_scope_notes` | 4 ghi chú | khoá id của dict `skill_spec` là `skill_id` ở **mọi** path; `services/tests/**` không có entry riêng (scope test = scope module production nó gọi); `services/iso42001/**` sửa theo `python_modules`, không theo `identifiers` |
| `known_exceptions_in_node_scope` | +4 seam | `worker_invocation_writes.py` (node scope nhưng hàng sổ), `recording_live_store.py` (cột `skill_id` thắng scope file), `SessionNotBoundError.worker_id`, `_session_worker_map` |
| `apply_order` + `api_path_rules` | +4 dòng luật | nói rõ đây là **MỘT lượt quét** (match trái nhất thắng; cùng vị trí thì nhóm trước thắng) và **CẤM engine 2 pha** — engine 2 pha biến `AgentOps` → `AgentOS` → `WorkerOS` (đã xảy ra thật ở chặng 0b) |

Verify sau khi vá: `python3 -m json.tool` OK · `apply_naming_map.py --selftest` **42/42**.

### 3.14 Gate T-20 — thiết kế + vì sao không dùng allowlist

`scripts/legacy_name_gate.py` (202 dòng) + 2 hook-point trong `lint-guardrails.sh` (whole-repo **và** staged). Tách file vì danh sách token / allowlist / cây loại trừ **phải đến từ MỘT nguồn** `contracts/naming-map.json`; gõ lại trong bash là fork chính thứ map tồn tại để chặn.

- **Check 1** — 0 định danh v2 (`agent*`/`archetype*`/`agentops*`, 3 dạng snake/UPPER/Camel) trong `services/` + `apps/`, 11 phần mở rộng code/config.
- **Check 2** — 0 **câu lệnh** SQL rename trong `services/runtime/migrations*`. Khớp `RENAME\s+(TO|COLUMN|CONSTRAINT)` thay vì `\bRENAME\b`: bản `\bRENAME\b` báo **17 dòng văn xuôi** của chính migration tree đang giải thích "v3 không có rename". *(Lần đầu tôi viết glob `migrations/**` — pathlib khớp **thư mục** ⇒ check rỗng âm thầm; negative test phát hiện, đã sửa thành `migrations/**/*.py|sql` và nay phủ 84 file.)*
- **Được chừa**: `keep` + `env_carve_out` + `metric_carve_out` + `brand_tokens` values của map · `exclude_paths` của map (`services/ui/**`, `migrations*`, `etl_v2/**`, `docs/**`) · vendored/generated/lock · `.md` (văn xuôi, cùng lý do map loại `docs/**`).
- **Escape** = `naming-ignore` **kèm lý do trên cùng dòng** — không phải allowlist file. Lý do: allowlist tập trung sẽ phình và không nói được *vì sao*; marker inline tự tài liệu hoá, khớp khuôn `# guardrail-ignore` đã có (§6.1), và reviewer thấy ngay lý do cạnh dòng. Hiện có **18 marker**, mỗi cái là một tham chiếu lịch sử có chủ đích (tên cột v2 mà comment đang giải thích, alias token người dùng ghi trong `scoring/conversation.py`, tên chart v2 của T-35, đường dẫn `docs/**` trong docstring).

---

## 4. Quyết định tự chọn (Autonomous Decisions) — 3 cái **đổi hành vi**, đọc kỹ

| # | Quyết định | Đổi hành vi? | Căn cứ + đường lùi |
|---|---|---|---|
| D-1 | skill type của worker là **giá trị suy ra** từ capability, không persist | **CÓ** — `POST/PUT /workers` nhận `skill_type` nhưng không lưu; đọc lại là giá trị suy ra | contract + ADR-0058 §6 + OQ-22 đều nói `Worker` không có field này; khuôn dẫn xuất đã tồn tại và được viết đúng cho ca này; writer canonical `migrations_run` đã bỏ cột. Parity test chứng minh dẫn xuất **không mất thông tin** trên toàn roster. Nợ `TD-0372`, T-2 đóng |
| D-2 | invocation của node vô-chủ ghi dưới sentinel `__governance__` | **CÓ** — telemetry per-worker bị nhoè cho node động | T-33 §5.3 prescribe đúng cách này; phương án còn lại là **mất** invocation (lỗi TD-0154 đã sửa ở v2) hoặc nới schema (trái SDD 2.3). Nợ `TD-0373` nêu rõ cách đóng |
| D-3 | `workflows.status` `'active'` → `'published'` ở 7 writer **+ 1 reader** | **CÓ** — giá trị dữ liệu | `enum_values` của map + `chk_workflows_status` **reject** `'active'`. Phải đổi reader cùng lúc, nếu không activate không tìm thấy workflow. Nợ `TD-0376` cho ETL |
| D-4 | `org_units` catalog: tenant `''` + seed-on-first-use trong store | không (phục hồi hành vi v2) | v2 migration seed bảng; v3 cố ý không ⇒ nếu chỉ vá đọc thì ghi 404. Nợ `TD-0374`, T-1 xoá bridge |
| D-5 | lane recording v1 tạo **cả** hàng `skills` | không (phục hồi hành vi v2) | FK đổi đích; comment sẵn có của route chỉ rõ lane v1 là chủ parent. Nợ `TD-0375` |
| D-6 | cổng FE chạy Node 20, **không** pin `engines` | không | CI đã `node:20` (verify `.gitlab-ci.yml`); pin chỉ làm máy Node 26 đỏ mà không chạm gốc. Nợ `TD-0379` |
| D-7 | whitelist dev-cred của `secret-scan.sh` giữ **cả hai** brand | không | thu hẹp ⇒ BLOCK giả trên `install-all.sh:128` (toạ độ T-35) ⇒ dụ `--no-verify`. **Không nới pattern nào**. Nợ `TD-0381` |
| D-8 | gate T-20 dùng marker `naming-ignore` inline, không allowlist file | không | §3.14 |
| D-9 | gate T-20 bỏ qua `.md` trong `services/` | không | văn xuôi, cùng lý do map loại `docs/**`. Brand trong `services/oss-toolkit/**/*.md` là **tên package đã publish** ⇒ nợ `TD-0401`, không phải việc của gate |
| D-10 | **xoá** `test_migration_archetype_rename.py`, không rename | không | chủ đề (migration RENOM `kind→archetype`) bị T-33 xoá có chủ ý; gate `grep RENAME = 0` là thứ thay thế nó. Giữ file = test một thứ không tồn tại |
| D-11 | 4 test module viết lại theo cơ chế v3 thay vì chỉ sửa import | không (giữ **cùng** bảo đảm) | §3.1 — sửa import sang module không tồn tại là bịa; nới/xoá assert là làm xanh giả. Mỗi bảo đảm v2 có một bảo đảm v3 tương đương, ghi rõ trong docstring |
| D-12 | KHÔNG set `AGENTOS_TEST_DB_URL` cho lần chạy cổng | không | giữ **parity với baseline** (ở `a398a3f` biến đó cũng không set ⇒ cùng skip). Bật lane này sẽ sinh đỏ không thể baseline được. Seed của lane đã được sửa sẵn (§3.2) ⇒ nợ `TD-0403` để T-35 cấp biến trong `env.ci` |

---

## 5. Drift check (§13.4)

- **166 file** tôi ghi (`tmp/my-files-final.txt`), **tất cả** trace được về một nhóm ở §3 hoặc một deliverable của prompt chặng:

| Cây | File | Vì sao |
|---|---|---|
| `services/tests/**` | 94 | §3 — seed/double/assertion lệch hợp đồng hoặc lệch DDL (37 câu `INSERT INTO workers`, 31 seed `workflows.status`, 4 module viết lại) |
| `services/runtime/**` | 23 | §3.2/§3.3/§3.7/§3.8 — registry, writer invocation, departments_store, boundary B1–B7 |
| `services/api/**` | 16 | §3.2/§3.5/§3.6/§3.10 — `/workers` derive, `_v2_shapes`, recording lane, hydrator |
| `templates/*.json` | 17 | brand `$schema` marker `ho-agentops` → `ho-agentos` (cây này không nằm trong scope agent nào) |
| `contracts/generated/**` | 4 | `make contracts-check` regenerate — `git diff` **rỗng** (byte-identical với output T-34) |
| `services/notifications/**` | 2 | §3.10 — key template `skill_type_proposal_*` + copy người dùng |
| `services/iso42001/**` | 2 | §3.9 — 2 probe đường dẫn đã bị `git mv` (không agent nào nhận cây này) |
| `scripts/**` | 5 | deliverable: `lint-guardrails.sh` + `legacy_name_gate.py` (MỚI) + `codemod/apply_naming_map.py` (F401) + 2 seed script |
| `contracts/naming-map.json` | 1 | deliverable §3.13 |
| `docs/techdebt/TECHDEBT.md` + handoff này | 2 | deliverable |
- 4 file `contracts/generated/**` bị `make contracts-check` regenerate: `git diff --stat -- contracts/generated` **rỗng** ⇒ byte-identical với output T-34, không phải thay đổi của tôi.
- 2 file MỚI, cả hai có lý do kiến trúc (không phải vẽ vời): `scripts/legacy_name_gate.py` (deliverable gate T-20; tách khỏi bash để map là MỘT nguồn) · `services/api/_worker_skill_type.py` (tách khỏi router đang ở trần 400 LOC).
- 1 file XOÁ: `services/tests/test_migration_archetype_rename.py` (D-10).
- **Không** thêm cờ cấu hình, tham số, endpoint, trang/tab, hay thư viện nào. `services/requirements.txt`, `pyproject.toml`, `package.json` **không đổi** ⇒ không có mục Context7 nào cần verify ở chặng này (0 dependency mới/đổi).
- Ratchet size: 7 file legacy chạm tới đều **≤ ceiling cũ** (§2.6) — phải gấp comment lại nhiều lần để không nới một dòng nào.

---

## 6. Việc BẮT BUỘC của chặng sau

| Ai | Việc | Ledger |
|---|---|---|
| **T-26** | `runs.workflow_version_id SET NOT NULL` sau khi `create_run` ghim version — **chặn go-live** | `TD-0382` |
| **T-26** | sentinel `__unattributed__` riêng (hoặc ADR mở lại nullable) để telemetry per-worker không bị nhoè | `TD-0373` |
| **T-1** | seed cây tổ chức thật → **xoá** `_PgDepartmentStore._ensure_seeded` + cho store nhận `tenant_id` | `TD-0374` |
| **T-2** | thay bề mặt `/workers` theo `contracts/openapi` (job_role) → bỏ field `skill_type` + bỏ bridge dẫn xuất | `TD-0372` |
| **T-2 / T-31** | nắm vòng đời `skills` → bỏ `ensure_skill_row` khỏi lane recording | `TD-0375` |
| **T-41** | ETL dịch `workflows.status` `active→published`; dịch mọi marker wire/persist ở runtime-core §6.4 | `TD-0376` |
| **T-35** | đổi **đồng thời** chart dir + release + service + namespace + host + image tag + 17 selector Grafana; cấp `AGENTOS_TEST_DB_URL` trong `env.ci`; sau cutover bỏ cặp dev-cred v2 khỏi whitelist | `TD-0380`, `TD-0381`, `TD-0403` |
| **B (Builder)** | quyết số phận `services/ui/**` (xoá khỏi repo `agentos` hay allowlist vĩnh viễn) | `TD-0407` |
| **B / owner OSS** | quyết tên package `agentops-eval-framework` / `agentops-casan-cli` đã publish | `TD-0401` |

---

## 7. Cách kiểm lại (một lệnh mỗi dòng, không cần phán đoán người)

```bash
# môi trường
kubectl port-forward -n ho-agentops-infra pod/postgres-postgresql-0 5455:5432 &
export AGENTOPS_TEST_PG_URL='postgresql://<user>:<pass>@127.0.0.1:5455/agentos_test'   # carve-out ADR-0069 §6
export AGENTOS_DB_URL="$AGENTOPS_TEST_PG_URL"

.venv/bin/python -m services.runtime.migrate                 # ×2 trên DB trắng ⇒ "schema up to date"
.venv/bin/python -m pytest services -q -ra --timeout=600     # đỏ còn lại phải ⊆ TD-0363
python3 scripts/legacy_name_gate.py                          # exit 0 — gate T-20
bash scripts/lint-guardrails.sh                              # 2 error == baseline TD-0368
bash scripts/secret-scan.sh --all                            # BLOCK=0
make contracts-check                                         # exit 0
.venv/bin/python scripts/codemod/apply_naming_map.py --selftest   # 42/42 sau khi vá map
cd services/ui-v2 && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npx vitest run && npx tsc --noEmit
```

Negative test của gate (chạy để chắc xanh không phải im lặng):

```bash
printf '\n# probe: agent_id = "x"\n' >> services/api/routes_workers.py
python3 scripts/legacy_name_gate.py            # phải in finding + exit 1
git checkout -- services/api/routes_workers.py # hoặc xoá dòng probe
printf '\n_P = "ALTER INDEX x RENAME TO y"\n' >> services/runtime/migrations/index_hygiene.py
python3 scripts/legacy_name_gate.py            # phải in [RENAME] + exit 1
```

---

## 8. Việc KHÔNG làm (đúng phạm vi)

- Không chạm `infra/helm` chart/release/namespace/host, `infra/grafana` selector `service_name` (**T-35**) — chỉ sửa **test** trỏ tên chart, kèm `naming-ignore` + ledger.
- Không thêm cột/bảng, không nới CHECK/FK nào để làm test xanh. Mọi lệch DB↔code sửa ở **tầng writer/reader**.
- Không nới assert, không `skip`/`xfail`, không nuốt lỗi, không hạ ngưỡng. 4 test module viết lại đều giữ **cùng bảo đảm** với bản v2 (§3.1, bảng đối chiếu).
- Không sửa `services/ui/**` (legacy, `exclude_paths`), `services/runtime/etl_v2/**`, `docs/**` (ngoài `TECHDEBT.md` + handoff này).
- Không chạy E2E qua kind / golden-gate (chặng này là tích hợp đơn vị + cổng tĩnh; E2E thật là chặng sau theo rules §5.8).
- Không commit, không push.

---

## 9. Phụ lục — 2 công cụ verify tự viết, nên dùng lại ở chặng sau

1. **Import sweep** — `importlib.import_module` **mọi** module `services.**` rồi phân loại lỗi bằng `traceback.extract_tb` (file sinh lỗi, không phải file import). Bắt được thứ `compileall` **không** thấy: module đã bị xoá, tên bind sai giữa scope.
2. **Stale path-literal scan** — quét mọi string literal dạng `services/...|scripts/...|contracts/...|infra/...` trong `.py` và so với đĩa. Bắt `services/iso42001` (§3.9) mà không agent nào thấy, vì `git mv` không làm chuỗi gãy.
3. **Workers-INSERT validator** — nối các literal SQL liền kề, so số placeholder với độ dài tuple tham số, và chặn `skill_type` trong cột list. Đã chạy: **53/53** câu hợp lệ. Lỗi nó bắt (SQL đổi mà tuple không đổi) là loại `compileall` + `ruff` đều im lặng.
