/**
 * Chữ của thẻ "Nhật ký tự duyệt" (`/admin/auto-approval-log`, spec approval-policy-admin R-10).
 * Bản EN ở `i18n/en/admin.json`.
 */
import { defineMessages, t } from "@/lib/i18n";

export const AUTO_APPROVAL_LOG_MSG = defineMessages({
  desc: { id: "admin.auto-approval-log.desc", defaultMessage: "Lịch sử đổi chế độ tự duyệt và các lần bước duyệt đã được duyệt tự động. Lọc theo quy trình, chuỗi và khoảng ngày (giờ UTC).", description: "Mô tả dưới tiêu đề thẻ Nhật ký tự duyệt" },
  tabs: { id: "admin.auto-approval-log.tabs", defaultMessage: "Loại nhật ký", description: "aria-label dải tab" },
  tabChanges: { id: "admin.auto-approval-log.tab-changes", defaultMessage: "Đổi chế độ", description: "Tab lịch sử đổi chế độ" },
  tabDecisions: { id: "admin.auto-approval-log.tab-decisions", defaultMessage: "Đã tự duyệt", description: "Tab các lần đã tự duyệt" },
  filterFlow: { id: "admin.auto-approval-log.filter-flow", defaultMessage: "Quy trình", description: "Bộ lọc quy trình" },
  filterTenant: { id: "admin.auto-approval-log.filter-tenant", defaultMessage: "Chuỗi", description: "Bộ lọc chuỗi" },
  filterFrom: { id: "admin.auto-approval-log.filter-from", defaultMessage: "Từ ngày", description: "Bộ lọc từ ngày" },
  filterTo: { id: "admin.auto-approval-log.filter-to", defaultMessage: "Đến ngày", description: "Bộ lọc đến ngày" },
  all: { id: "admin.auto-approval-log.all", defaultMessage: "Tất cả", description: "Lựa chọn không lọc" },
  loading: { id: "admin.auto-approval-log.loading", defaultMessage: "Đang tải nhật ký…", description: "Spinner tải nhật ký" },
  loadError: { id: "admin.auto-approval-log.load-error", defaultMessage: "Không tải được nhật ký tự duyệt.", description: "Lỗi tải nhật ký" },
  emptyTitle: { id: "admin.auto-approval-log.empty-title", defaultMessage: "Không có mục nào khớp bộ lọc", description: "Trạng thái rỗng" },
  more: { id: "admin.auto-approval-log.more", defaultMessage: "Xem thêm", description: "Nút tải trang kế" },
  changesCaption: { id: "admin.auto-approval-log.changes-caption", defaultMessage: "Lịch sử đổi chế độ tự duyệt", description: "Caption bảng đổi chế độ" },
  decisionsCaption: { id: "admin.auto-approval-log.decisions-caption", defaultMessage: "Các lần đã tự duyệt", description: "Caption bảng đã tự duyệt" },
  colAt: { id: "admin.auto-approval-log.col-at", defaultMessage: "Lúc", description: "Cột thời điểm" },
  colTenant: { id: "admin.auto-approval-log.col-tenant", defaultMessage: "Chuỗi", description: "Cột chuỗi" },
  colStep: { id: "admin.auto-approval-log.col-step", defaultMessage: "Quy trình · bước", description: "Cột quy trình và bước" },
  colBy: { id: "admin.auto-approval-log.col-by", defaultMessage: "Ai", description: "Cột người đổi" },
  colEvent: { id: "admin.auto-approval-log.col-event", defaultMessage: "Sự kiện", description: "Cột loại sự kiện" },
  colMode: { id: "admin.auto-approval-log.col-mode", defaultMessage: "Chế độ (cũ → mới)", description: "Cột chế độ" },
  colReason: { id: "admin.auto-approval-log.col-reason", defaultMessage: "Lý do", description: "Cột lý do" },
  colRun: { id: "admin.auto-approval-log.col-run", defaultMessage: "Lượt chạy", description: "Cột lượt chạy" },
  colOnBehalf: { id: "admin.auto-approval-log.col-on-behalf", defaultMessage: "Thay mặt", description: "Cột duyệt thay mặt ai" },
  colSource: { id: "admin.auto-approval-log.col-source", defaultMessage: "Nguồn", description: "Cột nguồn quyết định" },
  modeChange: { id: "admin.auto-approval-log.mode-change", defaultMessage: "{from} → {to}", description: "Chế độ cũ → mới" },
  eventSet: { id: "admin.auto-approval-log.event-set", defaultMessage: "Đặt chế độ", description: "Sự kiện admin đặt chế độ" },
  eventReview: { id: "admin.auto-approval-log.event-review", defaultMessage: "Chuyển cần xem lại", description: "Sự kiện bước đổi, luật cần xem lại" },
  eventAttention: { id: "admin.auto-approval-log.event-attention", defaultMessage: "Chuyển cần chú ý", description: "Sự kiện luật không dùng được lúc chạy" },
  eventRetired: { id: "admin.auto-approval-log.event-retired", defaultMessage: "Tắt luật cũ (theo người bật)", description: "Sự kiện migration tắt luật cũ" },
  sourceAuto: { id: "admin.auto-approval-log.source-auto", defaultMessage: "Luật tự duyệt", description: "Nguồn: chế độ tự duyệt" },
  sourceInherit: { id: "admin.auto-approval-log.source-inherit", defaultMessage: "Kế thừa người duyệt quy trình cha", description: "Nguồn: kế thừa từ quy trình cha" },
  sourceFallback: { id: "admin.auto-approval-log.source-fallback", defaultMessage: "Dự phòng tự duyệt", description: "Nguồn: dự phòng auto" },
  sourceLegacy: { id: "admin.auto-approval-log.source-legacy", defaultMessage: "Luật cũ", description: "Nguồn: cơ chế bật theo người trước đây" },
});

const M = AUTO_APPROVAL_LOG_MSG;
const EVENT = { set: M.eventSet, needs_review: M.eventReview, needs_attention: M.eventAttention, retired: M.eventRetired } as const;
const SOURCE = { auto: M.sourceAuto, inherit_parent: M.sourceInherit, fallback_auto: M.sourceFallback, legacy_rule: M.sourceLegacy } as const;

export function eventLabel(event: string): string {
  const desc = EVENT[event as keyof typeof EVENT];
  return desc ? t(desc) : event;
}

export function sourceLabel(source: string): string {
  const desc = SOURCE[source as keyof typeof SOURCE];
  return desc ? t(desc) : source;
}
