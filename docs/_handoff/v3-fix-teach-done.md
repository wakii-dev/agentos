# v3 fix-teach — đóng chặn cuối của `v3-teach-byot` O-1 (OQ-1 · OQ-2 · OQ-3)

> Spec: `docs/specs/v3-teach-byot.html` (B duyệt 2026-10-17) · nhánh `feat/v3-golden2-leave-cowork`
> Repo verify: `git remote get-url origin` → `https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git` ✅
> Cụm `kind-agentos`, ingress `https://agentos.test:8443`. KHÔNG commit, KHÔNG push.
> Vào từ: `docs/_handoff/v3-e2e-ui-done.md` §5 (OQ-1 / OQ-2 / OQ-3).
> Quyết định đã chốt của B: **AD-5** (OQ-1 = core grounding) · **AD-6** (OQ-2 = lọc marker ở gateway).

## 0. Kết quả một dòng

OQ-1/OQ-2/OQ-3 **đóng** (AD-5/AD-6/AD-7) + 6 lỗi generic khác lộ ra khi chạy E2E thật đã sửa ở đúng tầng
(§2b). Lane Playwright `teach` **18 test**: mọi bước O-1 tới **chạy thử** xanh ổn định; bước cuối
**kích hoạt ⇒ quy trình có ở "Chạy quy trình"** đạt **1/3** lần chạy (`wf_002cbaf9fd44` kích hoạt
thật) — 2/3 lần bị cổng `NEEDS_REFINEMENT` chặn đúng thiết kế vì model không sửa được bước kiểm tra
bằng lời. Đây là **G-5**, cần B quyết hướng (§6) — đã tới luật 2 lần (§13.3.6) nên KHÔNG vá tiếp.

## 1. Tiền đề đã VERIFY (lệnh thật, không suy đoán)

```
$ git remote get-url origin
https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git
$ git rev-parse --abbrev-ref HEAD
feat/v3-golden2-leave-cowork

$ kubectl --context kind-agentos get pods -n agentos
agentos-api / bff / ui-v2 / worker / worker-browser / edge-gateway  → 1/1 Running
```

Trạng thái working tree lúc nhận việc (quan trọng cho tranh chấp ghi file):

```
$ git status --short services/api/_teams_trial_fixtures.py services/runtime/ai/ …
 M services/runtime/ai/llm_openai_compat.py          ← lát khác đã sửa trước (OQ-2 sẽ sửa tiếp tại đây)
 M services/runtime/ai/llm_openai_compat_stream.py
?? services/api/routes_teach.py                      ← file mới của lát FE/teach
?? services/ui-v2/src/components/teach/ , src/lib/teachApi.ts , e2e/teach.spec.ts
   services/api/_teams_trial_fixtures.py             ← KHÔNG sửa trong working tree (bản committed)
```

## 2. Root cause theo tầng (rules §13.3 bước 2–3) — bằng chứng từ DỮ LIỆU THẬT trên cụm

Phiên dạy thật `ts_3d75c630c249` (`team_sessions.data`, đọc qua `psql` trong cụm):

```
slots (intake_spec.sample_columns):
  upload_1 → files[0] = {filename: "e2e-ui-mvcln8mx-sao-ke.csv",     columns: [ref, ngay, dien_giai, so_tien]}
  upload_2 → files[0] = {filename: "e2e-ui-mvcln8mx-so-ke-toan.csv", columns: [ref, ngay_ghi, tai_khoan, so_tien_ghi]}

analysis.data_sources:
  {name: "Sao kê ngân hàng",   type: file, description: …}        ← KHÔNG có slot, KHÔNG có filename, KHÔNG có header
  {name: "Sổ kế toán nội bộ",  type: file, description: …}
  {name: "Báo cáo chênh lệch", type: file, description: …}        ← đây là OUTPUT (deliverable)

skill_specs (đội đã dựng):
  sao_ke_ngan_hang   inputs[0].name = "sao_ke_ngan_hang_upload"   (source=upload)
  so_ke_toan_noi_bo  inputs[0].name = "so_ke_toan_noi_bo_upload"
  op_0_reconcile     params = {key: ["mã giao dịch"], compare_fields: ["amount"], left_ref: …, right_ref: …}
  op_1_detect        params = {checks: [{predicate: "expr: True", severity: warn}]}
```

**Gốc (một gap duy nhất, tầng Context của Harness — rules §0 bất biến 2):** lane hội thoại
**không bao giờ nhìn thấy các file đã nạp**. Kiểm trực tiếp: `_agentic_turn` (chat_worker.py)
chỉ gửi `{phase, current_analysis, user_message}` trong envelope mỗi lượt; `grep -rn
"sample_columns" services/runtime/ai/` chỉ khớp docstring của `intake_column_provenance.py`.
Hệ quả — ba triệu chứng khác nhau, CÙNG một gốc:

| # | Triệu chứng người dùng gặp | Vì sao thiết kế hiện tại cho phép |
|---|---|---|
| G-1 | chạy thử `MISSING_SAMPLE_FOR_SOURCE` ("Tệp mẫu cho nguồn 'An Trâm' chưa sẵn sàng") | slot do FE đặt (`upload_1`) vs input do composer đặt (`slugify(tên nguồn)_upload`): hai bộ từ vựng chỉ trùng nhau do may. `_slot_aliases` chỉ biết `slot id` · `filename` · `intake:<nguồn>` ⇒ không khớp ⇒ nguồn không có mẫu |
| G-2 | kích hoạt 422 `COLUMN_NOT_IN_SAMPLE` | `_synth_params._reconcile_key_compare` suy khoá/cột so sánh từ **văn xuôi** (vocab `mã giao dịch`/`amount`), không từ header thật (`ref`/`so_tien`) ⇒ op trỏ vào cột không tồn tại |
| G-3 | cột đầu vào mỗi kỹ năng là HỢP của mọi header | `teams_draft_read_helpers.compute_skill_input_columns` truyền `known_sample_columns` (union) ⇒ kỹ năng đọc file A "thấy" cả cột của file B ⇒ phán quyết cột không phản ánh sự thật |

**Sửa một lần ở đúng tầng** (một liên kết tất định, bốn chỗ tiêu thụ nó) — chi tiết §3.

## 2b. Lỗi generic lộ ra khi chạy E2E thật SAU AD-5 (mỗi nhóm: gốc · sửa · test đỏ-khi-gỡ)

| # | Lỗi quan sát (E2E thật) | Gốc theo tầng | Sửa (một lần, generic) | Test đỏ-khi-gỡ |
|---|---|---|---|---|
| G-4 | chạy thử đòi **tải tệp mẫu cho "Báo cáo chênh lệch"** (một đầu ra) | Tool contract: `submit_refined_analysis` (`analysis_refiner._REFINE_TOOL`) có `data_sources.items = {type: object}` trơn ⇒ model không có trường `role` để đặt; mọi consumer (`_is_generated_source`, `intake_builder`, `team_compose`) đều dựa `role=="output"` | MỘT schema item dùng chung `_job_analyzer_schema_parts.DATA_SOURCE_ITEM_SCHEMA` cho cả `submit_analysis` lẫn `submit_refined_analysis` | `test_spec_output_deliverable_exclusion.py::test_refine_tool_schema_can_express_role_like_submit_analysis` |
| G-6 | chạy thử **HTTP 500** `dataset_read: invalid period None` | Orchestration: designer LLM tự chọn `type` node từ `STEP_KINDS`, gán `dataset_source` (kind activity I/O) cho kỹ năng `form_upload` | `orchestration_designer._pin_activity_kinds`: kind activity là quyết định của composer (registry `activity_graph.ACTIVITY_BY_SKILL_TYPE`), không của LLM | `test_orchestration_designer.py::TestLlmDesignPinsActivityKinds` |
| G-7 | bước báo cáo **Lỗi**: `format 'xlsx' does not support channel 'inline'` | Composer: `team_compose._deliverables` + `build_report_skill_for` mặc định `xlsx` bất kể kênh | `capabilities.default_format_for_channel` (định dạng đầu tiên trong registry hỗ trợ kênh); `_deliverables` không ép `xlsx` nữa; định dạng tường minh vẫn giữ nguyên cho validator | `test_report_builder_delivery.py` (+3) |
| G-8 | kích hoạt xong ⇒ trang quy trình **500** `'TeamsSessionStore' object has no attribute '_fetchone'` (có sẵn từ HEAD) | Integration: `_v2_workflow_presentation` lấy nhầm store PHIÊN thay vì store runtime; test cũ monkeypatch đúng cái tên sai nên che lỗi | `_workflow_store()` = `app.get_store` (cùng resolver `routes_workflows`); test patch resolver thật | `test_workflow_presentation.py` (đổi điểm patch — đỏ khi gỡ) |
| G-9 | chạy thử có bước lỗi nhưng nhãn **"Đã chạy thử"** + readiness coi như đạt | Biên FE↔BE: BE nói `pass|fail|simulated|partial|not_ready`, FE chỉ biết `error` | `teachDraftModel.trialStatus` chuẩn hoá MỘT chỗ; nhãn `partial`; `simulated` (cổng tắt) vẫn kích hoạt được nhưng NÓI rõ | `teachDraftModel.test.ts` (+3) |
| G-10 | kích hoạt bị chặn chỉ hiện "Quy trình chưa sẵn sàng để kích hoạt." | Biên FE↔BE: 422 RFC 9457 mang lý do trong `errors[]`, `teachErrorMessage` chỉ đọc `detail` | Nối `errors[].detail` (bỏ trùng) | `lib/teachApi.test.ts` (mới, 3) |
| G-11 | nhân viên số `wk_device_sample_v1` có trong DB/picker nhưng registry **bỏ qua** (WARNING) | Seed: loader pack không áp luật tên persona mà registry áp lúc nạp | `loader._validate_worker_name` dùng lại `registry._validate_display_name` (fail-loud lúc seed); pack đổi tên `An Lấy Tệp Máy` | `test_workforce_seed_pack.py` (+2) |

Lỗi test (không phải sản phẩm) đã sửa trong `e2e/teach.spec.ts`: locator `systemAnswered` strict-mode
(lượt có cả câu dẫn + khung hỏi lại), nút `Gửi` trùng tên chip gợi ý (`exact: true`), đọc số bước
trước khi bản nháp kịp nạp lại, nhánh "nút đã mở" ở test chọn chủ. Không assertion nào bị nới.

## 3. Thiết kế — đã ghi spec `v3-teach-byot.html` §Design › Autonomous Decisions

- **AD-5** — binder tất định file↔nguồn `services/runtime/ai/sample_source_binding.py` (bằng chứng, không
  theo thứ tự; mơ hồ ⇒ để trống) + 4 chỗ tiêu thụ (`_teams_trial_fixtures`, `trial_fetch_inputs`,
  `teams_draft_read_helpers`→`intake_column_provenance`, `_synth_params.grounded_reconcile_columns` qua
  `team_compose` ở cả 2 cửa dựng đội). Lượt chat mang `uploaded_samples` trong envelope (đã redact).
- **AD-6** — `services/runtime/ai/llm_thinking_markers.py` cho cả blocking + stream, metric
  `agentos_llm_thinking_markers_stripped_total{path}`.
- **AD-7** — OQ-3 xử cùng AD-5 (tên nguồn tiếng Việt theo nghĩa file).
- Changelog spec ghi "Lỗi · Gốc · Vì sao trước không bắt được" (§13.3 bước 3).

## 4. FILES WRITTEN (lát fix-teach, cả 2 lượt)

Core/runtime: `ai/sample_source_binding.py` (mới) · `ai/llm_thinking_markers.py` (mới) · `ai/_chat_worker_prompt.py` (mới,
tách từ `chat_worker.py` 530→436 LOC) · `ai/chat_worker.py` · `ai/chat_worker_tools.py` · `ai/_synth_params.py` ·
`ai/team_compose.py` · `ai/team_composer.py` · `ai/trial_fetch_inputs.py` · `ai/intake_column_provenance.py` ·
`ai/llm_openai_compat.py` · `ai/llm_openai_compat_stream.py` · `ai/metrics.py` · `ai/analysis_refiner.py` ·
`ai/job_analyzer.py` · `ai/_job_analyzer_schema_parts.py` · `ai/orchestration_designer.py` · `ai/_intake_build_parts.py` ·
`report_delivery/capabilities.py` · `workforce_seed/loader.py` · `workforce_seed/packs/device-sample.json`.
API: `_teams_trial_fixtures.py` · `teams_draft_read_helpers.py` · `routes_teams_propose.py` · `_v2_workflow_presentation.py`.
FE: `ui-v2/src/components/teach/{teachDraftModel.ts,TeachDraftPanel.tsx,teachDraftModel.test.ts}` ·
`ui-v2/src/lib/{teachApi.ts,teachApi.test.ts}` · `ui-v2/e2e/teach.spec.ts` (+ test kích hoạt O-1).
Test: `test_sample_source_binding.py` · `test_llm_thinking_markers.py` · `test_llm_openai_compat_tool_stream.py` ·
`test_chat_worker_grounding.py` (mới) · `test_config_sot_p5_clean.py` + `test_sot_guard.py` (IR-F1) ·
`test_spec_output_deliverable_exclusion.py` · `test_orchestration_designer.py` · `test_report_builder_delivery.py` ·
`test_workflow_presentation.py` · `test_workforce_seed_pack.py`.
Docs: `docs/specs/v3-teach-byot.html` (Changelog + AD-5/6/7) · `docs/techdebt/TECHDEBT.md` (TD-0476…TD-0502, áp mọi
dòng nợ đang chờ trong handoff của Stage 1 + E2E + lát này).

## 5. Giữ xanh — số liệu thật (lệnh chạy trong phiên 2026-10-18)

| Cổng | Kết quả |
|---|---|
| pytest phạm vi lát (12 file, PG) | 232 passed (sau review: 205/205 phạm vi + 298 lan toả) |
| Full backend `pytest services -n 4` | 98 failed / 1761 errors — gần hết nhiễu kết nối PG (TD-0511); so tuần tự từng file × 2 lần với HEAD ⇒ **20 đỏ do nhánh** → đã đóng (`v3-stage2-regressions-done.md`, 20/20 xanh) |
| ui-v2 `npm run check:fe` | PASS · vitest 33 đỏ = đúng 6 file đỏ sẵn trên HEAD (TD-0471), không tăng |
| bff `npm run check` | 114 passed |
| cowork-tauri / edge-gateway `cargo test` | 251 / 72 passed (fmt + clippy sạch) |
| cowork-extension vitest | 89 passed |
| `lint-guardrails.sh` toàn repo | PASSED WITH WARNINGS (0 BLOCKED) |
| E2E API `teach_byot_e2e.py` | **25/25, exit 0** |
| Golden 2 `golden2-leave.sh` | **50/50, exit 0** |
| Playwright `parity` · `teach` O-3/O-7 | 20/20 · 10/10 |
| Device E2E 1 · E2E 2 (headed) | 37/37 · 17/17 |
| Playwright `teach` O-1 | 10/11 — bước kích hoạt đỏ (G-5) |

## 6. CHƯA ĐẠT — G-5 (cần B quyết) và phần chưa verify

### G-5 · Kích hoạt sau "sửa bằng lời" chỉ đạt 1/3 — gốc tất định, không phải "model kém"

Đo (lane Playwright `teach`, model thật qua ingress, 3 lượt O-1 đầy đủ sau mọi bản sửa ở §2b):

| Lượt | Phiên | Kết quả bước cuối |
|---|---|---|
| 1 | (run 8) | ✅ kích hoạt `wf_002cbaf9fd44`, có ở "Chạy quy trình" (trang chi tiết 500 → G-8, đã sửa) |
| 2 | `ts_0de105de5edf` | ❌ 422 `NEEDS_REFINEMENT step:op_1_detect` — tool sửa của chat trả lỗi, chat báo "chưa thực hiện được" |
| 3 | `ts_f19811400b29` | ❌ y hệt lượt 2 |

Gốc (tầng Context/Validation, file:dòng): `services/runtime/ai/_synth_params.py::synthesize_op_params`
nhánh `detect` LUÔN trả khung `{"predicate": "expr: True"}` — kể cả khi phân tích đã nói điều kiện
(`business_rules`: "chênh lệch > 1.000 VNĐ") và header thật đã biết (AD-5). Thêm: hai file đặt tên cột
tiền khác nhau (`so_tien` ↔ `so_tien_ghi`) nên `grounded_reconcile_columns` trả `compare_fields=[]`
(đúng — `reconcile` chỉ so cột CÙNG tên). Kết quả: luật người dùng nói KHÔNG được composer dựng ra một
cách tất định; đường duy nhất để đóng là LLM tự viết lại op qua `edit_skill_operations` /
`apply_requirement_change` — không tất định ⇒ 1/3. Cổng kích hoạt chặn **đúng** (fail-loud, không
kích hoạt no-op), và giờ nói rõ lý do (G-10).

Đây là lần sửa thứ 2 cùng vùng (lượt fix-teach 1 → AD-5; lượt 2 → §2b) mà phép đo cuối vẫn chưa đạt
⇒ theo §13.3.6 DỪNG vá, đổi cách tiếp cận, và hỏi B trước lần 3. Ba hướng:

1. **(Đề nghị) Ground điều kiện bằng dữ liệu, tất định** — composer dựng `detect` từ luật đã có cấu
   trúc + header thật: (a) ghép cột so sánh khác tên bằng một bước `transform rename` có sẵn (hoặc
   tham số `compare_pairs` mới cho `reconcile` — đổi hợp đồng op, cần B duyệt) và (b) ngưỡng lấy từ
   một trường số có cấu trúc trong `business_rules` (đổi schema phân tích — thêm `threshold`), KHÔNG
   parse văn xuôi. Đúng §0 bất biến 2; to hơn một bản vá (op/schema contract).
2. **Validation trong vòng lặp** — sau `build_team` (và mỗi tool sửa), trả `contract_validate` (mã +
   `where` + câu người đọc) về cho model trong CÙNG lượt để nó tự sửa; vẫn phụ thuộc model nhưng có
   phản hồi tất định. Rẻ, không đổi hợp đồng op. Có thể làm cùng (1).
3. **Chấp nhận** cổng hiện tại là đủ (fail-loud + nói lý do), coi O-1 "kích hoạt" đạt khi người dùng
   sửa thành công, và đo tỷ lệ thay vì đòi 100%.

### Chưa verify trong lượt này (nói rõ)
- O-1 phần "**báo cáo giống hệt v2** (`v2_parity_run.py`) với file CI thật" và "**dạy từ Cowork**" —
  chưa chạy; phụ thuộc G-5.
- Chặng native-messaging Chrome→bridge→Tauri: vẫn không có E2E tự động (TD-0484).
- BFF không refresh access token (TD-0436/TD-0502): lane dài >5 phút làm `describe` sau đỏ
  `Signature has expired` — chạy riêng `--grep "O-3|O-7"` thì 10/10 xanh.
