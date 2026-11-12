# Stage 1 (bản nháp 7) — phần dùng chung T-27, 2026-11-12

Issue #2009, nhánh `feat/2009-ams-inc-08-1-aegis`. Chưa commit. Spec: `docs/specs/ams-inc-08-1-aegis.html` (AD-51, AD-52, AD-54).

## Hợp đồng cho stage sau (T-28, pack W2)

### AD-54 — luật `explode` của `transform` + skill `table_unnest@1.0.0`
- Luật: `{type: "explode", column: <cột danh sách>, carry?: [<cột>…], keep_empty?: false}` (`services/runtime/operations/_explode_rows.py`, gọi từ `transform.py`; schema `operation_kinds.schema.json` → `transformRule`).
- Thứ tự: dòng theo bảng vào, phần tử theo thứ tự trong danh sách; index đặt lại 0..n-1; mỗi dòng mới giữ nguồn gốc (lineage) của dòng gốc.
- `carry` không đặt (`None`/`""`) ⇒ mọi cột còn lại theo thứ tự bảng; `[]` ⇒ không chép cột nào. Cột carry không có / trùng `column` ⇒ lỗi.
- Phần tử là object ⇒ mỗi khoá thành một cột, KHÔNG tiền tố, theo thứ tự gặp đầu tiên; thiếu khoá ⇒ ô rỗng (`None`, cột kiểu object: số giữ nguyên, không thành float). Khoá trùng cột carry ⇒ lỗi (đổi tên trước bằng `rename`, hoặc carry nhỏ hơn). Phần tử không phải object ⇒ một cột tên `column`. Lẫn hai loại ⇒ lỗi.
- Danh sách rỗng / null ⇒ bỏ dòng; `keep_empty: true` ⇒ giữ một dòng, cột phần tử rỗng. Ô không phải danh sách (chữ, số, object) ⇒ lỗi nêu số dòng. Mảng numpy (đọc lại từ Parquet) được nhận.
- Mọi danh sách rỗng ⇒ bảng 0 dòng có cột carry + cột `column` (chưa biết khoá) — bước sau đọc cột khoá sẽ dừng có tên cột. Pack cần tính đến (vd đơn không có thanh toán).
- Giới hạn `MAX_EXPLODE_ROWS = 200_000` dòng ra ⇒ quá thì lỗi.
- Skill: `table_unnest@1.0.0` (library-table **1.21.0**), L0, `skill_type: transform`, không library key. Tham số usage: `column` (bắt buộc, string), `carry` (array, tuỳ chọn), `keep_empty` (boolean, mặc định false). Input bảng `rows` (source skill); output `rows_unnested`. Ca hợp đồng: `packs/trials/library-table.json`.

### AD-52 — `regex_findall(text, pattern)`
- Thân ở `specs/expr_text.py::_regex_findall`; đăng ký qua `specs/expr_rows.py` (`ROW_FUNCTIONS`/`ROW_CALL_SHAPES`/`ROW_VOCAB`, cùng tiền lệ #1845 `pick_stable`), engine trải `**ROW_*` nên vẫn là một danh sách kiểm. Lý do không sửa `expr_engine.py`: file đang đúng trần ratchet 1010 dòng.
- Trả các đoạn khớp NGUYÊN (group 0, nhóm bắt không đổi kết quả), KHÁC NHAU, theo thứ tự xuất hiện. Text null/NaN/"" ⇒ `[]`; số đọc như ô (`12.0` → `"12"`); list/dict ⇒ `ExprSyntaxError`.
- Giới hạn như `regex_extract` (mẫu ≤ 200 ký tự, chữ ≤ 10 000) nhưng vượt là LỖI, không trả rỗng: mẫu sai/rỗng/quá dài ⇒ `ExprSyntaxError`; chữ > 10 000 hoặc > 100 đoạn khớp khác nhau ⇒ `ExprLimitError`.
- Lưu ý cho pack: mô tả ticket dài > 10 000 ký tự sẽ làm bước lỗi (có tên lỗi), không đoán. Nếu cần, pack cắt có chủ ý.

### AD-51 — kiểu ô chat "danh sách theo mẫu" (`intent/slots.py`)
- `KIND_PATTERN_LIST = "pattern_list"`: input `type: array` có `items.pattern` (cả `spec_from_input` và `spec_from_property`). Array không có mẫu vẫn `KIND_NONE`; array có `values`/`enum` vẫn `KIND_ENUM` như cũ.
- Đọc từ lượt nói: mọi token/chuỗi trong ngoặc `re.fullmatch` mẫu phần tử, khác nhau, giữ thứ tự ⇒ `params[name] = [..]` (JSON array), nguồn `text`. Không bao giờ mơ hồ vì số lượng. Không có mã ⇒ không điền.
- **order_code (một giá trị) + order_codes (danh sách) cùng mẫu:** danh sách lấy MỌI mã; giá trị danh sách đọc được bị bỏ khỏi cách đọc của ô một giá trị ⇒ `order_code` để trống, không mơ hồ (1 mã hay 2 mã đều vậy). Đúng AD-50/AD-60: chat điền `order_codes`, W1-01 chuyển giao `order_code`.
- Caller (form) gửi danh sách: list giữ nguyên; chữ tách theo dấu phẩy/chấm phẩy/khoảng trắng, bỏ trống + trùng. Rỗng ⇒ không có giá trị (hỏi nếu bắt buộc), không đọc lại từ câu. Danh sách do caller gửi vẫn "giữ" các mã cùng mẫu trong câu ⇒ ô một giá trị không mơ hồ.
- Hai ô danh sách cùng đọc một giá trị ⇒ cả hai mơ hồ (hỏi).
- Không đi qua bước mô hình (IR-7) và không đọc từ link (slot_derive): chỉ tất định.
- Kiểm phần tử: `chat_card_form.value_problems` (từng phần tử theo mẫu; nêu phần tử sai hoặc `x-agentos-pattern-reason`) và cửa chuyển giao `triggers/targets.check_declared_inputs` (phần tử không phải chữ hoặc sai mẫu ⇒ `SpawnRefused` `HandoffInputInvalid`).

## File đã đổi
`services/runtime/operations/_explode_rows.py` (mới) · `operations/transform.py` · `specs/schemas/operation_kinds.schema.json` · `workforce_seed/packs/library-table.json` (1.20.0 → 1.21.0) · `workforce_seed/packs/trials/library-table.json` · `specs/expr_text.py` · `specs/expr_rows.py` · `intent/slots.py` · `ai/chat_card_form.py` · `triggers/targets.py` · test mới `services/tests/test_transform_explode.py` (20), `test_expr_regex_findall.py` (13), `test_slots_pattern_list.py` (12).

## Số đo (đã chạy, offline `--noconftest`)
- 3 file test mới: 45 passed. Đỏ khi revert (worktree HEAD + từng file trả về HEAD): slots.py 7 đỏ · chat_card_form.py 1 · targets.py 2 · expr_rows.py 2 · schema 2 · library-table.json 1 · transform.py 18; không có code mới: explode lỗi import, findall 13 đỏ, slots 9 đỏ.
- Test có sẵn chạy được không PG (r3_slots, slot_options, slot_model, chat_cards_schema, transform_sort, transform_run_date_select, expr_engine, expr_rows, vocabulary_parity, pick_stable, safe_expression_vocabulary, op_normalize, handoff_required_nonempty, run_declared_numbers, conditions_vectorised_parity, library_contract_trial…): 7 đỏ — đúng 7 test đỏ y hệt trên worktree sạch tại HEAD (test_s1d_handoff_contract ×4, test_handoff_only_inputs ×2, library_contract_trial `mcp_confluence_confluence_find_user@1.0.0`) ⇒ có sẵn, nhánh không thêm đỏ. 8 error = test cần PG fixture (chạy `--noconftest`).
- `ruff check` sạch; `scripts/lint-guardrails.sh` (toàn repo) PASSED, không cảnh báo nào ở file đã đổi; `scripts/pack_lint.py library-table.json` 0 finding; `scripts/check_pack_versions.py --base HEAD` exit 0.

## G3
Không thêm thư viện. pandas trong `.venv` = 2.3.3 (pin `pandas>=2.2,<3` ở `services/requirements.txt`). Không dùng `DataFrame.explode` (cần trải khoá object, fail-loud ô không phải danh sách, giữ lineage) — chỉ `.loc` theo nhãn lặp + `Series(dtype=object)`; Context7 không tra. Regex: `re` stdlib.

## Còn lại / ghi nhận
- Thẻ xác nhận chat (`chat_cards.confirm_from_plan`) hiện giá trị danh sách bằng `str(list)` ("['A', 'B']") — đọc được nhưng xấu; ngoài file của stage này (P3).
- Cửa `POST /runs` / `typed_run_inputs` không kiểm `pattern` (cả ô chữ lẫn phần tử danh sách) — có sẵn từ trước, chỉ cửa chuyển giao + form chat kiểm.

## Chưa kiểm
- Chưa kiểm: pytest đầy đủ trên EKS (`scripts/test-eks.sh`), các test cần PG (gateway slots, slot_derive gateway) — tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước commit/MR.
- Chưa kiểm: lượt chat thật qua ingress, pack sync + trial trên DB (library-table 1.21.0) — tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước commit/MR.
