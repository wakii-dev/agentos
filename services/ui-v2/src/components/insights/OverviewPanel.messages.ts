/**
 * Chuỗi dùng chung của tab "Tổng quan" theo ticket (spec insights-ticket-dashboard): nhãn nhóm trạng thái,
 * nhãn trạng thái của dòng nguồn, "Chưa cấu hình", định dạng kỳ. Chuỗi riêng của một khối nằm ở file khối đó.
 */
import { fmtDate } from "@/lib/format";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import type { DateRange, StatusGroupId } from "@/lib/insightsTicketsApi";

export const MSG = defineMessages({
  heading: { id: "misc.insights.tickets.heading", defaultMessage: "Tổng quan ticket", description: "Tiêu đề ẩn (sr-only) của tab Tổng quan" },
  loading: { id: "misc.insights.tickets.loading", defaultMessage: "Đang tải tổng quan…", description: "Spinner khi tải tab Tổng quan" },
  notConfigured: { id: "misc.insights.tickets.not-configured", defaultMessage: "Chưa cấu hình", description: "Một khối của tab Tổng quan khi phòng ban chưa khai vai cho khối đó" },
  notConfiguredHint: { id: "misc.insights.tickets.not-configured-hint", defaultMessage: "Phòng này chưa khai cách tính cho khối này.", description: "Giải thích dưới 'Chưa cấu hình'" },
  emptyPeriod: { id: "misc.insights.tickets.empty-period", defaultMessage: "Chưa có ticket nào trong kỳ này.", description: "Một khối của tab Tổng quan khi kỳ không có dữ liệu" },
  openAria: { id: "misc.insights.tickets.open-aria", defaultMessage: "{text}. Mở danh sách nguồn.", description: "aria-label của một con số bấm được; {text} = mô tả đủ nghĩa của số" },
  range: { id: "misc.insights.tickets.range", defaultMessage: "{from} – {to}", description: "Khoảng ngày của một kỳ; {from}/{to} = ngày đầu/cuối" },
  todayRange: { id: "misc.insights.tickets.today-range", defaultMessage: "Hôm nay {date} (ngày chưa hết)", description: "Kỳ 'Hôm nay'; {date} = ngày hôm nay" },
  current: { id: "misc.insights.tickets.period-current", defaultMessage: "Kỳ này", description: "Nhãn kỳ đang xem" },
  previous: { id: "misc.insights.tickets.period-previous", defaultMessage: "Kỳ trước", description: "Nhãn kỳ liền trước, dài bằng kỳ đang xem" },
  // Nhóm trạng thái (§Design 2) — nhóm 6 và 7 chung một đoạn xám trên thanh, tách riêng ở tooltip và ngăn.
  sAutoDone: { id: "misc.insights.tickets.status.auto-done", defaultMessage: "Trọn luồng", description: "Nhóm: quy trình kết luận thành công, chưa từng lỗi" },
  sRerunDone: { id: "misc.insights.tickets.status.rerun-done", defaultMessage: "Chạy lại thành công", description: "Nhóm: lỗi rồi chạy lại thành công" },
  sManualDone: { id: "misc.insights.tickets.status.manual-done", defaultMessage: "Xử lý tay", description: "Nhóm: lỗi rồi được người xử lý tay" },
  sSystemError: { id: "misc.insights.tickets.status.system-error", defaultMessage: "Lỗi hệ thống", description: "Nhóm: đang có lỗi do hệ thống hoặc công cụ" },
  sNeedsReview: { id: "misc.insights.tickets.status.needs-review", defaultMessage: "AI chưa chắc", description: "Nhóm: quy trình dừng vì AI chưa chắc kết quả" },
  sRunning: { id: "misc.insights.tickets.status.running", defaultMessage: "Đang chạy / chờ người", description: "Nhóm: còn lượt chạy chưa kết thúc hoặc đang chờ người" },
  sUnconcluded: { id: "misc.insights.tickets.status.unconcluded", defaultMessage: "Chưa có kết luận", description: "Nhóm: không còn lượt chạy nhưng quy trình chưa kết luận" },
  sProcessing: { id: "misc.insights.tickets.status.processing", defaultMessage: "Đang xử lý", description: "Đoạn xám của thanh trạng thái: gộp 'đang chạy / chờ người' và 'chưa có kết luận'" },
  // Trạng thái của dòng nhắc / phiếu trong ngăn nguồn.
  stSucceeded: { id: "misc.insights.tickets.state.succeeded", defaultMessage: "Đã ghi nhắc", description: "Dòng nhắc: ghi nhắc thành công" },
  stFailed: { id: "misc.insights.tickets.state.failed", defaultMessage: "Ghi nhắc lỗi", description: "Dòng nhắc: lần ghi nhắc bị lỗi" },
  stApproved: { id: "misc.insights.tickets.state.approved", defaultMessage: "Đã duyệt", description: "Dòng phiếu: đã duyệt" },
  stRejected: { id: "misc.insights.tickets.state.rejected", defaultMessage: "Đã từ chối", description: "Dòng phiếu: đã từ chối" },
});

const STATUS_LABELS: Record<StatusGroupId, MessageDescriptor> = {
  auto_done: MSG.sAutoDone,
  rerun_done: MSG.sRerunDone,
  manual_done: MSG.sManualDone,
  system_error: MSG.sSystemError,
  needs_review: MSG.sNeedsReview,
  running: MSG.sRunning,
  unconcluded: MSG.sUnconcluded,
};

const STATE_LABELS: Record<string, MessageDescriptor> = {
  ...STATUS_LABELS,
  succeeded: MSG.stSucceeded,
  failed: MSG.stFailed,
  approved: MSG.stApproved,
  rejected: MSG.stRejected,
};

export function statusLabel(id: StatusGroupId): string {
  return t(STATUS_LABELS[id]);
}

/** Nhãn của `state` một dòng nguồn; mã lạ ⇒ in nguyên mã, rỗng ⇒ "—". */
export function stateLabel(state: string | null | undefined): string {
  if (!state) return "—";
  const msg = STATE_LABELS[state];
  return msg ? t(msg) : state;
}

/** Khoảng ngày của một kỳ theo ngôn ngữ đang chọn; kỳ "Hôm nay" ghi rõ là ngày chưa hết (R-2). */
export function rangeLabel(range: DateRange, today = false): string {
  if (today) return t(MSG.todayRange, { date: fmtDate(range.to) });
  if (range.from === range.to) return fmtDate(range.from);
  return t(MSG.range, { from: fmtDate(range.from), to: fmtDate(range.to) });
}

export const openAria = (text: string): string => t(MSG.openAria, { text });
