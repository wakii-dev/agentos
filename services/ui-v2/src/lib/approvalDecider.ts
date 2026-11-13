/**
 * Người đã quyết định một phiếu duyệt — MỘT chỗ format cho mọi bề mặt (danh sách,
 * hộp quyết định, khối việc dự kiến, kết quả ca làm). Hiện tài khoản (`decided_by`);
 * `system` / `system:*` hiện nhãn "Hệ thống".
 */
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  system: { id: "work.approval-decider.system", defaultMessage: "Hệ thống", description: "Người quyết định phiếu là hệ thống (decided_by = system / system:*); đứng sau \"Đã duyệt bởi\"" },
});

export function deciderLabel(decidedBy: string | null | undefined): string | null {
  const account = (decidedBy ?? "").trim();
  if (!account) return null;
  if (account === "system" || account.startsWith("system:")) return t(MSG.system);
  return account;
}
