---
inclusion: always
---

# Tech-Debt Capture — Ledger-first (frt-aix-bo)

> **↑ Application của north-star `harness-first.md`** (Harness / AI Agent OS) — ghi nợ tập trung để không **rải nợ / patch nhỏ lẻ ngoài component harness**; batch fix về đúng tầng component. Áp rule dưới trong khung đó.

> **Hard rule** — Loaded mỗi session. Khi LÀM VIỆC / REVIEW / DEBUG mà phát hiện nợ kỹ thuật
> KHÔNG thuộc scope hiện tại → **KHÔNG sửa lệch scope, KHÔNG bỏ quên**: ghi vào ledger
> `docs/techdebt/TECHDEBT.md` NGAY, rồi tiếp tục việc chính. Nợ được gom lại để xử **1 lần**
> (batch) có kế hoạch, thay vì fix rải rác gây drift.
>
> **Ngăn lỗi:** nợ phát hiện lúc review/làm rồi quên → tích luỹ vô hình; hoặc sửa ngoài scope
> giữa chừng → PR phình, mất focus, khó review.

## 1. Invariant

- **Một ledger duy nhất**: `docs/techdebt/TECHDEBT.md` (append-only, markdown table). Là NGUỒN
  DUY NHẤT của nợ đang mở. Không rải nợ trong TODO code, commit message, hay đầu người.
- **Ghi ngay khi phát hiện** — trong lúc code / review MR / debug / đọc handoff. Không đợi "xong rồi ghi".
- **Không sửa nợ ngoài scope giữa chừng** — trừ khi nó là P0 (security hole / data loss / crash đang xảy ra) hoặc chính là task được giao. Còn lại → ghi ledger, để batch.
- **Xử theo batch có kế hoạch** — gom nợ liên quan, mở 1 MR/epic xử nhiều mục cùng lúc, cập nhật trạng thái trong ledger.

## 2. Khi nào PHẢI ghi một dòng nợ (trigger)

- Review MR thấy finding P2/P3 mà author/mình không fix trong MR đó.
- Đang fix A, phát hiện B hỏng/smell nhưng B ngoài scope.
- Workaround/live-patch tạm (config sửa tay chưa vào source, hardcode tạm, secret plaintext, mock).
- Deferred-by-decision: user chủ động hoãn ("để sau", "prod tính sau") → vẫn ghi (status = Deferred).
- Guardrail vi phạm nhưng chấp nhận tạm (file >500 LOC chưa tách, duplication, thiếu test).

## 3. Anti-pattern CẤM (BLOCK)

- ❌ Phát hiện nợ rồi **im lặng bỏ qua** (không ghi ledger).
- ❌ **Sửa lệch scope** để "tiện tay" giữa một task/MR khác (trừ P0).
- ❌ Ghi nợ vào chỗ **phân tán** (comment `# TODO`, Jira lẻ, chat) thay vì ledger.
- ❌ Đánh dấu `Done` mà không có evidence (MR link / commit / verify).

## 4. Format ledger (mỗi dòng)

Bảng cột: `ID | Ngày | Severity | Area | Nguồn | Mô tả | Fix đề xuất | Status`.
- **ID**: `TD-NNNN` tăng dần, không tái dùng.
- **Severity**: `P1` (cần xử sớm: security/robustness) · `P2` (smell/architecture/perf) · `P3` (polish/nice-to-have). *(P0 không vào ledger — P0 phải fix ngay.)*
- **Area**: `api` · `ui` · `infra` · `keycloak` · `worker` · `docs` · `test` …
- **Nguồn**: MR số / session / file phát hiện.
- **Status**: `Open` · `Deferred` (user hoãn) · `In-progress` · `Done (<evidence>)`.

## 5. Conformance gate (trước khi tuyên bố xong 1 task/review)

1. Mọi finding không-fix-trong-scope đã có **1 dòng trong ledger** chưa?
2. Live-patch / workaround / secret tạm đã ghi nợ (kèm cách làm dứt điểm) chưa?
3. Nếu vừa xử nợ: đã update **Status = Done + evidence** trong ledger chưa?

## 6. Canonical references

- Ledger: `docs/techdebt/TECHDEBT.md` (append-only).
- Snapshot lịch sử (không append tiếp): `docs/tech-debt-followup.html`.
- Guardrail nguồn sinh nợ hay gặp: `.kiro/steering/architecture-conformance.md`, `frontend.md`, `infrastructure.md` (mục Code Health).

## 7. Khi nghi ngờ

Không chắc một thứ có phải "nợ" hay chỉ là "chưa thích" → cứ ghi `P3 / Open`, rẻ hơn quên. Batch review sau sẽ lọc.
