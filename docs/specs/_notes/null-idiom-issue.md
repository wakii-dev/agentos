# Issue — idiom kiểm-tra-null trong biểu thức derive (ngoài scope date-format)

> Ghi chú issue + đề xuất fix. **KHÔNG** liên quan và **KHÔNG** đụng tới spec
> `derive-date-format.html` (đã xong). Đây là một lớp bệnh riêng, cần spec riêng
> khi được duyệt.
>
> Trạng thái: **chưa fix** · Phát hiện: E2E session `ts_33a848ce101a` (2026-08-10).

---

## 1. Issue là gì

Biểu thức tự do của op `derive` (các bước KPI) do LLM sinh ra dùng cách viết kiểm
tra null kiểu pandas:

```python
__import__('pandas').isnull(col['Requested time'])
```

Expression sandbox **cấm `__import__`** (dunder), nên op fail ngay:

```
ExprSecurityError: private/dunder name not allowed: '__import__'
```

Hệ quả: bước KPI không chạy được → workflow đứng ở bước đó.

### Đây KHÔNG phải bug datetime
- Nó là **idiom kiểm-tra-null của pandas**, chỉ tình cờ lộ ra ở team này vì KPI có
  nhánh "nếu cột thời gian trống → Không xác định".
- Spec `derive-date-format` (đã xong) chỉ dịch **idiom datetime** (`.hour`,
  `.total_seconds()`, `.replace`, `.normalize`, `+Timedelta`). `isnull`/`notnull`
  không thuộc tập đó → không được xử → `__import__` còn nguyên → bị chặn.
- **Cùng gốc** "LLM với tay dùng `__import__('pandas').<gì đó>`" nhưng **khác lớp** →
  giữ scope date-format sạch, tách riêng.

### Bằng chứng
- Session `ts_33a848ce101a`: sau khi deploy fix date-format, **step 0–3 PASS**
  (idiom datetime đã tự dịch sang `dt_*`), còn **step 4–5 (KPI1/KPI2) FAIL** với
  `__import__ not allowed`.
- Biểu thức KPI (rút gọn): `'Không xác định' if __import__('pandas').isnull(col['Requested time']) or ... else (...)`.

---

## 2. Cách đề xuất fix

### 2.1 Fix tối thiểu, đúng scope null (khuyến nghị làm trước)
Thêm **vocabulary null-check an toàn** vào engine + dịch các biến thể idiom về nó,
cùng cơ chế build-rewrite đã có (deterministic, semantics-preserving, fail-loud phần dư):

- Thêm hàm thuần vào `expr_engine.SAFE_FUNCTIONS`:
  - `is_null(x)`  → `x is None`
  - `not_null(x)` → `x is not None`
- Dịch ở build (mở rộng `expr_datetime_rewrite` hoặc module null riêng):
  - `__import__('pandas').isnull(X)` / `pd.isnull(X)` / `pandas.isnull(X)` → `is_null(X)`
  - `*.notnull(X)` → `not_null(X)`

**An toàn ngữ nghĩa:** engine đã bind `null = None`, và `_cell` đã đổi `NaN`/`NaT` →
`None` trước khi vào biểu thức, nên `is_null(X)` bắt đúng mọi ô rỗng như `pd.isnull`.

**Nguyên tắc giữ:** bảng ánh xạ cố định (không per-case), chỉ map idiom đang chặn thực
tế (`isnull`/`notnull`), **không** map preemptive (`.fillna`, `.map`…). Idiom chưa map
→ để fail-loud.

### 2.2 Hạn chế của 2.1 (phải biết trước khi chọn)
Cách 2.1 vẫn là **per-idiom** — mỗi idiom pandas mới xuất hiện (`.fillna`, `.map`,
`.str.contains`…) lại phải thêm một dòng ánh xạ ⇒ **whack-a-mole**. Nó xử được `isnull`
nhưng không giải quyết gốc "LLM viết idiom pandas tùy ý".

### 2.3 Hướng generic thật (đầu tư lớn hơn — tách spec, tùy chọn)
Nếu về sau idiom pandas lạ cứ xuất hiện, mới cân nhắc hướng scale-được (không
whack-a-mole), gồm 3 lớp — **cộng thêm** vào cái đã có, KHÔNG thay thế:

1. **Vocabulary an toàn ĐÓNG + grounding (Context):** một danh mục hàm an toàn đóng
   (`dt_*`, `is_null`/`not_null`, `num`, `cell_text`, `regex_*`, toán tử). Dạy LLM chỉ
   dùng danh mục này, CẤM attribute-access/`__import__`/method pandas; hiện danh mục làm
   help cạnh ô công thức cho user.
2. **Fail-loud có hướng dẫn (Validation) — cái generic nhất:** một validator DUY NHẤT
   nhận diện *lớp* "idiom bị cấm" (attribute access / `__import__` trên biểu thức) và
   trả message hành động chỉ về vocabulary (vd "dùng `is_null(...)` thay `pandas.isnull`,
   `dt_hour(...)` thay `.hour`") — không cần biết trước từng idiom, scale vô hạn.
3. **Rewrite chỉ là tiện ích** cho số ít idiom phổ biến + tương thích ngược, KHÔNG nuôi
   thành bảng-mọi-idiom.

> Lưu ý harness-first: grounding KHÔNG phải "trông cậy LLM đúng" — lưới đảm bảo vẫn là
> sandbox (chặn) + validator fail-loud (degrade-to-resolvable). Grounding chỉ giảm tần suất.

---

## 3. Đề xuất scope

- **Trước mắt:** mở spec nhỏ `derive-null-idioms` làm theo **2.1** — đủ để KPI chạy,
  chi phí thấp, đúng tinh thần generic-tier cho lớp null.
- **Sau (tùy chọn):** nếu idiom pandas lạ tái diễn nhiều → nâng lên spec
  `safe-expression-vocabulary` theo **2.3**. Bug `isnull` này là test case đầu tiên
  validate hướng đó.
- **Ranh giới:** cả hai đều **KHÔNG** sửa spec `derive-date-format` đã xong.

---

## 4. Điểm chạm code (tham khảo — chưa sửa)

- `services/runtime/specs/expr_engine.py` — thêm `is_null`/`not_null` vào `SAFE_FUNCTIONS`.
- `services/runtime/specs/expr_datetime_rewrite.py` (hoặc module null riêng) — thêm ánh
  xạ `*.isnull/notnull` → `is_null/not_null`; wire vào build cùng chỗ rewrite datetime.
- Test riêng cho null-idiom (không trộn với `test_derive_date_format.py`).
