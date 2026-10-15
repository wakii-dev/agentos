# v3-digital-workforce — Chặng 0b / agent `tests-b2` (T-33 codemod tên sạch, nửa sau test backend) — DONE

> Ngày **2026-10-15** · Repo `/Users/koi/Documents/workspaces/agentos` · nhánh `main` · **chưa commit** (theo luật chặng)
> Vào: `contracts/naming-map.json` · `docs/_handoff/v3-digital-workforce-stage-0a-naming-done.md` ·
> `…-0b-tests-a-done.md` (20 file đã rename, hợp đồng conftest/fixtures) · `…-0b-runtime-core-done.md` (script + lỗ hổng HOA)
> **Đọc trước khi chạy pytest ở chặng tích hợp: §5 (2 lỗi biên production), §6 (việc chặng tích hợp PHẢI làm — 13 câu `INSERT INTO workers` sẽ vỡ vì schema v3 bỏ cột), §7 (hợp đồng với agent `tests-b1`).**

---

## 1. Phạm vi + kết quả

| | |
|---|---|
| Phạm vi được giao | `services/tests/test_[s-z]*.py` (TRỪ 17 file nửa `[s-z]` mà `tests-a` đã `git mv`) · `runtime_proof/**` · `security/**` · helper không phải `test_*.py` (`_*.py`, `__init__.py`, `_helpers/**`) · `contract/**` · `eval_corpus/**` · `fixtures/**` |
| File trong phạm vi | **251** (quét được 249 — 2 file bỏ qua theo `SKIP_EXT`: `.xlsx`) |
| **File tôi đã ghi** | **139** — verify bằng script: hợp của (báo cáo codemod 138 file) ∪ (bảng path literal của 3 pass sửa tay) ⇒ **0 file ngoài phạm vi** (entry duy nhất báo "ngoài" là *đường dẫn cũ* của file tôi `git mv`) |
| Diff | `git diff --cached --numstat` trên 251 path: **2239 insert / 1948 delete**. Lệch **đúng 291** = 2 file chỉ-thêm vì **đối tác rename nằm ngoài danh sách path**: `fixtures/an_khoa_skill_spec.json` (+72, rename của `tests-a`) và `test_worker_result_failure.py` (+219, rename của tôi). Trừ 2 file đó: **1948 = 1948 ⇒ đối xứng tuyệt đối, chỉ đổi tên, không thêm/bớt logic** |
| Rename của tôi | **1**: `test_worker_agent_failure.py` → `test_worker_result_failure.py` (§3.4) |
| Index (staging) | Thay đổi của tôi **đã `git add`**. Cố ý: `tests-a` từng phải `git checkout -- services/tests` để revert; nếu để unstaged thì lệnh đó sẽ **xoá sạch** việc của tôi, còn khi đã staged thì `checkout --` phục hồi *đúng* bản của tôi. Đã verify **750 file `.py` tracked dưới `services/tests` = 750 ở HEAD** ⇒ không mất/không thêm file nào |
| Không chạm | `test_[0-9a-r]*.py` · `services/tests/conftest.py` · 17 file rename của `tests-a` · `services/{runtime,api,ui,ui-v2}/**` · `contracts/**` · `scripts/**` · `infra/**` · `docs/**` (ngoài file này) |

---

## 2. Exit gate (output THẬT)

```
### 1 compileall
$ python3 -m compileall -q services/tests
exit=0 OK

### 2 kiểm biên import (AST: mọi `from services.X import NAME` phải giải được + NAME bind top-level)
checked 225 files · problems: 2
  services/tests/test_sot_closeout_a1.py:398: NAME MISSING services.runtime.migrations.departments_longchau_cleanup
  services/tests/test_sot_closeout_a1.py:430: NAME MISSING services.runtime.migrations.departments_longchau_cleanup
     ↑ KHÔNG phải lỗi rename: agent `migrations` đã **XOÁ** module v2 này có chủ ý
       (handoff migrations §5.5 bảng "đã xoá"), và chính họ ghi `test_sot_closeout_a1.py`
       thuộc "test cần cập nhật ở chặng tích hợp". Tôi không bịa module (§13.1 #5). → §6 D-3

### 3 kiểm biên SQL (parse 117 bảng từ migrations/** rồi so cột id trong câu SQL của test)
ddl tables parsed: 117 · SQL column problems: 0
   (so sánh: quét TOÀN services/tests còn 1 lỗi — `test_recording_discard.py:69`, nửa b1 → §7)

### 4 kiểm biên token (token mới trong test phải TỒN TẠI trong production; nếu không thì
###   biến thể worker↔skill của nó mà production CÓ là dấu hiệu codemod chọn sai nửa)
candidates: 3  → cả 3 đã soi tay, đều là DỮ LIỆU test, KHÔNG phải biên (§4.4)
  20 worker_01 -> skill_01     (test_teams_draft_coherence, test_teams_spec_lookup)
   9 min_skills -> min_workers (false positive: `min_workers` của production là tham số
                                self_healing/auto_scaler.py:42 — miền KHÁC hẳn)
   2 worker_04_transform_bcbh -> skill_04_transform_bcbh (id trong proposal do chính test cấp)

### 5 idempotent: chạy lại codemod trên phạm vi
[codemod] quét 249 file · sẽ đổi 0 file · 0 phép thay · 0 rename

### 6 grep tên cũ trong phạm vi (đúng ngữ nghĩa match_modes: snake = biên không-alnum, camel = literal)
files scanned: 251 · distinct tokens: 0 · hits: 0        ← 0 token `agent`/`archetype` còn lại
KEEP (được phép, đếm thật):
  41 agentos / 5 AgentOS      ← brand MỚI (keep để brand_tokens idempotent)
  15 AGENTOPS_VAULT_KEY        ← carve-out ADR-0069 §6
   8 AGENTOPS_TEST_PG_URL      ← carve-out ADR-0069 §6
   2 Agentic + 2 agentic       ← OWASP Agentic Top 10 (security/test_baseline_metrics.py) + op kind
   1 agentops.test             ← host v2 (test_session_remediation_model.py)
  (0 `user_agent`, 0 `agent_card`, 0 `AgentKind`, 0 `agentops_llm_decision_total` trong phạm vi)

### 7 GATE của chặng: test_recording_* dùng __agentosRecordStep khớp recording_engine.py
$ grep -rhoE '__agento[a-zA-Z]+' services/tests/test_recording_*.py | sort | uniq -c
   9 __agentosRecordStep
$ grep -rhoE '__agento[a-zA-Z]+' services/runtime/recording_engine.py | sort | uniq -c
   2 __agentosRecorderActive
   8 __agentosRecordStep
⇒ ĐẠT. Lưu ý minh bạch: 3 file `test_recording_*` thuộc nửa `[m-r]` (agent `tests-b1`),
  KHÔNG nằm trong FILES TO WRITE của tôi. Lúc tôi bắt đầu chúng vẫn là `__agentopsRecordStep`;
  tôi KHÔNG sửa (tránh write-conflict §2) và b1 đã sửa trong lúc tôi làm. Tôi chỉ **verify**.

### 8 bảo mật trước commit
$ bash scripts/secret-scan.sh <155 file tôi đổi>
BLOCK=0  WARN=0  INFO=17 — CLEAN
  17 INFO đều là DSN **mẫu** (dạng `<scheme>://<user>:<pass>@<host>/<db>` với giá trị placeholder)
  trong fixture test, **có sẵn**:
  quét 2 file chứa chúng ở bản HEAD (`git show HEAD:<file>`) ra INFO=6, quét bản hiện tại
  cũng INFO=6 ⇒ không có finding net-new.
```

### Bằng chứng CHẠY THẬT (không chỉ compileall) — Python 3.12, không cần DB/conftest

`pytest` cần `AGENTOPS_TEST_PG_URL` + conftest dựng template DB, và production đang được nhiều agent
codemod song song ⇒ chưa phải thời điểm (giống quyết định của `tests-a`). Thay vào đó tôi **import
production thật** để chứng minh từng assertion đã sửa:

```
$ PYTHONPATH=. ../frt-aix-bo/.venv/bin/python   (Python 3.12.13)
slug_skill_id("01-fetch")    = 'skill_01_fetch'     ← test cũ assert "worker_01_fetch" ⇒ SẼ ĐỎ, đã sửa
slug_skill_id("skill_01")    = 'skill_01'
operation_synthesizer._slug("") = 'skill'           ← test cũ assert "worker"          ⇒ SẼ ĐỎ, đã sửa
slugify_vi("---", fallback="worker") = 'worker'     ← fallback do caller cấp ⇒ GIỮ, đúng
PERSONA_BY_SKILL_TYPE["fetch"] = 'An Tải Xuất'      ← khớp rename ARCHETYPE→SKILL_TYPE của map
_norm_role("Worker") = 'worker' · _norm_role("Agent") = 'worker'   ← nhãn transcript vẫn nhận (§4.5)
skill_spec.schema.json: inputs[].source enum = ['user','skill','fetch','upload','const']
                        required = ['skill_id','name','skill_type','inputs','outputs','operations','version']

$ validate_skill_spec(...)  — chạy validator production trên dữ liệu test
fixture an_khoa_skill_spec.json            -> ok = True
spec test-shape với source='skill'         -> (chỉ lỗi `rules: []` của literal tôi tự gõ)
spec ĐÓ với source='worker'                -> "[schema] at inputs/0/source: 'worker' is not one of
                                              ['user','skill','fetch','upload','const']"
spec ĐÓ khoá bằng worker_id thay skill_id  -> "'skill_id' is a required property" +
                                              "Additional properties are not allowed ('worker_id' …)"
```

⇒ Hai lớp sửa lớn nhất của tôi (**`skill_spec`.`worker_id`→`skill_id`** và **`inputs[].source`
`"worker"`→`"skill"`**) KHÔNG phải thẩm mỹ: nếu để nguyên output codemod thì **mọi spec trong test
trượt `validate_skill_spec`**.

---

## 3. Cách áp bản đồ (và 3 chỗ phải tự vá vì bản đồ còn thiếu)

Dùng `scripts/codemod/apply_naming_map.py` của agent `runtime-core` (selftest 42/42 trước khi tin):

```bash
python3 scripts/codemod/apply_naming_map.py \
  --paths 'services/tests/test_[s-z]*.py' \
  --paths services/tests/runtime_proof --paths services/tests/security \
  --paths services/tests/fixtures --paths services/tests/_helpers \
  --paths services/tests/contract --paths services/tests/eval_corpus \
  --paths 'services/tests/_*.py' --paths 'services/tests/__init__.py' \
  $(17 lần --exclude <file tests-a đã rename>) --report tmp/apply.json --stats
# → quét 249 · đổi 138 file · 2425 phép thay · 34 rule trúng · 0 rename
```

Top rule: `agent→worker` 661 · `agent_id→worker_id` 432 · `agents→workers` 218 · `agent_spec→skill_spec` 190 ·
`archetype→skill_type` 165 · `agent_specs→skill_specs` 149 · `AGENTOPS_→AGENTOS_` 149 · `AGENT→WORKER` 96 ·
`/v1/teams→/teams` 87 · `Agent→Worker` 54.

> `--paths 'test_[s-z]*.py'` chạy được vì `iter_files` dùng `glob.glob` (hiểu `[s-z]`), còn `--exclude`
> đi qua `glob_to_regex` (**không** hiểu `[...]`) nên 17 file loại trừ phải khai bằng path đầy đủ.

### 3.1 Lỗ hổng bản đồ #1 — biến thể **HOA** (đúng như `runtime-core` §5.5 / `tests-a` §7 đã báo, **vẫn chưa được vá**)

`identifiers` không có `AGENT_TYPE(S)` / `AGENT_SPEC(S)` hoa ⇒ rule rộng `AGENT→WORKER` ăn mất chúng.
Tôi lift sau codemod, **theo đúng tên production**, 65 hit / 13 file:

| Sau codemod | Tôi sửa thành | Bằng chứng production |
|---|---|---|
| `WORKER_SPECS` (58, gồm `USECASE{2..5}_WORKER_SPECS`) | `SKILL_SPECS` | `ai/builtin_usecase_teams.py:27,37,41,45` khai `USECASE{1..5}_SKILL_SPECS` |
| `_WORKER_TYPES` (4) | `_SKILL_TYPES` | registry loại kỹ năng (`runtime-core` §5.5 đã hội tụ) |
| `WORKER_TYPE_PROPOSALS_PATH` (3) | `SKILL_TYPE_PROPOSALS_PATH` | khớp `tests-a` (7 file nửa a-l đã dùng tên này) |

Token HOA **giữ nguyên** (đã soi từng cái, không phải tên cũ): `_CQT_WORKER` 22 · `_WORKER` 9 ·
`WORKER_GRACEFUL_SHUTDOWN_S_DEFAULT` 5 · `WORKER_ID`/`PYTEST_XDIST_WORKER` (xdist) · `WORKERS` (comment).

### 3.2 Lỗ hổng bản đồ #2 — test KHÔNG nằm trong `node_scope_paths`

`disambiguation.node_scope_paths` chỉ có `runtime/specs/**`, `runtime/ai/**`, `api/routes_teams*`,
`api/routes_builder*`, `ui-v2/src/**` ⇒ **mọi** file test rơi về rule hàng sổ (`agent_id→worker_id`,
`agents→workers`). Với test *nói tiếng của* module node thì đó là **sai nửa**. Luật tôi dùng (giống `tests-a`):
**lane(test) = lane của module production mà nó gọi**, và tên lấy **từ chính production**, không đoán — xem §4.

### 3.3 `api_paths` dạng prefix không khớp f-string

`/agents`→`/workers` của `api_paths` biến `/teams/{sid}/agents/{aid}/spec` thành `/teams/{sid}/workers/…`,
nhưng router thật là **`/skills`**: `api/routes_teams_specs.py:36,127,183,290` (`@router.get("/{session_id}/skills/{skill_id}/spec")`)
và `api/routes_recording{,_library}.py:27,36` `APIRouter(prefix="/skills")`. Đã sửa tay:

| Sửa | Bằng chứng |
|---|---|
| `/teams/{sid}/workers/{worker_id}/spec` → `/teams/{sid}/skills/{skill_id}/spec` (5×, `test_tenant_isolation.py`) | `routes_teams_specs.py:36` |
| `"/workers/<id>/recordings/…"` → `"/skills/<id>/recordings/…"` (`test_v2_recording_shapes.py`, `test_v2_setup_recording_contracts.py`) | `routes_recording_library.py:36,395-638` · `routes_ws_tickets.py:21` `skill_router = APIRouter(prefix="/skills")` |
| **GIỮ** `"/v2/setup/workers/…"` | **đúng**: `api/_v2_shapes.py:250` `_V2_WORKERS_PREFIX = "/v2/setup/workers/"` + `_recording_owner_control.py:46` + `routes_v2_recording.py:32` `prefix="/v2/setup"` — facade v2 cố ý dùng `workers` |

> ⚠️ **Bẫy thứ tự tôi đã sập một lần** (ghi lại để agent sau tránh): pass path của tôi dùng literal
> `/teams/{sid}/workers/{worker_id}/spec`, nhưng pass node-lane chạy TRƯỚC đã đổi `worker_id`→`skill_id`
> nên f-string thật là `…/workers/{skill_id}/spec` ⇒ literal **không khớp, 5 path im lặng không được sửa**.
> `compileall` + 4 verifier của tôi **đều không bắt được** (path là chuỗi). Bắt được nhờ **đối chiếu handoff
> của `tests-b1`** (họ gặp cùng lớp, §5.1) rồi grep lại `"/workers` trên **toàn phạm vi sau khi sửa**.
> **Bài học: mọi pass sửa chuỗi path phải grep lại `"/<segment>` SAU CÙNG, không tin bảng literal.**

### 3.3b Danh sách path cuối cùng trong phạm vi (đã verify từng cái với router production)

```
"/skills/a1/recordings/r1/stream"                                  ← routes_ws_tickets.py:21 (prefix /skills)
"/skills/a1/recordings/r1/test-run/{status,file}"                  ← routes_recording_library.py:600,638
"/skills/src1/recordings/rec_1/stream"                             ← cùng trên
f"/teams/{sid}/skills/{skill_id}/spec"                             ← routes_teams_specs.py:36,127
"/v2/setup/workers/a1/recordings/r1/{stream,test-run/*}"           ← routes_v2_recording.py:32 + _v2_shapes.py:250 (GIỮ)
(còn lại không bị rename chạm: /runs*, /teams, /teams/{id}/{propose,trial,activate,directive,stream,telemetry})
```
Grep đóng lớp: `"/workers` trong phạm vi ⇒ **chỉ** còn `/v2/setup/workers/…`; `"/agents`/`/archetypes` ⇒ **0**.

### 3.4 Một tên FILE + 2 tên CLASS phải tự quyết

`test_worker_agent_failure.py` = "**Temporal worker** không được nuốt một **AgentResult** lỗi".
Áp bản đồ mù sẽ ra `test_worker_worker_failure.py` (vô nghĩa). Tôi đặt
**`test_worker_result_failure.py`** — đúng thứ nó kiểm (`worker._finalize_worker_result` → `WorkerResult`).
Đã grep: **0 chỗ** trong repo (ngoài `docs/**`) trỏ tới tên cũ. Đây là file duy nhất trong phạm vi còn
mang token cũ trên **đường dẫn**.

Hai class node-lane bị rule `AgentSpec→Worker` (py) / `agents→workers` đặt sai khái niệm (cùng lớp
`tests-b1` §5.6 gặp với `TestWorkerRead`):

| Class sau codemod | Tôi sửa | Vì |
|---|---|---|
| `TestTeamProposalWorkers` (`test_spec_generator.py:334`) | `TestTeamProposalSkills` | thành viên team proposal là **kỹ năng**: chính test dùng `{"skills": [...]}` + `generate_skill_specs` |
| `TestWorkerNameFor` (`test_work_chain.py:396`) | `TestSkillNameFor` | kiểm `skill_name_for` (`ai/skill_labels.py:221`) |

**Giữ nguyên** (đã soi từng cái, đều đúng): `TestACR2WorkerPersistence` / `TestWorkerBinding` /
`TestBoundWorkersAndTransfer` (hàng sổ) · `TestWorkerConcurrencyConfig` + `_FakeWorker` (**Temporal** worker) ·
`Worker`/`WorkerRuntime`/`WorkerResult`/`WorkerContext`/`WorkerFailed` (53/17/11/4/3 hit — `temporalio.worker.Worker`
hoặc `runtime/workers/registry.Worker`, đúng rule `AgentSpec`(py)`→Worker`).

---

## 4. Quyết định node (`skill_*`) vs hàng sổ (`worker_*`) — nguồn: production THẬT

Cách làm: (a) đếm `skill_id` vs `worker_id` trong **từng module production** mà test import; (b) đọc **cả hai
phía** hợp đồng; (c) file lẫn lane thì sửa **theo dòng**, không sửa cả file.

### 4.1 Bảng lane (đếm thật trong production)

| Module production | `skill_id` | `worker_id` | ⇒ lane |
|---|---|---|---|
| `ai/trial_runner` · `ai/spec_workflow` · `ai/spec_edit_proposer` · `ai/spec_generator` · `ai/sample_data_generator` · `ai/trial_fetch_inputs` | 29 · 28 · 19 · 10 · 9 · 11 | 0 | **node** |
| `api/_teams_trial_binding` · `api/_source_sample_resolver` · `api/routes_recording_library` | 6 · 2 · 50 | 0 · 0 · 1 | **node** |
| `session_vault_bindings` · `workflow_session_bindings` · `session_remediation` · `session_vault` | 0 | 20 · 27 · 12 · 2 | **hàng sổ** |
| `specs/run_skill_spec_exec` | 8 | 2 | **node + biên FK** (đúng `runtime-core` §5.1) |

⇒ 43 file node-lane: `worker_id→skill_id`, `worker_name→skill_name`, khoá `"workers"→"skills"`.
Hàng sổ giữ `worker_id` (vault/binding/remediation/`Principal`/bảng `workers`,`worker_invocations`,`contributions`).

### 4.2 Hợp đồng sửa theo bằng chứng (mỗi dòng đã grep hai phía)

| Test (tên sau codemod) | Sửa thành | Bằng chứng production |
|---|---|---|
| `_execute_worker` | `_execute_skill` | `ai/trial_runner.py:156` |
| `_simulate_worker_mock` | `_simulate_skill_mock` | `ai/trial_runner.py:126` |
| `fetch_data_by_worker` | `fetch_data_by_skill` | `ai/trial_runner.py:296,350,435` |
| `session_worker_map=` (lane trial) | `session_skill_map=` | `ai/trial_recording.py:32` (chữ ký `_replay_recording_fetch`) |
| `_build_session_worker_map` | `_build_session_skill_map` | `api/_teams_trial_session_map.py:10` |
| `_order_workers_by_graph` | `_order_skills_by_graph` | `api/teams_draft_mutations.py:157` |
| `remove_worker_id` | `remove_skill_id` | `ai/spec_edit_proposer.py:420,426` |
| `_sources_for_worker` | `_sources_for_skill` | `ai/spec_generator.py:147` |
| `slug_worker_id` | `slug_skill_id` | `specs/ids.py:26` |
| `canonical_worker_id` | `canonical_skill_id` | `ai/skill_identity.py:18` |
| `execute_sample_activity_worker` | `execute_sample_activity_skill` | `ai/trial_activity.py:182` |
| `worker_name_for` | `skill_name_for` | `ai/skill_labels.py:221` |
| directive `{"type":"add_worker","worker":…}` | `{"type":"add_skill","skill":…}` (+ `remove_worker`→`remove_skill`, tên test `test_add_skill_*`) | `api/teams_draft_mutations.py:353,357,364` · `ai/directive_engine.py:416-417` |
| `{"type":"set_position","worker_id":…}` | `"skill_id"` | `ai/directive_engine.py:354` |
| `TrialFetchInputMissing(worker_id=, worker_name=)` | `(skill_id=, skill_name=)` | `ai/trial_fetch_inputs.py:10-14` |
| hàng kết quả trial `r["worker_id"]`, `worker_name` | `skill_id`, `skill_name` | `ai/trial_runner.py:174-175,198-199` |
| `error_meta["worker_id"]`, `failure["worker_id"]` | `skill_id` | `ai/trial_recording.py:120,132,144,275` |
| team/proposal `{"workers": […]}` | `{"skills": […]}` | `ai/team_compose.py:392` · `api/_teams_contract.py:145` · `api/_teams_trial_session_map.py:20` |
| SQL `INSERT INTO skill_recordings (id, worker_id, …)` + `ON CONFLICT (worker_id, version)` | `skill_id` | DDL `migrations/_core_ddl_workforce.py:282` (`skill_id TEXT REFERENCES skills(id)`) |
| `inputs[].source: "worker"` (8 chỗ / 6 file, cả dạng `source="worker"`) | `"skill"` | schema `specs/schemas/skill_spec.schema.json:31` (chạy validator: `'worker' is not one of [...]`) |
| `slug_skill_id("01-fetch") == "worker_01_fetch"` | `"skill_01_fetch"` | chạy thật, §2 |
| `operation_synthesizer._slug("") == "worker"` | `"skill"` | `ai/operation_synthesizer.py:67` `slugify_vi(text, fallback="skill")` |

### 4.3 CỐ Ý GIỮ `worker_*` (đã kiểm từng chỗ — đổi sẽ thành sai)

| Giữ | Vì |
|---|---|
| `SessionNotBoundError(..., worker_id=…)` (`test_trial_runner.py:199`) | chữ ký **producer** `runtime/operations/base.py:57` là `worker_id` (xem §5 B7) |
| `Principal(worker_id=…)` (`test_ws_ticket`, `test_test_run_download`, `test_upload_data`) | `api/auth.py:109` `worker_id: str | None` |
| `owner_kind="worker"` (5 chỗ remediation) | `runtime/session_remediation.py` discriminator (`runtime-core` §6.3) |
| `level == "worker"` (`test_token_budget`) | `BudgetLevel.WORKER="worker"` (`enum_values.worker_token_budget.level`) |
| `GateLane` `["interactive","scheduled","trial","worker"]` | `runtime/session_run_gate.py:48-51` |
| `step_type="worker"` (value_metrics, 15 chỗ) | `runtime/events.py:47` ghi vocab "activity, approval, worker"; `metrics/value_queries.py:114` chỉ loại `approval` |
| `last_speaker == "worker"` | canonical mới của `_ROLE_MAP` (`scoring/conversation.py:31`) |
| `session_worker_binding` / `workflow_session_bindings` / `workers` / `worker_invocations` + cột `worker_id` | `columns` của map + DDL `base_schema.py:140-145`, `workflow_session_bindings.py:20` |
| `{"id":"n1","type":"worker"}` (node type, 6 chỗ) | **dữ liệu trơ**: grep production — không chỗ nào so `node["type"]` với `worker/skill/agent` (chỉ `ai_generated`/`noop`, `ai/spec_workflow.py:677,691`) |

### 4.4 Dữ liệu test giữ nguyên (ghi để reviewer không nghi là sót)

`worker_01` / `worker-01` / `worker_fetch` / `worker_04_transform_bcbh` / `f"Worker {skill_id}"` … là
**giá trị dữ liệu** do chính test cấp và dùng lại trong cùng file. Đã kiểm vô hại: `slug_skill_id` chỉ thêm
tiền tố fallback khi id **không bắt đầu bằng chữ** (`specs/ids.py:38-41`), nên `worker-01`→`worker_01` vẫn
round-trip khớp spec; `ai/spec_inputs.py:139` ghép nguồn theo **token** (`bcbh`/`cqt`), không theo tiền tố.
`tests-a` cũng đã phân tích đúng ca `worker_01` này và giữ nguyên ⇒ tôi giữ cho **khớp hai nửa**.
Nếu chặng sau muốn đẹp hoàn toàn: đổi sang `skill_01`/`skill-01` (production ghi đúng ví dụ đó ở
`api/_teams_spec.py:30`) — thuần thẩm mỹ, 20 hit / 2 file.

### 4.5 Copy tiếng Việt (gate riêng: chuỗi VN trong dòng đã đổi phải tồn tại nguyên văn ở production)

Quét 8 literal, sửa 3:

| Chỗ | Sửa | Vì |
|---|---|---|
| `test_spec_edit_proposer.py:51` `"Tách thành nhiều worker riêng …, mỗi worker một entity."` | `… nhiều kỹ năng riêng …, mỗi kỹ năng một entity.` | **đây là từ khoá, không phải văn**: `ai/spec_edit_proposer.py:121` `_DECOMPOSE_HINTS` đổi vocab v2 `"nhiều agent"/"agent riêng"` → `"nhiều kỹ năng"/"kỹ năng riêng"`. Text v2 khớp **3** hint; để "worker" thì chỉ còn khớp `"tách thành"` ⇒ **mất độ phủ âm thầm** (§13.3) |
| `test_teams_chat_store.py:63,68` `summary_vi="Xem danh sách worker"` | `"Xem danh sách nhân viên số"` | copy hiển thị; glossary + `ai/chat_worker_contract.py:75` dùng "nhân viên số" |
| `test_teams_conversational_entry.py:303` `"Đã dựng đội gồm 1 worker."` | `"… 1 kỹ năng."` | copy hiển thị (mock reply), theo glossary |

Còn lại **giữ**, đã kiểm: `"[01:19:40] Worker: …"` (nhãn transcript — `_norm_role` lower-case rồi tra, `"worker"` là khoá canonical ⇒ chạy đúng) và `"Lọc dữ liệu mới"` (tên dữ liệu).

---

## 5. [P1] 2 lỗi BIÊN trong production (do codemod song song, KHÔNG do nửa test) — chặng tích hợp phải xử

| # | Lỗi | Producer | Consumer | Hệ quả |
|---|---|---|---|---|
| **B7** | thuộc tính id trên `SessionNotBoundError` | `runtime/operations/base.py:57-59` đặt **`self.worker_id`** | `runtime/ai/trial_recording.py:120` đọc **`getattr(exc, "skill_id", None)`** | `failure["skill_id"]` **luôn** rơi về `spec["skill_id"]`, id mà exception mang theo bị **bỏ im lặng**. v2 hai bên cùng `agent_id` nên chạy đúng. Test của tôi theo **từng phía** (gọi với `worker_id=`, assert `failure["skill_id"]`) nên **không che lỗi**; chốt một tên rồi sửa phía kia |
| **B8** | `test_sot_closeout_a1.py` import `migrations.departments_longchau_cleanup` đã bị **xoá** có chủ ý | agent `migrations` (handoff §5.5 + §5.1 `departments`→`org_units`) | test (của tôi) | `ImportError` ở 2 test. Đúng như agent `migrations` đã ghi: "test cần cập nhật ở **chặng tích hợp**". Rename thuần không giải quyết được ⇒ **tôi không sửa, không nới assertion** |

---

## 6. Việc BẮT BUỘC của chặng tích hợp (schema v3 ≠ rename — tôi cố ý không tự vá)

| # | Việc | Bằng chứng | Đề xuất |
|---|---|---|---|
| **D-1** | **13 câu `INSERT INTO workers (… skill_type …)` sẽ vỡ**: DDL v3 **không có** cột `skill_type`/`archetype` trên `workers` | `migrations/_core_ddl_workforce.py:95-122` + comment `:121` "deliberately NO ``archetype`` column"; ADR-0058 §6 / OQ-22. Chỗ trong phạm vi tôi: `_remediation_fixtures.py:112` · `contract/test_phase4_postgres.py:104,134,176,182,190,207,410` · `runtime_proof/conftest.py:125` · `test_session_relogin_inherit.py:141` · `test_temporal_ai_generated.py:75` · `test_value_metrics_compute.py:70` · `test_worker_result_failure.py:48` | Bỏ cột khỏi seed, hoặc seed `skills`/`job_roles` rồi gắn. **Cùng lớp với `tests-a` A-2** (`test_inbox_tenant_scope.py:94`) ⇒ xử một lượt |
| **D-2** | `skill_recordings.skill_id` **FK → `skills(id)`**, nhưng helper seed cha vào bảng `workers` | `_core_ddl_workforce.py:282` vs `_remediation_fixtures.py:120` (`seed_worker` rồi insert recording) · `test_session_relogin_inherit.py:148` | Seed một hàng `skills` làm cha; khi đó tham số `worker_id=` của `seed_recording`/`_seed_recording` nên đổi thành `skill_id=` (tôi đã đổi **cột SQL** cho đúng DDL, **giữ** tên tham số để không bịa nửa-migration) |
| **D-3** | `test_sot_closeout_a1.py` — `departments` DDL/seed không còn ở `sot_closeout`, module migration v2 đã xoá (B8) | §2 gate 2 | Viết lại theo `org_units` + `agentos_core` (agent `migrations` §5.6 đã nêu) |
| **D-4** | `contract/test_phase4_postgres.py:81-84` assert bảng `('workers','capabilities','worker_capabilities','worker_invocations',…)` | tên đã khớp map; **chưa** kiểm tập bảng v3 có đủ/đúng | Đối chiếu `REQUIRED_TABLES` mới của `assert_required_schema` |
| **D-5** | `AGENTOS_TEST_DB_URL` (gate của `contract/**`), `AGENTOS_{DB_URL,DEV_AUTH,REQUIRE_TEMPORAL,TEMPORAL_HOST,…}` | 149 hit `AGENTOPS_→AGENTOS_` trong phạm vi | **Cùng `tests-a` A-1**: T-35 phải cấp tên mới trong overlay/`env.ci`; chỉ còn 2 carve-out |

---

## 7. Hợp đồng với agent `tests-b1` (nửa `[m-r]`) + `tests-a`

### 7.0 Đã đối chiếu handoff `tests-b1` (xuất hiện lúc tôi đang đo cuối) — **hai nửa KHỚP 100% trên mọi hợp đồng dùng chung**

| Hợp đồng | `tests-b1` (§5.1–§5.4, §7) | Tôi (§4) | Khớp |
|---|---|---|---|
| khoá định danh dict `skill_spec` = `skill_id` ở MỌI scope | ✓ (15 vùng / 8 file) | ✓ | ✓ |
| `inputs[].source` ∈ `{user,skill,fetch,upload,const}`, **không** `worker` | ✓ (3 chỗ) | ✓ (8 chỗ / 6 file) | ✓ |
| `/teams/{sid}/skills/{id}/spec` · `/skills/{id}/recordings/…` · **giữ** `/v2/setup/workers/…` | ✓ (17 path) | ✓ (5 + 4 path) | ✓ |
| directive `add_skill`/`remove_skill` + payload `"skill"` | ✓ | ✓ | ✓ |
| biến thể HOA `*_SKILL_SPECS` / `_SKILL_TYPES` / `SKILL_TYPE_PROPOSALS_PATH` | ✓ | ✓ | ✓ |
| cột `skill_recordings.skill_id` | ✓ | ✓ (2 câu SQL) | ✓ |
| `workers.skill_type` **không tồn tại** ở DDL v3 | ✓ (23 câu) | ✓ (13 câu, §6 D-1) | ✓ |
| id dữ liệu `worker_01`/`worker_1` là false positive, **giữ** | ✓ | ✓ | ✓ |
| `AgentSpec→Worker` (py) sai khái niệm ở class node-lane | ✓ `TestWorkerRead→TestSkillSpecRead` | ✓ `TestTeamProposalSkills`, `TestSkillNameFor` (§3.4) | ✓ |

`tests-b1` §5 có khuyến nghị *"agent nửa a-l và s-z gần như chắc chắn có cùng các lớp này — nên chạy lại 2
verifier của tôi"*. Tôi đã làm: chạy lại **toàn bộ 4 verifier** của mình **sau khi** đọc handoff của họ ⇒ bắt
thêm **5 path** bị sót (§3.3 bẫy thứ tự) + **2 class** đặt sai khái niệm (§3.4). Không còn lớp nào hở.

### 7.1 Việc còn lại / cảnh báo chéo
1. **Khớp rồi** (verify lúc tôi đo cuối): `test_recording_*` đã dùng `__agentosRecordStep` (gate §2.7).
2. **`tests-b1` còn 1 lỗi cột SQL**: `test_recording_discard.py:69` dùng `worker_id` trong câu `skill_recordings` (DDL là `skill_id`). Lệnh kiểm lại: script ở §8.
3. **`test_migration_archetype_rename.py`** (nửa `m-r`) kiểm migration `agents_rename_kind_to_archetype` mà agent `migrations` **đã xoá** ⇒ file này cần **xoá hoặc viết lại**, rename thuần vô nghĩa (tên file còn token `archetype`).
4. **Tên tôi đã chốt, nửa `m-r` phải dùng đúng** (nếu họ chạm cùng hợp đồng): `SKILL_SPECS`/`USECASE*_SKILL_SPECS` · `SKILL_TYPE_PROPOSALS_PATH` · `_SKILL_TYPES` · `/teams/{sid}/skills/{skill_id}/spec` · `/skills/{id}/recordings/…` (nhưng **giữ** `/v2/setup/workers/…`) · directive `add_skill`/`remove_skill` + payload `"skill"` · `inputs[].source="skill"` · cột `skill_recordings.skill_id`.
5. **Tham số helper dùng chung** (`services/tests/_remediation_fixtures.py` — của tôi): `seed_worker(…)`, `seed_recording(…, worker_id=…)`, `seed_workflow_binding(…, worker_id=…)` **giữ tên tham số**; chỉ **cột SQL** `skill_recordings` đổi sang `skill_id`. Caller duy nhất ngoài file đó là `test_session_remediation_revoke_pg.py` (trong phạm vi tôi) ⇒ không ai ngoài phải sửa.
6. **`tests-a`**: tôi đã tiêu thụ đúng 5/8 file mà họ báo còn trỏ fixture cũ — nay cả 5 trỏ `fixtures/an_khoa_skill_spec.json` (`test_sample_data_generator`, `test_spec_workflow`, `test_structured_field_extraction`, `test_temporal_ai_generated`, `test_work_chain`); gate "mọi path fixture trong phạm vi tồn tại" = **0 missing**. 3 file còn lại (`test_persona_registry`, `test_routes_teams`, `test_routes_teams_spec_directive`) thuộc `tests-b1`.
7. **`test_tenant_isolation.py` import từ `tests.test_routes_teams`** (nửa `m-r`) — tôi đã đổi path/khoá theo production; nếu `b1` chọn tên khác cho `_seed_session_with_spec` thì phải khớp lại.

---

## 8. Đề nghị vá `contracts/naming-map.json` (chủ sở hữu T-0) — **vẫn chưa vá** dù 3 agent đã báo

`runtime-core` §6.2 và `tests-a` §7 đã đề nghị; tôi xác nhận bản đồ hiện tại **vẫn thiếu** (đọc lại
`identifiers`, 53 rule, không có biến thể HOA). Đề nghị chèn **TRƯỚC** 3 rule `AGENTS`/`AGENT` cuối:

```json
{ "old": "AGENT_TYPES",  "new": "SKILL_TYPES",  "scope": "all", "match": "snake" },
{ "old": "AGENT_TYPE",   "new": "SKILL_TYPE",   "scope": "all", "match": "snake" },
{ "old": "AGENT_SPECS",  "new": "SKILL_SPECS",  "scope": "all", "match": "snake" },
{ "old": "AGENT_SPEC",   "new": "SKILL_SPEC",   "scope": "all", "match": "snake" },
{ "old": "AGENT_SCHEMA", "new": "SKILL_SCHEMA", "scope": "all", "match": "snake" }
```

Thêm 2 ghi chú (cả hai đều đã chứng minh được bằng validator production, §2):
- **khoá/trường định danh của một dict `skill_spec` là `skill_id` ở MỌI path** (schema `required` + `additionalProperties:false`);
- **`inputs[].source` là giá trị enum trong dữ liệu**: `["user","skill","fetch","upload","const"]` — `"worker"` **không hợp lệ**;
- và: `node_scope_paths` **không phủ `services/tests/**`** ⇒ mọi agent codemod test phải tự suy lane (§3.2). Nên thêm `services/tests/**` vào `node_scope_paths` kèm **danh sách ngoại lệ hàng sổ** (vault/binding/remediation/DDL), hoặc ghi rõ luật "lane theo module production được gọi".

**4 script gate tôi dùng** (file tạm ngoài repo `/tmp/t33b2/`, không để lại gì trong repo; dựng lại dễ):
`verify_imports.py` (AST import ↔ production) · `verify_sql.py` (ghép string literal → so cột với 117 bảng DDL) ·
`forced.py` (token mới phải tồn tại ở production, nếu không thì gợi ý biến thể) · `verify_copy.py` (literal VN trong
diff phải có nguyên văn ở production). **Khuyến nghị**: chặng tích hợp chạy cả 4 trên **toàn** `services/` —
`verify_sql` đã bắt được 1 lỗi của nửa b1 mà `compileall` không thấy.

---

## 9. Nợ / việc mở (ghi ledger ở chặng tích hợp — task này khoá file)

| # | Sev | Việc | Bằng chứng |
|---|---|---|---|
| B2-1 | P2 | `test_scoring_vision.py` giờ dùng nhãn canonical `Worker:`; **mất độ phủ** cho alias kế thừa `agent:` của `_ROLE_MAP` (alias vẫn sống trong production) | `scoring/conversation.py:31` giữ `"agent": "worker"` nhưng không còn test nào đi qua nó |
| B2-2 | P3 | Dữ liệu test còn tiền tố `worker_*` cho **id node** (`worker_01`, `worker_fetch`, `worker_04_transform_bcbh`, `f"Worker {skill_id}"`) — vô hại, nhưng production ghi ví dụ `skill_01` | §4.4 |
| B2-3 | P3 | `min_skills`/`min_workers`: `fixtures/usecases/_harness.py` dùng `min_skills` (của `tests-a`), production có `min_workers` **khác miền** (auto_scaler) ⇒ chỉ là false positive của gate, đừng "sửa" | `self_healing/auto_scaler.py:42` |
| B2-4 | P3 | `test_worker_result_failure.py` — tên file do tôi tự quyết (bản đồ sẽ sinh `test_worker_worker_failure.py`) | §3.4 |
| B2-5 | P3 | `eval_corpus/**` + `security/{adversarial_corpus,benign_control}.json`: **0 thay đổi** (không mang tên cũ) — ghi lại để không ai nghĩ là bị bỏ sót | grep §2.6 |

---

## 10. Việc KHÔNG làm (đúng phạm vi)

- Không chạm `test_[0-9a-r]*.py` (gồm `test_recording_*`, `test_migration_archetype_rename.py`, `test_recording_discard.py`) · `services/tests/conftest.py` · 17 file `tests-a` đã rename.
- Không chạm `services/{runtime,api,ui,ui-v2}/**`, `contracts/**`, `scripts/**`, `infra/**`, `docs/**` (ngoài file handoff này) ⇒ **không tự sửa B7** dù đã tìm ra, không tự sửa `contracts/naming-map.json` (nằm trong `exclude_paths`, chủ sở hữu T-0).
- Không áp `tables`/`columns`/`enum_values` như phép thay chữ (script chặn cứng); cột/bảng chỉ sửa khi **DDL thật** chứng minh (D-1, D-2).
- **Không nới/skip/xfail assertion nào.** Hai assertion bị sửa (`slug_skill_id("01-fetch")`, `_slug("")`) là sửa **giá trị kỳ vọng theo hành vi production đã chạy thật**, không phải nới điều kiện.
- Không chạy `pytest` (PG-only + production đang codemod song song) — thay bằng 8 gate ở §2, trong đó có **chạy thật validator + 6 hàm production**.
- Không commit, không push.
