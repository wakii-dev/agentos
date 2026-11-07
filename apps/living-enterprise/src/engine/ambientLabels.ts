/**
 * What background work between two colleagues says it is, by the team's department. `{n}` is filled with
 * a document number the schedule picks (src/engine/ambient.ts). Plain operational facts, nothing that
 * claims a measured result: these are the office's daily traffic in Demo Mode.
 */
import type { DepartmentId } from "@/domain/types";
import { defineMessages, type Message } from "@/i18n";

const IT = defineMessages({
  a: { vi: "Ticket #{n} đã chuyển đúng nhóm", en: "Ticket #{n} routed to its team" },
  b: { vi: "Cảnh báo #{n} đã xác nhận", en: "Alert #{n} acknowledged" },
  c: { vi: "Mã đơn #{n} đã tra log", en: "Order #{n} traced in the logs" },
});
const FINANCE = defineMessages({
  a: { vi: "Hoá đơn #{n} đã khớp đơn mua", en: "Invoice #{n} matched to its order" },
  b: { vi: "Giao dịch #{n} đã đối soát", en: "Transaction #{n} reconciled" },
});
const HR = defineMessages({
  a: { vi: "Hồ sơ #{n} đã sàng lọc", en: "CV #{n} screened" },
  b: { vi: "Yêu cầu #{n} của nhân viên đã trả lời", en: "Employee request #{n} answered" },
});
const LEGAL = defineMessages({
  a: { vi: "Hợp đồng #{n} đã rà soát", en: "Contract #{n} reviewed" },
  b: { vi: "Hồ sơ BHXH #{n} đã đối chiếu", en: "BHXH file #{n} cross-checked" },
});
const OPS = defineMessages({
  a: { vi: "Đơn #{n} đã khớp RSA và POS", en: "Order #{n} matches RSA and POS" },
  b: { vi: "Bản xuất #{n} đã chờ duyệt", en: "Export #{n} queued for approval" },
});
const FPT_SHOP = defineMessages({
  a: { vi: "Đơn #{n} đã kiểm tồn kho", en: "Order #{n} stock checked" },
  b: { vi: "Phiếu bảo hành #{n} đã ghi nhận", en: "Warranty slip #{n} recorded" },
  c: { vi: "Giá mã hàng #{n} đã đối chiếu", en: "Price of item #{n} checked" },
});
const PHARMACY = defineMessages({
  a: { vi: "Đơn thuốc #{n} đã ánh xạ mã", en: "Prescription #{n} mapped to codes" },
  b: { vi: "Lô #{n} sắp hết hạn đã báo", en: "Batch #{n} near expiry flagged" },
  c: { vi: "Tồn kho thuốc mã #{n} đã cân đối", en: "Stock of medicine #{n} balanced" },
});
const VACCINATION = defineMessages({
  a: { vi: "Lịch hẹn #{n} đã xác nhận", en: "Booking #{n} confirmed" },
  b: { vi: "Nhắc mũi tiêm #{n} đã gửi", en: "Dose reminder #{n} sent" },
  c: { vi: "Phiếu theo dõi #{n} đã phân loại", en: "Follow-up form #{n} graded" },
});
const ANY = defineMessages({
  a: { vi: "Việc #{n} đã bàn giao", en: "Task #{n} handed over" },
});

export const AMBIENT_LABELS: Record<DepartmentId, readonly Message[]> = {
  executive: Object.values(ANY),
  it_ops: Object.values(IT),
  finance: Object.values(FINANCE),
  hr: Object.values(HR),
  legal: Object.values(LEGAL),
  business_ops: Object.values(OPS),
  fpt_shop: Object.values(FPT_SHOP),
  pharmacy: Object.values(PHARMACY),
  vaccination: Object.values(VACCINATION),
};

/** A template with its number filled in both languages (the packet renders the Message as is). */
export function ambientLabel(department: DepartmentId | undefined, pick: number, n: number): Message {
  const list = AMBIENT_LABELS[department ?? "executive"] ?? AMBIENT_LABELS.executive;
  const tpl = list[pick % list.length];
  return { vi: tpl.vi.replace("{n}", String(n)), en: tpl.en.replace("{n}", String(n)) };
}
