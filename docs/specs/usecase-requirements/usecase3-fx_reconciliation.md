# Yêu cầu nghiệp vụ — Đối chiếu tỷ giá FX (Treasury vs Market)

> Tài liệu này mô phỏng một **bản yêu cầu nghiệp vụ thực tế** mà người dùng (bộ phận
> Treasury / Tài chính) sẽ tải lên màn hình `teams/new` để hệ thống AgentOps dựng nên
> một đội (team) tác tử tự động thực hiện việc đối chiếu tỷ giá cuối ngày. Nó là đầu
> vào cho hành trình tạo team end-to-end (creation journey).

## 1. Bối cảnh

Mỗi ngày trước khi chốt giá trị (mark-to-market) sổ ngoại hối, bàn Treasury phải
**đối chiếu hai nguồn tỷ giá độc lập** cho cùng một ngày giá trị (value date):

- **Nguồn A — Bảng tỷ giá Treasury** (`Treasury rate sheet`): tỷ giá nội bộ do bàn
  giao dịch tự chốt. Cột: `pair` (cặp tiền, ví dụ `USD/VND`), `base` (đồng tiền gốc),
  `quote` (đồng tiền định giá), `rate` (tỷ giá Treasury), `source` (nhãn nguồn).
- **Nguồn B — Feed tỷ giá Market/Bank** (`Market/bank feed`): tỷ giá tham chiếu từ
  thị trường/ngân hàng. Cột: `pair`, `market_rate` (tỷ giá thị trường).

Tỷ giá `rate` hiểu là "bao nhiêu đồng QUOTE cho 1 đồng BASE" (ví dụ `USD/VND = 25000`
nghĩa là 25.000 VND đổi 1 USD).

Hai nguồn hiếm khi khớp đến chữ số cuối; việc của đội tác tử là đối chiếu, định lượng
mức chênh lệch theo **điểm cơ bản (basis points — bps)**, và cảnh báo bất kỳ cặp tiền
nào lệch vượt ngưỡng dung sai của bàn.

## 2. Dữ liệu đầu vào (và các "vết bẩn" cần xử lý)

Dữ liệu thực tế xuất ra từ hệ thống thường "bẩn", đội tác tử phải làm sạch trước khi
so sánh:

1. Mỗi nguồn có **một dòng footer trống** ở cuối (dòng xuất file) → cần **bỏ dòng trống**.
2. Feed Market có **khoá cặp tiền lệch hoa/thường + thừa khoảng trắng** (ví dụ
   `" usd/vnd "` so với Treasury `"USD/VND"`) → cần **chuẩn hoá khoá** (cắt khoảng
   trắng + viết hoa) khi đối chiếu để khớp đúng cặp.
3. Một cặp tiền (`EUR/VND`) bị **gửi trùng** trong feed Market (ngân hàng gửi hai lần)
   → cần **khử trùng** còn một bản.
4. Bảng Treasury **thiếu nhãn `source`** ở một dòng → cần **điền mặc định** giá trị
   `"treasury"`.
5. Tỷ giá ở dạng chuỗi/số lẫn lộn → cần **ép kiểu về số** trước khi tính toán.

Ngoài hai nguồn trên, hệ thống còn cần một **bảng dư nợ (exposure)** — notional (triệu
đơn vị đồng tiền gốc) mà bàn đang nắm theo mỗi đồng tiền gốc — để quy đổi mức lệch
thành **tác động trọng số rủi ro**.

## 3. Thao tác / so sánh / đánh giá yêu cầu

Đội tác tử cần thực hiện tuần tự:

1. **Làm sạch** hai nguồn (bỏ footer trống, ép kiểu tỷ giá, điền nhãn nguồn thiếu).
2. **Chuẩn hoá + khử trùng** phía Market (chuẩn hoá khoá cặp tiền, bỏ bản ghi trùng).
3. **Đối chiếu (reconcile)** Treasury vs Market theo cặp tiền, dùng chuẩn hoá khoá để
   bỏ qua khác biệt hoa/thường/khoảng trắng; gắn trạng thái `match` / `mismatch`.
4. **Tính chênh lệch**: chênh lệch tuyệt đối `|market − treasury|`, quy ra **bps**
   (`|chênh lệch| / treasury × 10.000`), và cờ **vượt ngưỡng dung sai**.
5. **Tổng hợp theo đồng tiền gốc** (`base`): số cặp, mức bps lệch lớn nhất, tổng chênh
   lệch tuyệt đối.
6. **Phát hiện cảnh báo**: liệt kê các cặp tiền lệch **vượt ngưỡng dung sai** (mặc định
   **50 bps**) — đây là các cặp bàn phải điều tra trước khi chốt sổ.
7. **Gắn rủi ro theo dư nợ**: join bảng exposure theo `base`, tính **tác động trọng số**
   = `bps_lệch × notional`.
8. **Diễn giải** mỗi cặp một câu tóm tắt (trạng thái + mức bps).

## 4. Báo cáo đầu ra

Một báo cáo CSV `fx_reconciliation_report.csv` gồm các cột:

| Cột | Ý nghĩa |
| --- | --- |
| `pair` | Cặp tiền (ví dụ `USD/VND`) |
| `rate_left` | Tỷ giá Treasury |
| `rate_right` | Tỷ giá Market |
| `abs_delta` | Chênh lệch tuyệt đối |
| `delta_bps` | Mức lệch quy ra điểm cơ bản (bps) |
| `weighted_impact` | Tác động trọng số theo dư nợ |
| `status` | `OK` (khớp) / `WITHIN` (trong ngưỡng) / `BREACH` (vượt ngưỡng) |
| `summary` | Câu tóm tắt mỗi cặp |

Kèm theo: bảng **tổng hợp theo đồng tiền gốc** và danh sách **cảnh báo cặp tiền vượt
ngưỡng dung sai**.

## 5. Ràng buộc

- **Xác định (deterministic)**: ngưỡng dung sai là hằng số cố định (không lấy giá trị
  "tỷ giá trong ngày"); không dùng đồng hồ hệ thống hay số ngẫu nhiên — cùng đầu vào
  luôn cho cùng đầu ra.
- **Không PII**: mã tiền tệ theo chuẩn ISO 4217 công khai, tỷ giá là số tổng hợp tròn,
  không có dữ liệu cá nhân.
- **Chạy một-cú-nhấp (one-click)**: dữ liệu mẫu (hai nguồn + bảng exposure) đã được
  nhúng sẵn theo dạng bản ghi, nên người dùng có thể bấm "Chạy" để xem toàn bộ luồng
  mà không cần tải file lên.
