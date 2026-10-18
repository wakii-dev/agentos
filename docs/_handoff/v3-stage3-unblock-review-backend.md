# v3-stage3-unblock — SENIOR REVIEW (backend + contracts) · DONE

> Spec: `docs/specs/v3-stage3-unblock.html` (B duyệt 2026-10-18 18:02 · 1C 2A 3A 4A 5A 6B 7A 8B 9B)
> Phạm vi: `services/api/**` · `services/runtime/**` · `services/tests/**` · `contracts/**` (109 file đổi).
> Ngoài phạm vi (reviewer khác): `services/ui-v2/**` · `services/bff/**` · `apps/**` · `services/edge-gateway/**` · `scripts/e2e/**` · `docs/architecture/**`.
> Role: senior architect · Ngày 2026-10-18 · **KHÔNG commit / push / deploy / chạm cụm kind** (đúng yêu cầu).
> Handoff đã đọc trước khi review: T-1 · T-2 · T-3 · T-4 · T-5 · T-6-7 · T-8 · T-12-backend · T-12-clients · T-12b · T-13 · detect-gate · stage-1 · stage-2.

---

## 0. VERDICT

**SẴN SÀNG (có điều kiện)** — 0 finding **P0**, 0 **P1**. Toàn bộ 8 điểm kiểm đặc biệt của task đạt, verify bằng lệnh (§3). Full suite **không thêm net-new failure** (so **theo danh sách**, không chỉ con số — §5.1). Guardrails **0 BLOCKED**, secret-scan **CLEAN**, `contracts-gen` **idempotent**.

Điều kiện trước khi commit (không phải lỗi code):
1. **4 thay đổi chưa có handoff/§Tasks** (§6) — §13.4.4 đòi spec khớp việc đã làm. Tôi không được sửa `docs/specs/**` ⇒ orchestrator/B thêm vào.
2. **5 dòng ledger** (§7) — tôi không được sửa `docs/techdebt/TECHDEBT.md`.
3. **2 finding P2/P3 không patch được** vì trần LOC (§1 F-1, F-2) — cần một lát tách file trước.

---

## 1. Findings

| Sev | File:line | Mô tả | Action |
|---|---|---|---|
| **P2** | `services/api/routes_workflows.py:443-445` vs `:467-474` | `PUT /workflows/{id}`: `assign_workflow_owner` **commit `workflows.worker_id` TRƯỚC** cổng `assert_workflow_definition_mutable`. Body `{definition, worker_id}` trên quy trình `published`/đang có lịch ⇒ **409 sau khi chủ đã bị gán lại** — một ghi có ý nghĩa quản trị (O-3/O-4 đọc `worker_id`) còn lại sau một request 4xx. Comment của chính hàm khẳng định tính nguyên tử theo chiều ngược ("một `worker_id` bị từ chối thì request không để lại thay đổi nào"), chiều này thì không. | **KHÔNG patch được — có bằng chứng blocker:** file **584/584** = đúng ceiling ratchet (`scripts/.code-health-size-baseline.tsv:16`, budget 400). Bản sửa tối thiểu đúng = tách `require_worker_id`+`assert_worker_assignable` (trước mọi ghi) khỏi `bind_workflow_owner` (sau cổng definition **và NGOÀI** `with store._conn()` — lồng vào sẽ **self-deadlock** với row lock `FOR UPDATE`) ⇒ **+4…+7 LOC** ⇒ guardrail BLOCK. ⇒ ledger L-1 + tách `routes_workflows.py` trước. |
| **P3** | `services/runtime/ai/_synth_params.py:260-266` | `detect_predicate_from_rule`: rule `column_role: "amount"`/`"count"` nằm **sau một reconcile** ground vào vế nào xếp hạng trước trong cặp `x_left`/`x_right` còn sống ⇒ hệ thống **tự chọn giúp** người dùng "số tiền của file nào". Đo thật: cột sau reconcile `[ref, ngay_left, …, so_tien_left, …, so_tien_right, _match]` + rule `amount gt 5_000_000` ⇒ `expr: col['so_tien_left'] > 5000000`. Cùng module đã **từ chối khi mơ hồ** ở chỗ khác (2 ngưỡng `amount_diff` khác nhau ⇒ `None`; role `date` ⇒ `None`), nên đây là lệch khỏi kỷ luật của chính nó. Cổng cột **không** bắt được (cột tồn tại thật) và chạy thử **không** báo lỗi ⇒ báo cáo sai mà trông đúng. | **KHÔNG patch được:** file **498/500** (budget 500, **không** có dòng baseline) ⇒ +4 LOC BLOCK. Remedy: trả `None` khi ứng viên hạng nhất là một vế của cặp reconcile còn sống (cùng khuôn "mơ hồ ⇒ scaffold + NEEDS_REFINEMENT", và `_FIX_BY_CODE[NEEDS_REFINEMENT]` đã dẫn model/người dùng nói rõ vế nào). Cần IR-3 split (`_op_columns.py`) trước. ⇒ ledger L-2. |
| **P3** | `services/runtime/ai/_chat_contract_feedback.py:99` (docstring `_shape`) | Docstring khẳng định "**DESCRIPTIVE only**. What to DO about a block lives in the system prompt … a tool_result is DATA and never an instruction" — nhưng chính hàm đó **gắn `fix`**, là câu lệnh mệnh lệnh (`_FIX_BY_CODE`, thêm sau handoff T-2). Phát biểu sai về đầu ra của chính nó, đúng chỗ người sau sẽ đọc khi muốn thêm field vào `tool_result`. | ✅ **ĐÃ PATCH** (§4.1): docstring nói đúng luật thật (`fix` là **platform-authored, tra verbatim theo code, không bao giờ dựng từ chữ của gate/phiên** ⇒ không có đường cho chữ của người dùng/tài liệu đi vào model dưới dạng chỉ dẫn) + **test mới đỏ-khi-gỡ** ghim đúng tính chất đó. |
| **P3** | `services/tests/conftest.py:250` + `:700-709` | Bản sửa flake (đóng đúng gốc T-2 §8: tên clone nay mang `PYTEST_XDIST_TESTRUNUID`) nhưng **pattern sweep cũng bị thu về run id hiện tại** ⇒ clone của một phiên **bị kill/crash** không còn phiên nào dọn ⇒ `agentos_flip_*` tích luỹ vô hạn trên `agentos-test-pg`. Đề xuất ledger của T-2 có hai nửa ("gắn id phiên" **hoặc** "chỉ sweep DB cũ hơn thời điểm phiên bắt đầu"); chỉ nửa đầu landed, mà nửa đầu một mình tạo rác. | Không patch (sửa harness dùng chung khi lát khác đang chạy test = rủi ro write-conflict; và heuristic tuổi DB cần kiểm `pg_stat_activity` cho đúng). ⇒ ledger L-3. |
| **P3** | `services/api/auth_keycloak.py:51` | `HTTPException(503, f"keycloak unreachable: {exc}")` chuyển **nguyên văn exception transport** (có thể chứa host/DNS Keycloak nội bộ) ra **bề mặt pre-auth**. Chuyển verbatim từ `auth.py::login` (⇒ không phải regression) nhưng nay có **bề mặt pre-auth thứ hai** dùng nó (`/auth/refresh`). Không test nào ghim chuỗi này (grep: 0 hit ngoài chính file). | Không patch: đổi body 503 chạm hành vi `/auth/login` đang chạy (ngoài scope lát này, và `ui-v2` hiển thị `detail` — cần reviewer FE xác nhận copy). ⇒ ledger L-4 (log `exc_info`, trả message hằng). |
| **P3** | `services/api/auth.py:196` (`_grant`) | `fallback = form.get("username", "")` — grant **refresh** không có `username` trong form, nên nếu `jwt.decode(..., verify_signature=False)` hỏng (`auth_keycloak.py:61` nuốt về `claims={}`) thì response mang `user.username == ""`. | **Không hành động** — đã đọc phía tiêu thụ duy nhất: `services/bff/src/session.ts:45-49` `sessionUserFrom` trả `null` khi username rỗng và `refresh.ts` dùng `tokens.user ?? session.user` ⇒ giữ hồ sơ cũ. Biên đóng; chỉ ghi để không ai "sửa" BFF theo chiều khác. |
| **P3** | `services/api/routes_teach.py:123` | `except Exception:` **không có lý do** quanh `bind_workflow_owner` (biến mọi lỗi, kể cả lỗi lập trình, thành 503 `DEPENDENCY_UNAVAILABLE`). §6.6 đòi catch cụ thể **hoặc** justify — sibling `_revert_to_draft:79` làm đúng (`# noqa: BLE001 + lý do`). | **Pre-existing, đã chứng minh:** `git show HEAD:services/api/routes_teach.py` ⇒ `147: # noqa…`, `196: except Exception:` (bare) ⇒ HEAD=1, NOW=1, **net-new 0**. Không sửa ngoài scope (§10). ⇒ ledger L-5. *(Chỉnh lại attribution của T-4 §4: dòng bare là nhánh bind-failure, không phải `_revert_to_draft` vốn đã có `noqa`.)* |
| **Obs** | `scripts/lint-guardrails.sh:407-418` | Rule "bare except Exception" ở **repo mode** in `head -10` ⇒ con số "61 warning(s)" là **đã cắt**; số match thật toàn repo = **270**. Vì vậy "61 warnings" **không dùng được** làm thước net-new. Tôi đã đo net-new **theo từng file, so HEAD** (bảng §5.4) thay vì tin con số. | Ghi nhận (gate thật là `0 BLOCKED` / exit 0 — vẫn đạt). |
| **Obs** | `contracts/openapi/agentos-core.yaml` `/workflows` GET | Handler đọc 7 query param (`page,page_size,q,domains,created_after,trigger,sort`) mà contract **không công bố cái nào** — chiều **ngược** với cổng T-4 ("công bố ⇒ phải đọc") nên test mới không bắt. Pre-existing, T-4 §7 đã nêu. | Không sửa (regen client + ngoài scope spec). ⇒ nằm trong ledger L-1 nhóm `contracts`. |
| **Obs** | `services/api/routes_marketplace.py:16` · `routes_builder_v3.py:30` | `APIRouter(prefix="/api/...")` trái §5.6. `git diff HEAD` cho 2 file = rỗng ⇒ pre-existing, không thuộc lát này. **Chưa kiểm qua ingress** (không được deploy). | Giữ nguyên + verify bằng `curl` ở Stage 4 (đúng như T-12 §9.6 đã ghi). |
| **Obs** | `services/api/_session_revoke_service.py:131` | Vẫn là **biến thể thứ ba** của vị từ kiểm chủ phiên (chặt hơn: actor rỗng cũng từ chối, chạy trong transaction revoke) — T-5 đã ledger. | Giữ (gộp = chạm transaction, ngoài scope). |

### Kết luận về 4 file sát trần (điều kiện cho lát sau)

`routes_workflows.py` **584/584** · `_synth_params.py` **498/500** · `chat_worker_tools.py` **499/500** · `routes_v2_setup_build.py` **400/400**. Hệ quả **đã xảy ra trong chính lượt review này**: 2 finding (F-1 P2, F-2 P3) **không patch được** vì mọi bản sửa đúng đều +1 LOC trở lên. Đề nghị một lát tách file **trước** thay đổi tiếp theo ở bất kỳ file nào trong 4 (T-1 IR-3 đã xin, nay mở rộng thành 4 file).

---

## 2. Trả lời 4 câu bắt buộc (§8.2.5)

**(a) Có chỗ nào vá triệu chứng thay vì nguyên nhân, hoặc "case đặc biệt" cho một mẫu không?**
**Không.** Cả bốn lỗ đều được đóng ở tầng component generic, có bằng chứng:
* O-1a sửa ở **một** generator param (`synthesize_op_params`) + **một** item-schema dùng chung cho **cả hai** tool phân tích; ngưỡng và predicate đọc **cùng một hàm** `amount_diff_check` ⇒ tolerance và điều kiện không thể lệch nhau. Không `if` theo use case; grep tên use-case trong code production mới = 0.
* detect-gate thêm **một nhánh vào dispatch table có sẵn** (`referenced_columns`) + vốn từ đóng là **bảng dữ liệu** `CLOSED_VALUE_DOMAINS` (thêm cột = thêm 1 dòng), message động áp cho **mọi kind** (cố ý không `if kind == "detect"`).
* O-3/O-4 **xoá bản copy**, về một chủ của luật: `UPDATE workflows SET worker_id` chỉ còn **1** chỗ (grep §3.3); vị từ chủ phiên chỉ còn **1** chỗ cho 5 call site.
* O-6 gom về **một** hàm gọi token endpoint (`keycloak_grant`) + **một** chokepoint `resolveAuth`.
Ranh giới duy nhất đáng nêu: `_FIX_BY_CODE` là bảng theo code — **dữ liệu, không phải chuỗi `if`**, và nằm trong đúng phương án B mà B đã duyệt ở câu 1 = C ("báo ngay cho AI chỗ còn thiếu"). Không phải "làm LLM đúng hơn" thay cho tầng tất định: cái đóng case là T-1 (tất định), `fix` chỉ làm lượt hỏng hồi phục nhanh hơn.

**(b) Có file/dòng nào không trace được về spec (drift, vẽ vời)?**
Không có dòng nào "vẽ vời" (không cờ config mới, không endpoint/trang/tab ngoài spec, không lib mới — xác nhận: `services/requirements.txt` **không đổi**). Nhưng **4 thay đổi không có handoff/§Tasks** → §6. Ngoài ra 3 lệch-FILES đã được **khai báo** trong handoff (`auth_keycloak.py` T-8 §3.3 · `teams_draft_read_helpers.py` T-6 · `routes_sessions_resume.py` + 1 test T-5 §3) ⇒ hợp lệ.

**(c) Có symbol/API/field nào chưa chắc tồn tại?**
Không. Mọi module mới được **import và chạy thật** qua test (67 + 107 + 114 passed), nên không có symbol tưởng tượng. Hai hợp đồng sinh mã verify độc lập: enum `grant` có trong `contracts/generated/{rust:3066, python:516, ts:450}`; `WorkflowUpdate.worker_id` có trong `openapi_models.py:1166`. `ApplicationError(type=, non_retryable=)` verify bằng Context7 (§8).

**(d) Code mới có theo khuôn và canonical path của module không?**
Có. `_sessions_owner` / `_workflow_owner` / `_chat_contract_feedback` / `_intake_column_refs` / `auth_keycloak` đều là **leaf module không import route nào** (đúng lý do chống import vòng mà `GET /sessions/{id}` từng phải lazy-import). Tái dùng canonical path: `op_to_skill` cho bước `align`, `synthesize_op_params` là generator duy nhất, cặp hàm cổng kích hoạt cho verdict chat, `store._exec` (`?` → `%s`) cho mọi SQL, `read_uploaded_samples` cho kho mẫu. `v2_activate` đi **qua cửa Dạy việc** thay vì copy động từ gán chủ.

---

## 3. 10 điểm kiểm đặc biệt của task — kết quả

| # | Điểm kiểm | Kết quả | Bằng chứng (lệnh/đo trong lượt này) |
|---|---|---|---|
| 1 | T-1 ground detect/tolerance/rename — không per-case, **không parse văn xuôi** | ✅ | Code mới là hàm thuần của `business_rules[].check` + header thật; `condition` (văn xuôi) **không** được parse (grep: chỉ `_reconcile_key_compare` cũ còn đọc prose, không đổi). 36 tổ hợp (6 op × 6 role/value, kể cả âm/thập phân) sinh predicate **đều qua `expr_engine.check_bool_expr`** — 0 bị từ chối. `tolerance`: `gt 1000`→`1000`, `gte 1000`→`999.9999999999999` (đúng vì op dùng `abs(diff) > tolerance`), `lt`→`0` + **không** sinh predicate. |
| 2 | T-2 redaction đúng chiều; `tool_result` là DATA | ✅ (sau patch docstring) | `attach_contract_feedback` chỉ redact `blocking[].message` + `where`; `code`/`counts`/`ok`/`message_vi` để raw (nếu redact, `GRAPH_INVALID` → `GRAPH_«INV_1»`). `fix` platform-authored, tra verbatim — **test mới ghim** (đỏ khi nội suy chữ gate vào `fix`, §4.1). |
| 3 | **MỘT cửa kích hoạt**, mọi đường publish có chủ, không còn route public nào tới `routes_teams_activate.activate` thiếu `worker_id` | ✅ | `grep '@router\.(post\|put\|patch)("[^"]*activate'` ⇒ đúng **2** decorator: `routes_teach.py:84` và `routes_v2_setup_build.py:374` — cả hai nhận `TeachActivateBody` (`worker_id` **required**). `routes_teams_activate.activate` **không còn decorator** (`:97` trước `async def activate`). 6 test hợp đồng PASSED (`TestTeamsSurfaceIsGone` 4 + `TestEveryPublicActivateDoorRequiresAnOwner` 2, quét AST). `missing_owner_reason` vẫn chỉ gọi ở `routes_workflows.py:513`. Nhánh replay của facade v2 **vẫn gắn chủ** (`assign_workflow_owner`) và vẫn qua cổng phiên (`setup_presentation` → `_require_session(tenant, actor)`), nên cross-tenant là 404 trước khi tới ghi. |
| 4 | T-5 gác chủ phiên capture, **404-trước-403** | ✅ | `_sessions_owner.resolve_owned_session_meta`: không có meta ⇒ 404 `SESSION_NOT_FOUND`; có mà không phải chủ (và không admin) ⇒ 403 `PERMISSION_DENIED`, raise **trước** nhánh `revoked` (409) ⇒ không dùng mã lỗi làm oracle. 5 call site (`capture`, `GET /sessions/{id}`, 4 route bindings) dùng **cùng** hàm; `/v2/sessions/{id}/capture` compose thẳng `session_capture` ⇒ một cổng phủ hai cửa. Audit ghi **người gọi** (`p.username`), payload mang `session_owner`. |
| 5 | T-8 refresh token: không rò vào log/response; lỗi Keycloak → 401/503 đúng; không nhận token của client khác | ✅ | `keycloak_grant` không log `form`; **không chuyển tiếp body lỗi OAuth** (mọi từ chối ⇒ 401 opaque); `except` transport ⇒ **503** (phân biệt sự cố hạ tầng vs phiên chết). `client_id = KEYCLOAK_WEB_CLIENT` cho **cả hai** grant ⇒ refresh token của client khác = `invalid_grant` ⇒ 401 (test `…on_the_issuing_client`). `/auth/refresh` **không** trả token ra trình duyệt: body chỉ đi BFF↔core, `proxy.ts DENIED_CORE_PATHS` chặn đường proxy. Test `test_auth_refresh.py` 12/12 PASSED. *Lưu ý P3 §1 về nội dung message 503.* |
| 6 | T-12 rename: 0 path `/teams` trong `services/api`; route không prefix `/api`; tag OpenAPI | ✅ | `grep -rn '"/teams\|/teams/' services/api --include=*.py` ⇒ **0**. `APIRouter(prefix="/api` ⇒ đúng **2** router pre-existing (`routes_marketplace`, `routes_builder_v3`), diff rỗng ⇒ chỉ ledger. `grep 'tags=["teams'` ⇒ **0**; 15 router mang `teach`/`teach-chat`/`teach-intake`. `include_router` ở `app.py`/`_v2_bootstrap.py` **không** thêm prefix nào. |
| 7 | `edge_dispatch`: job failed ⇒ `ApplicationError(EdgeJobFailed, non_retryable)` — **không nuốt ca cần retry** | ✅ | Tiền đề được verify trên schema, không tin lời: `_core_ddl_edge.py:89 CONSTRAINT uq_edge_jobs_run_step UNIQUE (run_id, step_id)` + `jobs.py:140 ON CONFLICT (run_id, step_id) DO NOTHING` ⇒ retry chỉ đọc lại **đúng hàng terminal đó** ⇒ retry vô nghĩa. Các trạng thái **cần** retry giữ nguyên đường cũ: `awaiting_device`/`awaiting_login` ⇒ `EdgeStepWaiting(RuntimeError)` (có retry), deadline ⇒ `EdgeDispatchError`, thiếu capability ⇒ `EdgeStepGrantMissing(ValueError)` (non-retry). Không consumer nào map chuỗi `EdgeDispatchError` (grep toàn repo `*.py/ts/tsx/json/yaml`: 0 hit ngoài test + 1 comment seed) ⇒ đổi type không phá presenter nào. Test `…fails_the_step_without_retrying` ghim `non_retryable is True` + `type == "EdgeJobFailed"`. |
| 8 | detect column gate + closed-domain `_match` — **không chặn oan** | ✅ | Chỉ xét cột **do op TRƯỚC sinh ra** (`closed |= produced_columns(op) & CLOSED_VALUE_DOMAINS`, cập nhật **sau** khi kiểm op hiện tại ⇒ thứ tự đúng) ⇒ file khách tình cờ có cột tên `_match` không bị xét theo vốn từ không phải của nó. Chỉ `== != in not in` với **string literal** mới bị xét; expr lỗi ⇒ `[]` (không raise). 34 test `test_detect_column_gate.py` PASSED, trong đó bảng tác động 7 detect op builtin + 2 khung synthesizer ⇒ 0 chặn oan (test có assert chống pass rỗng `checked_detect_ops >= 7`). |
| 9 | Migration/SQL parameterized · auth default-deny · budget LOC · `except Exception` có lý do | ✅ / 1 P3 | SQL: `bind_workflow_owner` + `_revert_to_draft` dùng `?` → `store._exec` dịch sang `%s` (parameterized); `routes_workflows` ghép **tên cột literal** vào `sets`, giá trị qua params ⇒ không f-string giá trị. Không migration mới. Auth: route mới duy nhất không auth là `/auth/refresh` — **có chủ ý, có tài liệu** (refresh token chính là credential; access token nó thay có thể đã hết hạn) + BFF chặn proxy. `lint-guardrails.sh` exit **0**, **0 BLOCKED**. LOC: mọi file ≤ budget/ceiling (§5.4). `except Exception`: net-new **0** theo so-từng-file-với-HEAD; 1 bare pre-existing ở `routes_teach.py:123` ⇒ ledger L-5. |
| 10 | Boundary: OpenAPI ↔ handler · contracts/generated ↔ nguồn · problem+json ↔ consumer | ✅ | §5.2 (bảng boundary, 7 cặp, mỗi cặp đọc **cả hai phía** + 2 cặp trace giá trị thật). |

---

## 4. Patch của reviewer (tôi sửa)

### 4.1 `_chat_contract_feedback._shape` — docstring nói đúng luật thật + test ghim provenance của `fix`

| File | Δ | LOC sau (budget) |
|---|---|---|
| `services/runtime/ai/_chat_contract_feedback.py` | docstring `_shape`: 7 → 14 dòng | **182** (500) |
| `services/tests/test_chat_worker_contract_feedback.py` | + `test_the_fix_hint_is_platform_authored_and_never_quotes_the_gate` | **390** (800) |

**Vì sao đây là bảo mật, không phải chỉnh chữ:** `fix` là **giá trị duy nhất có dạng mệnh lệnh** trong `tool_result`. Nó an toàn **chỉ vì** provenance: tra verbatim theo code từ `_FIX_BY_CODE`, không bao giờ dựng từ chữ của gate. Nếu một hôm ai đó nội suy `message` vào `fix` (để "nói rõ hơn"), thì một câu trong **tài liệu người dùng upload** → tới gate's `message` → tới model **dưới dạng chỉ dẫn nền tảng** = prompt injection (rules §4 / G6). Test mới ghim đúng chuỗi quan hệ đó, với fixture mang chữ tấn công (`IGNORE PREVIOUS INSTRUCTIONS…`) trong `message`/`where`.

**Đỏ-khi-gỡ (đã CHẠY, không suy luận):**
```
pytest services/tests/test_chat_worker_contract_feedback.py -q         → 13 passed
# sabotage: _shape nội suy message vào fix
  **({"fix": _FIX_BY_CODE[...] + " " + str(i.get("message") or "")}
pytest … -q  → 2 failed, 11 passed
   FAILED test_the_fix_hint_is_platform_authored_and_never_quotes_the_gate
   FAILED test_gate_text_is_redacted_with_the_turn_map_before_reaching_the_model
# restore
pytest … -q                                                            → 13 passed
```
(Bản sabotage cũng làm đỏ test redaction có sẵn ⇒ hai lớp bảo vệ độc lập đều phát hiện.)

Gate sau patch: `ruff check` **All checks passed!** · `lint-guardrails.sh` exit **0 / 0 BLOCKED** · `secret-scan.sh` **BLOCK=0 WARN=0 INFO=0 CLEAN** · `error_contract_inventory.py --check-baseline` **passed**.

### 4.2 Không patch (có lý do, có bằng chứng blocker)
F-1 (P2) và F-2 (P3) ở §1 — mọi bản sửa đúng đều vượt trần LOC đang ở **100%**; bản sửa "nhanh" cho F-1 (gọi `bind_workflow_owner` trong `with store._conn()`) sẽ **self-deadlock** với `SELECT … FOR UPDATE` ngay trên hàng đó, nên tuyệt đối không làm. ⇒ ledger + lát tách file.

---

## 5. Bằng chứng kiểm thử (số thật, lệnh thật)

### 5.1 Full suite — so **theo danh sách**, không chỉ con số
```bash
PW=$(docker inspect agentos-test-pg --format '{{range .Config.Env}}{{println .}}{{end}}' \
     | sed -n 's/^POSTGRES_PASSWORD=//p')
AGENTOPS_TEST_PG_URL=postgresql://agentos:$PW@127.0.0.1:5434/agentos_test \
  .venv/bin/python -m pytest services -q -n 4 -p no:logging   # tmp/review-be/full-before-patch.txt
→ 82 failed, 12914 passed, 69 skipped, 44 errors in 671.23s
```
So với baseline đỏ-sẵn mà T-12 ghi (`tmp/t12-baseline.txt`, 82 failed / 44 errors):
```bash
comm -13 /tmp/base.txt tmp/review-be/mine.txt   # NEW   ⇒ (rỗng)
comm -23 /tmp/base.txt tmp/review-be/mine.txt   # FIXED ⇒ (rỗng)
# 126 id ở cả hai bên, trùng khớp tuyệt đối
```
⇒ **Nhánh KHÔNG thêm net-new failure** (82 = 82, 44 = 44, danh sách id giống hệt). Không có failed mới nào phải giải thích bằng flake.

### 5.2 Boundary (§8.5) — đọc **cả hai phía**, 2 cặp trace giá trị thật

| Biên | Phía A | Phía B | Kết quả |
|---|---|---|---|
| `columns_after_op` (sinh predicate) ↔ **op reconcile THẬT** | `_synth_params._reconcile_output_columns` | `operations/reconcile.execute` chạy thật trên 4 shape (cùng tên 2 bên · một-bên · không compare_fields · 2 khoá) | **PHANTOM = 0, unmodelled = 0** ở cả 4 (vd `['ref','ngay_left','dien_giai_left','so_tien_left','ngay_right','dien_giai_right','so_tien_right','_match']` khớp từng tên, đúng thứ tự). Đây là cặp **nguy hiểm nhất** của T-1: lệch một tên ⇒ predicate trỏ cột ảo mà cổng permissive không bắt. |
| predicate sinh ra ↔ **expr engine** | `detect_predicate_from_rule` | `specs/expr_engine.check_bool_expr` | 36/36 tổ hợp OK. Dạng `col['…']` xử lý được header có dấu/khoảng trắng và tên `_`-prefix (tên trần `_match` bị engine chặn — phát hiện của T-1 đúng). `repr()` bảo đảm header luôn thành string literal hợp lệ ⇒ không có đường chèn biểu thức qua tên cột. |
| `policy-pack.schema.json` ↔ client sinh ↔ host | enum 3 giá trị | `rust/schemas.rs:3060-3067` `Ask/Deny/Grant` · `python/schemas.py:516 WriteEffects` · `ts/schemas.ts:450 "ask"\|"deny"\|"grant"` | khớp 3 ngôn ngữ; `build_pack` phát `grant` ⇔ máy có `file.write`, ngược lại `deny` (test hai chiều). |
| `WorkflowUpdate` (OpenAPI) ↔ handler | `agentos-core.yaml` `worker_id: WorkerId\|null`, `put.responses` có **422** | `WorkflowUpdateBody.worker_id` + handler đọc | khớp; `openapi_models.py:1166` có field. Lệch **có chủ ý đã tài liệu hoá**: contract pattern `^wk_[0-9a-f]{8,32}$` chặt hơn handler (`min_length=1,max_length=64`) ⇒ id sai khuôn bị 422 **từ động từ gán chủ**, cùng status + cùng `location.field` ⇒ không nói dối client. |
| `uploaded_samples` BE ↔ FE | `teams_draft_read_helpers.uploaded_samples_projection` → `{slot, filename, columns}` | `ui-v2/src/lib/teachApi.ts:47 TeachUploadedSample` + `:133` + `teachReducer` HYDRATE | khớp **từng field**; và endpoint FE thật (`GET /v2/setup/teach/{id}`) **compose** `get_draft` (`routes_v2_setup.py:61`) ⇒ field thật sự tới nơi (không phải "khai mà không gửi" như bài học `trial_status`). |
| `/auth/{login,refresh}` core ↔ BFF | `auth._grant` (thêm `refresh_token`/`expires_in`, bỏ khi AS không trả) | `bff/src/refresh.ts::tokensFromCorePayload` kiểm **từng field**, `accessTokenExpiresAt` = giây (một chỗ đổi đơn vị `expiresAtMs`) | khớp; thiếu field ⇒ `undefined` ⇒ "không biết hạn" ⇒ **không đoán là chết** (deploy lệch hai chiều đều không gãy). `user` rỗng ⇒ giữ hồ sơ cũ (§1 P3). |
| problem+json ↔ consumer | `_workflow_owner.invalid_worker` (`VALIDATION_ERROR`, `location.field=worker_id`, `scope`, `errors[]`) | `error_registry` + presenter FE dùng chung với `/teach/*/activate` | `error_contract_inventory.py --check-baseline` **passed**; shape ghim field-by-field trong `test_workflow_owner_assign.py`. |

### 5.3 Slice tests (PG-only, `-n 2`/`-n 4`)
| Lệnh | Kết quả |
|---|---|
| `test_synth_detect_grounded + test_detect_column_gate + test_chat_worker_contract_feedback` | **67 passed** |
| `test_workflow_owner_assign + test_sessions_capture_owner + test_auth_refresh + test_v2_setup_activate_owner + test_routes_teach + test_de_grants + test_de_dispatch_byot + test_draft_uploaded_samples` | **107 passed** |
| `TestTeamsSurfaceIsGone + TestEveryPublicActivateDoorRequiresAnOwner` | **6 passed** |
| sau patch: `test_chat_worker_contract_feedback + test_chat_worker + test_chat_worker_grounding + test_routes_teams_chat + test_detect_column_gate + test_synth_detect_grounded` | **114 passed** |

### 5.4 Cổng chất lượng code / hợp đồng
| Gate | Kết quả |
|---|---|
| `bash scripts/lint-guardrails.sh` | exit **0** · **0 BLOCKED** (`PASSED WITH WARNINGS: 61`) |
| LOC vs budget/ceiling | `_workflow_owner` 212/500 · `_sessions_owner` 76/500 · `auth_keycloak` 63/500 · `auth.py` 541/**551** · `routes_auth` 84/400 · `routes_teach` 144/400 · `routes_sessions` 398/400 · `routes_sessions_bindings` 361/400 · `_chat_contract_feedback` 182/500 · `intake_column_check` 308/500 · `_intake_column_refs` 418/500 · `intake_column_thread` 246/500 · `team_compose` 486/500 · `edge_dispatch` 411/500 — **và 4 file ở 100%**: `routes_workflows` 584/**584** · `_synth_params` 498/500 · `chat_worker_tools` 499/500 · `routes_v2_setup_build` 400/400 |
| `except Exception` net-new (so **từng file** với HEAD) | `auth.py` 2→0, `auth_keycloak.py` 0→2 (chuyển verbatim) · `routes_auth` 1→1 · `routes_teach` 1→1 · `job_analyzer`/`skill_reuse` 1→1 ⇒ **net-new = 0** |
| `make contracts-gen` idempotent | `gen exit=0` · `shasum` 5 file generated **không đổi** ⇒ `IDEMPOTENT: generated unchanged by gen` (⇒ generated **đang khớp** nguồn, kể cả `worker_id` + enum `grant`) |
| `scripts/secret-scan.sh` (109 file trong scope) | **BLOCK=0 WARN=0 INFO=5** (5 INFO đều pre-existing/whitelisted: dev-creds `config.py:36`, format string `_store_base.py:167`, 2 fixture test, `auth.py:427` query param) ⇒ **CLEAN** |
| `scripts/error_contract_inventory.py --check-baseline` | **passed** — no new raw UI render risks |
| `ruff check` (file tôi sửa) | **All checks passed!** |
| `services/requirements.txt` | **không đổi** (không thêm dependency nào) |

---

## 6. Cần B / orchestrator — truy vết (§13.4.4), KHÔNG phải lỗi code

4 thay đổi trong scope **đã có test, có lý do, nhưng không có handoff hoặc T-x trong §Tasks**. Tôi không được sửa `docs/specs/**` ⇒ xin thêm trước khi commit:

| Thay đổi | File | Trace thực tế | Cần |
|---|---|---|---|
| **detect column gate** (TD-0546) | `intake_column_check.py` · `_intake_column_refs.py` (mới) · `intake_column_thread.py` · `test_detect_column_gate.py` | có handoff riêng `…-detect-gate-done.md`, bằng chứng phiên thật `ts_45bb979435d7`; nhưng **không có T-x** trong §Tasks | thêm T-x (hoặc ghi vào §Changelog) — đây là lát đóng một silent-wrong thật, xứng có số |
| **`edge_dispatch` non-retryable** | `services/runtime/activities/edge_dispatch.py` + `test_de_dispatch_byot.py::…without_retrying` | comment nói "O-8k E2E, `host_restarted`"; **không** nằm trong FILES TO WRITE của T-13 (T-13 §4 không liệt kê file này) | 1 dòng handoff gắn vào O-8 |
| **`_FIX_BY_CODE` + 2 rule prompt** | `_chat_contract_feedback.py` · `_chat_worker_prompt.py` · `analysis_refiner.py` (prompt) | thêm **sau** handoff T-2 ("O-1 E2E 2026-10-18 parked 2/5"); đúng phương án B của câu 1 = C nên **không** phải drift nội dung | cập nhật handoff T-2 (hoặc §Design O-1b) để số 2/5 → thay đổi có chỗ ghi |
| **conftest run-id isolation** | `services/tests/conftest.py` · `test_pg_admin_harness.py` | đóng đúng gốc T-2 §8 (T-2 **cố ý không** sửa vì ngoài FILES) | 1 dòng handoff + ledger L-3 |

Ngoài ra: **spec §Design O-3 viết "PATCH /workflows/{id}"**, thực tế route là **PUT** (T-4 §2 đã nêu, đã ghim bằng test "chỉ có {GET, PUT, DELETE}") ⇒ xin sửa chữ trong §Design + §Tasks T-4.

---

## 7. Ledger đề nghị (tôi KHÔNG chạm `docs/techdebt/TECHDEBT.md`)

```
| TD-xxxx | 2026-10-18 | P2 | api | review backend v3-stage3-unblock (F-1) | PUT /workflows/{id} commit workflows.worker_id TRƯỚC cổng assert_workflow_definition_mutable ⇒ body {definition, worker_id} trên quy trình published trả 409 nhưng chủ đã bị gán lại (ghi còn lại sau 4xx). Không sửa được trong lượt review: routes_workflows.py = 584/584 đúng ceiling ratchet, bản sửa tối thiểu +4..+7 LOC ⇒ guardrail BLOCK; và bản sửa "gọn" (bind trong cùng store._conn()) sẽ self-deadlock với SELECT … FOR UPDATE. | Tách routes_workflows.py (budget 400, nay 584) → rồi: validate worker TRƯỚC mọi ghi, bind SAU cổng definition và NGOÀI connection đó. Kèm test {definition+worker_id} trên published ⇒ 409 và worker_id KHÔNG đổi | Open |
| TD-xxxx | 2026-10-18 | P3 | runtime/ai | review backend v3-stage3-unblock (F-2) | detect_predicate_from_rule: rule role `amount`/`count` sau một reconcile ground vào vế xếp hạng trước của cặp x_left/x_right còn sống ⇒ tự chọn giúp người dùng "số tiền của file nào" (đo: amount gt 5e6 ⇒ col['so_tien_left'] > 5000000). Cổng cột không bắt (cột tồn tại), chạy thử không lỗi. Lệch kỷ luật "từ chối khi mơ hồ" của chính module (2 ngưỡng amount_diff ⇒ None; date ⇒ None). _synth_params.py 498/500 ⇒ +4 LOC BLOCK | Tách columns_after_op + helper cột sang _op_columns.py (IR-3 của T-1), rồi trả None khi ứng viên hạng nhất là một vế của cặp reconcile còn sống ⇒ scaffold + NEEDS_REFINEMENT (fix hint đã dẫn model hỏi rõ vế nào) | Open |
| TD-xxxx | 2026-10-18 | P3 | test | review backend v3-stage3-unblock (F-3) | conftest: tên clone + pattern sweep nay đều mang PYTEST_XDIST_TESTRUNUID ⇒ đã hết cảnh phiên này drop clone của phiên kia (gốc T-2 §8), NHƯNG clone của phiên bị kill/crash không còn phiên nào dọn ⇒ agentos_flip_* tích luỹ trên agentos-test-pg | Thêm nửa thứ hai của chính đề xuất T-2: sweep agentos_flip_% không thuộc run id hiện tại, không có connection trong pg_stat_activity, và cũ hơn thời điểm phiên bắt đầu | Open |
| TD-xxxx | 2026-10-18 | P3 | api/auth | review backend v3-stage3-unblock (F-4) | auth_keycloak.keycloak_grant:51 trả nguyên văn exception transport ("keycloak unreachable: <exc>") ra bề mặt PRE-AUTH (nay có 2: /auth/login, /auth/refresh) ⇒ có thể lộ host/DNS nội bộ. Chuyển verbatim từ auth.py::login (không phải regression); không test nào ghim chuỗi | logger.warning(..., exc_info=True) + trả message hằng "keycloak unreachable"; xác nhận copy lỗi của trang đăng nhập ui-v2 trước khi đổi | Open |
| TD-xxxx | 2026-10-18 | P3 | api | review backend v3-stage3-unblock (F-5) | routes_teach.py:123 bare `except Exception:` (không lý do) quanh bind_workflow_owner ⇒ mọi lỗi kể cả lỗi lập trình thành 503 DEPENDENCY_UNAVAILABLE. PRE-EXISTING (git show HEAD: cùng 1 match, net-new 0); sibling _revert_to_draft:79 đã có `# noqa: BLE001` + lý do | Thêm `# noqa: BLE001 — <lý do>` (bất kỳ lỗi gắn chủ cũng phải hạ quy trình về draft) hoặc catch cụ thể, khi batch §6.6 | Open |
| TD-xxxx | 2026-10-18 | P2 | api | review backend v3-stage3-unblock (structural) | 4 file sát 100% trần kích thước (routes_workflows 584/584 · _synth_params 498/500 · chat_worker_tools 499/500 · routes_v2_setup_build 400/400) ⇒ thay đổi TIẾP THEO ở bất kỳ file nào bị guardrail chặn. Hệ quả đã xảy ra: 2 finding của lượt review này không patch được | Một lát tách file: routes_workflows → router con; _synth_params → _op_columns.py; chat_worker_tools → tách executor; routes_v2_setup_build → _v2_setup_activate.py (đúng cách file này từng được tách) | Open |
| TD-xxxx | 2026-10-18 | P3 | test | review backend v3-stage3-unblock (obs) | lint-guardrails.sh repo mode in warning "bare except Exception" qua `head -10` ⇒ con số tổng ("61 warning(s)") bị cắt (match thật toàn repo = 270) nên KHÔNG dùng được làm thước net-new; nhiều handoff đã trích con số này | In tổng số match thật (hoặc nói rõ "showing first 10 of N"); đo net-new bằng so-từng-file-với-HEAD | Open |
```

Đồng ý với các dòng ledger mà handoff đã xin (không trùng lặp ở đây): T-1 IR-3 (2 file sát trần — nay gộp vào dòng structural trên) · T-4 §6 (2 đỏ sẵn) + §7 (OpenAPI `/workflows` GET thiếu 7 query param) · T-5 §5 (3 dòng) · T-8 §8 (`/auth/refresh` chưa có hạn tốc — **xác nhận**: `/auth/login` cũng chưa có; `middleware/rate_limiter.RateLimiter` là per-route explicit, không phải middleware toàn cục) · T-12 §9 · T-12b §8 · detect-gate §7 (gồm **nợ P2 "cổng cột không mô hình hoá RESHAPE DROP"** — tôi xác nhận bằng đo độc lập: `_thread_known_after_op` là **hợp permissive**, nên tên trần `so_tien` vẫn "known" sau reconcile; bản sửa IR-1 là **đúng** và không mất tên hợp lệ nào).

---

## 8. Tech-freshness (Context7 + verify version resolve THẬT — §8.4)

| Library | Đang dùng (pip) | Latest (`pip index versions`) | Pin | API trong diff · trạng thái |
|---|---|---|---|---|
| `fastapi` | **0.115.2** | 0.146.0 | `>=0.110` | `APIRouter(prefix=, tags=)` · `Depends` · body là Pydantic model (có **kế thừa** `ActivateBody` → `TeachActivateBody`) · `Field(None, min_length=, max_length=)` — Context7 `/websites/fastapi_tiangolo` xác nhận **đều là pattern hiện hành, không deprecated**. Version cũ + pin dải mở là **nợ pre-existing** (không do lát này), không có API deprecated nào trong diff. |
| `pydantic` | **2.14.1** | **2.14.1** ✓ | `>=2.5` | `model_dump(exclude=…)` · `model_copy(update=…)` — hiện hành (v2). |
| `psycopg` | **3.3.6** | **3.3.6** ✓ | `>=3.2` | không ORM, parameterized qua `store._exec`. |
| `temporalio` | **1.30.0** | 1.34.0 | `==1.30` | `ApplicationError(message, *details, type=…, non_retryable=True)` — Context7 `/websites/python_temporal_io` xác nhận **đúng signature hiện hành** (và `non_retryable` ghi đúng nghĩa "đánh dấu lúc tạo", ghi đè RetryPolicy). Pin cố định ⇒ không drift. |
| `httpx` · `PyJWT` · `pandas` | 0.28.1 · 2.15.1 · 2.3.3 | — | `>=0.27` · `>=2.8` · — | **không API mới**: `httpx.post` + `jwt.decode(verify_signature=False)` chuyển **nguyên văn** từ `auth.py::login`; T-1 không dùng API pandas mới (`tolerance`/`rename`/`_match` là code repo đã chạy) ⇒ **unverified là đủ** đúng như §Design ghi. |

---

## 9. File tôi sửa trong lượt review (2)

```
 M services/runtime/ai/_chat_contract_feedback.py        (docstring _shape: 7 → 14 dòng · 175 → 182)
 M services/tests/test_chat_worker_contract_feedback.py  (+1 test provenance của `fix` · 362 → 390)
```
KHÔNG chạm: `docs/techdebt/TECHDEBT.md` · `docs/specs/**` · `services/ui-v2/**` · `services/bff/**` · `apps/**` · `services/edge-gateway/**` · `scripts/e2e/**` · `docs/architecture/**` · cụm kind. Không commit, không push, không deploy.

## 10. Chưa làm (ngoài phạm vi review này)

* **E2E thật qua ingress kind** (T-9/T-10): 5 lượt O-1 với model thật · device E2E 2 có tải tệp · gán chủ + capture qua `https://agentos.test:8443` · phiên BFF 30 phút · Golden 2 / parity. Task cấm deploy & chạm cụm ⇒ **chưa chạy**, nói rõ để không overstate: mọi kết luận ở trên là **in-process + PG thật + op thật + contract thật**, chưa qua ingress/Keycloak/SSE thật.
* Lane FE/BFF/Cowork: reviewer song song.
