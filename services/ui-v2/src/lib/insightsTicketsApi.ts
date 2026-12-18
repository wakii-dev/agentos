/**
 * Typed client của tab "Tổng quan" theo ticket (spec insights-ticket-dashboard §Design 4).
 *
 * Route core đăng ký TRẦN (ingress strip `/api`), quyền `insights.view_domain`, mọi số theo phòng ban
 * (`department` = slug của gói phòng ban, vd `ams`). `summary`, `items` và `export` cùng ra từ MỘT hàm dòng
 * gốc ở backend nên số trên ô = `items.total` = số dòng Excel (R-5); FE không tính lại số nào.
 * Tệp tải qua `call()` (trả `Blob`) rồi `saveExportFile` — đường tải duy nhất (`lib/fileDownload.ts`).
 */
import { call, qs } from "@/lib/http";

/** Kỳ của tab Tổng quan; `today` chỉ có ở tab này (§Design 7). */
export const TICKET_WINDOWS = ["today", "7", "30", "90"] as const;
export type TicketWindow = (typeof TICKET_WINDOWS)[number];

/** Thứ tự nhóm trạng thái — backend luôn trả đủ 7 mã, đúng thứ tự này (§Design 2). */
export const STATUS_GROUP_IDS = [
  "auto_done", "rerun_done", "manual_done", "system_error", "needs_review", "running", "unconcluded",
] as const;
export type StatusGroupId = (typeof STATUS_GROUP_IDS)[number];

export const TICKET_METRICS = [
  "status", "project", "request_type", "reminder", "approval", "monitor", "jira_status", "timing", "reason",
] as const;
export type TicketMetric = (typeof TICKET_METRICS)[number];
export type TicketPeriod = "current" | "previous";

/**
 * Danh sách mà MỖI dòng là một ticket (có ngày tạo, Monitor, trạng thái Jira…). Hai danh sách còn lại là dòng nhắc
 * và dòng phiếu duyệt — các trường ticket của chúng luôn rỗng, nên ngăn nguồn không dựng cột đó cho chúng.
 */
export const TICKET_ROW_METRICS: readonly TicketMetric[] = [
  "status", "project", "request_type", "monitor", "jira_status", "timing", "reason",
];

/** `value` của `request_type` cho ticket chưa phân loại. */
export const UNCLASSIFIED = "__none__";
/** Hậu tố `value` của `reminder` cho các lần ghi nhắc lỗi: `"<at>|failed"`. */
export const FAILED_SUFFIX = "|failed";
/** `value` của `monitor` cho ticket chưa gắn Monitor. */
export const NO_MONITOR = "__none__";
/** Ngăn giữa tên Monitor và nhóm "Kết quả" trong `value` của `monitor`: `"<tên>|<nhóm>"`. */
export const MONITOR_STATE_SEP = "|";
/** `value` của `jira_status` cho các ticket mà Jira không trả được trạng thái. */
export const JIRA_UNREAD = "__unread__";
/** `value` của `timing` cho "tổng" (ticket mà hệ thống đã chuyển trạng thái); giá trị khác = tên trạng thái. */
export const TIMING_TOTAL = "total";
/** Tên trạng thái đích mà backend ghi khi không tra ra được tên (`insights_tickets_timing.UNKNOWN`). */
export const UNKNOWN_MOVE_STATUS = "unknown";

/** Lý do một ticket "Chưa có kết luận" (§Design 9c), đúng thứ tự backend trả; cộng lại bằng số của nhóm. */
export const REASON_IDS = ["asking_requester", "no_handoff", "no_conclusion_run", "other"] as const;
export type ReasonId = (typeof REASON_IDS)[number];

export interface InsightsDepartment {
  id: string;
  name: string;
  /** `false` = gói phòng ban chưa khai khối `insights` (hoặc chưa có gói) ⇒ "Phòng này chưa có dashboard". */
  configured: boolean;
}

/** `GET /insights/departments`: các phòng người gọi được xem + có được chọn phòng hay không. */
export interface InsightsDepartments {
  /**
   * `true` = người xem được chọn phòng (platform admin — kể cả khi mới có một phòng khai dashboard — hoặc lead
   * nhiều phòng) ⇒ hiện ô chọn phòng. Do backend quyết; FE không suy từ số phòng hay tên vai (R-12).
   */
  can_pick: boolean;
  /**
   * `true` chỉ cho admin nền tảng (spec platform-overview-dashboard R-1) ⇒ ô chọn phòng có thêm "Tất cả" (id URL
   * `all`) ở đầu. Thiếu = `false`. Do backend quyết; lead không bao giờ có.
   */
  can_all?: boolean;
  items: InsightsDepartment[];
}

export interface DateRange {
  from: string;
  to: string;
}

export interface TicketStatusBlock {
  total: number;
  groups: { id: StatusGroupId; count: number }[];
  /** Nhóm "Chưa có kết luận" tách theo lý do; cộng lại bằng số của nhóm đó. */
  reasons?: { id: ReasonId; count: number }[];
}
/** Một dòng của bảng theo Monitor; `monitor = null` = ticket chưa gắn Monitor. `groups` rỗng khi phòng chưa khai kết luận. */
export interface MonitorRow {
  monitor: string | null;
  total: number;
  groups: Partial<Record<StatusGroupId, number>>;
}
/** Số ticket theo trạng thái trên Jira, đọc lúc dựng màn; `unread` = ticket Jira không trả được trạng thái. */
export interface JiraStatusBlock {
  read_at: string | null;
  groups: { status: string; count: number }[];
  unread: number;
}
/** Trung bình (giây) trên các ticket có số; `avg_seconds = null` khi chưa ticket nào. */
export interface TimingStat {
  avg_seconds: number | null;
  count: number;
}
export interface TimingBlock {
  total: TimingStat;
  statuses: (TimingStat & { status: string })[];
}
export interface ProjectCount {
  key: string;
  count: number;
  previous: number;
}
export interface RequestTypeCount {
  code: string;
  name: string | null;
  count: number;
  previous: number;
}
export interface RequestTypesBlock {
  top: RequestTypeCount[];
  classified: number;
  unclassified: number;
}
export interface ReminderPoint {
  /** `YYYY-MM-DD` (ngày) hoặc `YYYY-MM-DDTHH:00` (giờ, kỳ "Hôm nay"). */
  at: string;
  /** `null` = không có lượt quét nào ⇒ để trống, không vẽ 0. */
  tickets: number | null;
  failed: number;
}
export interface RemindersBlock {
  granularity: "day" | "hour";
  last_run_at: string | null;
  points: ReminderPoint[];
}
export interface ApprovalsBlock {
  auto: number;
  human: number;
  previous: { auto: number; human: number };
}

/**
 * `null` ở một khối = vai tương ứng chưa khai trong gói phòng ban ⇒ "Chưa cấu hình" (không hiện 0).
 * `window = null` khi kỳ là một khoảng ngày tự chọn (`from`/`to`). Ba khối đợt 3 (`monitors`, `jira_status`,
 * `timing`) thiếu hẳn cũng đọc như `null`.
 */
export interface TicketSummary {
  department: string;
  window: TicketWindow | null;
  as_of: string;
  period: DateRange;
  previous: DateRange;
  status: TicketStatusBlock | null;
  projects: ProjectCount[] | null;
  request_types: RequestTypesBlock | null;
  reminders: RemindersBlock | null;
  approvals: ApprovalsBlock;
  monitors?: MonitorRow[] | null;
  jira_status?: JiraStatusBlock | null;
  timing?: TimingBlock | null;
}

/** Một lần Nhân viên số chuyển ticket tới một trạng thái: thời gian tính từ lần đầu hệ thống thấy ticket. */
export interface TicketMove {
  status: string;
  at: string;
  seconds: number;
}

export interface TicketItem {
  ticket_key: string | null;
  title: string | null;
  ticket_url: string | null;
  project: string | null;
  request_type: string | null;
  /** Mã nhóm trạng thái (dòng ticket) · `succeeded|failed` (nhắc) · `approved|rejected` (phiếu). */
  state: string | null;
  at: string;
  run_id: string | null;
  approval_id: string | null;
  workflow_name: string | null;
  step: string | null;
  decided_by: string | null;
  reason_code: string | null;
  /** Các trường dưới chỉ có nghĩa ở dòng ticket (`TICKET_ROW_METRICS`); dòng nhắc / phiếu để rỗng. */
  created_at: string | null;
  monitor: string | null;
  /** `true` = không đọc được ngày tạo trên Jira (ticket xếp kỳ theo lần đầu thấy). */
  created_unknown: boolean | null;
  /** Lý do chưa có kết luận; chỉ có ở ticket nhóm "Chưa có kết luận". */
  reason: ReasonId | null;
  /** `null` = Jira không trả được trạng thái lúc đọc (không lấy trạng thái cũ). */
  jira_status: string | null;
  jira_error: string | null;
  jira_read_at: string | null;
  moved_by_worker: boolean | null;
  total_seconds: number | null;
  last_status: string | null;
  waiting_seconds: number | null;
  moves: TicketMove[] | null;
}
export interface TicketItemsPage {
  total: number;
  next_cursor: string | null;
  items: TicketItem[];
}

/** Một danh sách nguồn: ô nào đang mở (cũng là trạng thái ngăn trên URL). */
export interface TicketListTarget {
  metric: TicketMetric;
  value: string;
  period: TicketPeriod;
}

/**
 * Phạm vi một lần gọi: một kỳ có sẵn (`window`) HOẶC một khoảng ngày tự chọn (`from` + `to`, `YYYY-MM-DD`, tính theo
 * ngày tạo trên Jira). Có `from`/`to` thì không gửi `window` (backend bỏ `window` khi có khoảng ngày).
 */
export interface TicketScope {
  /** Bỏ trống khi người xem chỉ xem được đúng một phòng (backend tự chọn). */
  department?: string;
  window?: TicketWindow;
  from?: string;
  to?: string;
}

/** Dựng `TicketScope` từ kỳ có sẵn hoặc khoảng ngày (khoảng ngày thắng); không để khoá `undefined` nào lọt vào. */
export function ticketScope(department: string, win: TicketWindow, range: DateRange | null): TicketScope {
  return range ? { department, from: range.from, to: range.to } : { department, window: win };
}

export const ITEMS_PAGE_SIZE = 50;

/** Phần "loại" trong tên tệp xuất: metric của danh sách (khớp backend), `overview` cho tệp toàn màn. */
const EXPORT_KIND: Record<TicketMetric, string> = {
  status: "status", project: "project", request_type: "request-type", reminder: "reminder", approval: "approval",
  monitor: "monitor", jira_status: "jira-status", timing: "timing", reason: "reason",
};

/** `YYYY-MM-DD…` → `YYYYMMDD`: chỉ cắt chuỗi ngày đã có, không tính ngày. */
const compactDay = (ymd: string): string => ymd.slice(0, 10).replace(/-/g, "");

/**
 * Tên tệp xuất — PHẢI trùng tên backend đặt: `<phòng>-<loại>-<YYYYMMDD>-<YYYYMMDD>.xlsx`, hai ngày là
 * ngày đầu và cuối của kỳ đang xuất. Mọi ngày lấy từ `summary` của chính màn đang xem (không tính lại): kỳ trước ⇒
 * `summary.previous`; danh sách nhắc ⇒ ngày của mốc, ghi hai lần (mốc theo giờ cũng chỉ lấy ngày).
 */
export function exportFilename(summary: TicketSummary, target?: TicketListTarget): string {
  const kind = target ? EXPORT_KIND[target.metric] : "overview";
  const range = target?.period === "previous" ? summary.previous : summary.period;
  const [from, to]: [string, string] = target?.metric === "reminder" ? [target.value, target.value] : [range.from, range.to];
  return `${summary.department}-${kind}-${compactDay(from)}-${compactDay(to)}.xlsx`;
}

/** `value` của `monitor` cho một ô của bảng theo Monitor: tên (hoặc "chưa gắn") + nhóm "Kết quả" nếu là ô theo nhóm. */
export function monitorValue(monitor: string | null, state?: StatusGroupId): string {
  const who = monitor ?? NO_MONITOR;
  return state ? `${who}${MONITOR_STATE_SEP}${state}` : who;
}

/**
 * Ngược của `monitorValue`, cùng luật với backend (`insights_tickets_enrich.split_monitor`): nhóm là phần sau dấu `|`
 * CUỐI CÙNG khi nó là một mã nhóm; ngoài ra cả chuỗi là tên Monitor (tên có thể chứa `|`).
 */
export function splitMonitorValue(value: string): { monitor: string | null; state: StatusGroupId | null } {
  const at = value.lastIndexOf(MONITOR_STATE_SEP);
  const tail = at >= 0 ? value.slice(at + 1) : "";
  const hasState = (STATUS_GROUP_IDS as readonly string[]).includes(tail);
  const name = hasState ? value.slice(0, at) : value;
  return { monitor: name === NO_MONITOR ? null : name, state: hasState ? (tail as StatusGroupId) : null };
}

export const insightsTicketsApi = {
  departments(): Promise<InsightsDepartments> {
    return call(`/insights/departments`);
  },
  summary(scope: TicketScope): Promise<TicketSummary> {
    return call(`/insights/tickets/summary${qs({ ...scope })}`);
  },
  items(scope: TicketScope & TicketListTarget & { cursor?: string | null; limit?: number }): Promise<TicketItemsPage> {
    const { limit = ITEMS_PAGE_SIZE, ...rest } = scope;
    return call(`/insights/tickets/items${qs({ ...rest, limit })}`);
  },
  /**
   * Nội dung tệp xlsx; không có `target` ⇒ tệp toàn màn (§Design 5), có ⇒ chỉ danh sách đó, đủ mọi dòng (R-8).
   * Tên tệp do caller dựng bằng `exportFilename(summary, target)` (header `Content-Disposition` không ra tới đây).
   * Quá trần ⇒ 422 `INSIGHTS_EXPORT_TOO_LARGE` kèm số dòng — caller hiện nguyên văn câu của server.
   */
  exportBlob(scope: TicketScope, target?: TicketListTarget): Promise<Blob> {
    return call<Blob>(`/insights/tickets/export${qs({ ...scope, ...(target ?? {}) })}`);
  },
};
