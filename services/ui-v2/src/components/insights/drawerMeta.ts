/**
 * Mô tả của ngăn nguồn cho một ô (spec insights-ticket-dashboard R-4, R-5): tiêu đề, cách tính bằng câu thường,
 * kỳ, con số người đọc vừa bấm (lấy từ `summary`, để so với `items.total`) và các lựa chọn chuyển trong ngăn
 * (đổi kỳ; tách hai loại "đang xử lý" và các lý do "Chưa có kết luận"). Hàm thuần — mọi số lấy từ backend, không đếm lại.
 */
import { fmtDate, fmtNumber } from "@/lib/format";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import { pointLabel } from "@/components/insights/reminderGeometry";
import { MSG as SHARED, moveStatusLabel, rangeLabel, reasonLabel, statusLabel } from "@/components/insights/OverviewPanel.messages";
import {
  FAILED_SUFFIX, JIRA_UNREAD, REASON_IDS, STATUS_GROUP_IDS, TIMING_TOTAL, UNCLASSIFIED, splitMonitorValue,
  type ReasonId, type StatusGroupId, type TicketListTarget, type TicketSummary,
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
  hAll: { id: "misc.insights.tickets.drawer.how-all", defaultMessage: "Mỗi ticket tính một lần, vào kỳ có ngày tạo trên Jira (không đọc được ngày tạo thì theo lần đầu hệ thống thấy ticket).", description: "Cách tính: mọi ticket" },
  hAutoDone: { id: "misc.insights.tickets.drawer.how-auto-done", defaultMessage: "Quy trình đã kết luận thành công và ticket chưa từng có dòng lỗi.", description: "Cách tính: trọn luồng" },
  hRerunDone: { id: "misc.insights.tickets.drawer.how-rerun-done", defaultMessage: "Dòng lỗi mới nhất đã được chạy lại và quy trình đã kết luận thành công.", description: "Cách tính: chạy lại thành công" },
  hManualDone: { id: "misc.insights.tickets.drawer.how-manual-done", defaultMessage: "Dòng lỗi mới nhất đã được người xử lý tay.", description: "Cách tính: xử lý tay" },
  hSystemError: { id: "misc.insights.tickets.drawer.how-system-error", defaultMessage: "Ticket đang có dòng lỗi mở do hệ thống hoặc công cụ.", description: "Cách tính: lỗi hệ thống" },
  hNeedsReview: { id: "misc.insights.tickets.drawer.how-needs-review", defaultMessage: "Ticket đang có dòng mở vì AI chưa chắc kết quả.", description: "Cách tính: AI chưa chắc" },
  hRunning: { id: "misc.insights.tickets.drawer.how-running", defaultMessage: "Ticket còn lượt chạy chưa kết thúc hoặc đang chờ người.", description: "Cách tính: đang chạy / chờ người" },
  hUnconcluded: { id: "misc.insights.tickets.drawer.how-unconcluded", defaultMessage: "Không còn lượt chạy nào nhưng quy trình chưa có kết luận.", description: "Cách tính: chưa có kết luận" },
  hProject: { id: "misc.insights.tickets.drawer.how-project", defaultMessage: "Ticket có mã bắt đầu bằng {key}-, tính vào kỳ có ngày tạo trên Jira.", description: "Cách tính: theo dự án" },
  hType: { id: "misc.insights.tickets.drawer.how-type", defaultMessage: "Ticket có mã loại {code} ở lượt tiếp nhận mới nhất.", description: "Cách tính: theo loại yêu cầu" },
  hUnclassified: { id: "misc.insights.tickets.drawer.how-unclassified", defaultMessage: "Lượt tiếp nhận mới nhất của ticket không có mã loại.", description: "Cách tính: chưa phân loại" },
  hReminder: { id: "misc.insights.tickets.drawer.how-reminder", defaultMessage: "Mỗi ticket khác nhau đã được ghi nhắc thành công ở mốc này, tính một lần.", description: "Cách tính: ticket đã nhắc" },
  hReminderFailed: { id: "misc.insights.tickets.drawer.how-reminder-failed", defaultMessage: "Các lần ghi nhắc bị lỗi ở mốc này.", description: "Cách tính: ghi nhắc lỗi" },
  hAuto: { id: "misc.insights.tickets.drawer.how-auto", defaultMessage: "Phiếu được duyệt mà người quyết là hệ thống, theo thời điểm quyết.", description: "Cách tính: tự duyệt" },
  hHuman: { id: "misc.insights.tickets.drawer.how-human", defaultMessage: "Phiếu do người duyệt hoặc từ chối, theo thời điểm quyết. Không tính phiếu đã huỷ.", description: "Cách tính: người duyệt" },
  hApprovalAll: { id: "misc.insights.tickets.drawer.how-approval-all", defaultMessage: "Mọi phiếu đã duyệt hoặc từ chối, theo thời điểm quyết. Không tính phiếu đã huỷ.", description: "Cách tính: mọi phiếu đã quyết" },
  // Danh sách đợt 3 (§Design 9): Monitor, trạng thái Jira, thời gian xử lý tự động, lý do chưa có kết luận.
  tMonitor: { id: "misc.insights.tickets.drawer.title-monitor", defaultMessage: "Ticket của Monitor {name}", description: "Tiêu đề ngăn: ticket của một Monitor" },
  tMonitorNone: { id: "misc.insights.tickets.drawer.title-monitor-none", defaultMessage: "Ticket chưa gắn Monitor", description: "Tiêu đề ngăn: ticket chưa có Monitor" },
  tMonitorState: { id: "misc.insights.tickets.drawer.title-monitor-state", defaultMessage: "Ticket của Monitor {name} · {label}", description: "Tiêu đề ngăn: ticket của một Monitor ở một nhóm Kết quả" },
  tMonitorNoneState: { id: "misc.insights.tickets.drawer.title-monitor-none-state", defaultMessage: "Ticket chưa gắn Monitor · {label}", description: "Tiêu đề ngăn: ticket chưa gắn Monitor ở một nhóm Kết quả" },
  hMonitor: { id: "misc.insights.tickets.drawer.how-monitor", defaultMessage: "Monitor ghi ở lần đọc ticket mới nhất của hệ thống; ticket tính vào kỳ có ngày tạo trên Jira.", description: "Cách tính: theo Monitor" },
  hMonitorState: { id: "misc.insights.tickets.drawer.how-monitor-state", defaultMessage: "Ticket của Monitor này có kết quả “{label}”. Monitor ghi ở lần đọc ticket mới nhất của hệ thống.", description: "Cách tính: theo Monitor và nhóm Kết quả" },
  tJira: { id: "misc.insights.tickets.drawer.title-jira", defaultMessage: "Ticket có trạng thái Jira {status}", description: "Tiêu đề ngăn: ticket ở một trạng thái trên Jira" },
  tJiraUnread: { id: "misc.insights.tickets.drawer.title-jira-unread", defaultMessage: "Ticket không đọc được trạng thái Jira", description: "Tiêu đề ngăn: ticket mà Jira không trả được trạng thái" },
  hJira: { id: "misc.insights.tickets.drawer.how-jira", defaultMessage: "Trạng thái Jira của ticket, đọc từ Jira lúc mở màn này.", description: "Cách tính: theo trạng thái Jira" },
  hJiraUnread: { id: "misc.insights.tickets.drawer.how-jira-unread", defaultMessage: "Jira không trả được trạng thái của ticket lúc đọc; hệ thống không lấy trạng thái cũ thay vào.", description: "Cách tính: không đọc được trạng thái Jira" },
  tTimingTotal: { id: "misc.insights.tickets.drawer.title-timing-total", defaultMessage: "Thời gian xử lý tự động: tổng", description: "Tiêu đề ngăn: ticket mà hệ thống đã tự chuyển trạng thái" },
  tTiming: { id: "misc.insights.tickets.drawer.title-timing", defaultMessage: "Thời gian xử lý tự động: tới {status}", description: "Tiêu đề ngăn: ticket mà hệ thống đã tự chuyển tới một trạng thái" },
  hTimingTotal: { id: "misc.insights.tickets.drawer.how-timing-total", defaultMessage: "Ticket mà hệ thống đã tự chuyển trạng thái ít nhất một lần; thời gian tính từ lần đầu hệ thống thấy ticket đến lần chuyển cuối, ghi giờ:phút.", description: "Cách tính: tổng thời gian xử lý tự động" },
  hTiming: { id: "misc.insights.tickets.drawer.how-timing", defaultMessage: "Ticket mà hệ thống đã tự chuyển tới trạng thái này; thời gian tính từ lần đầu hệ thống thấy ticket đến lần đầu chuyển tới trạng thái đó, ghi giờ:phút.", description: "Cách tính: thời gian xử lý tự động tới một trạng thái" },
  tReason: { id: "misc.insights.tickets.drawer.title-reason", defaultMessage: "Chưa có kết luận: {label}", description: "Tiêu đề ngăn: ticket chưa có kết luận vì một lý do" },
  hReasonAsking: { id: "misc.insights.tickets.drawer.how-reason-asking", defaultMessage: "Lượt gần nhất của quy trình kết luận chỉ hỏi lại người yêu cầu và giữ nguyên trạng thái.", description: "Cách tính: lý do đang hỏi lại người yêu cầu" },
  hReasonNoHandoff: { id: "misc.insights.tickets.drawer.how-reason-no-handoff", defaultMessage: "Ticket chưa có lượt bàn giao nào sang quy trình xử lý.", description: "Cách tính: lý do chưa chuyển sang quy trình xử lý" },
  hReasonNoConclusion: { id: "misc.insights.tickets.drawer.how-reason-no-conclusion", defaultMessage: "Quy trình xử lý đã chạy nhưng chưa có lượt nào của quy trình kết luận.", description: "Cách tính: lý do chưa tới bước phản hồi kết quả" },
  hReasonOther: { id: "misc.insights.tickets.drawer.how-reason-other", defaultMessage: "Các ticket chưa có kết luận còn lại, không thuộc ba lý do trên.", description: "Cách tính: lý do khác" },
});

const REASON_HOW: Record<ReasonId, MessageDescriptor> = {
  asking_requester: MSG.hReasonAsking,
  no_handoff: MSG.hReasonNoHandoff,
  no_conclusion_run: MSG.hReasonNoConclusion,
  other: MSG.hReasonOther,
};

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

/** Nút chuyển trong ngăn của nhóm "đang xử lý": hai nhóm trên thanh và các lý do của "Chưa có kết luận" (kèm số). */
function processingChoices(target: TicketListTarget, s: TicketSummary): DrawerChoice[] {
  const groups = (["running", "unconcluded"] as const).map((id) => ({
    label: statusLabel(id), target: { ...target, metric: "status" as const, value: id },
  }));
  const reasons = (s.status?.reasons ?? []).map((r) => ({
    label: `${reasonLabel(r.id)} · ${fmtNumber(r.count)}`, target: { ...target, metric: "reason" as const, value: r.id },
  }));
  return [...groups, ...reasons];
}

/**
 * Ngăn của bốn danh sách đợt 3 (§Design 9): `monitor`, `jira_status`, `timing`, `reason`. Số kỳ này lấy từ khối
 * tương ứng của `summary`; kỳ trước không có số trên màn ⇒ `expected = null` (không so).
 */
function describeEnriched(target: TicketListTarget, s: TicketSummary, range: string): DrawerMeta {
  const { metric, value, period } = target;
  const current = period === "current";
  const base = { period: range, choices: [] as DrawerChoice[] };
  if (metric === "monitor") {
    const { monitor, state } = splitMonitorValue(value);
    const row = s.monitors?.find((m) => m.monitor === monitor);
    const label = state ? statusLabel(state) : "";
    const expected = !current || !row ? null : state ? row.groups[state] ?? 0 : row.total;
    const title = monitor === null
      ? t(state ? MSG.tMonitorNoneState : MSG.tMonitorNone, { label })
      : t(state ? MSG.tMonitorState : MSG.tMonitor, { name: monitor, label });
    return { ...base, title, how: state ? t(MSG.hMonitorState, { label }) : t(MSG.hMonitor), expected };
  }
  if (metric === "jira_status") {
    const unread = value === JIRA_UNREAD;
    const expected = !current || !s.jira_status ? null : unread ? s.jira_status.unread : s.jira_status.groups.find((g) => g.status === value)?.count ?? null;
    return {
      ...base, expected,
      title: unread ? t(MSG.tJiraUnread) : t(MSG.tJira, { status: value }),
      how: t(unread ? MSG.hJiraUnread : MSG.hJira),
    };
  }
  if (metric === "timing") {
    const total = value === TIMING_TOTAL;
    const stat = !current || !s.timing ? null : total ? s.timing.total : s.timing.statuses.find((x) => x.status === value) ?? null;
    return {
      ...base, expected: stat ? stat.count : null,
      title: total ? t(MSG.tTimingTotal) : t(MSG.tTiming, { status: moveStatusLabel(value) }),
      how: t(total ? MSG.hTimingTotal : MSG.hTiming),
    };
  }
  const known = (REASON_IDS as readonly string[]).includes(value);
  return {
    title: t(MSG.tReason, { label: reasonLabel(value) }), period: range,
    how: known ? t(REASON_HOW[value as ReasonId]) : t(MSG.hUnconcluded),
    expected: current ? s.status?.reasons?.find((r) => r.id === value)?.count ?? null : null,
    choices: processingChoices(target, s),
  };
}

export function describeDrawer(target: TicketListTarget, s: TicketSummary): DrawerMeta {
  const { metric, value, period } = target;
  const prev = period === "previous";
  const range = rangeLabel(prev ? s.previous : s.period, !prev && s.window === "today");
  if (metric === "monitor" || metric === "jira_status" || metric === "timing" || metric === "reason") {
    return describeEnriched(target, s, range);
  }
  if (metric === "status") {
    const groups = s.status?.groups ?? [];
    const expected = s.status === null ? null : value === "all" ? s.status.total : groups.find((g) => g.id === value)?.count ?? null;
    const choices = value === "running" || value === "unconcluded" ? processingChoices(target, s) : [];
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
