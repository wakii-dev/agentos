/**
 * Chuỗi dùng chung của tab "Tổng quan" theo ticket (spec insights-ticket-dashboard): nhãn nhóm trạng thái,
 * nhãn trạng thái của dòng nguồn, "Chưa cấu hình", định dạng kỳ. Chuỗi riêng của một khối nằm ở file khối đó.
 */
import { fmtDate, intlLocale } from "@/lib/format";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import { UNKNOWN_MOVE_STATUS, type DateRange, type ReasonId, type StatusGroupId } from "@/lib/insightsTicketsApi";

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
  // Lý do "Chưa có kết luận" (§Design 9c): cộng lại bằng số của nhóm.
  rAsking: { id: "misc.insights.tickets.reason.asking-requester", defaultMessage: "Đang hỏi lại người yêu cầu", description: "Lý do chưa có kết luận: lượt gần nhất của quy trình kết luận chỉ hỏi lại người yêu cầu" },
  rNoHandoff: { id: "misc.insights.tickets.reason.no-handoff", defaultMessage: "Chưa chuyển sang quy trình xử lý", description: "Lý do chưa có kết luận: ticket chưa được bàn giao sang quy trình xử lý" },
  rNoConclusion: { id: "misc.insights.tickets.reason.no-conclusion-run", defaultMessage: "Chưa tới bước phản hồi kết quả", description: "Lý do chưa có kết luận: quy trình xử lý đã chạy nhưng chưa tới bước kết luận" },
  rOther: { id: "misc.insights.tickets.reason.other", defaultMessage: "Khác", description: "Lý do chưa có kết luận: các ticket còn lại" },
  // Nhãn dùng chung của cột / khối đợt 3.
  jiraUnread: { id: "misc.insights.tickets.jira-unread", defaultMessage: "Không đọc được", description: "Trạng thái Jira của ticket mà Jira không trả được lúc đọc" },
  noMonitor: { id: "misc.insights.tickets.no-monitor", defaultMessage: "Chưa gắn", description: "Ticket chưa có Monitor (người phụ trách)" },
  unknownStatus: { id: "misc.insights.tickets.unknown-status", defaultMessage: "Không rõ trạng thái", description: "Trạng thái đích của lần chuyển mà không tra ra được tên" },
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

const REASON_LABELS: Record<ReasonId, MessageDescriptor> = {
  asking_requester: MSG.rAsking,
  no_handoff: MSG.rNoHandoff,
  no_conclusion_run: MSG.rNoConclusion,
  other: MSG.rOther,
};

/** Nhãn lý do "Chưa có kết luận"; mã lạ ⇒ in nguyên mã. */
export function reasonLabel(id: string): string {
  const msg = REASON_LABELS[id as ReasonId];
  return msg ? t(msg) : id;
}

/** Tên trạng thái Jira mà Nhân viên số chuyển tới; `unknown` (không tra ra tên) ⇒ "Không rõ trạng thái". */
export function moveStatusLabel(status: string | null | undefined): string {
  if (!status) return "—";
  return status === UNKNOWN_MOVE_STATUS ? t(MSG.unknownStatus) : status;
}

/** Giờ:phút (24 giờ) của một thời điểm ISO theo ngôn ngữ đang chọn; không đọc được ⇒ "". */
export function fmtClock(iso: string | null | undefined): string {
  const d = iso ? new Date(iso) : null;
  return d && !Number.isNaN(d.getTime()) ? d.toLocaleTimeString(intlLocale(), { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }) : "";
}

/** Giây → `giờ:phút` (giờ có thể quá 24, phút làm tròn); không có số ⇒ "—". Cùng cách ghi với cột thời gian của tệp Excel. */
export function fmtHm(seconds: number | null | undefined): string {
  if (seconds == null || Number.isNaN(seconds)) return "—";
  const minutes = Math.round(Math.max(0, seconds) / 60);
  return `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}`;
}
