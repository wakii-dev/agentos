# hr-12-bhxh-decrease-resigned v2.3 — Execution Prompt
> Plan: docs/specs/hr-12-bhxh-decrease-resigned.html (B duyệt v2.3 2026-11-02, `approve spec hr-12-bhxh-decrease-resigned`) · Stages: 1 (2 worker song song) + verify · Issue #1627

## TASK
WF-HR-12a "Giảm BHXH do nghỉ việc" (pack `hr-bhxh-decrease`) đổi sang file quy đổi mới của HR (`Mapping HR-12`):
vùng + Mã vùng tra theo **mã phường `wardCode`** (bỏ tra theo mã kho), bảng mã tỷ lệ thành dữ liệu thật, đổi tên.

## WORKING DIR
`/Users/hungnt49/Workplace/agentos/tmp/wt-1627` — nhánh `feat/1627-hr-12-bhxh-decrease-resigned` (cắt từ `origin/ci`).
Python: `/Users/hungnt49/Workplace/agentos/.venv/bin/python` (venv của checkout chính). KHÔNG có PG trên máy: test cần
`pg_store`/`pg_conn` báo "fixture not found" là bình thường (chạy trên EKS sau).

## CONTEXT
- Pack hiện ở 2.2.0 (đọc `docs/_handoff/hr-12-bhxh-decrease-resigned-v22-stage-2-done.md` để biết từng bước).
- File quy đổi thật (NGOÀI repo, KHÔNG chép dữ liệu vào repo): `/Users/hungnt49/Downloads/Mapping-HR-12-chuan.xlsx`. Chỉ đọc
  tên sheet + tiêu đề cột để làm fixture GIẢ cùng hình dạng.
- Fake engine chạy golden: `services/tests/_golden_fake_engine.py`; test pack `services/tests/test_hr_bhxh_decrease_pack.py`.

## OWNER DECISIONS (B 2026-11-02 — phải phản ánh đúng)
1. **File quy đổi `bhxh_mapping`** = 3 sheet (tiêu đề ở dòng 1):
   - `Mã Vùng BHXH`: `wardCode`, `Tên phường Insde`, `Mã Vùng BHXH`, `Tên Xã/phường/đặc khu BHXH`, `Tên Tỉnh /TP`, `Vùng BHXH`,
     `Mã tỉnh KCB`, `Mã nơi KCB`, `Tên nơi KCB`. `wardCode` là chữ 5 số giữ số 0 đầu (vd `08974`), duy nhất. `Mã Vùng BHXH` = Mã QH 8 số.
     `Vùng BHXH` = "Vùng 1".."Vùng 4" (HR chốt tên cột ổn định `Vùng BHXH`).
   - `Chức danh`: `Mã chức danh`, `Chức danh`, `Chức danh chuyển đổi` (20 dòng; như sheet "Mapping chức danh" cũ).
   - `Mapping tỉnh`: HAI bảng đặt cạnh nhau như file gốc — A `Tỉnh trên Inside` → B `Tên Tỉnh mới` (5 dòng), cột C trống,
     D `Phường trên inside` → E `Phường mapping` (13 dòng). Bảng tỉnh ngắn hơn ⇒ các dòng dưới chỉ có D–E.
2. **Cột G + AI tra theo `wardCode`** (cả FO lẫn BO): G = chức danh (theo mã, không có thì `jobName`) + `", " & Vùng BHXH`;
   AI = `Mã Vùng BHXH`. Không tra được ⇒ G không ghép vùng, AI trống, AJ có lý do
   **`Không tra được mã phường <wardCode> trong bảng vùng bảo hiểm`** (wardCode trống ⇒ `<wardCode>` = `(trống)`). Dòng vẫn ở trong file.
3. **Bảng `hr_bhxh_insurance_rate_codes`** thành dữ liệu thật (HR xác nhận): `32PT`→32, `05PT`→0.5, `5PT`→0.5;
   `provenance: "real"`, mô tả bỏ chữ SYNTHETIC, version bảng 1.1.0. AB: 32⇒`GH`, 0,5⇒`GL`, khác (hoặc mã lạ) ⇒ AB trống +
   lý do AJ **`Tỷ lệ đóng chưa xác định được`** (thay câu cũ "Tỷ lệ đóng không thuộc 32% hoặc 0,5% (…)").
4. **Tên**: workflow `name` (cả `workflows[].name` và `definition.name`) và `worker.display_name` = **`HR-12a - Giảm BHXH do nghỉ việc`**;
   bỏ "(D02-LT)" khỏi tên. Mô tả / câu tóm tắt duyệt (`s09_approval.payload.summary`) bắt đầu bằng "Giảm BHXH do nghỉ việc".
   Id kỹ thuật (`wf_hr_bhxh_decrease`, `wk_hr_bhxh_decrease`, pack id, slug spec) GIỮ NGUYÊN.
5. Pack / worker / workflow version **2.3.0**. Trigger vẫn chỉ `chat`. Input `bhxh_mapping` vẫn `provenance: synthetic`
   (đổi `real` sau khi HR lưu file thật trên CI và chạy kiểm — T-17); sửa `label`/`note` theo 3 sheet mới.

## CONSTRAINTS
- Rules: G0 (sửa ở tầng chung, không `if` riêng cho ca nào), G4 (đọc module + caller + test trước khi sửa; chỉ sửa file trong danh sách
  của mình), G5 (test ≤ 800 dòng; không `pd.read_excel` ngoài `csv_io`), P1.2 (không hardcode theo use case trong code production).
- KHÔNG commit, KHÔNG push, KHÔNG deploy. KHÔNG chép dòng dữ liệu nào của file HR thật (wardCode thật, Mã QH thật, tên phường thật)
  vào repo — fixture là GIẢ (mã `99xxx` / `MOCK`), cùng tên sheet + tên cột.
- KHÔNG đổi `tools/mcp_mock/fixtures/lc-inside-hr.json` (test `test_mcp_catalog_aegis.py` ghim nó). wardCode của mock:
  `99901`, `99902`, `99903`, `99999`, `''` (NV-MOCK-0216, BO). Fixture sheet `Mã Vùng BHXH` phải có 99901/99902/99903, KHÔNG có 99999.

## STAGE 1 (song song, không file chung)

### Worker A — pack + fixture + golden + test (+ một sửa nhỏ trong op chung)
FILES TO WRITE:
- `services/runtime/workforce_seed/packs/hr-bhxh-decrease.json`
- `services/tests/fixtures/workflow_golden/files/hr12-bhxh-mapping-synthetic.xlsx` (dựng lại bằng openpyxl, đúng 3 sheet trên;
  có ít nhất 1 wardCode lưu dạng SỐ Excel và 1 wardCode chữ có số 0 đầu để chứng minh đọc dạng chữ)
- `services/tests/fixtures/workflow_golden/wf_hr_bhxh_decrease.jsonl`, `wf_hr_bhxh_decrease_broken.jsonl`
- `services/tests/test_hr_bhxh_decrease_pack.py`, `services/tests/test_wf_readiness.py` (chỉ phần HR-12: bảng tỷ lệ giờ `real` ⇒ không còn gap bảng)
- `services/runtime/operations/_replace_by_table.py` + `services/tests/test_derive_replace_by_table.py` — CHỈ thêm: một dòng mà CẢ `from`
  lẫn `to` đều trống thì không phải cặp ⇒ bỏ qua (không lỗi); một bên trống vẫn lỗi như cũ. Cần vì sheet `Mapping tỉnh` có 2 bảng dài khác nhau.
- `services/tests/fixtures/intent_golden/factory_scenario.json` (tên mới của `wf_hr_bhxh_decrease`)
- `docs/integrations/mcp-tool-contracts.html` — CHỈ sinh lại bằng `docs/integrations/_tools/build_mcp_tool_contracts.py` sau khi sửa pack
- Handoff: `docs/_handoff/hr-12-bhxh-decrease-resigned-v23-stage-1a-done.md`

THAY ĐỔI PACK (gợi ý; đặt tên step rõ nghĩa, vd `s02m_ward_region_table`, `s03_ward_region`):
- s02m: `uploaded_table_intake@1.1.0`, sheet `Mã Vùng BHXH`, required `[wardCode, Mã Vùng BHXH, Vùng BHXH]`,
  text `[wardCode, Mã Vùng BHXH]`, unique `wardCode`.
- s02j: sheet `Chức danh` (cột như cũ).
- s02t: sheet `Mapping tỉnh`, required 4 cột `[Tỉnh trên Inside, Tên Tỉnh mới, Phường trên inside, Phường mapping]`.
- s03: `table_lookup` `wardCode` ↔ `wardCode`.
- s04: HAI phép `replace_by_table` cùng bảng `replacements`: tỉnh (`Tỉnh trên Inside`→`Tên Tỉnh mới`, `shopOrganAddress`→`noi_lam_viec`)
  rồi phường (`Phường trên inside`→`Phường mapping`, `noi_lam_viec`→`noi_lam_viec`).
- s05: `vung_bhxh = col['Vùng BHXH']`; `chuc_danh` giữ công thức.
- s06: luật `khong_tra_duoc_ma_phuong` (cột `Mã Vùng BHXH` rỗng); luật tỷ lệ đổi câu lý do (quyết định 3).
- s06b: ghi wardCode (hoặc `(trống)`) vào lý do mã phường — dùng hàm sẵn có của `expr_engine` (`text_replace`, `not_null`, …), không thêm hàm.
- s07: `ma_vung` ← `Mã Vùng BHXH`.
- Bảng tỷ lệ, tên, version, mô tả, `_comment` (thêm 1 dòng "2026-11-02 v2.3: …").

EXIT GATE (chạy trong WORKING DIR, dán kết quả vào handoff):
```
/Users/hungnt49/Workplace/agentos/.venv/bin/python -m pytest --noconftest -q -p no:cacheprovider -o addopts='' \
  services/tests/test_hr_bhxh_decrease_pack.py services/tests/test_wf_readiness.py \
  services/tests/test_derive_replace_by_table.py services/tests/test_mcp_tool_contracts_doc.py \
  services/tests/test_mcp_catalog_aegis.py services/tests/test_dwf_pack_lint.py services/tests/test_pack_sync_plan.py
/Users/hungnt49/Workplace/agentos/.venv/bin/ruff check <các file .py đã sửa>
bash scripts/secret-scan.sh <các file đã sửa>
```
Đạt = 0 failed (chỉ còn lỗi `fixture 'pg_store'/'pg_conn' not found`); golden 2 tenant strict 1.0; broken exit 1; secret-scan CLEAN.
Golden phải có: ca wardCode không có trong bảng (99999) và ca wardCode trống (0216 BO) ⇒ lý do đúng câu; ca `99PT` ⇒ AB trống + "Tỷ lệ đóng chưa xác định được"; ca 05PT ⇒ GL.

### Worker B — spec + hướng dẫn người dùng
FILES TO WRITE:
- `docs/specs/hr-12-bhxh-decrease-resigned.html`: thêm dòng Changelog 2026-11-02 v2.3 (đầu bảng); title/h1 → "WF-HR-12a — Giảm BHXH do nghỉ việc";
  Requirements thêm R-21 (tra vùng + Mã vùng theo wardCode, thay R-15 — ghi R-15 "thay bởi R-21"), R-22 (bảng tỷ lệ thật + câu lý do AB/AJ),
  R-23 (tên HR-12a); sửa R-17 (sheet tỉnh 2 bảng cạnh nhau) và R-19 (3 sheet + tên cột mới); Design thêm mục "v2.3 — thay đổi" (bảng cột/bước
  như OWNER DECISIONS) + Autonomous Decisions (tiêu đề `Vùng BHXH` đã đổi trong file chuẩn; bỏ qua dòng trống cả 2 phía của replace_by_table;
  `(trống)` khi wardCode rỗng; `bhxh_mapping` còn synthetic tới T-17); Tasks thêm T-21 (pack v2.3, Worker A) + T-22 (spec + hướng dẫn) trạng thái 🔄;
  Verification thêm dòng R-21..R-23; Open Questions: đóng OQ-1 (theo wardCode, file Mapping HR-12), OQ-2 (32PT=32; 05PT=5PT=0,5),
  OQ-15 (BO tra theo wardCode như FO), OQ-16 (sheet cũ không dùng nữa), thêm **OQ-17**: wardCode `90105` Inside trả cho một nhân viên FO
  không có trong bảng (phường của kho đó trong bảng là mã khác) — hỏi Inside mã này là gì. KHÔNG sửa Reviewer Log. KHÔNG ghi dữ liệu cá nhân.
- `docs/guide/user-guide.html` (callout `#workflow-stored-data-file`) + `docs/guide/agentops-user-guide.html` (`#s5-stored-data-file`):
  file quy đổi gồm 3 sheet mới + tên cột, tra theo mã phường, lý do lỗi mới, tên "HR-12a - Giảm BHXH do nghỉ việc"; VN và EN cân nhau.
- Handoff: `docs/_handoff/hr-12-bhxh-decrease-resigned-v23-stage-1b-done.md`

EXIT GATE:
```
/Users/hungnt49/Workplace/agentos/.venv/bin/python -c "import html.parser,sys;[html.parser.HTMLParser().feed(open(f,encoding='utf-8').read()) for f in sys.argv[1:]]" docs/specs/hr-12-bhxh-decrease-resigned.html docs/guide/user-guide.html docs/guide/agentops-user-guide.html
grep -c "R-21\|R-22\|R-23\|OQ-17\|T-21\|T-22" docs/specs/hr-12-bhxh-decrease-resigned.html
bash scripts/secret-scan.sh docs/specs/hr-12-bhxh-decrease-resigned.html docs/guide/user-guide.html docs/guide/agentops-user-guide.html
```

## ORCHESTRATOR
Kiểm exit gate bằng lệnh (không tin lời tóm tắt), chạy lại test của A, rà diff, rồi báo B. Deploy + chạy thử trên dev EKS + commit chỉ sau khi B test.
