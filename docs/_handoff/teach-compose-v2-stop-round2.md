# teach-compose-v2 — STOP sau vòng sửa 2 (luật 2 vòng của B)

> 2026-10-23 · Nhánh `feat/v3-teach-compose-golden` @ `c4d1bef8` · Draft MR !25 · Số đo: `-stage-9-k9.md`, `-k9b.md`, `-k9c.md`

## 1. Số đo (cổng: bài thi đạt mean-of-3 ≥ 0.90, min ≥ 0.87; toàn vẹn a=0, b=0, Δ ≥ −0.03)

| Đo | Golden v3 | Held-out v3 | Toàn vẹn | Lane cờ ON / OFF |
|---|---|---|---|---|
| k9 (trước sửa) | 0.000 | 0.000 | đạt hình thức (không bài nào tới thi) | 0/4 · 2/2 |
| k9b (sau vòng 1) | 0.058 | 0.139 | trượt (c) Δ −0.056 | 0/4 · 2/2 |
| k9c (sau vòng 2) | **0.290** | **0.167** | gold đạt; held-out trượt (c) Δ −0.042 | 0/4 · 2/2 |

Đã đạt và giữ được: (a) 0 thay đổi ngoài ý muốn ở kỹ năng đã khoá; (b) 0 trường không có bằng chứng tới bài thi; 0 lỗi 500; 0 lần 429 trên lượt dạy (ngân sách bài dạy hoạt động, bài dài tới 134 lượt); v1 (cờ tắt) 55/55. Cờ `teach.compose_v2` mặc định TẮT ⇒ không đổi hành vi sản phẩm.

## 2. Nhóm lỗi còn lại (k9c, đếm theo lượt chạy ngắn)

| Nhóm | Số | Tầng gốc | Vì sao thiết kế hiện tại cho phép |
|---|---|---|---|
| K4 tên cột | 19 | Validation (`validate.py:451-465`) | Cặp so sánh khác tên ở hai bên, tên sau gộp/suy cột lệch với cách người dạy gọi; cột không có danh tính ổn định giữa các bước |
| K7 + K5 độ hạt | 28 | Extract (độ hạt kỹ năng) | Model gộp tính + lọc vào một kỹ năng; kịch bản học trò tách khác — hai bên không có hợp đồng chung "một kỹ năng = một phép" |
| K12 lọc bị đảo | 11 | Extract + Validation (`compile_rules.py:269`, `validate.py:386`) | "bỏ dòng = 'Huỷ'" thành `drop_rows not(eq)`; không có gì đối chiếu chiều lọc với ví dụ hay câu người dạy |
| K16 sửa bị nuốt | integrity | Skill loop (`skill_correct.py:121-123`) | Cổng K11 chỉ nhận lời sửa có giá trị cụ thể; "không phân biệt hoa thường" bị bỏ |
| K13 đối soát chỉ có khoá | 4 | Business check (`ground_columns.py:348`) | Câu hỏi mới chặn kiểu đối soát "có mặt/vắng mặt" |
| Lane v3 | 0/4 | Lane + extract | Như trên + nguồn BI chưa thành bước máy trong IR |

**Nhận định:** mỗi vòng sửa đóng được nhóm cũ, rồi nhóm mới lộ ra; các nhóm còn lại có chung một gốc. **Bản chất của một quy tắc** (cột nào, chiều lọc, so cái gì với cái gì, một kỹ năng gồm những phép nào) vẫn do model **suy ra từ câu chữ tự do**. Ta đã bọc nhiều lớp kiểm tất định, nhưng không lớp nào biết ý định thật, nên chỉ chặn được, không sửa được. Người dạy là nguồn sự thật duy nhất về ý định, mà vòng dạy hiện tại không cho họ một cách rẻ và rõ để nói ý định đó.

## 3. Các concept thay thế (cần B chọn)

### C-1. Dạy bằng ví dụ trên bảng mẫu (programming-by-example)
- Ở mỗi kỹ năng, Tím hiện bảng mẫu. Người dạy **đánh dấu trực tiếp**: dòng nào giữ, dòng nào bỏ, giá trị đúng của cột mới ở 2–3 dòng.
- Nền tảng tổng hợp quy tắc **tất định** từ ví dụ (kiểu FlashFill: tìm điều kiện/biểu thức ngắn nhất khớp mọi ví dụ). LLM chỉ đề xuất ứng viên, ví dụ là bộ kiểm.
- Đóng K12 (chiều lọc lấy từ ví dụ), K16 (sửa = thêm ví dụ), phần lớn K4 (cột người dạy chỉ vào).
- Rủi ro: cần UI chọn ô/dòng; quy tắc khó (đối soát, gộp nhóm) vẫn cần câu chữ. Cần ADR về INV-2 (đây là đánh dấu dữ liệu, không phải editor op-chain).

### C-2. Phiếu quy tắc có cấu trúc, chat chỉ để điền phiếu
- Mỗi kỹ năng là một **phiếu ngắn** chọn từ danh sách lấy từ file mẫu: cột, phép (bằng / khác / lớn hơn / chứa…), giá trị, giữ hay bỏ.
- Tím điền sẵn từ câu nói; người dạy thấy và sửa từng ô bằng một chạm. Lời giải thích sinh từ phiếu ("Tôi hiểu: BỎ các dòng có Trạng thái = Đã huỷ").
- Đóng K12, K16, K4, K7 (một phiếu = một phép). Tất định hoàn toàn sau khi phiếu được xác nhận.
- Rủi ro: chạm INV-2 / ADR "không có surface sửa op-chain" ⇒ cần B duyệt một ADR ngoại lệ có phạm vi hẹp (phiếu theo từng kỹ năng, không phải editor chuỗi thao tác).

### C-3. Giữ hội thoại, thêm "đọc lại bắt buộc" + kiểm bằng ví dụ người dạy xác nhận
- Ít thay đổi nhất. Trước bài kiểm tra, Tím **đọc lại quy tắc bằng câu sinh tất định từ IR**, rồi hỏi người dạy xác nhận 2 dòng mẫu: "dòng 3 (Đã huỷ) sẽ BỊ BỎ — đúng không?".
- Sai thì lời sửa của người dạy được hiểu tương đối với câu đọc lại đó.
- Đóng K12, giảm K16. Không giải K4/K7 tận gốc.
- Rủi ro: thêm lượt cho mỗi kỹ năng; độ chính xác vẫn phụ thuộc model ở khâu trích.

### C-4. Ghi thao tác trên bảng tính (như ghi thao tác trình duyệt)
- Người dạy thao tác một lần trên bảng mẫu trong Portal (lọc, xoá cột, thêm cột công thức, đối chiếu 2 bảng). Nền tảng ghi lại thành IR, giống cách bước máy ghi trình duyệt.
- Không cần suy ý định từ chữ.
- Rủi ro: tốn công UI nhất; người dùng nghiệp vụ phải quen thao tác dạng bảng tính.

**Đề xuất của M:** C-3 trước (ít rủi ro, làm nhanh, đo được ngay), rồi C-1 (dạy bằng ví dụ) cho lọc và cột mới. Nếu B muốn tất định tuyệt đối thì chọn C-2, kèm một ADR hẹp cho INV-2. C-4 để dài hạn.

## 4. Trạng thái
- Code: Stage 0–8 + 2 vòng sửa đã commit và push. Chưa merge.
- Cờ mặc định TẮT.
- Lane v1 xanh; gateway `json_schema` (ADR-0092), log sự kiện lượt chạy bền, ngân sách bài dạy đều dùng được độc lập với cổng golden.
- Việc mở cần chú ý: values-local trên `ci` vẫn ghi issuer `agentos.localhost` trong khi Keycloak kind cấp `agentos.test`, nên `--helm` sẽ gây 401 (R-K9C-1). k9c chỉ patch 4 key structured-output vào ConfigMap kind (local).
- Dừng theo luật 2 vòng; chờ B chọn concept.
