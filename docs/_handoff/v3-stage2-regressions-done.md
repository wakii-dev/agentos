# v3 stage-2 — đóng 20 test đỏ do nhánh — handoff

> Nhánh `feat/v3-golden2-leave-cowork` · baseline sạch `/tmp/wt-head` @ `39bce9d` (chỉ đọc)
> Specs: `docs/specs/v3-teach-byot.html` (AD-1…AD-4, O-3…O-7) · `docs/specs/v3-device-execution.html`
> **KHÔNG commit, KHÔNG push, KHÔNG deploy, KHÔNG chạm cụm kind.**
> Trạng thái: **XONG** — 20/20 test trong `docs/_handoff/.regressions-tmp.txt` xanh (§4).

## 0. Kết quả một dòng

| | |
|---|---|
| 20 test được giao | **20 passed, exit 0** (`-n 0`, PG thật — §4) |
| Phân loại | **(A) hợp đồng đổi có chủ đích: 19** · **(B) hồi quy thật: 1** |
| Nhóm nguyên nhân | **5** (không phải 20 lỗi rời) |
| Test đỏ *thực sự* trong 20 | **19** — 1 test (`test_cancel_run_parked_awaiting_login_is_allowed`) là **nhiễu hạ tầng PG**, không phải hồi quy (§3.6) |
| Phát sinh cùng nhóm, ngoài danh sách | **+5 test** (`test_workflow_lifecycle_api` 4 · `test_proof_lifecycle_e2e` 1) — đã xử cùng gốc |
| Không nới assertion / không skip / không xfail | ✅ — mỗi bản sửa (A) **siết thêm** một assertion mới; (B) sửa CODE + 3 pin đỏ-khi-gỡ |
| guardrails toàn repo | **PASSED WITH WARNINGS** (0 BLOCKED, 61 warning) |
| ruff trên file đã sửa · secret-scan | **All checks passed** · **CLEAN** (BLOCK=0 WARN=0 INFO=0) |
| Cần B quyết | **1 việc** (không chặn 20 test này) — §6 |

---

## 1. Bảng phân loại — `test | nhóm | A/B | gốc | sửa | bằng chứng`

### Nhóm G1 · Vốn từ quyền `devices.*` (A)

| Test | A/B | Gốc (file:dòng) | Sửa | Bằng chứng |
|---|---|---|---|---|
| `test_rbac_matrix.py::TestCatalogCompleteness::test_every_migrated_tuple_has_a_permission` | **A** | `services/api/permissions.py:39,293` splice `device_permissions(...)`; spec ở `services/api/_device_permissions.py` | thêm `devices.link` (`_ALL_VALID_ROLES`) + `devices.manage` (`_ADMIN_ONLY`) vào `_EXPECTED_DEFAULTS` | handoff `v3-device-be-done.md` **IR-D1** ("⛔ P0, API không boot được nếu thiếu"); spec `v3-device-execution` O-1/O-6; ADR-0066 §2 |
| `test_rbac_matrix.py::TestCatalogCompleteness::test_admin_floor_flag_matches_admin_class` | **A** | cùng trên — `devices.manage` khai `admin_floor=True` | thêm `devices.manage` vào `_ADMIN_CLASS` | `_device_permissions.py` docstring: *"IT only … an admin can never be removed from the only permission that can retire a lost laptop belonging to someone else"* |
| `test_rbac_open_to_all.py::TestRegistryMarking::test_exactly_the_intended_perms_are_open_to_all` | **A** | cùng trên — `devices.link` khai `open_to_all=True` | thêm `devices.link` vào `_OPEN_TO_ALL` | như trên; đã kiểm bằng lệnh: `default_roles == tuple(sorted(VALID_ROLES))`, `admin_floor=False` ⇒ thoả cả 4 assertion khác của class |

### Nhóm G2 · Thẻ hội thoại chưa biết trạng thái `awaiting_login` — **HỒI QUY THẬT (B)**

| Test | A/B | Gốc (file:dòng) | Sửa | Bằng chứng |
|---|---|---|---|---|
| `test_chat_cards_schema.py::test_run_phase_vocabulary_is_the_runs_status_check_constraint` | **B** | `_status_vocab.py:118-124` thêm `awaiting_login` vào `runs.status`, nhưng `ai/chat_card_schema.py:63 RUN_PHASES` **không học theo** | **sửa CODE** ở 3 chỗ cùng một tầng (xem dưới) | spec O-5 (*"trạng thái `awaiting_login` (degrade-to-resolvable), thông báo Portal + Cowork"*); handoff `v3-teach-byot-byot-done.md` D-5 |

**Vì sao là (B), không phải nới test:** test này là **contract test** ép "vốn từ thẻ ≡ CHECK của DB". Vế DB đúng; vế thẻ thiếu. Hệ quả thật, không chỉ test:

1. `ai/chat_cards.py:439` — `normalised = phase if phase in RUN_PHASES else "running"` ⇒ ca làm **đỗ chờ đăng nhập** hiện ra ở chat là **"Đang chạy…"**. Đúng loại **silent-wrong** (§0 invariant 4) và **phá chính câu Chứng minh của O-5**: người dùng không bao giờ được bảo là phải đăng nhập.
2. `_PHASE_TEXT` thiếu copy ⇒ `status_text` rỗng.
3. `ai/chat_stream.py::relay_run_status` chỉ kết thúc lượt ở `awaiting_approval` ⇒ ca làm đỗ `awaiting_login` bị **poll tới `max_seconds`** (giữ HTTP mở) thay vì trả watch về client — trong khi `LOGIN_WAIT_TIMEOUT` là **2 giờ**.

**Sửa ở đúng tầng (một lần cho cả nhóm):**

| File | Thay đổi |
|---|---|
| `services/runtime/ai/chat_card_schema.py` | `RUN_PHASES` ⊕ `awaiting_login`; **thêm `PARKED_RUN_PHASES`** = `{awaiting_approval, awaiting_login}` cạnh `TERMINAL_RUN_PHASES` — một chủ duy nhất của câu hỏi "phase nào kết thúc lượt", nên một park-state mới không thể bị bỏ sót nữa |
| `services/runtime/ai/chat_cards.py` | `_PHASE_TEXT` ⊕ copy tiếng Việt (*"Đang chờ anh chị đăng nhập hệ thống liên quan để chạy tiếp…"*) |
| `services/runtime/ai/chat_stream.py` | `relay_run_status` park theo `PARKED_RUN_PHASES` (thẻ `approval` chỉ bắn cho `awaiting_approval` — `awaiting_login` không có phiếu duyệt nào) |

**3 pin đỏ-khi-gỡ (đã chứng minh, output thật):** gỡ bản sửa (bỏ copy + bỏ `awaiting_login` khỏi `PARKED_RUN_PHASES`) ⇒
```
FAILED test_chat_cards_schema.py::test_every_run_phase_has_vietnamese_copy
FAILED test_chat_cards_schema.py::test_a_parked_phase_is_in_the_vocabulary_and_is_not_terminal
FAILED test_chat_stream_frames.py::test_the_relay_parks_when_the_run_waits_for_the_person_to_sign_in
3 failed, 51 passed      →  phục hồi: 54 passed
```

### Nhóm G3 · `fetch_session(..., on_behalf_of)` — test double còn 3 tham số (A)

| Test | A/B | Gốc (file:dòng) | Sửa | Bằng chứng |
|---|---|---|---|---|
| `test_browser_worker_recording_cutover.py::test_recording_reads_session_via_endpoint` | **A** | `runtime_session_client.py:52-53` thêm tham số 4; `browser_worker.py:142-143` truyền `job.on_behalf_of` | double nhận `on_behalf_of=None` **và** assert nó được truyền thật (`== "finance.lead"`) | handoff `v3-teach-byot-byot-done.md` §3 (`browser_worker.py` · `runtime_session_client.py`); spec O-5 BYOT (a) |
| `test_browser_worker_recording_cutover.py::test_recording_session_forbidden_maps_to_code` | **A** | cùng trên | `boom()` nhận tham số 4 | như trên |
| `test_browser_worker_replay_failloud.py::test_handle_maps_replay_failure_to_ok_false` | **A** | cùng trên | lambda nhận tham số 4 | như trên |
| `test_browser_worker_replay_failloud.py::test_handle_success_still_returns_evidence` | **A** | cùng trên | double ghi lại + assert `on_behalf_of` | như trên |

**Chẩn đoán chính xác (không đoán):** double 3 tham số ⇒ `TypeError: … takes from 2 to 3 positional arguments but 4 were given` ⇒ bị `except Exception` của `_handle` bắt ⇒ `code="SESSION_FETCH_ERROR"`, **che** mã thật (`SESSION_FORBIDDEN` / `REPLAY_FAILED`). Đây là lý do triệu chứng trông như "đổi mã lỗi".
**Khuôn đã dùng:** đúng khuôn lát `byot` đã áp cho `test_live_fetch.py` (`fs.assert_called_once_with(..., None)` + comment nêu lý do) — không mở cách thứ hai.

### Nhóm G4 · Publish bắt buộc có nhân viên số chủ (A)

| Test | A/B | Gốc (file:dòng) | Sửa | Bằng chứng |
|---|---|---|---|---|
| `test_phase3_crud.py::TestWorkflowsCRUD::test_publish_workflow` | **A** | `services/api/routes_workflows.py:513-514` → `missing_owner_reason(wf)` ⇒ 422 `VALIDATION_ERROR` | gán chủ trước khi publish qua helper dùng chung | spec **O-7** (*Chứng minh: `workflows.worker_id IS NULL = 0` cho quy trình published*); handoff `v3-teach-byot-byot-done.md` **IR-3**; E2E `v3-e2e-api-done.md` check **o7b PASS** (422 qua ingress thật) |
| `test_phase3_crud.py::TestWorkflowsCRUD::test_workflow_versions` | **A** | cùng trên | như trên | như trên |
| `test_workflow_lifecycle_api.py::TestOwnership::test_a_stranger_in_the_same_tenant_cannot_deprecate` | **A** | cùng trên (qua helper `publish()`) | `make_workflow()` gán chủ | như trên |
| `test_workflow_lifecycle_api.py::TestTransitions::test_deprecate_requires_a_reason_and_records_it` | **A** | cùng trên | như trên | như trên |
| `test_workflow_lifecycle_api.py::TestVersions::test_diff_names_the_changed_step_and_the_added_input` | **A** | cùng trên | như trên | như trên |
| `test_workflow_lifecycle_api.py::TestVersions::test_publish_increments_the_version_instead_of_reusing_1_0_0` | **A** | cùng trên | như trên | như trên |
| `test_workflow_lifecycle_api.py::TestVersions::test_restore_is_denied_to_a_stranger` | **A** | cùng trên | như trên | như trên |
| `test_workflow_lifecycle_api.py::TestVersions::test_restore_publishes_a_new_version_and_leaves_history_intact` | **A** | cùng trên | như trên | như trên |
| `test_workflow_lifecycle_api.py::TestVersions::test_version_list_and_get_by_id_or_semver` | **A** | cùng trên | như trên | như trên |
| `runtime_proof/test_proof_orphan_schedule.py::test_proof_delete_workflow_leaves_zero_live_schedules` | **A** | cùng trên (gọi `publish_workflow()` trực tiếp) | gán chủ trước `publish_workflow` | như trên |

**+4 test cùng gốc, KHÔNG có trong danh sách 20** (cùng một `publish()` helper, cùng 422): `TestTransitions::test_unarchive_is_admin_only_and_needs_a_reason` · `TestTransitions::test_archive_refuses_before_the_grace_window_and_admin_can_force` · `TestTransitions::test_archive_is_blocked_while_an_enabled_schedule_references_it` · `TestCloneLineage::test_clone_records_based_on_and_the_forked_version`. Một bản sửa đóng cả 14.

**Vì sao (A) chứ không phải nới cổng:** cổng là **đúng chủ đích**, có 3 nguồn độc lập — spec O-7, IR-3, và E2E o7b đã đo qua ingress thật. Sửa code để test xanh = gỡ invariant của spec.

**Cách sửa (không phải đi vòng cổng):** sản phẩm ghi chủ ở **`POST /teach/{sid}/activate`** (`routes_teach.py:114 _bind_workflow_owner`, `worker_id` **bắt buộc**). Bề mặt `/workflows` (T-28) **không có động từ gán chủ** (đã grep: `WorkflowCreateBody` chỉ có `name/description/domain/owner_role/definition`), nên test tạo quy trình qua `POST /workflows` **không có API nào** để làm nó publish được. Vì vậy:

* thêm **một** module dùng chung `services/tests/_workflow_owner_support.py::give_workflow_an_owner` (DRY §6.4 — 4 suite cần nó), đóng vai **writer đó**, đúng vai mà `test_workflow_lifecycle_api.set_definition` đã đóng cho writer của wizard (tiền lệ có sẵn trong chính file, kèm lý do);
* **và siết thêm một test mới** để cổng không thể bị gỡ âm thầm:
  `TestTransitions::test_publish_refuses_a_workflow_with_no_digital_employee_owner` — tạo quy trình **không** gán chủ ⇒ 422 + `code=VALIDATION_ERROR` + câu tiếng Việt chứa "nhân viên số" + hàng vẫn `draft` + `worker_id IS NULL`, rồi gán chủ ⇒ 200.
  **Đỏ-khi-gỡ (output thật):** xoá 2 dòng cổng ở `routes_workflows.py:513-514` ⇒
  `FAILED test_workflow_lifecycle_api.py::TestTransitions::test_publish_refuses_a_workflow_with_no_digital_employee_owner — 1 failed, 39 passed`; phục hồi byte-identical (`cmp` xác nhận) ⇒ **40 passed**.

Worker fixture để `visibility='personal'` (default DDL) **có chủ ý**: helper nói về *quyền sở hữu*, không mở rộng *ai được chạy* (`workers/membership.py`) — tránh chạm vùng AD-1 đang chờ xử.

### Nhóm G5 · `POST /sessions/{id}/capture` trả thêm `resumed_runs` (A)

| Test | A/B | Gốc (file:dòng) | Sửa | Bằng chứng |
|---|---|---|---|---|
| `test_routes_sessions_runs_characterization.py::test_capture_then_get_reports_captured_status` | **A** | `services/api/routes_sessions.py:262` — `return {... "resumed_runs": resumed}`; HEAD **không có** field này (`git show HEAD:… | grep -c resumed_runs` = **0**) | cập nhật assertion **vẫn so khớp CHÍNH XÁC cả dict** (characterization test ⇒ không nới thành `>=`/subset) + comment nêu nguồn | handoff `v3-teach-byot-byot-done.md` §3 (hook capture, `routes_sessions_resume.py`); E2E `v3-e2e-api-done.md` **o5e** `resumed_runs=[]` và **o5f** `resumed_runs=['run_2deaaeed202f4ed7']` |

### Nhóm G6 · KHÔNG phải hồi quy — nhiễu hạ tầng PG

| Test | Kết luận | Bằng chứng |
|---|---|---|
| `test_routes_sessions_runs_characterization.py::test_cancel_run_parked_awaiting_login_is_allowed` | **Không sửa gì** — test này **xanh** khi PG khoẻ | Lần đỏ đầu tiên: cả file `7 failed, 34 passed, 21 errors` với `psycopg.OperationalError: server closed the connection unexpectedly`. Sau khi dọn **475 DB clone rác** `agentos_t%`: `1 failed, 51 passed` (chỉ còn `test_capture_…`, tức G5). Lần chạy cuối `-n 0`: **52 passed**. Test này là test **MỚI của nhánh** (FIX-3 của lát `e2e-api`; `git show HEAD:… | grep -c` = 0) nên "xanh trên HEAD" không áp dụng được cho nó. |

---

## 2. File đã sửa (15 file — tất cả trace về đúng 1 trong 5 nhóm; §13.4 drift check sạch)

| File | Diff của tôi | LOC | Nhóm |
|---|---|---|---|
| `services/runtime/ai/chat_card_schema.py` | +12 / −4 | 314 | G2 (code) |
| `services/runtime/ai/chat_cards.py` | +2 / −2 | **500** (= đúng budget) | G2 (code) |
| `services/runtime/ai/chat_stream.py` | +14 / −8 | 247 | G2 (code) |
| `services/tests/test_chat_cards_schema.py` | +27 / −0 | 307 | G2 (2 pin mới) |
| `services/tests/test_chat_stream_frames.py` | +20 / −0 | 274 | G2 (1 pin mới) |
| `services/tests/test_rbac_matrix.py` | +13 / −1 | 485 | G1 |
| `services/tests/test_rbac_open_to_all.py` | +6 / −0 | 227 | G1 |
| `services/tests/test_browser_worker_recording_cutover.py` | +11 / −3 | 80 | G3 |
| `services/tests/test_browser_worker_replay_failloud.py` | +17 / −7 | 221 | G3 |
| `services/tests/test_routes_sessions_runs_characterization.py` | +8 / −1 | 687 | G5 |
| `services/tests/_workflow_owner_support.py` | **MỚI** | 74 | G4 (helper dùng chung) |
| `services/tests/test_workflow_lifecycle_api.py` | +46 / −2 | 560 | G4 (+1 pin cổng) |
| `services/tests/test_phase3_crud.py` | +13 / −4 | 332 | G4 |
| `services/tests/runtime_proof/test_proof_orphan_schedule.py` | +8 / −0 | 174 | G4 |
| `services/tests/runtime_proof/test_proof_lifecycle_e2e.py` | +8 / −0 | 258 | G4 (collateral — §5) |

**Không sửa** (theo giao kèo): `docs/techdebt/TECHDEBT.md` · `docs/specs/**` · `services/runtime/workflow.py` · bất kỳ file ngoài 5 nhóm nguyên nhân. Không commit, không push, không deploy, không chạm cụm kind.

**Một đánh đổi do budget LOC, nêu thẳng:** `chat_cards.py` ở **đúng 500 LOC** trên HEAD (= budget, không có baseline legacy), nên bản sửa bắt buộc +1 dòng (`_PHASE_TEXT` entry) sẽ **BLOCK** guardrail. §6.2 cấm nới baseline ("giữ-hoặc-giảm"), nên tôi **nén comment 2 dòng của chính map đó xuống 1 dòng** để file về **đúng 500** — cùng construct tôi đang sửa, không reformat gì khác. Phần "vì sao phải có copy" chuyển vào docstring của pin test (`test_every_run_phase_has_vietnamese_copy`), nơi nó đúng chỗ hơn. Đề nghị ledger: tách `chat_cards.py` (§7).

---

## 3. Quy trình §13.3 đã đi đủ

1. **Tái hiện** — chạy 9 file bị ảnh hưởng trên working tree, lưu output `/tmp/reg/wt-*.txt`.
2. **Gom toàn bộ mẫu** — không dừng ở mẫu đầu: `test_workflow_lifecycle_api` lộ **11** đỏ (danh sách chỉ nêu 7), `test_proof_lifecycle_e2e` lộ thêm 1 ⇒ nhóm G4 thật ra là **14 test**, không phải 10.
3. **Root cause theo tầng** — mỗi nhóm chỉ ra file:dòng sinh lỗi + `git diff` chỗ đổi (bảng §1), và **vì sao trước không bắt được**: lát `byot` đã cập nhật `test_live_fetch.py`/`test_runtime_session_read.py` cho hợp đồng `on_behalf_of` nhưng **bỏ sót 2 file browser-worker**; cổng publish có test riêng (`test_tb_owner_backfill`) nhưng **không ai chạy lại 3 suite publish qua API**; `_status_vocab` có test "DDL ≡ vocabulary" nhưng **không có test "thẻ chat ≡ vocabulary" nào được chạy lại**.
4. **Sửa một lần cho cả nhóm** — 5 bản sửa cho 5 nhóm (không phải 20 bản vá); G4 một helper đóng 14 test.
5. **Đo lại toàn bộ** — chạy lại **cả file**, không chỉ test vừa sửa (§4), cộng **8 suite tiêu thụ** cùng symbol (§4.3).
6. **Luật 2 lần** — không vùng nào phải vá lần 2. Ngoại lệ duy nhất: `chat_cards.py` phải chỉnh LOC 3 lượt (503→502→501→500) — đó là **đếm dòng**, không phải đổi cách tiếp cận; đã chốt phương án nén comment ngay khi thấy pattern.
7. **Đỏ có sẵn** — `test_proof_lifecycle_e2e` đã **chứng minh trên baseline sạch** (§5), ghi ledger, **không sửa lệch scope**.

---

## 4. Kết quả chạy THẬT sau khi sửa

PG thật (`AGENTOPS_TEST_PG_URL` → container `agentos-test-pg`, cổng **5434**), **`-n 0`** (tắt xdist — xem §5.2), từng file một.

### 4.1 Đúng 20 test được giao

```
$ pytest $(cat docs/_handoff/.regressions-tmp.txt) -n 0 -q
20 passed, 1 warning in 18.82s          EXIT=0
```

### 4.2 Toàn bộ file bị ảnh hưởng (chạy cả file)

| File | Trước (working tree) | Sau |
|---|---|---|
| `test_rbac_matrix.py` | 2 failed, 34 passed | **36 passed** |
| `test_rbac_open_to_all.py` | 1 failed, 17 passed | **18 passed** |
| `test_chat_cards_schema.py` | 1 failed, 31 passed | **34 passed** (+2 pin mới) |
| `test_chat_stream_frames.py` | 19 passed (chưa phủ) | **20 passed** (+1 pin mới) |
| `test_browser_worker_recording_cutover.py` | 2 failed, 1 passed | **3 passed** |
| `test_browser_worker_replay_failloud.py` | 2 failed, 2 passed | **4 passed** |
| `test_routes_sessions_runs_characterization.py` | 1 failed, 51 passed | **52 passed** |
| `test_workflow_lifecycle_api.py` | **11** failed, 28 passed | **40 passed** (+1 pin cổng) |
| `test_phase3_crud.py` | 2 failed, 23 passed | **25 passed** |
| `runtime_proof/test_proof_orphan_schedule.py` | 1 failed, 1 passed | **2 passed** |
| `runtime_proof/test_proof_lifecycle_e2e.py` | 1 failed, 1 passed | **1 failed, 1 passed** — đỏ **có sẵn trên HEAD** (§5.1), không phải nhánh |

### 4.3 Hồi quy — 8 suite tiêu thụ cùng symbol (không regress)

| Suite | Vì sao chạy | Kết quả |
|---|---|---|
| `test_chat_gateway_routes.py` + `test_kb_routes.py` | tiêu thụ `chat_cards` / `chat_stream` | **70 passed** |
| `test_tb_owner_backfill.py` | chủ của `missing_owner_reason` | **12 passed** |
| `test_workflows_tenant_scope.py` + `test_routes_workflow_drafts.py` | bề mặt `/workflows` | **21 passed** |
| `test_builder_endpoints.py` | publish qua builder | **6 passed** |
| `test_builder_persistence.py` | publish qua builder | **15 passed** |
| `test_skills_routes.py` | `/publish` họ skill | **49 passed** |
| `test_version_pin_pg.py` | pin version lúc publish | **27 passed** |
| `test_de_devices_api.py` + `test_de_enrolment.py` | tiêu thụ `devices.*` | **46 passed** |

### 4.4 Cổng code-health / bảo mật

```
$ bash scripts/lint-guardrails.sh                  (toàn repo)
PASSED WITH WARNINGS: 61 warning(s)                ← 0 BLOCKED
$ .venv/bin/python -m ruff check <15 file đã sửa>
All checks passed!
$ bash scripts/secret-scan.sh <15 file đã sửa>
BLOCK=0  WARN=0  INFO=0   CLEAN
```

---

## 5. Đỏ KHÔNG do việc này — đã chứng minh, không sửa lệch scope (§10 · §13.3.7)

### 5.1 `test_proof_lifecycle_e2e.py::test_proof_create_then_run_reaches_succeeded_with_output` — đỏ sẵn trên HEAD

Test này **không nằm trong 20**. Nó có **hai** lớp lỗi; tôi đã gỡ lớp do nhánh và để nguyên lớp có sẵn:

| | |
|---|---|
| Lớp 1 (do nhánh, **đã sửa**) | `publish_workflow` ⇒ `AppException: VALIDATION_ERROR` (cổng O-7) — cùng gốc G4, đã gán chủ |
| Lớp 2 (**có sẵn**, không sửa) | `assert published["status"] == "active"` nhưng route trả `"published"` |

**Bằng chứng (worktree sạch `/tmp/wt-head` @ `39bce9d`, `git status --porcelain` rỗng):**
```
$ grep -c "missing_owner_reason" services/api/routes_workflows.py     # tại HEAD
0 — no gate at HEAD
$ pytest services/tests/runtime_proof/test_proof_lifecycle_e2e.py -q
E   AssertionError: {'id': 'finance.proof_lifecycle_wf_a28855', 'status': 'published', …}
E   assert 'published' == 'active'
1 failed, 1 passed
```
Thêm bằng chứng không phải suy đoán: `git show HEAD:services/api/routes_workflows.py | grep -n '"status": "published"'` ⇒ **dòng 537**, giống y nguyên bản working tree ⇒ route **chưa bao giờ** trả `"active"`; assertion của test sai từ trước.
**Verdict: việc này KHÔNG thêm net-new failure.**

### 5.2 Nhiễu hạ tầng PG — nguyên nhân đã tìm ra, ảnh hưởng tới cách đo

Triệu chứng: `psycopg.OperationalError: server closed the connection unexpectedly` theo cụm (có lượt **71 error**, lượt khác **13 failed/3 errors** trên *cùng* file vừa xanh 25/25).

**Đã chứng minh KHÔNG phải lỗi sản phẩm:**
* `pg_postmaster_start_time()` = `01:32:30 UTC` **không đổi** qua mọi lượt; `docker inspect … RestartCount` = **0** ⇒ postmaster không hề restart/crash.
* `max_connections = 100`, nhưng `pyproject.toml:29 addopts = "… -n auto --dist loadgroup"` ⇒ **xdist bật mặc định**, mỗi worker `CREATE DATABASE … TEMPLATE` + fixture clone **mỗi test** ⇒ bão connection + checkpoint.
* Dọn **475** rồi **45** DB clone rác `agentos_t%` + chạy `-n 0` ⇒ mọi file xanh, **0** dòng nhiễu (`grep -c "server closed" = 0`).

⇒ Mọi số ở §4 đo bằng **`-n 0`**, từng file một. Đề nghị ledger (§7) vì nhiễu này đã tạo **false red** (chính `test_cancel_run_parked_awaiting_login_is_allowed` trong danh sách 20).

---

## 6. Cần B quyết — 1 việc (KHÔNG chặn 20 test này)

**Bề mặt `/workflows` không có động từ gán chủ, nên quy trình tạo bằng `POST /workflows` không thể publish được qua API.**

Đã kiểm, không đoán:
* cổng O-7 áp ở `routes_workflows.py:513` cho **mọi** caller của `POST /workflows/{id}/publish`;
* `WorkflowCreateBody` / `WorkflowUpdateBody` (`routes_workflows.py:46-57`) **không có** `worker_id`;
* chỗ DUY NHẤT ghi `workflows.worker_id` ở tầng API là `routes_teach.py:114 _bind_workflow_owner`, gọi từ `POST /teach/{sid}/activate` (`worker_id` bắt buộc);
* ⇒ luồng "tạo quy trình bằng `POST /workflows` rồi publish" là **đường chết** (422) cho tới khi có cách gán chủ. Đó chính là lý do 14 test phải nhờ helper test-side.

Đây là **quyết định thiết kế**, spec không nói, nên tôi **không tự quyết** (§11 "M quyết architecture không có B input" = BLOCK · §3.8). Ba phương án:
1. **`/workflows` nhận chủ** — thêm `worker_id` vào `WorkflowCreateBody` (hoặc một `PATCH /workflows/{id}/owner`), áp cùng gate `_assert_worker_assignable` mà `routes_teach` đã dùng. Hợp với O-1 ("kích hoạt, **chọn nhân viên số chủ**").
2. **`/teach/*` là đường duy nhất tạo quy trình chạy được**; `/workflows` chỉ là bề mặt lifecycle cho quy trình đã có chủ ⇒ ghi rõ vào spec + ADR, và xem test-side helper là hợp lệ lâu dài.
3. Dùng **nhân viên số giữ chỗ** (AD-3 `An Chờ Giao <Tenant>`, `unassigned_worker_id`) làm mặc định khi publish không có chủ ⇒ **không khuyến nghị**: nó làm rỗng ý nghĩa của cổng O-7 (quy trình "có chủ" nhưng chủ là placeholder).

*(Việc này không ảnh hưởng 20 test: cả 3 phương án đều giữ cổng, nên bản sửa G4 vẫn đúng.)*

**Ngoài ra, một mục xin B xác nhận (không chặn):** AD-1 nói bỏ ngoại lệ `tenant_visibility`, và `v3-e2e-api-done.md` §4 đang chờ B quyết. Helper mới để worker `visibility='personal'` nên **không** chạm vùng đó — nêu ra để lát xử AD-1 biết là không có xung đột.

---

## 7. Dòng ledger đề nghị (tôi KHÔNG sửa `docs/techdebt/TECHDEBT.md` theo giao kèo — ID để orchestrator cấp)

| Ngày | Sev | Area | Nguồn | Mô tả | Fix đề xuất | Status |
|---|---|---|---|---|---|---|
| 2026-10-18 | P2 | test (đỏ sẵn trên HEAD) | v3-stage2-regressions §5.1 | `runtime_proof/test_proof_lifecycle_e2e.py::test_proof_create_then_run_reaches_succeeded_with_output` assert `published["status"] == "active"` nhưng `routes_workflows.publish_workflow` trả `"published"` — **giống y nguyên trên worktree HEAD sạch** (`39bce9d`), và `git show HEAD:…` cho thấy route chưa bao giờ trả `"active"`. | Sửa assertion về `"published"`, hoặc nếu `"active"` là hợp đồng mong muốn thì sửa route + mọi consumer trong cùng một thay đổi. Ngoài scope việc này. | Open |
| 2026-10-18 | **P1** | test-infra | v3-stage2-regressions §5.2 | Harness PG sinh **false red** diện rộng: `pyproject.toml:29 addopts` bật `-n auto`, mỗi test clone một DB, `max_connections=100` ⇒ `server closed the connection unexpectedly` theo cụm (đo được: 71 error / 13 failed trên file chạy riêng thì 25 passed). Postmaster **không** crash (`pg_postmaster_start_time` không đổi, `RestartCount=0`). Clone rác tích tụ (dọn 475 + 45 hàng `agentos_t%`). | Giới hạn worker cho lane PG (`-n 2` thay `-n auto`) hoặc nâng `max_connections`/pool; teardown chắc chắn DROP clone; thêm retry-on-connection-refused ở fixture clone. Nhiễu này đã làm 1 test trong danh sách 20 bị báo oan. | Open |
| 2026-10-18 | P3 | runtime/ai | v3-stage2-regressions §2 | `services/runtime/ai/chat_cards.py` ở **đúng 500 LOC = budget** (không có baseline legacy) ⇒ không thêm nổi một dòng; bản sửa `awaiting_login` phải nén comment của chính `_PHASE_TEXT` để giữ 500. | Tách `chat_cards.py` (vd copy/phase-text sang module riêng) rồi hạ budget thực tế — giống tiền lệ `config.py` ở `v3-fix-device-done.md` §7. | Open |
| 2026-10-18 | P3 | runtime/browser | v3-stage2-regressions §1 G3 | `browser_worker._handle` bọc lời gọi `fetch_session` trong `except Exception` ⇒ một `TypeError` (lỗi lập trình, vd lệch arity) bị **biến thành** `code="SESSION_FETCH_ERROR"`, che mã lỗi thật (`SESSION_FORBIDDEN`/`REPLAY_FAILED`). Đúng cơ chế đã làm 4 test trông như "đổi mã lỗi". Có sẵn trên HEAD, không phải hồi quy của nhánh. | Bắt riêng nhóm lỗi hạ tầng mong đợi (httpx/config) và **re-raise** phần còn lại, hoặc log loud kèm `exc_info` để lỗi arity không im lặng. | Open |

---

## 8. Conformance (§0 · §13.4 self-check)

1. **Map harness** — G1/G4 = **Governance** (catalog quyền · ownership là cổng), G2/G5 = **Observability/Context** (trạng thái ca làm hiện ra đúng cho người dùng), G3 = **Security** (BYOT: phiên của chính người chạy). ✅
2. **Độ tin cậy từ harness, không từ "LLM đúng hơn"** — 0 lời gọi model; mọi bản sửa là vốn từ tất định + cổng tất định + contract test. ✅
3. **Tầng generic, không per-case** — G2 thêm **một** `PARKED_RUN_PHASES` ở module sở hữu vốn từ (không rải `if phase == "awaiting_login"`); G4 **một** helper cho 4 suite (không copy 4 bản); G1/G3/G5 sửa đúng vế lệch, không mở đường thứ hai. ✅
4. **Fail-loud, không silent-wrong** — G2 chính là một silent-wrong đã bị đóng (ca làm đỗ không còn hiện "Đang chạy"); G4 giữ cổng fail-loud và **siết thêm** pin; không test nào bị nới/skip/xfail. ✅
5. **Outcome đo được** — 20/20 xanh; 11 file bị ảnh hưởng xanh (trừ 1 đỏ-sẵn đã chứng minh); 8 suite tiêu thụ không regress (**246 passed**); 4 pin đỏ-khi-gỡ mới; guardrails 0 BLOCKED; scan CLEAN. ✅
6. **Drift check (§13.4)** — `git diff --numstat` của 15 file khớp đúng danh sách §2, mỗi file trace về 1 trong 5 nhóm; không thêm cờ/tham số/endpoint/trang nào ngoài scope; không sửa `TECHDEBT.md`/`docs/specs/**`/`workflow.py`; không commit/push/deploy; không chạm cụm kind. ✅
