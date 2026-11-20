/**
 * Người đã quyết định một phiếu duyệt — MỘT chỗ format cho mọi bề mặt (danh sách,
 * hộp quyết định, khối việc dự kiến, kết quả ca làm). Hiện tài khoản (`decided_by`);
 * `system` / `system:*` hiện nhãn "Hệ thống".
 */
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  system: { id: "work.approval-decider.system", defaultMessage: "Hệ thống", description: "Người quyết định phiếu là hệ thống (decided_by = system / system:*); đứng sau \"Đã duyệt bởi\"" },
});

/**
 * Phiếu đã xong — không còn duyệt/từ chối được (MỘT nguồn cho danh sách, hộp quyết định,
 * khối việc dự kiến). `cancelled` = ca làm đã kết thúc trước khi có người quyết định (#2111).
 */
const SETTLED_STATUSES: ReadonlySet<string> = new Set(["approved", "rejected", "cancelled"]);
/** Phiếu có một quyết định duyệt/từ chối thật (`Đã duyệt bởi` / `Từ chối bởi`). */
const DECIDED_STATUSES: ReadonlySet<string> = new Set(["approved", "rejected"]);

export function isApprovalSettled(status: string | null | undefined): boolean {
  return SETTLED_STATUSES.has(status ?? "");
}

export function isApprovalDecided(status: string | null | undefined): boolean {
  return DECIDED_STATUSES.has(status ?? "");
}

export function deciderLabel(decidedBy: string | null | undefined): string | null {
  const account = (decidedBy ?? "").trim();
  if (!account) return null;
  if (account === "system" || account.startsWith("system:")) return t(MSG.system);
  return account;
}
