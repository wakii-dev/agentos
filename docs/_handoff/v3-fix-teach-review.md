# v3 fix-teach — Senior review (pass 1, 2026-10-18)

> Reviewer: senior architect (sub-agent, model cao nhất đang có) · Phạm vi: lát `fix-teach`
> (AD-5 / AD-6 / AD-7 + G-4, G-6…G-11). Spec `docs/specs/v3-teach-byot.html`,
> handoff `docs/_handoff/v3-fix-teach-done.md`.
> Nhánh `feat/v3-golden2-leave-cowork`. KHÔNG commit · KHÔNG push · KHÔNG deploy · KHÔNG chạm cụm kind.
> **G-5 không implement** (chờ B quyết) — không có finding nào ở đây đụng vào G-5.

## 0. Verdict

**APPROVED cho phạm vi lát này** — sau 7 bản patch của reviewer. 0 finding `P0`–`P3` actionable còn
lại trong phạm vi file được giao. Mọi số liệu dưới là output thật trong phiên này.

Tóm tắt: AD-5 (binder) và các bản sửa G-4/G-6…G-11 đúng tầng, generic, có test đỏ-khi-gỡ. Bốn lỗi
**thật** lộ ra khi review: một **sai lệch chữ hiển thị cho người dùng** ở bộ lọc marker stream (P0),
một **rò token điều khiển** của model (`assistant`) ra câu trả lời (P1), một **cổng kích hoạt
fail-open** khi BE trả trạng thái lạ/thiếu (P1), một **nhãn sai cho bước chạy thử thất bại** (P1) —
cùng một lớp lỗi biên FE↔BE mà G-9/G-10 đang đóng, chỉ ở chỗ khác. Thêm 2 P2 (stream của kênh
`final` không chảy; `_pin_activity_kinds` đọc sai khuôn) và 1 P2 test-pollution làm 2 test mới đỏ
khi chạy cùng file khác.

## 1. Bảng finding

| Sev | file:line | Mô tả | Action |
|---|---|---|---|
| **P0** | `services/runtime/ai/llm_thinking_markers.py:~190` (`_pending_from`/`_take`) | **Chữ gửi người dùng bị sai lệch** khi tên kênh bị cắt giữa 2 SSE frame. `"<|channel|>f"` + `"inal<|message|>Answer here"` ⇒ stream phát `fnswer here` (blocking đúng: `Answer here`). `_pending_from` coi một token ĐÃ đóng là "đã chốt", nhưng `_strip` sau đó ăn luôn tên kênh đi sau nó ⇒ `clean` co lại dưới chỗ đã phát ⇒ `_emitted` (chỉ số) cắt lệch. Vi phạm chính bất biến module ("streaming never retracts") + §0 #4 silent-wrong. Text END_EVENT (bản được PERSIST vào transcript) cũng sai y vậy. | **patched** (`_unsettled_name_start` + `_take` giữ CHỮ đã phát, lệch ⇒ log cảnh báo rồi phát tiếp từ tiền tố chung) |
| **P1** | `services/runtime/ai/llm_thinking_markers.py` (`_ORPHAN_TOKEN`) | Rò control-plane: `<|start|>assistant<|channel|>final<|message|>Dap an` ⇒ hiển thị `assistantassistantDap an`. Token bỏ nhưng **tên role harmony giữ lại**. Đồng thời danh sách tên dùng CHUNG cho mọi token nên `<|message|>Final report: 12 dòng` **ăn mất chữ "Final"** của câu trả lời. | **patched** (3 lớp token: `channel`→tên kênh · `start/end/return`→tên role · còn lại→chỉ token) |
| **P1** | `services/ui-v2/src/components/teach/teachDraftModel.ts` (`activationReadiness`) | **Fail-open**: cổng là deny-list (`not_ready`/`error`/`partial`), nên `overall_status` **thiếu** hoặc **lạ** (`""`, `needs_review`) rơi xuống `return {ready:true}` ⇒ FE mở cổng kích hoạt. Đúng lớp lỗi G-9 ở hình thức khác. Đã tái hiện đỏ trước khi sửa (`expected true to be false`). | **patched** (allow-list `{pass, simulated}` + lý do cụ thể, lạ/thiếu ⇒ "chưa đọc được kết quả") |
| **P1** | `TeachDraftPanel.tsx:~166` + `teachDraftModel.ts` (`trialView`) | Nhãn dòng chạy thử là ternary trong component: `pass→"Đạt"`, `error→"Lỗi"`, **mọi thứ khác → "Chưa dùng dữ liệu thật"**. BE phát theo dòng `pass·error·warning·simulated·skipped` (+ rollup dùng `fail`): một bước **thất bại** (`fail`) hoặc **chưa chạy** (`skipped`) hiện như "chỉ mô phỏng", tone cũng trung tính. Tái hiện đỏ trước khi sửa. | **patched** (chuẩn hoá `trialRowStatus`/`trialRowLabel` trong MỘT chỗ — model; component chỉ render `row.statusLabel`; `TRIAL_ROW_TONE` thêm `warning`/`skipped`) |
| **P2** | `services/tests/test_chat_worker_grounding.py:11` | 2 test MỚI **đỏ** khi xếp cùng worker với `test_orchestration_designer.py` (file này `os.environ.setdefault("LLM_MOCK","1")` lúc import). Module mượn `ScriptedLLM`/`teams_session` từ `test_chat_worker` nhưng **không mượn fixture autouse `_no_ambient_mock`** (autouse chỉ áp cho module nó hiện diện) ⇒ lượt chat đi đường mock, `llm.calls[0]["user_prompt"]` rỗng. Tái hiện: `2 failed, 196 passed`. | **patched** (import `_no_ambient_mock` + comment nêu lý do) |
| **P2** | `services/runtime/ai/llm_thinking_markers.py` (`_BLOCKS[2]` opener) | Opener của block harmony liệt kê `final` nhưng block pattern chỉ drop `analysis|thought|commentary` ⇒ opener **không bao giờ đóng** ⇒ `_pending_from` ghim tại đó: với model harmony **toàn bộ câu trả lời bị giữ tới `flush`** (không còn streaming). | **patched** (opener == vốn từ của block; `final` là NỘI DUNG) |
| **P2** | `services/runtime/ai/orchestration_designer.py:~318` (`_pin_activity_kinds`) | Đọc `s.get("skill_type")` + khoá `s.get("id")`, trong khi chính module đọc `skill.get("skill_type", skill.get("type", …))` và suy node-id `a.get("id") or a.get("name")`. Đội theo khuôn cũ (`type`/`name`) ⇒ skill `dataset_source` bị coi là không có type và **bị hạ xuống `transform`** (đúng thứ G-6 muốn bảo vệ). | **patched** (dùng cùng accessor + khoá; không có type ⇒ KHÔNG rewrite, không đoán) |
| P3 | `services/runtime/workforce_seed/loader.py:371` | Pack dạng dict bị báo lỗi với đường dẫn bịa `…/packs/<dict>`. | **patched** (`source: str`, dict ⇒ `"<in-memory dict>"`) |
| P3 | `services/runtime/ai/_synth_params.py` (`_KEY_TOKENS`) | Khớp token theo **substring**: `"so"` ⊂ `"sotien"` ⇒ header không có cột id-like (vd `[ngay, so_tien]`) thì **cột tiền thành khoá join**, `compare_fields=[]`. Không crash (cột có thật, cổng cột vẫn xanh) nhưng sai nghĩa; người dùng phải sửa trong form Đặc tả. | **ledger** (không patch: giá trị này là "điểm khởi đầu" theo AD-5, sửa heuristic sẽ đụng test đã ghim) |
| P3 | `services/runtime/ai/sample_source_binding.py` (`_NOISE_TOKENS`) | Danh sách noise của heuristic PRODUCTION chứa vốn từ test (`e2e`, `ui`, `test`, `demo`, `tmp`). Đã kiểm: **vô hại/inert** cho các test đang ghim (token đó không xuất hiện ở phía tên nguồn nên không vào phần giao). | **ledger** (giữ nguyên: một thay đổi một mục đích; chưa có case đỏ) |
| P3 | `sample_source_binding.read_uploaded_samples` vs `samples_from_upload_bindings` | Hai kho mẫu khác nhau: reader **bỏ** slot không có header, bindings **giữ** mọi slot ⇒ nếu upload ghi binding mà chưa ghi header thì fixture chạy thử và ref chạy thật có thể ra liên kết khác nhau (vẫn theo bằng chứng, không theo thứ tự). | **ledger** (một kho duy nhất sẽ chắc hơn) |
| P3 | `services/ui-v2/e2e/teach.spec.ts:156,448` | `test.describe.serial` — Context7 (`/microsoft/playwright`): *"Using serial is not recommended … This method is discouraged. See Test.describe.configure"*. Không deprecated, 1.60 vẫn hỗ trợ; file có docstring giải thích vì sao cần serial (chung một `page`, phiên dựng dần). | **ledger** (đổi spelling không đổi hành vi) |
| P3 | `llm_thinking_markers.ThinkingMarkerFilter.feed` | Strip lại toàn bộ lượt mỗi delta (O(n²) theo độ dài câu trả lời). Đo được vài chục ms cho câu trả lời dài; không sai. | **ledger** |

## 2. Bốn câu bắt buộc (rules §8.2.5)

**(a) Có chỗ nào vá triệu chứng / "case đặc biệt" cho một mẫu không?** — **Không** trong bản gốc của
lát. Mọi bản sửa đứng ở tầng sinh lỗi và chạy theo registry/quy tắc chung: `_pin_activity_kinds` đọc
`activity_graph.ACTIVITY_BY_SKILL_TYPE` (không bảng per-skill); `default_format_for_channel` suy từ
`OUTPUT_FORMATS` × `Capability.channels` (không bảng per-channel); binder là 4 quy tắc bằng chứng
+ "mơ hồ ⇒ để trống"; `trialStatus` chuẩn hoá một chỗ; `loader._validate_worker_name` dùng lại
`registry._validate_display_name`. Hai chỗ *gần* ranh giới, đã ghi ledger: `_KEY_TOKENS` /
`_NOISE_TOKENS` là vốn từ xếp hạng (không bịa tên cột, không quyết định đúng/sai — chỉ xếp thứ tự
giữa các header THẬT). Bốn finding P0–P1 của reviewer thì ngược lại: đều là **vá đúng tầng** (gateway
marker, model FE), không thêm case riêng.

**(b) Dòng nào không trace về spec/handoff (drift, vẽ vời)?** — Không có trong AD-5/AD-6/AD-7 và
G-4…G-11; từng file trong `git diff` map được về một AD/G trong handoff §2/§2b. **Một lưu ý ranh
giới chủ sở hữu:** phần lớn diff của `llm_openai_compat.py` + `llm_openai_compat_stream.py`
(`anthropic_history_to_openai`, `_ToolAccumulator`, `_FINISH_REASON_TO_STOP_REASON`,
`CompatMessage/CompatTextBlock/CompatToolUseBlock`) **không thuộc AD-6** — handoff §1 đã nói hai file
này do lát khác sửa trước, và chúng có test riêng (`test_llm_openai_compat_tool_stream.py`, xanh).
Tôi đã đọc và không thấy lỗi (args rỗng ⇒ giữ `{}` để tầng tool bắt; args hỏng ⇒ **drop + warning**,
không đoán; `finish_reason=tool_calls` mà không khôi phục được tool ⇒ hạ về `end_turn` + warning,
không để caller trả câu rỗng), nhưng verdict của tôi không bao chủ quyền lát đó.

**(c) Symbol/API nào chưa chắc tồn tại?** — Đã grep/đọc xác nhận **tất cả**:
`workers.registry._validate_display_name` · `activity_graph.ACTIVITY_BY_SKILL_TYPE`
(`{dataset_sink,dataset_source}`) · `orchestration_designer._resolve_step_kind` ·
`api.app.get_store` (`services/api/app.py:104`, cùng resolver `routes_workflows.py:39`) ·
`store._exec/_fetchone/_conn/_json` · `error_models.ValidationIssue.detail` (bắt buộc, `min_length=1`)
và `ProblemDetail.detail` (chuỗi, top-level) · `llm_structured_fallback.extract_json_object` ·
`chat_worker_tools._get_session` (tenant-gated) · `chat_turn_redaction.TurnRedaction.redact_obj`
(có nhánh `list`) · `_intake_build_parts.slugify` · `capabilities.{CAPABILITIES,OUTPUT_FORMATS,
normalize_deliverables,normalize_report_format}` · `spec_inputs._is_generated_source`
(`role in {output,pipeline,generated}`) · `metrics.LLM_THINKING_MARKERS_STRIPPED` ·
`builder_dsl.STEP_KINDS` (chứa `dataset_source`/`dataset_sink`).

**(d) Code theo khuôn + canonical path của module?** — Có. Prompt tách ra `_chat_worker_prompt.py`
theo đúng khuôn `_intake_extractor_prompt.py`/`_job_analyzer_prompt.py` (và kéo `chat_worker.py`
530→437 LOC). Marker lọc ở **gateway** (một module, hai đường provider), không vá
`routes_teams_chat`. Cả **hai** cửa dựng đội (`chat_worker_tools.build_team` và
`routes_teams_propose`) đi qua `compose_team_from_analysis` với cùng tham số `samples` — không mở
đường thứ hai. Một schema `DATA_SOURCE_ITEM_SCHEMA` cho cả hai tool ghi analysis (test ghim
`refine_item is analyze_item`). FE: không `fetch()` thô trong `src/` (chỉ trong `page.evaluate` của
e2e — chạy phía browser); không raw palette (`check:fe` xanh); không dựng op-chain editor (§3.5 giữ).

## 3. Boundary table (đọc CẢ HAI phía, so field-by-field)

| Hợp đồng | Phía A | Phía B | Kết quả |
|---|---|---|---|
| `uploaded_samples` envelope ↔ prompt | `chat_worker._uploaded_sample_context` phát `{slot, filename, columns}` | `_chat_worker_prompt` §GROUNDING nói đúng `{slot, filename, columns}` | ✅ khớp, có test ghim (`test_chat_worker_grounding`) |
| `DATA_SOURCE_ITEM_SCHEMA` ↔ consumer | schema cho `role` enum `[input, output]`, **optional** | `spec_inputs._is_generated_source` nhận `output\|pipeline\|generated`, thiếu ⇒ `input` | ✅ back-compat giữ |
| BE `overall_status` ↔ FE `trialStatus` | `trial_verdict._gate_status` → `pass\|fail\|simulated\|partial`; `routes_teams_trial` → `not_ready` (+ có thể `None`) | `trialStatus` map `fail→error`, giữ phần còn lại | ✅ sau patch: allow-list, lạ/thiếu ⇒ KHÔNG ready (trước: fail-open) |
| BE row `status` ↔ FE nhãn dòng | `trial_runner` `pass\|error\|warning`; `trial_activity` `simulated`; `trial_inputs._SKIPPED`; rollup đọc cả `fail` | nhãn ternary trong component | ✅ sau patch: `trialRowStatus/Label` một chỗ, `unknown ⇒ "Chưa rõ"` |
| RFC 9457 ↔ `teachErrorMessage` | `build_problem_dict` → `detail: str` (top-level) + `errors: [ValidationIssue{code, detail(min_length=1), …}]` | FE đọc `body.detail` (chuỗi) · `body.detail.detail` · nối `errors[].detail` bỏ trùng | ✅ khớp; chữ trong `errors[].detail` là copy Việt từ `contract_validator.humanize_issue` (an toàn cho end-user) |
| report `deliverables` ↔ `normalize_deliverables` | `team_compose._deliverables` **không** còn ép `format` | `_report_format` → `default_format_for_channel(channel)`; `inline ⇒ md` (xlsx chỉ `download`) | ✅ test gọi `normalize_deliverables(params)` không raise |
| graph node `type` ↔ `activity_graph.bind_activity_node` | `_pin_activity_kinds` set cả `node["type"]` **và** `data.stepType` | `bind_activity_node` đọc `data.stepType or node.type` | ✅ hai trường đồng bộ; `dsl["nodes"] is dsl_nodes` (cùng object) nên mutate sau `validate_dsl` không làm DSL lệch, và kind gán luôn ∈ `STEP_KINDS` (schema chỉ ràng buộc enum kind — đã đọc `_DSL_SCHEMA`) |
| `upload_bindings` slot ↔ input name | `trial_fetch_inputs._upload_refs` (name → slot → single-legacy) | `_teams_trial_fixtures` alias index (slot/filename/canonical) + `bound_samples` | ✅ cùng một binder; không bind ⇒ nêu tên nguồn thiếu (degrade-to-resolvable) |

Trace E2E một giá trị: cột `ref` của `e2e-ui-…-sao-ke.csv` → `read_uploaded_samples` →
`bind_upload_inputs` → `_headers_by_output_ref` → `synthesize_op_params(source_headers=…)` →
`params["key"] == ["ref"]` (test `test_reconcile_joins_on_a_column_the_files_actually_have`), và cùng
header đó → `columns_by_skill` → `skill_input_columns` (test `…reports_each_source_its_own_columns`).

## 4. Bảo mật (§4 / §8.6 bước 5)

- **Redaction trước LLM — fail-closed ✅.** `uploaded_samples` (filename + tên cột) đi qua
  `red.redact_obj(...)` **ngoài** khối `try`; chỉ việc ĐỌC session được bọc `except Exception` (có
  log, best-effort đúng như docstring). Redaction lỗi ⇒ raise ⇒ lượt chat chết, không gửi thô.
- **Không rò cross-tenant ✅.** `_get_session` chặn theo tenant; sai tenant ⇒ `None` ⇒ `[]`.
- **Không rò chữ chưa kiểm ra end-user ✅.** Chữ hiển thị thêm ở FE chỉ là `errors[].detail` do BE
  soạn (copy Việt của `contract_validator`), không phải output model chưa verify. Marker filter nay
  không phát nửa marker **và** không phát chữ sẽ bị thu lại (P0 đã sửa).
- **Guard/no-leak**: không thêm bề mặt hội thoại mới ⇒ registry `CONVERSATIONAL_SURFACES` không đổi.
- Không thấy SSRF / zip-bomb / XXE / path-traversal / CSV-injection surface mới trong lát này
  (không nhận input mới từ ngoài; `filename` chỉ dùng để so khớp, không dùng làm đường dẫn).

## 5. Code health (§6)

| Gate | Kết quả |
|---|---|
| `bash scripts/lint-guardrails.sh` (whole-repo) | **PASSED WITH WARNINGS: 61 warning(s)** (như trước patch) |
| `ruff check` (mọi file .py trong phạm vi) | **All checks passed!** |
| LOC budget | `llm_thinking_markers.py` 303 · `sample_source_binding.py` 348 · `chat_worker.py` 437 · `team_compose.py` 439 · `orchestration_designer.py` 457 (budget 500) · `routes_teams_propose.py` 336 (route 400) · `TeachDraftPanel.tsx` 207 (tsx 300) · `teachDraftModel.ts` 252 · `teachApi.ts` 407 (500) · test lớn nhất 281/364 (800) — **không file nào vượt** |
| `os.getenv` ngoài allowlist | không có mục mới; 2 dòng allowlist thêm vào `test_sot_guard`/`test_config_sot_p5_clean` là `services/runtime/devices/config.py` (IR-F1) — cùng lớp với các entry `*config.py` đã có |
| `except Exception` | 3 chỗ, đều có `# noqa` + lý do + log: `_uploaded_sample_context` (grounding best-effort), `llm_thinking_markers._count` (metric không bao giờ load-bearing), `compute_skill_input_columns` (dữ liệu bổ trợ không được làm chết resume) |
| metric | `agentos_llm_thinking_markers_stripped_total{path}` — label bounded `{blocking, stream}` ✅ |

## 6. Tech freshness

| Dep | Đang dùng | Mới nhất (lệnh thật) | API deprecated trong code MỚI? |
|---|---|---|---|
| pydantic | 2.14.1 | 2.14.1 (`pip index versions`) | không (lát này không viết model mới; `ProblemDetail` cũ dùng `model_dump(mode="json")` — API v2 hiện hành) |
| psycopg | 3.3.6 | 3.3.6 | không (chỉ dùng `store._exec/_fetchone`, khuôn có sẵn) |
| @playwright/test | 1.60.0 | 1.64.1 (`npm view`) | không. Context7 `/microsoft/playwright`: `getByText/getByRole(..., {exact:true})` là API hiện hành ✅; `test.describe.serial` **discouraged** (khuyến nghị `test.describe.configure({mode:'serial'})`) → P3 ledger |
| vitest | 3.2.7 | 5.0.5 | không (chỉ `describe/it/expect` — core ổn định). Nâng 2 major là việc repo-wide, ngoài lát này |
| react / react-dom | 19.3.0 | 19.3.1 | không |
| @tanstack/react-query | 5.102.8 | 5.104.4 | không dùng trong file mới (data đi qua `lib/http.ts`/`lib/sse.ts`) |
| typescript | 5.9.3 | 7.0.2 | không; `tsc --noEmit` + `tsc -p tsconfig.e2e.json` xanh |

Context7: khả dụng, đã dùng cho Playwright (ghi trên). Các dep còn lại xác nhận bằng
`pip index versions` / `npm view` (version resolve THẬT, không tin con số trong spec).

## 7. Test results (output thật, sau patch)

```
# backend, PG-only (AGENTOPS_TEST_PG_URL=…@127.0.0.1:5434/agentos_test)
pytest <11 file trong phạm vi> -q -p no:logging
  → 205 passed in 25.15s          (trước patch: 2 failed, 196 passed)

pytest services/tests/test_orchestration_designer.py services/tests/test_chat_worker_grounding.py -n 0
  → 20 passed in 11.72s           (trước patch: 2 failed, 18 passed — tái hiện P2 test-pollution)

# lan toả: mọi test import symbol bị chạm
pytest test_coherence_p2a/p2b/p6a/p6b, test_de_schedule_and_pack, test_directive_engine,
       test_generic_autobuild_reconciliation, test_guard_retry, test_intake_column_provenance,
       test_llm_extra_body, test_llm_openai_compat_tool_choice, test_llm_stream_cost,
       test_mcp_mock_contract, test_run_terminal_degrade, test_scoring_vision,
       test_team_composer, test_teams_conversational_entry, test_v2_import, test_chat_worker
  → 298 passed, 15 warnings in 38.32s
pytest services/tests/test_routes_teams.py services/tests/test_tb_byot_service_grants.py
  → 128 passed, 15 warnings in 20.04s

# frontend
npx vitest run src/components/teach src/lib/teachApi.test.ts
  → Test Files 4 passed (4) · Tests 49 passed (49)
npm run check:fe   (eslint src --max-warnings=0 → tsc --noEmit → tsc -p tsconfig.e2e.json)
  → tất cả xanh, không output lỗi
npx eslint --quiet <6 file FE đã đổi>  → không finding

# guardrails
bash scripts/lint-guardrails.sh  → PASSED WITH WARNINGS: 61 warning(s)
ruff check <28 file .py phạm vi>  → All checks passed!
```

Không chạy: toàn bộ `services` (theo yêu cầu — có lượt baseline chạy nền trên cùng PG), Playwright
lane `teach` (cần cụm kind — ngoài phạm vi review này), golden/eval.

## 8. File reviewer đã sửa (7 file)

| File | Sửa gì |
|---|---|
| `services/runtime/ai/llm_thinking_markers.py` | P0 `_unsettled_name_start` + `_take` giữ chữ đã phát (fail-loud khi lệch) · P1 tách 3 lớp token (channel-name / role-name / không tên) · P2 opener harmony bỏ `final` · cập nhật docstring luật |
| `services/tests/test_llm_thinking_markers.py` | +3 test đỏ-khi-gỡ: tên bị cắt giữa delta không làm sai chữ · token chỉ ăn tên THUỘC nó (4 case parametrize) · kênh `final` stream tăng dần |
| `services/runtime/ai/orchestration_designer.py` | P2 `_pin_activity_kinds` dùng đúng accessor (`skill_type` else `type`) + đúng khoá node-id (`id` else `name`); không có type ⇒ không rewrite |
| `services/tests/test_orchestration_designer.py` | +1 test đỏ-khi-gỡ: khuôn skill cũ (`type`+`name`) vẫn được pin |
| `services/tests/test_chat_worker_grounding.py` | P2 import fixture autouse `_no_ambient_mock` + comment nêu vì sao (thứ tự xdist) |
| `services/ui-v2/src/components/teach/teachDraftModel.ts` | P1 cổng kích hoạt thành allow-list `{pass, simulated}` + `TRIAL_BLOCK_REASONS` · P1 `trialRowStatus`/`trialRowLabel` + `TeachTrialRowView.statusLabel` |
| `services/ui-v2/src/components/teach/TeachDraftPanel.tsx` | Render `row.statusLabel` (bỏ ternary vốn-từ trong component) · `TRIAL_ROW_TONE` thêm `warning`/`skipped` |
| `services/ui-v2/src/components/teach/teachDraftModel.test.ts` | +2 test đỏ-trước-khi-sửa (đã chứng minh đỏ): trạng thái lạ/thiếu ⇒ chưa sẵn sàng · từ vựng status từng bước có nhãn riêng; cập nhật 1 expectation thành strict hơn (thêm `statusLabel`) |
| `services/runtime/workforce_seed/loader.py` | P3 thông báo lỗi không bịa đường dẫn cho pack dạng dict |

Không sửa file nào ngoài phạm vi được giao; không đổi public API; không chạm `docs/techdebt/TECHDEBT.md`;
không implement G-5; không commit/push/deploy.

## 9. Ledger cho orchestrator (P3 ngoài scope — reviewer KHÔNG ghi TECHDEBT.md)

1. `_synth_params._KEY_TOKENS` khớp substring (`"so"` ⊂ `"sotien"`): header không có cột id-like thì
   cột tiền có thể thành khoá join (không crash, người dùng sửa trong form). Đề xuất: ưu tiên loại
   cột "amount-like" khỏi ứng viên khoá khi còn ứng viên khác.
2. `sample_source_binding._NOISE_TOKENS` chứa vốn từ test (`e2e`, `ui`) — đã kiểm là inert; dọn khi
   chạm lần sau.
3. Hai kho mẫu (`sample_columns` vs `upload_bindings`) có thể lệch membership nếu upload ghi binding
   mà chưa ghi header ⇒ liên kết chạy-thử và chạy-thật có thể khác. Đề xuất một kho duy nhất.
4. `ThinkingMarkerFilter.feed` O(n²) theo độ dài lượt (strip lại toàn bộ mỗi delta).
5. `e2e/teach.spec.ts` dùng `test.describe.serial` (Playwright khuyến nghị `describe.configure({mode:'serial'})`).
6. Nâng dep FE ngoài lát: `@playwright/test` 1.60→1.64, `vitest` 3.2→5.0, `typescript` 5.9→7.0,
   `react` 19.3.0→19.3.1, `@tanstack/react-query` 5.102→5.104.
7. `test_orchestration_designer.py` đặt `LLM_MOCK=1` toàn process lúc import (mọi `design_orchestration`
   trong file đó đã truyền `mock=True` tường minh) — nên dọn về fixture có phạm vi, tránh tái diễn
   lớp lỗi P2 ở test mới khác.

## 10. Còn lại (không phải finding của lát này)

- **G-5** vẫn mở, chờ B quyết (handoff §6). Không bản patch nào ở đây đụng tới đường `detect`.
- Phần `llm_openai_compat*.py` thuộc lát khác (xem §2b) — đã đọc, không thấy lỗi, nhưng không nằm
  trong verdict của tôi.
- Lane Playwright `teach` và golden chưa chạy lại trong phiên này (cần cụm kind — bị cấm theo task).
  Mọi bản patch ở trên đều có test đơn vị/hợp đồng tương ứng chạy thật ở §7.
