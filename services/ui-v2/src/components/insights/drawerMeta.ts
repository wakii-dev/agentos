/**
 * Mô tả của ngăn nguồn cho một ô (spec insights-ticket-dashboard R-4, R-5): tiêu đề, cách tính bằng câu thường,
 * kỳ, con số người đọc vừa bấm (lấy từ `summary`, để so với `items.total`) và các lựa chọn chuyển trong ngăn
 * (đổi kỳ; tách hai loại "đang xử lý"). Hàm thuần — mọi số lấy từ backend, không đếm lại.
 */
import { fmtDate } from "@/lib/format";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import { pointLabel } from "@/components/insights/reminderGeometry";
import { MSG as SHARED, rangeLabel, statusLabel } from "@/components/insights/OverviewPanel.messages";
import {
  FAILED_SUFFIX, STATUS_GROUP_IDS, UNCLASSIFIED, type StatusGroupId, type TicketListTarget, type TicketSummary,
} from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  tStatusAll: { id: "misc.insights.tickets.drawer.title-status-all", defaultMessage: "Ticket tiếp nhận", description: "Tiêu đề ngăn: mọi ticket của kỳ" },
  tStatus: { id: "misc.insights.tickets.drawer.title-status", defaultMessage: "Ticket: {label}", description: "Tiêu đề ngăn: ticket của một nhóm trạng thái" },
  tProject: { id: "misc.insights.tickets.drawer.title-project", defaultMessage: "Ticket dự án {key}", description: "Tiêu đề ngăn: ticket của một dự án" },
  tType: { id: "misc.insights.tickets.drawer.title-type", defaultMessage: "Ticket loại {code}", description: "Tiêu đề ngăn: ticket của một loại yêu cầu" },
  tUnclassified: { id: "misc.insights.tickets.drawer.title-unclassified", defaultMessage: "Ticket chưa phân loại", description: "Tiêu đề ngăn: ticket chưa phân loại" },
  tReminder: { id: "misc.insights.tickets.drawer.title-reminder", defaultMessage: "Ticket được nhắc {label}", description: "Tiêu đề ngăn: ticket đã nhắc ở một mốc" },
  tReminderFailed: { id: "misc.insights.tickets.drawer.title-reminder-failed", defaultMessage: "Lần ghi nhắc lỗi {label}", description: "Tiêu đề ngăn: các lần ghi nhắc lỗi ở một mốc" },
  tAuto: { id: "misc.insights.tickets.drawer.title-auto", defaultMessage: "Phiếu tự duyệt", description: "Tiêu đề ngăn: phiếu được tự duyệt" },
  tHuman: { id: "misc.insights.tickets.drawer.title-human", defaultMessage: "Phiếu người duyệt", description: "Tiêu đề ngăn: phiếu do người quyết" },
  tApprovalAll: { id: "misc.insights.tickets.drawer.title-approval-all", defaultMessage: "Phiếu đã quyết", description: "Tiêu đề ngăn: mọi phiếu đã duyệt hoặc từ chối" },
  hAll: { id: "misc.insights.tickets.drawer.how-all", defaultMessage: "Mỗi ticket tính một lần, vào kỳ có lần đầu hệ thống thấy nó.", description: "Cách tính: mọi ticket" },
  hAutoDone: { id: "misc.insights.tickets.drawer.how-auto-done", defaultMessage: "Quy trình đã kết luận thành công và ticket chưa từng có dòng lỗi.", description: "Cách tính: trọn luồng" },
  hRerunDone: { id: "misc.insights.tickets.drawer.how-rerun-done", defaultMessage: "Dòng lỗi mới nhất đã được chạy lại và quy trình đã kết luận thành công.", description: "Cách tính: chạy lại thành công" },
  hManualDone: { id: "misc.insights.tickets.drawer.how-manual-done", defaultMessage: "Dòng lỗi mới nhất đã được người xử lý tay.", description: "Cách tính: xử lý tay" },
  hSystemError: { id: "misc.insights.tickets.drawer.how-system-error", defaultMessage: "Ticket đang có dòng lỗi mở do hệ thống hoặc công cụ.", description: "Cách tính: lỗi hệ thống" },
  hNeedsReview: { id: "misc.insights.tickets.drawer.how-needs-review", defaultMessage: "Ticket đang có dòng mở vì AI chưa chắc kết quả.", description: "Cách tính: AI chưa chắc" },
  hRunning: { id: "misc.insights.tickets.drawer.how-running", defaultMessage: "Ticket còn lượt chạy chưa kết thúc hoặc đang chờ người.", description: "Cách tính: đang chạy / chờ người" },
  hUnconcluded: { id: "misc.insights.tickets.drawer.how-unconcluded", defaultMessage: "Không còn lượt chạy nào nhưng quy trình chưa có kết luận.", description: "Cách tính: chưa có kết luận" },
  hProject: { id: "misc.insights.tickets.drawer.how-project", defaultMessage: "Ticket có mã bắt đầu bằng {key}-, tính vào kỳ có lần đầu hệ thống thấy ticket.", description: "Cách tính: theo dự án" },
  hType: { id: "misc.insights.tickets.drawer.how-type", defaultMessage: "Ticket có mã loại {code} ở lượt tiếp nhận mới nhất.", description: "Cách tính: theo loại yêu cầu" },
  hUnclassified: { id: "misc.insights.tickets.drawer.how-unclassified", defaultMessage: "Lượt tiếp nhận mới nhất của ticket không có mã loại.", description: "Cách tính: chưa phân loại" },
  hReminder: { id: "misc.insights.tickets.drawer.how-reminder", defaultMessage: "Mỗi ticket khác nhau đã được ghi nhắc thành công ở mốc này, tính một lần.", description: "Cách tính: ticket đã nhắc" },
  hReminderFailed: { id: "misc.insights.tickets.drawer.how-reminder-failed", defaultMessage: "Các lần ghi nhắc bị lỗi ở mốc này.", description: "Cách tính: ghi nhắc lỗi" },
  hAuto: { id: "misc.insights.tickets.drawer.how-auto", defaultMessage: "Phiếu được duyệt mà người quyết là hệ thống, theo thời điểm quyết.", description: "Cách tính: tự duyệt" },
  hHuman: { id: "misc.insights.tickets.drawer.how-human", defaultMessage: "Phiếu do người duyệt hoặc từ chối, theo thời điểm quyết. Không tính phiếu đã huỷ.", description: "Cách tính: người duyệt" },
  hApprovalAll: { id: "misc.insights.tickets.drawer.how-approval-all", defaultMessage: "Mọi phiếu đã duyệt hoặc từ chối, theo thời điểm quyết. Không tính phiếu đã huỷ.", description: "Cách tính: mọi phiếu đã quyết" },
});

const STATUS_HOW: Record<StatusGroupId, MessageDescriptor> = {
  auto_done: MSG.hAutoDone,
  rerun_done: MSG.hRerunDone,
  manual_done: MSG.hManualDone,
  system_error: MSG.hSystemError,
  needs_review: MSG.hNeedsReview,
  running: MSG.hRunning,
  unconcluded: MSG.hUnconcluded,
};

export interface DrawerChoice {
  label: string;
  target: TicketListTarget;
}

export interface DrawerMeta {
  title: string;
  how: string;
  period: string;
  /** Con số trên ô vừa bấm; `null` = màn không có số đó (vd mã lạ trên URL) ⇒ không so. */
  expected: number | null;
  /** Lựa chọn chuyển trong ngăn (rỗng = không có). */
  choices: DrawerChoice[];
}

const isStatus = (v: string): v is StatusGroupId => (STATUS_GROUP_IDS as readonly string[]).includes(v);

function periodChoices(target: TicketListTarget): DrawerChoice[] {
  return (["current", "previous"] as const).map((period) => ({
    label: t(period === "current" ? SHARED.current : SHARED.previous),
    target: { ...target, period },
  }));
}

function pointFullLabel(at: string): string {
  const day = fmtDate(at.slice(0, 10));
  return at.length > 10 ? `${day} ${at.slice(11, 16)}` : day;
}

export function describeDrawer(target: TicketListTarget, s: TicketSummary): DrawerMeta {
  const { metric, value, period } = target;
  const prev = period === "previous";
  const range = rangeLabel(prev ? s.previous : s.period, !prev && s.window === "today");
  if (metric === "status") {
    const groups = s.status?.groups ?? [];
    const expected = s.status === null ? null : value === "all" ? s.status.total : groups.find((g) => g.id === value)?.count ?? null;
    const choices = value === "running" || value === "unconcluded"
      ? (["running", "unconcluded"] as const).map((id) => ({ label: statusLabel(id), target: { ...target, value: id } }))
      : [];
    if (!isStatus(value)) return { title: t(MSG.tStatusAll), how: t(MSG.hAll), period: range, expected, choices };
    return { title: t(MSG.tStatus, { label: statusLabel(value) }), how: t(STATUS_HOW[value]), period: range, expected, choices };
  }
  if (metric === "project") {
    const row = s.projects?.find((p) => p.key === value);
    return {
      title: t(MSG.tProject, { key: value }), how: t(MSG.hProject, { key: value }), period: range,
      expected: row ? (prev ? row.previous : row.count) : null, choices: periodChoices(target),
    };
  }
  if (metric === "request_type") {
    if (value === UNCLASSIFIED) {
      return {
        title: t(MSG.tUnclassified), how: t(MSG.hUnclassified), period: range,
        expected: s.request_types && !prev ? s.request_types.unclassified : null, choices: [],
      };
    }
    const row = s.request_types?.top.find((r) => r.code === value);
    return {
      title: t(MSG.tType, { code: value }), how: t(MSG.hType, { code: value }), period: range,
      expected: row ? (prev ? row.previous : row.count) : null, choices: periodChoices(target),
    };
  }
  if (metric === "reminder") {
    const failed = value.endsWith(FAILED_SUFFIX);
    const at = failed ? value.slice(0, -FAILED_SUFFIX.length) : value;
    const point = s.reminders?.points.find((p) => p.at === at);
    const short = pointLabel(at, s.reminders?.granularity ?? "day");
    return {
      title: t(failed ? MSG.tReminderFailed : MSG.tReminder, { label: short }),
      how: t(failed ? MSG.hReminderFailed : MSG.hReminder),
      period: pointFullLabel(at),
      expected: point ? (failed ? point.failed : point.tickets) : null,
      choices: [],
    };
  }
  const a = prev ? s.approvals.previous : s.approvals;
  const byValue = {
    auto: { title: MSG.tAuto, how: MSG.hAuto, n: a.auto },
    human: { title: MSG.tHuman, how: MSG.hHuman, n: a.human },
    all: { title: MSG.tApprovalAll, how: MSG.hApprovalAll, n: a.auto + a.human },
  } as const;
  const hit = byValue[value as keyof typeof byValue];
  return {
    title: t(hit?.title ?? MSG.tApprovalAll), how: t(hit?.how ?? MSG.hApprovalAll), period: range,
    expected: hit ? hit.n : null, choices: periodChoices(target),
  };
}
