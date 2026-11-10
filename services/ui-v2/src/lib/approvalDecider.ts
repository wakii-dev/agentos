/**
 * Tên người đã quyết định một phiếu duyệt — MỘT chỗ format cho mọi bề mặt (danh sách,
 * hộp quyết định, kết quả ca làm). Thứ tự: tên hiển thị chốt lúc ký (`decided_by_name`,
 * `approval_decider.decider_name`) → tài khoản (`decided_by`) → nhãn hệ thống cho `system*`.
 */
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  system: { id: "work.approval-decider.system", defaultMessage: "Hệ thống tự duyệt", description: "Người quyết định phiếu là hệ thống (decided_by = system / system:*)" },
});

export function deciderLabel(
  decidedBy: string | null | undefined,
  decidedByName?: string | null,
): string | null {
  const account = (decidedBy ?? "").trim();
  if (!account) return null;
  if (account === "system" || account.startsWith("system:")) return t(MSG.system);
  return (decidedByName ?? "").trim() || account;
}
