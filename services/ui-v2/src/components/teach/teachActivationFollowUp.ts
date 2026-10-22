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

/**
 * Mặc định NGÀY TƯƠNG ĐỐI của các tham số đề xuất trong bản nháp (`param_proposals`, mode
 * `relative`) — thứ bộ xem trước lịch giải TRƯỚC khi có quy trình (review MAP-11: "tháng
 * trước" hiện ngay ở bảng kích hoạt). Dạng `default_inputs` của server
 * (`{khoá: {relative, format}}`); khoá đầu tiên thắng. Không tự giải ngày ở FE.
 */
export function draftRelativeDefaults(draft: TeachDraft | null): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const card of draft?.team_proposal?.skills ?? []) {
    for (const param of card.config_draft?.param_proposals ?? []) {
      const relative = (param.default as { relative?: unknown } | null | undefined)?.relative;
      if (param.mode !== "relative" || typeof relative !== "string" || param.key in out) continue;
      out[param.key] = { relative, ...(param.format ? { format: param.format } : {}) };
    }
  }
  return out;
}
