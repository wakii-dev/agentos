# hr-12-bhxh-decrease-resigned — Stage 1a done (Agent A: T-1, T-2 engine `marker`)

> Spec: `docs/specs/hr-12-bhxh-decrease-resigned.html` R-6, R-7, §Design "Năng lực mới: chế độ marker".
> Chưa commit (theo luật stage).

## Files changed

| File | Thay đổi |
|---|---|
| `services/runtime/report_delivery/template_marker.py` | **mới** (360 LOC) — engine `fill_marker_template` |
| `services/runtime/report_delivery/xlsx_sheet_xml.py` | **mới** (290 LOC) — helper OOXML chung: đọc part bằng defusedxml, tra sheet → part, sharedStrings, neo drawing, dựng ô, giãn sqref/dimension, cắt-ghép XML |
| `services/runtime/report_delivery/renderers.py` | thêm nhánh `elif template.get("mode") == "marker"` cạnh `update_by_key` (+ docstring) |
| `services/requirements.txt` | thêm `defusedxml>=0.7.1` (kèm comment) |
| `services/tests/test_template_marker.py` | **mới** (≈440 LOC, 30 test) |

`services/tests/fixtures/template_marker/` **không tạo**: mọi fixture dựng bằng code trong test (openpyxl + PIL, sau đó chuyển chuỗi sang `sharedStrings.xml` như Excel lưu), không có file nhị phân.

## Contract / shape

```python
fill_marker_template(frame, template: bytes, *, sheet: str | None, sheet_pattern: str | None = None,
                     label: str = "workbook mẫu") -> TemplateFill   # (content, sheet, rows, warnings=())
```
- Deliverable: `{"format": "xlsx", "template": {"input": …, "sheet": …, "mode": "marker"}}`; renderer truyền `sheet`, `sheet_pattern`, `label` như chế độ `fill`. Sheet resolve bằng `resolve_configured_sheet(list_sheets(...))` (cùng quy ước), sheet → part qua `xl/workbook.xml` + rels.
- Frame đã qua `neutralize_formula_cells` ở renderer; engine vẫn gọi `cell_safety.neutralize_cell` cho từng chuỗi (dùng trực tiếp không qua renderer vẫn an toàn).
- Marker: ô có text đúng `{{name}}` (`[a-z0-9_]+`, cho phép khoảng trắng hai đầu), đọc được từ sharedStrings (kể cả rich text nhiều run), inline string, hoặc `t="str"`.
- Ghi: số → `<v>` số; date/datetime/`pd.Timestamp` → serial theo epoch 1900 hoặc 1904 (`workbookPr date1904`); bool → `t="b"`; chuỗi → `t="inlineStr"` (`xml:space="preserve"`, ký tự cấm XML → `_xHHHH_`); `None`/NaN/NaT/`""` → ô rỗng giữ style; ±inf → `ValueError`. Mọi ô ghi dùng lại `s=` của ô đánh dấu.
- Giãn `sqref` của `dataValidation`/`conditionalFormatting` (thuộc tính) và `<xm:sqref>` (x14) có chứa dòng đánh dấu; cập nhật `<dimension ref>`; `spans` của dòng bị sửa được tính lại. Công thức `<f>` để nguyên.
- Chỉ part sheet đích đổi (ghép text, không serialize lại cây XML ⇒ khai báo namespace / `mc:Ignorable` giữ nguyên). Mọi part khác chép nguyên byte, cùng thứ tự, cùng compress_type; `_assert_fidelity` kiểm lại trên bytes kết quả (danh sách part + byte từng part + sheet đích còn well-formed).

Lỗi (ValueError, tiếng Việt): `.xlsm`; vượt `TEMPLATE_MAX_BYTES`; zip-bomb (dùng lại `template_writer._zip_parts`); part trùng tên; DTD/entity (defusedxml `forbid_dtd=True`); sheet không phải worksheet transitional; 0 hoặc ≥2 dòng đánh dấu (`hiện không có dòng nào` / `hiện có 2 dòng (7, 16)`); trường trùng trong dòng; lệch trường (`ô đánh dấu không có cột dữ liệu: …; cột dữ liệu không có ô đánh dấu: …`); thiếu chỗ (`cần N dòng trống dưới dòng đánh dấu (dòng R), hiện chỉ có M — dòng X <ô có nội dung | thuộc vùng gộp ô … | có hình ảnh/biểu đồ neo vào>`); file kết quả đổi part ngoài sheet đích.

## Tests — cách chạy + output thật

PG **không** chạy (`pg_isready -h 127.0.0.1 -p 5433` → `no response`) ⇒ **pytest dưới harness PG CHƯA chạy**. Đã chạy cùng file test bỏ conftest, trong venv scratch (python3 hệ thống 3.10 + `defusedxml 0.7.1`):

```
$ <scratch>/venv/bin/python -m pytest --noconftest -q -p no:cacheprovider services/tests/test_template_marker.py
..............................                                           [100%]
30 passed in 4.50s
$ <scratch>/venv/bin/python -m ruff check template_marker.py xlsx_sheet_xml.py renderers.py test_template_marker.py
All checks passed!
```

Đỏ-khi-gỡ (mutation, mỗi lần sửa 1 chỗ rồi khôi phục): bỏ giãn sqref, bỏ neutralize, bỏ reuse style, bỏ kiểm chỗ trống, bỏ kiểm trung thực, bỏ 1904, bỏ nhánh renderer, bỏ cập nhật dimension, bỏ kiểm số dòng đánh dấu, bỏ chặn macro ⇒ mỗi mutation làm ≥1 test đỏ (1–4 test).

Test phủ: header 3 tầng gộp + dòng số cột + dòng mã giữ nguyên; marker trong sharedStrings (rich text 2 run) + sharedStrings không đổi; marker inline có khoảng trắng; kiểu giá trị (ngày/số/chữ, mã có số 0 đầu giữ chữ); style dùng lại; mọi part khác (drawing, media ảnh, chart, sheet phụ, styles…) giống từng byte; vùng XML không đụng trong sheet giữ nguyên; DV/CF giãn (DV khác không đổi); `extend_sqref` 7 case; dimension; epoch 1904; frame rỗng xoá marker giữ style; lệch trường 2 chiều; 0/2 dòng đánh dấu; chân ký sát bảng (form + list); vùng gộp bên dưới; ảnh neo trong bảng; vừa đủ / thiếu 1 dòng; `.xlsm`; DTD; kiểm trung thực bắt part bị đổi; `render_delivery` vào nhánh marker.

## Decisions (Autonomous)

1. **Không dùng lxml / không serialize lại cây XML**: lxml không có trong `requirements.txt`, còn `ElementTree` khi ghi lại sẽ đổi prefix và bỏ khai báo namespace không dùng (Excel báo lỗi với `mc:Ignorable`). Vì vậy defusedxml chỉ dùng để **đọc/kiểm**, còn khi **ghi** thì cắt-ghép text của part sheet đích. Mọi byte ngoài các dòng ghi, `<dimension>` và `sqref` của DV/CF được giữ nguyên.
2. Helper OOXML tách sang `xlsx_sheet_xml.py` (tên chung) để `template_marker.py` dưới budget 500.
3. Frame rỗng ⇒ xoá text `{{…}}` ở dòng đánh dấu (giữ style), `rows=0`, để file không bao giờ giao ra chữ `{{field}}`.
4. "Dòng trống" xét trong phạm vi cột min..max của các marker (gồm cả cột trống không có marker nằm giữa). Ô chỉ có style thì coi là trống. Neo hình chỉ chặn khi giao cả dòng lẫn cột của bảng (biểu đồ đặt bên phải bảng không chặn). `absoluteAnchor` và VML (comment) không gắn với ô nên bỏ qua.
5. Phần tử con của `<row>` ngoài `<c>` ⇒ ValueError (không đoán). Thiếu `r` ở row/c ⇒ ValueError.
6. Chuỗi ghi luôn là text, kể cả khi trông như số; int/float ghi số; Decimal ghi float.

## Open issues (cho orchestrator)

- **[P1] `capabilities.py` chưa nhận `mode: "marker"`.** `TEMPLATE_MODES = ("fill", "update_by_key")` ⇒ `normalize_deliverables` trả `mode must be one of …` cho deliverable thật. Engine và renderer đã sẵn sàng (test renderer dựng `DeliveryRequest` trực tiếp). Spec §Design "File sẽ tạo hoặc sửa" **không liệt kê** `capabilities.py` và file này không nằm trong FILES TO WRITE của tôi. Cần thêm `"marker"` vào `TEMPLATE_MODES`, bắt buộc `("input", "sheet")` cho marker, giữ `mode` trong `out`, kèm test kiểu `test_template_update.py::test_update_by_key_request_validates_its_members`. Đề xuất bổ sung vào T-1 hoặc stage 2.
- `.venv` (py3.12) và image runtime chưa có `defusedxml` ⇒ cần cài lại theo `services/requirements.txt` (rebuild image api/worker) trước E2E.
- Version defusedxml: `pip index versions defusedxml` → 0.7.1 (mới nhất). Context7 không có ⇒ **`unverified`** (ghi vào spec §Design khi đồng bộ).
- `xl/tables/*.xml` (Excel Table/ListObject) có `ref` chứa dòng đánh dấu sẽ **không** được giãn, vì R-6a yêu cầu part ngoài sheet đích giữ nguyên byte. Dữ liệu vẫn ghi đúng, chỉ table không tự mở rộng. Mẫu D02 không dùng Table. Ghi nhận, chưa xử lý.
- Spec §Tasks T-1/T-2 vẫn ⬜, tracker chưa cập nhật. Orchestrator đồng bộ sau khi chạy pytest dưới PG.
