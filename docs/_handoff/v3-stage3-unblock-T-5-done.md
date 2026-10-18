# v3-stage3-unblock — T-5 (O-4) DONE

> Plan: `docs/specs/v3-stage3-unblock.html` §Design O-4 · §Tasks T-5 · câu 4 của B = **A** ("chặn — chỉ chủ phiên, hoặc quản trị viên, được ghi đè")
> Nguồn finding: `docs/_handoff/v3-stage2-review-perm-byot.md` B-1 (§1, §7.1, §8)
> Thành phần harness: **Security** (cổng per-row) + **Observability** (audit ghi người gọi)
> Ngày: 2026-10-18 · Nhánh: `feat/v3-golden2-leave-cowork` · **KHÔNG commit / push / deploy**

---

## 1. Đỏ sẵn trên HEAD — chứng minh TRƯỚC khi sửa

Worktree sạch: `git worktree add --detach /tmp/wt-t5 HEAD` → `HEAD is now at 647acb7`. Copy nguyên file test mới vào worktree rồi chạy bằng venv của repo chính (`PYTHONPATH=/tmp/wt-t5`, module resolve đúng bản worktree: `routes_sessions: /private/tmp/wt-t5/services/api/routes_sessions.py`).

```
services/tests/test_sessions_capture_owner.py  →  4 failed, 3 passed

FAILED ::test_non_owner_same_tenant_is_denied_before_any_write
E       AssertionError: {"status":"captured","session_id":"sess_35ae33e16841","resumed_runs":[]}
E       assert 200 == 403
FAILED ::test_non_owner_cannot_learn_the_session_is_revoked
FAILED ::test_audit_names_the_caller_and_the_row_owner          (không có hàng audit nào)
FAILED ::test_both_session_route_modules_share_one_owner_predicate
E       ImportError: cannot import name '_sessions_owner' from 'services.api'
```

Bằng chứng tĩnh kèm theo trên worktree: `sed -n '204,212p' /tmp/wt-t5/services/api/routes_sessions.py` cho thấy giữa `_read_meta` và phần còn lại **không có cổng nào**; `ls /tmp/wt-t5/services/api/_sessions_owner.py` → *No such file*.

Worktree đã xoá: `git worktree remove /tmp/wt-t5 --force` (và `/tmp/wt-t5b` dùng cho baseline ở §5 cũng đã xoá).

**Dòng ledger đề nghị (tôi KHÔNG chạm `docs/techdebt/TECHDEBT.md` — ngoài FILES; xin orchestrator append):**

```
| TD-xxxx | 2026-10-18 | P1 | api | spec v3-stage3-unblock T-5 (review perm+byot B-1) | `POST /sessions/{id}/capture` thiếu cổng chủ sở hữu — đã chứng minh đỏ trên worktree HEAD 647acb7 (capture của người cùng tenant trả 200 thay vì 403) | Đã fix trong T-5: `_sessions_owner.assert_session_owner`, hai route dùng chung | Done (T-5, `services/tests/test_sessions_capture_owner.py`, 9 test đỏ-khi-gỡ) |
```

---

## 2. Đã làm

| # | Việc | File |
|---|---|---|
| 1 | **Rút vị từ kiểm chủ ra module lá dùng chung** — `assert_session_owner(meta, p, session_id)` (403 `PERMISSION_DENIED`) + `resolve_owned_session_meta(vault, session_id, p, tid)` (404 → 403 → trả meta). Copy lỗi VI/EN + `resolution` **giữ nguyên văn**, thứ tự 404-trước-403 giữ nguyên | `services/api/_sessions_owner.py` (mới, 76 LOC) |
| 2 | **Gác `POST /sessions/{id}/capture`** bằng chính hàm đó (thay cho đoạn `_read_meta` + 404 tự viết) | `services/api/routes_sessions.py` |
| 3 | **Audit ghi người gọi** — `store.audit(actor=p.username, event_type="session.captured", payload={session_id, session_owner}, tenant_id=tid)` | `services/api/routes_sessions.py` |
| 4 | **Bỏ bản copy trong bindings**, 4 call site + `GET /sessions/{id}` chuyển sang hàm dùng chung; xoá luôn lazy-import vòng tròn mà `GET` phải dùng trước đây | `routes_sessions_bindings.py`, `routes_sessions.py` |
| 5 | **Test mới 9 ca**, mọi ca đỏ-khi-gỡ | `services/tests/test_sessions_capture_owner.py` (mới) |

**Vì sao module lá riêng, không đặt helper vào một trong hai route:** `routes_sessions` sở hữu `_get_vault`/`_get_store`/`_vault_tenant` mà `routes_sessions_bindings` import, nên để cổng ở bất kỳ phía nào cũng sinh import vòng tròn — đúng lý do `GET /sessions/{id}` trước đây phải `from .routes_sessions_bindings import _authorize_owner_or_403` **bên trong hàm**. Module lá không import route nào ⇒ **cả hai** import ở top level, một chủ của luật (§13.1.3).

**Hợp đồng biên (đọc cả hai phía, đã verify không đoán):**

| Biên | Kết quả |
|---|---|
| `POST /sessions/{id}/capture` ↔ `/v2/sessions/{id}/capture` | `routes_v2_sessions.v2_session_capture` **compose** thẳng `session_capture(session_id, req, p)` ⇒ một cổng phủ **cả hai** cửa, không có đường thứ hai |
| route ↔ FE | caller duy nhất là `ui-v2/src/lib/api.ts:160 captureSession` → `lib/http.ts:143` ném `ApiError(status, …)` **chung** cho mọi non-OK ≠ 401 ⇒ 403 đi đúng đường cũ, không cần nhánh FE mới. Shape response thành công **không đổi** |
| `event_type` ↔ FE audit view | `session.captured` **đã có nhãn** trong `ui-v2/src/lib/auditApi.ts:89` ("Lưu phiên đăng nhập") nhưng backend chưa từng phát ⇒ nhãn nay có dữ liệu, không thêm field/nhãn mới |
| mã lỗi ↔ registry | `PERMISSION_DENIED` → 403 đã khai ở `services/api/error_registry.py:69`; `scripts/error_contract_inventory.py --check-baseline` **pass** |

**Quyết định tự chọn (ghi để B/A soi):**

1. **Thứ tự cổng = 404 → 403 → 409.** Người không phải chủ nhận 403 **trước** nhánh "đã thu hồi" ⇒ không dùng mã lỗi làm oracle đọc trạng thái phiên người khác. Trùng thứ tự của 4 route bindings. Phía chủ sở hữu, nhánh 409 `RESOURCE_CONFLICT` **giữ nguyên** (có test riêng).
2. **Audit là best-effort** (`except Exception` + `logger.warning`), KHÔNG fatal. Lý do: tới dòng đó blob đã nằm trong vault và người dùng đã đăng nhập thật — raise sẽ (a) báo lỗi cho một việc đã thành công, (b) bỏ luôn hook resume O-5. Đây đúng chính sách mà route này đã tự ghi cho hook resume ("never fatal"), và đúng khuôn có sẵn `services/runtime/workers/ho_access.py:227` + `services/api/routes_guard.py:235` (`audit must not break a lawful read`). Có test ghim cả hai chiều (mất audit ⇒ đỏ; audit fatal ⇒ đỏ).
3. **Không đổi `actor` của hook resume.** Sau O-4 caller vẫn khác chủ hàng ở đúng một trường hợp (admin làm hộ); giữ `p.username` nghĩa là capture của admin **không** mở lại ca đang chờ của chủ — đọc an toàn hơn. Đổi sang `meta["actor"]` là việc ngoài T-5 (và trái O-5), không làm.

---

## 3. Lệch FILES — 2 file, khai báo rõ

| File | Vì sao bắt buộc | Mức |
|---|---|---|
| `services/tests/test_routes_sessions_runs_characterization.py` | `test_capture_resumes_the_login_waits_of_the_caller_not_the_row_owner` **ghim chính hành vi B vừa quyết bỏ** (docstring: *"gated on `sessions.manage` + tenant but NOT on ownership"*, caller `finance.lead` capture hàng của `other.person` ⇒ 200). Sau O-4 nó phải đỏ. Giữ **nguyên ý định** test (resume keyed theo caller, không theo chủ hàng) bằng cách đổi caller sang `admin.platform` — sau O-4 đây là principal duy nhất còn hợp lệ khi caller ≠ chủ hàng, nên đồng thời phủ luôn nhánh admin. Tính đỏ-khi-gỡ **giữ nguyên** (nếu `session_capture` lại truyền `meta.get("actor")` thì spy ghi `other.person` ⇒ đỏ) | sửa 1 test, không nới assert |
| `services/api/routes_sessions_resume.py` | Docstring của `resume_shifts_awaiting_login` **khẳng định sai sau O-4**: *"capture is gated on sessions.manage + tenant but NOT on ownership"*. Để lại = một phát biểu sai về biên quyền nằm đúng chỗ người sau sẽ đọc khi sửa `actor`. Sửa **chỉ docstring**, 0 dòng code (`git diff` không có dòng `def/return/import/raise/=` nào) | comment-only |

Cả hai đều là `services/{api/routes_sessions*,tests/test_routes_sessions*}` — ma trận chống trùng của spec ghi *"`api/routes_sessions*.py` chỉ T-5"*, và `git status` xác nhận các agent song song (T-1…T-4, T-6) đang chạm `routes_teach.py`, `routes_workflows.py`, `_workflow_owner.py`, `runtime/ai/*`, `devices/policy_pack.py` — **không giao** với 6 file của tôi.

---

## 4. Đỏ-khi-gỡ (4 nhóm, chạy thật, đã phục hồi file sau mỗi lần)

| Gỡ gì | Kết quả |
|---|---|
| Thay `resolve_owned_session_meta(...)` bằng `_read_meta` + 404 trần | `3 failed, 6 passed` — `non_owner_same_tenant_is_denied_before_any_write`, `non_owner_cannot_learn_the_session_is_revoked`, `unknown_session_is_still_404_not_403` |
| Xoá hẳn lời gọi audit | `FAILED ::test_audit_names_the_caller_and_the_row_owner` |
| Bỏ `try/except` quanh audit (làm nó fatal) | `FAILED ::test_a_failed_audit_write_does_not_undo_the_capture` |
| Thêm lại một bản copy `!= p.username` vào bindings | `AssertionError: routes_sessions_bindings.py re-implements the owner predicate — it must call services.api._sessions_owner instead` |

---

## 5. Exit gate

| Cổng | Lệnh | Kết quả |
|---|---|---|
| Test slice | `pytest test_sessions_capture_owner.py test_routes_sessions_runs_characterization.py test_tb_byot_resume.py -q -n 2 -p no:logging` | **83 passed** (chạy lại 3 lần: 83/83/83, 0 failed) |
| Mở rộng | thêm `test_session_name_continuity.py test_sessions_api_tenant.py` | **113 passed** |
| Trần LOC | `wc -l services/api/routes_sessions.py` | **398** ≤ 400 (trước 395; đã nén comment của mình để về dưới trần sau khi lỡ chạm 402) |
| | `routes_sessions_bindings.py` 380 → **361** · `_sessions_owner.py` **76** · test mới **279** (budget 800) | ✅ |
| ruff | `ruff check` 6 file | **All checks passed** |
| Guardrails | `bash scripts/lint-guardrails.sh --staged` | **ALL CLEAN** (0 BLOCKED) |
| Secret scan | `bash scripts/secret-scan.sh --staged` | **CLEAN** — BLOCK=0 WARN=0 INFO=0 |
| Error-contract | `scripts/error_contract_inventory.py --check-baseline docs/reports/error-contract-inventory.json` | **pass** |
| Dòng > 100 ký tự trong code mới | đếm bằng Python (awk đếm **byte** nên báo sai với tiếng Việt) | 0 (3 dòng dài còn lại trong `routes_sessions.py` là của sẵn, không nằm trong diff) |

**Đỏ sẵn, KHÔNG phải của nhánh này** (`-n 2`, họ `GET /sessions` đếm danh sách — đã reproduce trên worktree HEAD sạch `/tmp/wt-t5b`, 5 lần chạy cùng lệnh):

| Lần | HEAD 647acb7 sạch |
|---|---|
| sweep 1 | `test_list_sessions` |
| sweep 2 | `test_list_sessions`, `test_list_sessions_emits_expires_in_days` |
| sweep 3 | **`test_list_sessions_non_admin_own_admin_all`**, `test_list_sessions` |
| sweep 4 | **`test_list_sessions_non_admin_own_admin_all`**, `test_list_sessions` |
| sweep 5 | `test_list_sessions` |

Nhánh này fail đúng 2 cái nằm trong tập đó (`test_list_sessions_non_admin_own_admin_all`, `test_list_sessions_emits_expires_in_days`), và cả hai **xanh khi chạy riêng** (24 passed khi chỉ chạy 2 file đó). Nguyên nhân chung đã soi được: `services/api/app._store` / `AGENTOS_DB_URL` còn trỏ vào clone `agentos_t_gw*_*` **đã bị drop** (`FATAL: database "agentos_t_gw0_1c5a87a8a5" does not exist` — xuất hiện y hệt trên HEAD lẫn nhánh, kể cả ở `Organisation seed failed` lúc reload app, và làm một lần chạy phình từ 27s lên 9m46). → **Verdict: nhánh KHÔNG thêm net-new failure.**

**Dòng ledger đề nghị (orchestrator append — tôi không chạm TECHDEBT.md):**

```
| TD-xxxx | 2026-10-18 | P1 | test | T-5 (v3-stage3-unblock) | Harness rò `app._store`/`AGENTOS_DB_URL` sang clone `pg_store` ĐÃ DROP ⇒ false red không tiền định ở họ `GET /sessions` (`test_list_sessions*`) + teardown error + một lần chạy 27s→9m46. Reproduce 5 lần trên worktree HEAD 647acb7 sạch (sweep 3 & 4 fail đúng cùng test với nhánh). | Reset `app._store` (+ đóng pool theo DSN) trong teardown của mọi fixture reload app, hoặc cho autouse fixture restore vô điều kiện | Open |
| TD-xxxx | 2026-10-18 | P2 | api | T-5 review | `_session_revoke_service.py:131` còn **biến thể thứ ba** của vị từ kiểm chủ (`not principal.is_admin and (not actor or actor != principal.username)` — chặt hơn: actor rỗng cũng từ chối, chạy trong transaction revoke). Không gộp trong T-5 vì phải chạm transaction + ngoài FILES. | Gọi `_sessions_owner.assert_session_owner` sau khi đọc hàng trong transaction, giữ nhánh actor-rỗng bằng một tham số tường minh | Open |
| TD-xxxx | 2026-10-18 | P3 | test | T-5 | `services/tests/test_session_name_continuity.py:373` còn nhắc tên cũ `_authorize_owner_or_403` trong docstring (symbol đã đổi thành `_sessions_owner.resolve_owned_session_meta`) | Sửa 1 dòng docstring khi chạm file | Open |
```

---

## 6. Scope T-5

| Deliverable (spec §Tasks T-5) | Trạng thái |
|---|---|
| `services/api/_sessions_owner.py` (mới) | ✅ 2 hàm, copy lỗi nguyên văn, không import route nào |
| `routes_sessions.py` dùng cổng chung + capture bị gác + audit ghi caller | ✅ 398 LOC |
| `routes_sessions_bindings.py` dùng cổng chung (4 call site) | ✅ 361 LOC, hành vi không đổi |
| `services/tests/test_sessions_capture_owner.py` (mới) | ✅ 9 test, 4 nhóm đỏ-khi-gỡ |
| Chứng minh đỏ sẵn trên worktree HEAD trước khi sửa | ✅ §1 |
| Cột "Chứng minh" của O-4: B capture phiên của A ⇒ 403 (nay 200) · admin vẫn làm hộ được · audit ghi người gọi | ✅ 3/3 có test |

**Chưa làm (thuộc T-9, không thuộc T-5):** E2E API thật qua ingress kind (`deploy-fast.sh` trước, rồi gán chủ + capture qua `https://agentos.test:8443/api`). Lát này chỉ chạy lane PG trong process.

---

## 7. File đã sửa (6)

```
?? services/api/_sessions_owner.py                               (mới, 76)
 M services/api/routes_sessions.py                               (395 → 398)
 M services/api/routes_sessions_bindings.py                      (380 → 361)
 M services/api/routes_sessions_resume.py                        (docstring-only — lệch FILES, §3)
?? services/tests/test_sessions_capture_owner.py                 (mới, 279)
 M services/tests/test_routes_sessions_runs_characterization.py  (1 test — lệch FILES, §3)
```

KHÔNG chạm: `docs/techdebt/TECHDEBT.md` · `docs/specs/**` · `contracts/**` · `services/ui-v2/**` · `apps/**` · `services/api/_session_revoke_service.py` · file của agent khác. Không commit, không push, không deploy, không chạm cụm kind.
