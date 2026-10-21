/**
 * Bảng "Kích hoạt" cần biết bản nháp có bước gửi tin (notify) không — để chỉ hiện mục
 * "Gửi tóm tắt qua FPT Chat" khi có chỗ gửi (spec `teach-recorded-workflow-e2e` R-15).
 *
 * Lịch sử: file này từng chứa `persistAfterActivation` — client PUT danh sách tham số và
 * người nhận thêm NGAY SAU khi kích hoạt. Nay hai thứ đó bền TRƯỚC kích hoạt trong
 * `form_draft` (INV-1, `teachFormDraft` + `useTeachFormDraft`) và CỬA KÍCH HOẠT của server
 * lưu chúng (một cửa; thiếu danh sách cho bước lặp ⇒ 422 nêu tên bước, quy trình về bản
 * nháp). Client không còn đường lưu thứ hai sau kích hoạt.
 */
import type { TeachDraft } from "@/lib/teachApi";

/** Id các bước notify trong bản nháp (thẻ kỹ năng `notify`). */
export function draftNotifyStepIds(draft: TeachDraft | null): string[] {
  return (draft?.team_proposal?.skills ?? [])
    .filter((card) => card.skill_type === "notify")
    .map((card) => card.id);
}
