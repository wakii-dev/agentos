# hr-07b-econtract-signing-reminder — Kế hoạch thực hiện

> **Cho agent thực hiện:** BẮT BUỘC dùng skill superpowers:subagent-driven-development (khuyến nghị) hoặc superpowers:executing-plans để làm từng task. Các bước dùng `- [ ]` để đánh dấu.

**Mục tiêu:** Dựng `wf_hr_07b` (pack `hr-h5-labor-contract-review`, nhân viên số `wk_hr_h5`, tenant `long_chau`). Mỗi ngày 12h00 quy trình đọc 3 danh sách hồ sơ trên eContract **bằng phiên đăng nhập HR đã lưu**, tính mốc D+2 / D+3, rồi gửi FChat nhắc từng nhân viên chưa ký. Kết quả là 6 bảng trên trang Ca làm.

**Kiến trúc:**
- Một nguồn **live** mới `portal_session_api`, đăng ký trong sổ `specs/live_capabilities.py` (đường chuẩn, đã được `resolve_live_fetch_data` nối sẵn vào `run_skill_spec`). Nguồn này đọc phiên qua endpoint runtime, kiểm `exp` của cookie JWT, và làm mới phiên trong trình duyệt khi token hết hạn. Sau khi làm mới thì ghi phiên lại qua endpoint runtime mới. Cuối cùng GET cùng origin qua `http_gateway` và trả `{"records": [...]}`.
- Thêm phần gắn phiên và cổng kiểm phiên cho cổng mà op khai (`params.params.portal`), không dựa vào tên trường.
- Digest có thêm: `once_key` (bảng mới `notify_once`), `per_item`, `run_link: false`, kiểm độ dài tin, `on_failure: report`.
- Fragment `wf_hr_07b` chỉ dùng skill có sẵn, không có bước LLM.

**Tech stack:** Python 3.12, httpx `>=0.28.1,<0.29`, Playwright Python `1.59.0` (bản đang pin, không đổi), PostgreSQL, pack JSON, dev EKS (`eks-agentos-dev`, ns `agentos`).

**Spec:** `docs/specs/hr-07b-econtract-signing-reminder.html`, B duyệt 2026-11-19. Bản BU: `docs/architecture/hr-07b.html`. Khi spec và kế hoạch này lệch nhau thì **Autonomous Decisions** của kế hoạch thắng. Chúng được ghi ngược vào spec §Design ở Task 0.

## TASK
Làm theo spec đã duyệt. Chạy thành DAG sub-agent (rules G2). Mỗi stage kết thúc bằng một cổng kiểm chạy bằng lệnh, cộng file handoff `docs/_handoff/hr-07b-econtract-signing-reminder-stage-N-done.md`.

## WORKING DIR
- Repo `/Users/macbook/orca/workspaces/agentos/HR-07`. Nhánh `feat/<n>-hr-07b-econtract-signing-reminder`, tạo bằng `bash scripts/gitlab/claim.sh <n> --spec hr-07b-econtract-signing-reminder` từ `origin/ci` (Task 0).
- Đường dẫn pack trong kế hoạch tính từ `services/runtime/workforce_seed/`.

## CONTEXT
- Test offline: `.venv/bin/python -m pytest --noconftest -o addopts='' <files> -q`.
- Test PG: `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <files> -n 4`. Máy hiện **không có** `~/.kube/agentos-eks-dev.yaml`, nên lane PG và mọi bước deploy chỉ chạy được qua pipeline `deploy-eks` khi MR vào `ci`, hoặc trên máy có kubeconfig. Ghi rõ "chưa chạy PG" trong handoff nếu không chạy được, không đánh dấu ✅.
- CI đã có (dữ liệu, không code): cổng `econtract_fpt_com` trong `portal_catalog` của tenant `long_chau`, và phiên `sess_6b26f190a103` (chủ `hongvtx`, hạn 26/11).
- Khuôn mẫu: resolver `activities/live_resolver.py`, capability `prior_run_table` (`activities/prior_run_table.py`), đọc phiên `activities/live_fetch._read_session_state`, chọn phiên của người chạy `session_binding_resolver.runner_session_for_worker` / `_own_session_sql`, trình duyệt `browser_pool_client.acquire_browser` + `browser_context_opts.apply_tls_opts`, dừng chờ đăng nhập `session_resume.park_and_raise_awaiting_login`, HTTP `tools/http_gateway.fetch` (caller mẫu `activities/api_fetch._pinned_request`), lịch + duyệt `wf_ams_w1_03` (`packs/ams-w1-ticket-coordination.json`), fragment `packs/authoring/fragments/wf_hr_07a.json`.

## Global Constraints
- Chỉ `long_chau`. Chỉ đọc eContract (GET). Thao tác ghi ra ngoài duy nhất là FChat.
- Không bước nào dùng LLM. Không thêm thư viện. Không gõ cứng email, mã tổ chức hay tên người trong code hoặc pack.
- Cookie, token, email, tên nhân viên không bao giờ vào log, artifact, audit hay biên nhận. Audit chỉ ghi số đếm.
- Mọi lỗi đều fail loud hoặc dừng ở trạng thái người xử lý được (`awaiting_login`). Không bao giờ trả bảng rỗng khi thực ra là lỗi.
- Budget file theo P2.3: `routes_*.py` 400 · `*.tsx` 300 · test 800 · file khác 500. `routes_portal_catalog.py` đang **đúng 400**.
- Lịch: `0 12 * * *`, `Asia/Ho_Chi_Minh`. Ngày tính theo ngày lịch và múi giờ tenant.
- Luật nhắc (R-10): lần 1 khi D+2 ≤ ngày chạy < D+3. Lần 2 khi ngày chạy ≥ D+3 và thời điểm chạy < 18:00 ngày D+4. Quá hạn khi thời điểm chạy ≥ 18:00 ngày D+4. Đã ký hoặc chưa có D thì bỏ qua.
- Digest của 07b: `per_item: true`, `once_key` `"{envelope_id}:{email}:lan1"` / `"{envelope_id}:{email}:lan2"` (R-20: khoá gồm người nhận để tin thử không chiếm khoá của người ký thật), `run_link: false`, `on_failure: report`, `max_recipients: 200`. Giới hạn độ dài lấy từ `services/integrations/fptchat/client.py::_MAX_MESSAGE_LEN` (2000), không gõ lại số.
- Bước duyệt: `guard` "danh sách nhắc không rỗng", `auto_approve_allowed: true`, `approver_role: "hr.approver"`.
- Chữ hiển thị: tiếng Việt, đúng thuật ngữ v3. Định danh trên URL, slug, tên file phải là tiếng Anh kebab-case.

## Review Focus
1. **eContract trả 200 nhưng là trang HTML** (phiên đã chết, SPA trả `index.html`): phải coi là chưa đăng nhập, làm mới 1 lần, rồi `awaiting_login`. Không được báo lỗi "không phải JSON" kiểu chung chung. Test ở Task 2.
2. **Hôm nay không có hồ sơ nào chờ** (danh sách rỗng): bảng rỗng hợp lệ, bỏ qua duyệt, không gửi gì, lượt chạy thành công. Không được coi là lỗi. Test ở Task 2 (`allow_empty`) và Task 6 (golden).
3. **Nhiều cookie cùng tên `access_token`** (domain `.fpt.com` và `econtract.fpt.com`, hoặc khác path): chọn cookie khớp host cổng, `exp` muộn nhất. Không có cookie nào khớp thì báo lỗi. Test ở Task 2.
4. **Ngày đóng dấu có giờ UTC** (ví dụ `…T17:30:00Z` thực ra là ngày hôm sau ở giờ VN): đổi sang `Asia/Ho_Chi_Minh` trước khi tính D (`dt_in_zone`). Test golden ở Task 6.
5. **Hai lượt chạy cùng lúc** (bấm tay trùng giờ chạy lịch): `notify_once` giành quyền nên không gửi trùng. Ghi phiên bị lệch generation (409) thì đọc lại phiên rồi dùng tiếp, không fail. Test ở Task 3 (409 → đọc lại) và Task 5 (giành quyền đồng thời).

## AUTONOMOUS DECISIONS (ghi vào spec §Design ở Task 0)
| # | Quyết định | Căn cứ |
|---|---|---|
| AD-5 | Nguồn eContract là capability **live** `portal_session_api` trong `LIVE_CAPABILITIES` (`generic_resolvable=True`, `needs_session=True`, `session_role="fetch.portal_api"`, `allow_empty=True`, `records_key="records"`). Op khai `{"kind":"fetch","params":{"source":"live","access_method":"portal_session_api","params":{…}}}`. Không thêm resolver mới, không đổi `params_fetch` trong schema. | `live_resolver.resolve_live_fetch_data` đã nối trong `workflow.py:986-995`; `prior_run_table` đọc `fetch["params"]` theo cùng cách. Schema `params_fetch.source` không có `portal` và `query` chỉ nhận chuỗi (khảo sát 2026-11-19). |
| AD-6 | `LiveParam` có thêm kiểu `"object"` (giá trị là dict, JSON được). Trong `query`, giá trị là dict hoặc list thì được `json.dumps(separators=(",",":"), ensure_ascii=False)` trước khi URL-encode. Bỏ khoá `query_json_keys` ghi trong spec. | `_coerce_scalar` chỉ hỗ trợ string/number/date/boolean. API eContract nhận `search` là JSON. |
| AD-7 | Worker `automation_portal_api` (năng lực `fetch.portal_api`) thêm vào roster `_FINANCE_WORKERS` của `workers/bootstrap_finance.py`, không tạo file bootstrap mới. Tên file "finance" lệch nghĩa thì mở issue tech-debt. | `register_finance_workers` được gọi ở 6 chỗ (`executor_governance`, `activate_flow`, `bootstrap_enterprise`, `worker_seed`, `session_binding_resolver`, `_run_start_service`). Một roster thì không phải sửa 6 chỗ. |
| AD-8 | Phiên của cổng (không có key trong definition) được chọn theo `(tenant, source_system = params.portal, actor = người chạy)` bằng hàm mới `own_portal_session_key(...)` trong `session_binding_resolver.py`, dùng lại `_own_session_sql`. Gọi ở 3 chỗ: run start (`bind_run_sessions`), cổng kiểm (keys), cổng kiểm theo lịch (`extra_keys`). Activity chọn lại mỗi lần chạy (như #490). | `runner_session_for_worker` cần `mapped_key` để biết cổng; `_own_session_sql` đã có điều kiện `source_system`. |
| AD-9 | Cả lệnh đọc và lệnh ghi phiên runtime chuyển sang `services/api/routes_runtime_sessions.py`. `routes_portal_catalog.py` re-export `runtime_read_session` để import cũ không gãy. Đường dẫn và hành vi lệnh đọc giữ nguyên. Lệnh đọc trả thêm `credential_generation`. | `routes_portal_catalog.py` đã đúng 400 LOC. |
| AD-10 | `per_item: false` + `once_key`: dòng đã gửi bị loại trước khi gom, tin của mỗi email chỉ gồm các dòng chưa gửi. `per_item: true`: mỗi dòng một tin, khoá ledger `notify_sends` = `<step_id>#<sha256(once_key)[:12]>`. | Giữ hành vi cũ khi không có `once_key` / `per_item`. |

## QUYẾT ĐỊNH CỦA B (bắt buộc làm theo)
- Đọc eContract bằng phiên đăng nhập trên AgentOS, không chờ MCP. Mỗi lượt kiểm `access_token`, hết hạn thì làm mới và lưu lại phiên.
- Nhắc theo cách A (D+2 / D+3). Không duyệt tay hằng ngày: dùng Tự duyệt theo khuôn `wf_ams_w1_03`.
- Mỗi hồ sơ một tin. Tin quá dài thì không gửi, báo lỗi, không cắt.

## STAGES (DAG)

### Stage 0 — chuẩn bị (orchestrator)
| Agent | Task | File ghi |
|---|---|---|
| orchestrator | Task 0 | `docs/specs/hr-07b-econtract-signing-reminder.html`, `docs/roadmap/decisions/0108-portal-api-source-via-session.md` |
- Cổng kiểm: issue tồn tại và đã nhận việc (`glab issue view <n>` có assignee, `status::doing`, milestone đúng slug); ADR có trên nhánh; spec có AD-5…AD-10.
- Handoff: `…-stage-0-done.md`.

### Stage 1 — năng lực nền tảng (song song, không trùng file)
| Agent | Task | File ghi |
|---|---|---|
| A | Task 1 (phiên theo cổng + worker + cổng kiểm) | `session_requirements.py`, `session_binding_resolver.py`, `workers/bootstrap_finance.py`, `api/_run_start_service.py`, `api/_run_session_gate.py`, `session_scheduled_gate.py`, test mới |
| B | Task 2 (capability `portal_session_api`) | `specs/live_capabilities.py`, `activities/portal_session_api.py`, `activities/portal_session_refresh.py`, `activities/__init__.py`, test mới |
| C | Task 3 (ghi phiên runtime) | `api/routes_runtime_sessions.py`, `api/routes_portal_catalog.py`, `api/app.py`, `runtime/runtime_session_client.py`, `runtime/session_vault.py`, test mới |
| D | Task 4 + Task 5 (digest) | `activities/notify_digest.py`, `activities/notify_once.py`, `migrations/notify_once.py`, `migrations/_steps_platform.py`, test mới |
- Task 2 dùng chữ ký của Task 3 (`write_session`) và Task 1 (`own_portal_session_key`) **theo Interfaces**, test bằng fake. Không chờ code thật.
- Cổng kiểm: `.venv/bin/python -m pytest --noconftest -o addopts='' services/tests/test_portal_session_requirements.py services/tests/test_portal_session_api.py services/tests/test_runtime_session_write.py services/tests/test_notify_digest_once.py -q` xanh; `bash scripts/lint-guardrails.sh` sạch; `test-eks.sh` cho các file PG (hoặc ghi "chưa chạy PG"); `services/tests/test_session_*` và `test_notify*` cũ không có test đỏ mới so với `origin/ci`.

### Stage 2 — lượt dò cấu trúc trên EKS (Task 6a)
- Đọc handoff stage 1. Cần deploy (MR nháp vào `ci` hoặc `deploy-fast.sh` trên máy có kubeconfig) và cần T-2 phía người (đổi `login_url` cổng sang `/app/`, HR tạo phiên mới, `/probe` alive).
- Cổng kiểm: file `…-stage-2-done.md` có **tên trường, kiểu, số dòng** của 3 response (không giá trị), `rows_path` đã chốt, và trả lời OQ-1, OQ-2. Không có giá trị PII nào trong file (`scripts/secret-scan.sh` sạch).

### Stage 3 — quy trình (Task 6b, Task 7)
- Đọc handoff stage 2. Cổng giả trong cluster (Task 7) và fragment (Task 6b) chạy song song: file không trùng.
- Cổng kiểm: golden `wf_hr_07b` strict 1.0, `_broken` exit 1; test pack xanh; `scripts/wf_readiness.py` không còn gap trừ `e2e_lane`; pack lint 0 lỗi.

### Stage 4 — RAI, review, E2E, commit
- Task 8 (RAI, A ký) → Task 9 (senior review G8 + scan G9) → Task 10 (E2E qua ingress) → Task 11 (B test → commit → MR; push khi B bảo).

---

### Task 0: Issue, ADR, cập nhật spec

**Files:**
- Modify: `docs/specs/hr-07b-econtract-signing-reminder.html` (Changelog, §Design thêm AD-5…AD-10, sửa ví dụ op G-1 theo AD-5/AD-6, Tasks thêm số issue)
- Create: `docs/roadmap/decisions/0108-portal-api-source-via-session.md` (khuôn `docs/roadmap/decisions/0001-adr-template.md`)

- [ ] **Bước 1:** Tạo issue GitLab: tiêu đề `HR-07b · Nhắc ký HĐLĐ trên eContract (Flow 2)`, nhãn `kind::feature`, `P2`, `area::worker`, milestone `hr-07b-econtract-signing-reminder`. Rồi chạy `bash scripts/gitlab/claim.sh <n> --spec hr-07b-econtract-signing-reminder`. Mong đợi: nhánh `feat/<n>-hr-07b-econtract-signing-reminder` và worktree `tmp/wt-<n>`.
- [ ] **Bước 2:** Viết ADR 0108: bối cảnh (eContract không có API cho service), quyết định (nguồn live `portal_session_api`: chỉ GET, cùng origin với `login_url` cổng, phiên đúng chủ, cookie không ra khỏi cluster, làm mới bằng trình duyệt, runtime ghi lại phiên có kiểm generation), lựa chọn đã loại (client viết riêng từng cổng; lấy cookie ra máy; chờ MCP), rủi ro còn lại (phiên HR hết hạn sau tối đa 7 ngày nếu eContract không gia hạn refresh token; giao diện eContract đổi thì `refresh_url` có thể phải sửa), quan hệ với MCP (MCP vẫn ưu tiên khi hệ thống có API cho service). Trạng thái "Chờ B ký".
- [ ] **Bước 3:** Cập nhật spec như ở mục Files. Chạy `python3 -c "import html.parser;p=html.parser.HTMLParser();p.feed(open('docs/specs/hr-07b-econtract-signing-reminder.html').read())"` và `bash scripts/secret-scan.sh docs/specs/hr-07b-econtract-signing-reminder.html docs/roadmap/decisions/0108-portal-api-source-via-session.md`. Mong đợi: không lỗi, CLEAN.
- [ ] **Bước 4:** Commit `docs(hr-07b): spec + ADR 0108 nguồn API cổng qua phiên (#<n>)`, kèm `docs/architecture/hr-07b.html`.

### Task 1: Phiên theo cổng — chọn, gắn, cổng kiểm (R-5)

**Files:**
- Modify: `services/runtime/session_requirements.py`, `services/runtime/session_binding_resolver.py`, `services/runtime/workers/bootstrap_finance.py`, `services/api/_run_start_service.py` (`bind_run_sessions`, `assert_required_sessions_bound`), nơi tạo keys cho cổng kiểm interactive (`services/api/_run_session_gate.py`, gọi `session_run_gate.required_session_keys`), `services/runtime/session_scheduled_gate.py` (`assert_scheduled_sessions_live`, tham số `extra_keys`)
- Test: `services/tests/test_portal_session_requirements.py`

**Interfaces:**
- Produces:
  - `session_requirements.portal_session_needs(definition: Any) -> list[dict]`: mỗi op `fetch` có `params.source == "live"` mà capability `needs_session` và `session_role == "fetch.portal_api"` cho ra `{"source_system": params.params.portal, "capability": "fetch.portal_api", "op_id": op.id}`. Bỏ trùng theo `source_system`. Op có `guard` sai với inputs thì không tính (bản theo inputs: `portal_session_needs_for_inputs(definition, inputs)`).
  - `derive_required_sessions` và `required_sessions_for_inputs` thêm các `source_system` này. `definition_fetch_capabilities` thêm `"fetch.portal_api"` khi có nhu cầu.
  - `session_binding_resolver.own_portal_session_key(store, *, worker_id: str, tenant_id: str, owner: str, source_system: str) -> str | None`: `_own_session_sql(require_bound=False, source_system=…, entity=None)`, tham số `(worker_id, tenant_id, owner, MACHINE_KEY_PREFIXES, source_system)`. Store không có `_conn` thì trả `None`.
  - `bootstrap_finance._FINANCE_WORKERS` thêm `{"worker_id": "automation_portal_api", "display_name": "An Cổng", "capabilities": ["fetch.portal_api"], "owner_role": "platform.admin", "risk_level": "sensitive"}`.
  - `bind_run_sessions`: với mỗi nhu cầu cổng, `key = own_portal_session_key(store, worker_id="automation_portal_api", tenant_id, owner=initiator, source_system)`. Có key thì `vault.bind_worker(key, worker_id, bound_by=initiator)`, `worker_map[key] = worker_id`, `bound.append(key)`. `assert_required_sessions_bound` coi cổng đó là đã có khi `key in bound_keys`.
  - Cổng kiểm interactive và theo lịch: key của chủ (người bấm / `schedule_run_actor`) được thêm vào tập key kiểm. Không có key thì cổng kiểm từ chối với `SESSION_REQUIRED` (409) và nêu `source_system`.

- [ ] **Bước 1: Viết test đỏ**
```python
def test_live_portal_op_needs_its_portal():
    defn = {"steps": [{"id": "s01", "skill_spec": {"operations": [{"id": "f", "kind": "fetch",
        "params": {"source": "live", "access_method": "portal_session_api",
                   "params": {"portal": "econtract_fpt_com"}}}]}}]}
    assert {"source_system": "econtract_fpt_com"} in derive_required_sessions(defn)
    assert "fetch.portal_api" in definition_fetch_capabilities(defn)

def test_guard_false_portal_op_not_required():
    # cùng defn, step có guard "flag == true", inputs {"flag": False} ⇒ [] từ required_sessions_for_inputs

def test_tax_tables_unchanged():
    # definition có cqt_session_key ⇒ derive_required_sessions == [{"source_system": "cqt_portal"}] như trước

def test_portal_worker_registered():
    reg = WorkerRegistry(); register_finance_workers(reg)
    assert [w.worker_id for w in reg.find_by_capability("fetch.portal_api")] == ["automation_portal_api"]

def test_own_portal_session_key_without_db_is_none():
    assert own_portal_session_key(object(), worker_id="w", tenant_id="t", owner="u", source_system="p") is None
```
- [ ] **Bước 2:** Chạy `.venv/bin/python -m pytest --noconftest -o addopts='' services/tests/test_portal_session_requirements.py -q`. Mong đợi: FAIL (`portal_session_needs` / capability chưa có).
- [ ] **Bước 3:** Cài như Interfaces. Đọc capability qua `specs.live_capabilities.live_capability(access_method)` (dùng `needs_session` + `session_role`). Không gõ cứng chuỗi `portal_session_api` trong `session_requirements`.
- [ ] **Bước 4:** Thêm test PG `test_bind_run_sessions_binds_owner_portal_session` (nếu chạy được PG): seed phiên `source_system="econtract_fpt_com"`, `actor="u1"`; `bind_run_sessions(..., initiator="u1")` trả `{key: "automation_portal_api"}`, `out_bound == [key]`; `initiator="u2"` ⇒ không gắn, `assert_required_sessions_bound` raise `SESSION_REQUIRED`.
- [ ] **Bước 5:** Chạy lại file test mới + `services/tests/test_session_requirements*.py services/tests/test_run_start*.py services/tests/test_session_run_gate*.py`. Mong đợi: PASS, không có test đỏ mới.

### Task 2: Capability `portal_session_api` (R-1, R-2, R-3, R-17)

**Files:**
- Modify: `services/runtime/specs/live_capabilities.py` (LiveParam kiểu `"object"`, capability mới), `services/runtime/activities/__init__.py` (import module mới)
- Create: `services/runtime/activities/portal_session_api.py` (activity + hàm thuần), `services/runtime/activities/portal_session_refresh.py` (trình duyệt làm mới)
- Test: `services/tests/test_portal_session_api.py`

**Interfaces:**
- Consumes: `own_portal_session_key` (Task 1), `runtime_session_client.fetch_session` (có sẵn, trả thêm `credential_generation` sau Task 3), `runtime_session_client.write_session` (Task 3), `session_resume.park_context` / `park_and_raise_awaiting_login`, `session_runner_gate.resolve_run_actor`, `tools.http_gateway.fetch` / `HttpFetchPolicy`, `browser_pool_client.acquire_browser`, `browser_context_opts.apply_tls_opts`.
- Produces:
  - `LiveCapability(access_method="portal_session_api", label="Cổng web qua phiên đăng nhập", description=…, params=(LiveParam("portal","string",…,required=True), LiveParam("path","string",…,required=True), LiveParam("query","object",…), LiveParam("rows_path","string",…,required=True), LiveParam("token_cookie","string",…,required=True), LiveParam("refresh_url","string",…,required=True), LiveParam("page_size","number",…), LiveParam("max_pages","number",…), LiveParam("max_rows","number",…)), needs_session=True, session_role="fetch.portal_api", generic_resolvable=True, activity="portal_session_api", allow_empty=True)`. Mặc định: `page_size=50`, `max_pages=20`, `max_rows=1000`.
  - `@register("portal_session_api") async def portal_session_api(ctx: dict, *, run_id: str | None = None, fetch: dict | None = None, **_) -> dict`, trả `{"records": list[dict]}`.
  - Hàm thuần (test không cần mạng):
    - `pick_token_cookie(cookies: list[dict], *, name: str, host: str) -> dict`: chọn cookie có `name` khớp, domain khớp host, `exp` muộn nhất. Không có thì raise `PortalSessionError("token_cookie_missing")`.
    - `token_claims(jwt: str) -> dict`: đọc không kiểm chữ ký. Không phải JWT thì raise `PortalSessionError("token_not_jwt")`.
    - `token_fresh(claims: dict, *, now: float, margin_s: int = 300) -> bool`.
    - `fill_claims(query: dict, claims: dict) -> dict`: thay `{{session.claim.a.b}}`. Claim thiếu thì raise `PortalSessionError("claim_missing:a.b")`.
    - `encode_query(query: dict) -> dict[str, str]`: giá trị dict/list thành JSON gọn (AD-6).
    - `rows_at(body: Any, path: str) -> list[dict]`: không có thì raise `PortalSessionError` nêu tối đa 10 khoá cấp 1.
    - `same_origin(url: str, login_url: str) -> bool`.
  - `portal_session_refresh.refresh_storage_state(storage_state: dict, *, url: str, token_cookie: str, host: str, timeout_s: float = 30.0, poll_s: float = 0.5) -> dict | None`: mở `url` qua `acquire_browser` + `new_context(**apply_tls_opts({"storage_state": storage_state}))`, lấy mẫu `context.cookies()` tới khi `token_fresh`, rồi trả `await context.storage_state()`. Hết giờ thì trả `None`. Không thao tác gì trên trang.
  - `class PortalSessionError(OperationError)`: lỗi cấu hình hoặc cấu trúc, không retry.
- Luồng activity:
  1. `validate_live_config("portal_session_api", fetch["params"])`.
  2. Lấy `login_url` của cổng qua vault (`list_portals` theo tenant).
  3. `refresh_url` và URL gọi đều phải `same_origin`.
  4. Chọn key bằng `own_portal_session_key(..., owner=resolve_run_actor(ctx))`. Không có thì `park_and_raise_awaiting_login(..., source_system=portal, title="Cần đăng nhập eContract")` (title lấy `display_name` của cổng).
  5. `fetch_session` (lỗi `awaiting_login` thì dừng như `live_fetch._read_session_state`).
  6. Kiểm token. Hết hạn thì `refresh_storage_state` rồi `write_session(..., expected_generation)`. Bị 409 thì đọc lại phiên một lần rồi kiểm lại. Vẫn không có token mới thì dừng `awaiting_login`.
  7. GET từng trang qua `http_gateway.fetch(client, "GET", url, cap=5_000_000, policy=HttpFetchPolicy(redirect="reject", allowed_hosts=frozenset({host})), headers={"Cookie": …, "Accept": "application/json"}, params=…)`. Client là `httpx.AsyncClient(timeout=httpx.Timeout(connect=10, read=60, write=10, pool=5))`.
  8. 401/403, hoặc 200 mà content-type không phải JSON, thì làm mới đúng 1 lần (Review Focus 1). Vẫn vậy thì `awaiting_login`.
  9. Lật trang tới khi số dòng < `page_size`, hoặc hết `max_pages` (raise nếu vẫn còn dòng), hoặc vượt `max_rows` (raise).
- Metric `agentos_session_api_fetch_total{portal,outcome}` (outcome: `ok`, `refreshed`, `awaiting_login`, `error`) và histogram `agentos_session_api_fetch_seconds{portal}`, theo khuôn `services/runtime/ai/metrics.py`. Audit `session_api.read` gồm `{portal, rows, pages, refreshed}`.

- [ ] **Bước 1: Viết test đỏ**, mỗi tên test một hành vi:
  - `test_pick_token_cookie_prefers_host_match_and_latest_exp` (Review Focus 3)
  - `test_pick_token_cookie_missing_raises`
  - `test_token_fresh_margin`: `exp = now + 299` ⇒ False, `now + 301` ⇒ True
  - `test_fill_claims_reads_nested_and_missing_raises`: `{{session.claim.ui.login}}` ⇒ `"x@example.com"`; `ui.nope` ⇒ `claim_missing:ui.nope`
  - `test_encode_query_dumps_objects_compact`: `{"search": {"a": 1}}` ⇒ `{"search": "{\"a\":1}"}`
  - `test_rows_at_missing_path_lists_keys`
  - `test_cross_origin_refused_before_call`: GET không bao giờ được gọi (fake client đếm 0)
  - `test_fresh_token_no_browser`: fake refresh không được gọi
  - `test_expired_refreshes_writes_once_then_calls`: `write_session` gọi 1 lần với `expected_generation` đúng
  - `test_refresh_timeout_parks_awaiting_login`: raise kiểu `AwaitingLoginError`
  - `test_401_then_refresh_then_200` và `test_401_twice_parks`
  - `test_html_200_treated_as_logged_out` (Review Focus 1)
  - `test_empty_list_is_valid`: `{"content": []}` ⇒ `{"records": []}`; qua `resolve_live_fetch_data` ra bảng rỗng (Review Focus 2)
  - `test_paging_stops_short_page_and_max_pages_raises`
  - `test_write_conflict_rereads_session` (Review Focus 5)
  - `test_no_secret_in_logs`: `caplog` không chứa giá trị cookie / JWT ở mọi ca lỗi
- [ ] **Bước 2:** Chạy file test. Mong đợi: FAIL.
- [ ] **Bước 3:** Cài như Interfaces. Có seam để test: tham số `_client_factory`, `_refresh`, `_session_api` với giá trị mặc định là thật (khuôn `_worker=` của `fetch_via_recording`).
- [ ] **Bước 4:** Chạy lại cùng `services/tests/test_live_capabilities*.py services/tests/test_live_resolver*.py`. Mong đợi: PASS. `wc -l` mỗi file mới ≤ 500.

### Task 3: Runtime ghi lại phiên (R-4)

**Files:**
- Create: `services/api/routes_runtime_sessions.py` (chuyển `runtime_read_session` sang, thêm `runtime_write_session`)
- Modify: `services/api/routes_portal_catalog.py` (bỏ route runtime, re-export), `services/api/app.py` (`include_router`), `services/runtime/runtime_session_client.py` (thêm `write_session`), `services/runtime/session_vault.py` (thêm `put_if_generation`)
- Test: `services/tests/test_runtime_session_write.py` (PG)

**Interfaces:**
- Produces:
  - `POST /runtime/sessions/{key}/storage-state`: đường dẫn và body như cũ; response thêm `"credential_generation": int`.
  - `PUT /runtime/sessions/{session_key}/storage-state`, body `{"worker_id": str, "on_behalf_of": str, "expected_generation": int, "storage_state": {"cookies": [...], "origins": [...]}}`. Trả `200 {"credential_generation": int, "expires_at": float | null}` · `403 SESSION_FORBIDDEN` hoặc `awaiting_login` (giống lệnh đọc) · `409 SESSION_GENERATION_CONFLICT` · `422 VALIDATION_ERROR` khi có cookie mà domain không khớp host `login_url` của cổng của phiên.
  - `SessionVault.put_if_generation(key, value: bytes, *, expected_generation: int, tenant_id: str, ttl_seconds: int | None) -> int | None`: `UPDATE … WHERE key=%s AND tenant_id=%s AND credential_generation=%s RETURNING credential_generation`, cùng các cột mà `put` đặt (generation + 1, `last_probe_alive_at = NULL`, `expires_at`). Lệch thì trả `None`. Giữ nguyên `actor` và `source_system`.
  - `runtime_session_client.write_session(session_key: str, worker_id: str, *, chain: str | None, on_behalf_of: str | None, expected_generation: int, storage_state: dict) -> dict` (sync, như `fetch_session`): `409` raise `RuntimeSessionError(status=409, code="SESSION_GENERATION_CONFLICT")`.
  - Hạn phiên tính bằng `services/api/_sessions_helpers._session_ttl_seconds(storage_state)`. Audit `session.refreshed` gồm `{session_key, credential_generation, reason: "token_refresh"}`.

- [ ] **Bước 1: Viết test đỏ (PG):**
  - `test_write_ok_bumps_generation_and_expiry`
  - `test_write_wrong_tenant_403`, `test_write_unbound_worker_403`, `test_write_not_owner_403`
  - `test_write_cross_origin_cookie_422`
  - `test_write_stale_generation_409_and_unchanged`
  - `test_read_returns_generation`
  - `test_old_import_path_still_works`: `from services.api.routes_portal_catalog import runtime_read_session`
- [ ] **Bước 2:** Chạy `bash scripts/test-eks.sh services/tests/test_runtime_session_write.py` (hoặc ghi "chưa chạy PG"). Mong đợi: FAIL.
- [ ] **Bước 3:** Cài như Interfaces. Ba cổng kiểm làm đúng như `runtime_read_session` (tenant theo `p.tenant_id`, `vault.get(..., caller_kind="service", caller_worker_id=worker_id, on_behalf_of=…)` dùng làm kiểm quyền trước khi ghi).
- [ ] **Bước 4:** Chạy lại cùng các test hiện có của lệnh đọc (`grep -l "runtime/sessions" services/tests/*.py`). Mong đợi: PASS. `wc -l services/api/routes_portal_catalog.py services/api/routes_runtime_sessions.py`: mỗi file ≤ 400.

### Task 4: Bảng `notify_once` (R-6)

**Files:**
- Create: `services/runtime/migrations/notify_once.py` (`STATEMENTS`, `apply_postgres(conn)`), `services/runtime/activities/notify_once.py`
- Modify: `services/runtime/migrations/_steps_platform.py` (gọi `apply_postgres` sau `notify_recipients`)
- Test: `services/tests/test_notify_digest_once.py` (phần PG)

**Interfaces:**
- Bảng `notify_once(tenant_id TEXT NOT NULL, workflow_id TEXT NOT NULL, once_key_hash TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'sending' CHECK (status IN ('sending','sent','failed','skipped')), attempts INT NOT NULL DEFAULT 1, run_id TEXT, step_id TEXT, message_id TEXT, error TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), PRIMARY KEY (tenant_id, workflow_id, once_key_hash))`, tạo bằng `IF NOT EXISTS`.
- `notify_once.key_hash(once_key: str) -> str` (sha256 hex).
- `notify_once.claim(store, *, tenant_id: str, workflow_id: str, once_key: str, run_id: str, step_id: str) -> str | None`: `None` nghĩa là được gửi. Trả về trạng thái trước đó nếu đã có dòng: `failed`/`skipped` thì đổi về `sending`, `attempts + 1`, trả trạng thái cũ (được gửi lại); `sent`/`sending` thì không gửi.
- `notify_once.settle(store, *, tenant_id, workflow_id, once_key, status: str, message_id: str | None, error: str | None) -> None`.
- `notify_once.already_sent(store, *, tenant_id, workflow_id, once_keys: list[str]) -> set[str]`: các khoá có trạng thái `sent` hoặc `sending`.

- [ ] **Bước 1:** Viết test đỏ (PG): `test_claim_first_then_duplicate`, `test_failed_can_retry`, `test_concurrent_claim_one_wins` (2 luồng, 1 `None`; Review Focus 5), `test_migration_twice_ok`.
- [ ] **Bước 2:** Chạy (`test-eks.sh` hoặc ghi "chưa chạy PG"). Mong đợi: FAIL.
- [ ] **Bước 3:** Cài như Interfaces, khuôn `notify_send._claim` / `_settle` (`ON CONFLICT DO NOTHING RETURNING`, rồi `SELECT … FOR UPDATE`). Tenant đóng dấu như `notify_sends`.
- [ ] **Bước 4:** Chạy lại cùng `services/tests/test_fresh_db_migrate_pg.py -o addopts=''`. Mong đợi: PASS.

### Task 5: Digest — `once_key`, `per_item`, `run_link`, độ dài, `on_failure` (R-6, R-7)

**Files:**
- Modify: `services/runtime/activities/notify_digest.py`, `services/runtime/activities/notify_send.py` (truyền `on_failure` cho `run_digest`)
- Test: `services/tests/test_notify_digest_once.py` (phần offline, fake store / fake `send_text`)

**Interfaces:**
- Consumes: Task 4 (`claim`, `settle`, `already_sent`).
- Khoá mới trong `config.digest`: `once_key: str` (mẫu `format_map` theo cột của dòng; giá trị rỗng hoặc `—` thì dòng đó vào lỗi `NOTIFY_ONCE_KEY_EMPTY`), `per_item: bool = false`, `run_link: bool = true`. `digest_config_problems` kiểm kiểu của từng khoá.
- `render(cfg: dict, items: list[dict], link: str | None) -> str`: `link=None` thì không thêm dòng link.
- Trước khi giành quyền, mỗi tin được kiểm `len(text) > _MAX_MESSAGE_LEN` (import từ `services.integrations.fptchat.client`). Vượt thì không gửi, ghi `failed`, `error="NOTIFY_MESSAGE_TOO_LONG:<len>"`.
- `async run_digest(ctx, *, store, run, config, channel, items, on_failure: str = "fail") -> dict`: với `report`, lỗi ở lần thử cuối (`notify_send._last_attempt()`) không raise mà trả biên nhận `{"status": "partial", "failed_keys": [...], …}` và đếm metric `reported`.

- [ ] **Bước 1: Viết test đỏ (offline):**
  - `test_run_link_false_has_no_runs_path`
  - `test_per_item_two_rows_same_email_two_messages`
  - `test_once_key_skips_already_sent_across_runs`: fake `already_sent` trả `{"E1:lan1"}` ⇒ chỉ gửi E2
  - `test_too_long_not_sent_reported`: 2001 ký tự ⇒ `send_text` không được gọi
  - `test_exactly_limit_sent`: 2000 ký tự ⇒ gửi
  - `test_report_mode_failure_does_not_raise`
  - `test_default_mode_unchanged`: không có khoá mới ⇒ cùng nội dung tin và cùng ledger key như trước
  - `test_bad_config_types_listed` (`digest_config_problems`)
- [ ] **Bước 2:** Chạy. Mong đợi: FAIL.
- [ ] **Bước 3:** Cài như Interfaces. Thứ tự giữ đúng rule 3 của `notify_send`: mọi việc có thể lỗi (render, độ dài, policy, duyệt) chạy **trước** khi giành quyền.
- [ ] **Bước 4:** Chạy lại cùng `services/tests/test_notify*.py`. Mong đợi: PASS, không có test đỏ mới.

### Task 6a: Lượt dò cấu trúc eContract trên EKS (T-6)

**Files:**
- Create (tạm, không commit): `tmp/hr07b-econtract/probe-shape.mjs` (khuôn `tmp/hr07b-econtract/check-session.mjs`)
- Create: `docs/_handoff/hr-07b-econtract-signing-reminder-stage-2-done.md`

- [ ] **Bước 1:** Phía người (T-2): quản trị sửa `login_url` cổng `econtract_fpt_com` thành `https://econtract.fpt.com/app/` (cần `portal_catalog.admin`). HR tạo phiên mới. `check-session.mjs --probe` phải trả `alive`. Nếu vẫn `unknown` thì dừng và mở issue cho máy kiểm phiên (G4.3), không vá riêng cho eContract.
- [ ] **Bước 2:** Deploy code stage 1 lên dev EKS.
- [ ] **Bước 3:** Workflow tạm `wf_hr_07b_probe.long_chau` (chỉ s01a/b/c, `rows_path` tạm `"."`) chạy bằng phiên của HR. Bước chạy ghi ra **tên khoá, kiểu, số dòng**, không ghi giá trị. Đọc qua `GET /runs/{id}` bằng `probe-shape.mjs`. Xoá workflow tạm sau đó.
- [ ] **Bước 4:** Ghi handoff: cây khoá của 3 response, `rows_path`, trường nào là D, ngày hiệu lực, người ký (email hoặc mã NV), trạng thái ký; có cần API chi tiết từng hồ sơ không (nếu cần thì dừng, cập nhật spec, hỏi B); lời đề xuất cho OQ-2. Chạy `scripts/secret-scan.sh` trên handoff. Mong đợi: CLEAN.

### Task 6b: Fragment `wf_hr_07b` (R-8 … R-15)

**Files:**
- Create: `packs/authoring/fragments/wf_hr_07b.json`, `services/tests/fixtures/workflow_golden/wf_hr_07b.jsonl`, `…/wf_hr_07b_broken.jsonl`, `services/tests/test_hr_07b_signing_reminder_pack.py`, intent golden (≥ 5 dòng, do agent độc lập viết, theo khuôn intent golden của 07a)
- Modify: `packs/authoring/hr-h5-labor-contract-review.json` (`include_workflows` thêm `wf_hr_07b`), `packs/hr-h5-labor-contract-review.json` (chỉ sinh lại bằng finisher, không sửa tay), test hr-h5 có ghim version / số workflow

**Interfaces:**
- Consumes: handoff stage 2 (tên trường thật), capability `portal_session_api` (Task 2), digest mới (Task 5).
- Workflow: `id` `wf_hr_07b`, `name` "HR-07b - Nhắc ký HĐLĐ trên eContract", `triggers` `[{"kind":"chat"},{"kind":"schedule","cron":"0 12 * * *","test_cron":"*/5 * * * *","time_zone":"Asia/Ho_Chi_Minh","inputs":{"skip_if_manual_success":"day","notify_on":["failed"]}}]`, input `run_date` (kiểu ngày, không bắt buộc), `send_mode` (enum `test`|`real`, mặc định `test`) và `test_recipient` (email, không bắt buộc) — R-20. Bước `s06b` (sau duyệt, trước gửi): `send_mode = test` ⇒ `email := test_recipient`; thiếu người nhận thử ⇒ dừng trước khi gửi; chỉ dùng op có sẵn (đọc khuôn trong thư viện trước khi chọn). Không ghi địa chỉ người nhận thử vào pack; trên CI đặt nó lúc chạy tay và trong input của lịch khi bật lịch. Các bước s01a/b/c … s08 như bảng G-6 của spec. `result_steps` gồm 6 bảng, tiêu đề "Đã nhắc lần 1", "Đã nhắc lần 2", "Quá hạn", "Lỗi dữ liệu", "Lỗi gửi", "Chờ xử lý của HR". Bảng "Lỗi gửi" đọc biên nhận của s07a/s07b. Các bảng kia chỉ phụ thuộc s05.
- Mẫu tin lần 1 / lần 2: chép **câu** từ sheet "Template nhắc ký" (không có dữ liệu cá nhân), thay ngày mẫu bằng `{ngay_hieu_luc}`, `{han_lan1}` / `{han_lan2}`, `{ten_tai_lieu}`.

- [ ] **Bước 1:** Viết test pack đỏ:
  - `test_triggers_and_cron`
  - `test_only_long_chau_and_worker_h5`
  - `test_fetch_ops_are_live_portal_session_api_get_only`
  - `test_approval_step_shape`: `guard`, `auto_approve_allowed: true`, `approver_role: "hr.approver"`
  - `test_digest_configs`: `per_item`, `once_key` lan1/lan2 có `{email}`, `run_link: false`, `on_failure: report`, `max_recipients: 200`
  - `test_send_mode_defaults_to_test_and_redirects`: mặc định `test`; golden `test` ⇒ mọi tin tới người nhận thử; `test` không người nhận thử ⇒ 0 tin + lỗi rõ; `real` ⇒ đúng người ký
  - `test_result_tables_titles_and_independence`
  - `test_template_text_matches_bu_sheet_sentences`
  - `test_no_llm_step`
- [ ] **Bước 2:** Viết golden: các ca D+1, D+2, D+3, D+3 khi lỡ lần 1, D+4 trước / sau 18h, đã ký, chưa đóng dấu, biên tháng, biên năm, D có giờ UTC (Review Focus 4), danh sách rỗng (Review Focus 2), chỉ có mã NV thì tra Inside, mã NV không có trên Inside, email ngoài `@fpt.com`, 2 hồ sơ cùng một người. `_broken`: một ca lệch có chủ đích, phải exit 1.
- [ ] **Bước 3:** Viết fragment rồi chạy finisher theo đúng lệnh trong `docs/_handoff/hr-07a-econtract-import-prep-stage-*-done.md` (đọc handoff để lấy lệnh, không đoán).
- [ ] **Bước 4:** Chạy `.venv/bin/python -m pytest --noconftest -o addopts='' services/tests/test_hr_07b_signing_reminder_pack.py services/tests/test_s3_h5_pack.py -q`, rồi golden runner (như 07a), pack lint, `scripts/wf_readiness.py`. Mong đợi: PASS, golden strict 1.0, `_broken` exit 1.

### Task 7: Cổng eContract giả trong cluster

**Files:**
- Create: `mock_sites/econtract_portal.py`, `infra/eks/econtract-mock-portal.yaml`, `scripts/e2e/hr_07b_portal.py` (khuôn `scripts/e2e/teach_byot_portal.py`: `apply` / `verify` / `ensure`), `scripts/e2e/hr_07b_e2e.py`
- Modify: `infra/helm/bootstrap/install-all.sh` (bước áp cổng giả, cạnh bước 10d)

**Interfaces:**
- Cổng giả phục vụ:
  - `/app/login` (form, sau khi đăng nhập thì đặt cookie `access_token` JWT hạn **2 phút** và `refresh_token` hạn 1 giờ, ký bằng khoá giả);
  - `/app/`: trang SPA tối giản, dùng `refresh_token` để đặt `access_token` mới;
  - 3 API theo đúng đường dẫn thật, trả cấu trúc lấy từ handoff stage 2, dữ liệu giả (`NV-MOCK-07B-nn`, `nv.mock07bnn@example.com`);
  - `/app/__control` để thu hồi phiên.
- Cổng giả được đăng ký trong `portal_catalog` của tenant test bằng `POST /portal-catalog`.
- E2E (`hr_07b_e2e.py`) đăng nhập qua BFF như `teach_byot_o5.make_session`, chạy các ca 1–5 trong §Verification của spec, và in tóm tắt PASS/FAIL theo từng ca.

- [ ] **Bước 1:** Viết cổng giả + manifest + script apply/verify. `--dry-run` in ra manifest.
- [ ] **Bước 2:** Viết E2E. Chạy cục bộ ở chế độ `--help` / kiểm cú pháp: `python3 -m py_compile scripts/e2e/hr_07b_e2e.py scripts/e2e/hr_07b_portal.py mock_sites/econtract_portal.py`.
- [ ] **Bước 3:** Chạy thật ở Task 10.

### Task 8: RAI + phiên bản pack
- [ ] Cập nhật RAI hr-h5 (`docs/governance/responsible-ai-checklist.md`, theo cách 07a làm ở commit `91f58c27`), tăng `pack_version`. `validate_checklist` phải trả `(True, [])`. A ký.

### Task 9: Senior review (G8) + scan (G9)
- [ ] Reviewer là sub-agent dùng model mạnh nhất, đọc spec rồi đọc toàn bộ diff (`git diff $(git merge-base origin/ci HEAD)..HEAD`). Lặp tới khi còn 0 lỗi P0–P1. Các P2/P3 không sửa thì mở issue.
- [ ] `bash scripts/secret-scan.sh --staged` và quét thêm toàn bộ nội dung file mới. Mong đợi: CLEAN.

### Task 10: E2E trên dev EKS qua ingress (R-13…R-16)
- [ ] Deploy (`./scripts/deploy-fast.sh api worker` hoặc pipeline `deploy-eks`), áp cổng giả, chạy `scripts/e2e/hr_07b_e2e.py` (ca 1–5 trong §Verification). Mong đợi: mọi ca PASS.
- [ ] B chạy trên eContract thật ở chế độ thử (`initiator = trial`, không gửi tin): 3 danh sách đọc được, bảng "Sẽ nhắc" khớp màn hình eContract.
- [ ] Ghi số đo vào handoff: thời gian một lượt, số lần làm mới phiên, tin gửi / trùng / lỗi.

### Task 11: B test → commit → MR
- [ ] Đồng bộ spec §Tasks (✅ kèm bằng chứng), issue và README trong cùng commit. Commit tham chiếu `#<n>`. MR vào `ci` có `Closes #<n>` trong mô tả. Push chỉ khi B bảo.

### Task 12: Bỏ qua lượt lịch khi đã chạy tay xong (R-18, spec G-7)

**Files:**
- Create: `services/runtime/schedule_skip.py`, `services/tests/test_schedule_skip.py`
- Modify: `services/runtime/workflow.py` (`create_scheduled_run`, `ScheduledRunWorkflow.run`), `services/runtime/workforce_seed/pack_v2.py` (`_check_schedule_inputs`)

**Interfaces:**
- Produces:
  - `schedule_skip.SKIP_KEY = "skip_if_manual_success"`, `schedule_skip.SKIP_DAY = "day"`.
  - `schedule_skip.day_window(now_local: datetime) -> tuple[datetime, datetime]`: (đầu ngày lịch, now) theo múi giờ của `now_local` (aware), trả về aware datetimes.
  - `schedule_skip.manual_success_today(store, *, workflow_id: str, tenant_id: str, now_local: datetime) -> str | None`: `run_id` của lượt chạy tay thành công gần nhất trong `day_window`, else `None`. SQL tham số hoá trên `runs` (`workflow_id`, `tenant_id`, `status = 'succeeded'`, `started_at >= start AND started_at < now`), lọc người khởi chạy bằng `run_owner.is_person_initiator`. Store không có `_conn` ⇒ `None`.
  - `create_scheduled_run`: khi `run_inputs.get(SKIP_KEY) == SKIP_DAY` và có `manual_success_today(...)` ⇒ không `create_run`; audit `schedule.skipped` `{workflow_id, reason: "manual_run_succeeded", manual_run_id}`; metric `agentos_schedule_skipped_total{reason}`; trả `{"skipped": True, "reason": "manual_run_succeeded", "manual_run_id": …, "workflow_def_id": …}`. Giá trị khoá khác `"day"` ⇒ log WARNING, không bỏ qua. Khoá không phải input của lượt: bỏ khỏi `run_inputs` trước khi tạo lượt.
  - `ScheduledRunWorkflow.run`: `if workflow.patched("schedule-skip-manual-success") and boot.get("skipped"): return {...boot}` trước khi start child.
  - `pack_v2._check_schedule_inputs`: `skip_if_manual_success` có mặt mà khác `"day"` ⇒ `PackShapeError`.

- [ ] **Bước 1: Viết test đỏ** (`services/tests/test_schedule_skip.py`, offline với fake store):
  - `test_day_window_vn_midnight`
  - `test_manual_success_same_day_skips` (lượt tay 09:00, lịch 12:00 giờ VN ⇒ trả run_id)
  - `test_manual_failed_does_not_skip`, `test_manual_yesterday_does_not_skip` (23:30 hôm trước giờ VN), `test_scheduler_run_not_counted`
  - `test_create_scheduled_run_skips_without_run_row` (monkeypatch store; `create_run` không được gọi; audit 1 dòng)
  - `test_no_key_keeps_old_behaviour`, `test_unknown_value_warns_and_runs`
  - `test_pack_lint_rejects_bad_value`
  - Test PG (đánh dấu PG) cho câu SQL thật: `test_manual_success_today_pg`.
- [ ] **Bước 2:** Chạy `.venv/bin/python -m pytest --noconftest -o addopts='' services/tests/test_schedule_skip.py -q`. Mong đợi: FAIL.
- [ ] **Bước 3:** Cài như Interfaces. Không đổi hành vi khi không có khoá. `workflow.py` có budget riêng (xem `scripts/.code-health-size-baseline.tsv`): logic đặt ở `schedule_skip.py`, `workflow.py` chỉ thêm vài dòng gọi.
- [ ] **Bước 4:** Chạy lại cùng `services/tests/test_scheduled_run_dispatch.py services/tests/test_schedule_timezone.py services/tests/test_pack_v2*.py` (bản chạy được offline). Mong đợi: không có test đỏ mới.

### Task 13: Báo lỗi lịch chạy qua FChat (R-19, spec G-8)

**Files:**
- Create: `services/runtime/run_failure_alert.py`, `services/tests/test_run_failure_alert.py`
- Modify: `services/runtime/worker.py` (`_with_run_summary`: thêm hook)

**Interfaces:**
- Produces:
  - `run_failure_alert.FAILED_STATUSES = ("failed", "partially_failed", "cancelled")`, `run_failure_alert.NOTIFY_TOKENS = frozenset({"failed", "error", "failure"})`, `run_failure_alert.STEP_ID = "_run_failed_alert"`.
  - `run_failure_alert.wants_alert(run: dict) -> bool`: `run.initiator == "scheduler"` và `inputs.notify_on` (đọc cả dạng lồng `_inputs`) giao với `NOTIFY_TOKENS`.
  - `run_failure_alert.message(*, workflow_name: str, started_local: datetime, status: str, error: str | None, link: str) -> str`: đúng mẫu spec G-8, lý do = phần đầu của error, cắt 300 ký tự.
  - `run_failure_alert.run_end_hook(run_id: str) -> None`: không bao giờ raise. Đọc lượt + workflow; `wants_alert`; chủ = `run_owner.run_owner(run, workflow)`; email theo đúng cách `notify_send` (dùng lại hàm có sẵn, không viết lại); giành quyền `notify_sends(run_id, STEP_ID)` bằng `notify_send._claim`/`_settle` (dùng lại); gửi bằng `services.notifications.service.send_text`; tôn trọng `channel_enabled(tenant)`; audit `notify.run_failed_alert` `{outcome}`; metric qua `count_send`.
  - `worker._with_run_summary`: khi `status in run_failure_alert.FAILED_STATUSES` ⇒ thêm `run_failure_alert.run_end_hook` vào danh sách hook.
- [ ] **Bước 1: Viết test đỏ** (`services/tests/test_run_failure_alert.py`, offline với fake store + fake `send_text`):
  - `test_scheduled_failed_with_notify_on_sends_one`
  - `test_second_call_does_not_resend` (ledger)
  - `test_manual_run_failed_no_alert`, `test_no_notify_on_no_alert`, `test_aliases_error_failure_accepted`
  - `test_channel_disabled_skips_with_audit`
  - `test_owner_without_email_logs_and_returns` (không raise)
  - `test_message_has_no_pii_and_truncates_reason`
  - `test_worker_hook_registered_for_failed_statuses`
- [ ] **Bước 2:** Chạy test. Mong đợi: FAIL.
- [ ] **Bước 3:** Cài như Interfaces.
- [ ] **Bước 4:** Chạy lại cùng `services/tests/test_notify*.py services/tests/test_worker*.py` (bản chạy được offline). Mong đợi: không có test đỏ mới.

## ORCHESTRATOR
Đọc lại spec ở mỗi stage. Chạy các stage bằng sub-agent. Kiểm cổng của mỗi stage bằng lệnh, không tin lời kể của agent. Lỗi thì đi đúng thứ tự G4.3 trong chính stage đó, không bỏ qua. Viết handoff rồi mới mở stage sau.

## ERROR RECOVERY
- Agent trả về thiếu thì chạy lại đúng phần thiếu.
- Không có kubeconfig thì đi đường pipeline `deploy-eks` sau khi MR vào `ci`, và ghi "chưa chạy PG/E2E" cho tới khi chạy được.
- Lượt dò stage 2 cho thấy cần API chi tiết từng hồ sơ thì dừng, cập nhật spec và hỏi B (thay đổi phạm vi lớn).
- `/probe` vẫn `unknown` sau T-2 thì dừng và mở issue cho máy kiểm phiên.

## FINAL EXIT
R-1…R-17 ✅ có bằng chứng · golden strict 1.0 · E2E ca 1–5 PASS qua ingress · chạy thử trên eContract thật khớp · review 0 P0–P1 · scan CLEAN · commit.
