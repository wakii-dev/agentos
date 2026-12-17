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

export const TICKET_METRICS = ["status", "project", "request_type", "reminder", "approval"] as const;
export type TicketMetric = (typeof TICKET_METRICS)[number];
export type TicketPeriod = "current" | "previous";

/** `value` của `request_type` cho ticket chưa phân loại. */
export const UNCLASSIFIED = "__none__";
/** Hậu tố `value` của `reminder` cho các lần ghi nhắc lỗi: `"<at>|failed"`. */
export const FAILED_SUFFIX = "|failed";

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
  items: InsightsDepartment[];
}

export interface DateRange {
  from: string;
  to: string;
}

export interface TicketStatusBlock {
  total: number;
  groups: { id: StatusGroupId; count: number }[];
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

/** `null` ở một khối = vai tương ứng chưa khai trong gói phòng ban ⇒ "Chưa cấu hình" (không hiện 0). */
export interface TicketSummary {
  department: string;
  window: TicketWindow;
  as_of: string;
  period: DateRange;
  previous: DateRange;
  status: TicketStatusBlock | null;
  projects: ProjectCount[] | null;
  request_types: RequestTypesBlock | null;
  reminders: RemindersBlock | null;
  approvals: ApprovalsBlock;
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

export interface TicketScope {
  /** Bỏ trống khi người xem chỉ xem được đúng một phòng (backend tự chọn). */
  department?: string;
  window: TicketWindow;
}

export const ITEMS_PAGE_SIZE = 50;

/** Phần "loại" trong tên tệp xuất: metric của danh sách (khớp backend), `overview` cho tệp toàn màn. */
const EXPORT_KIND: Record<TicketMetric, string> = {
  status: "status", project: "project", request_type: "request-type", reminder: "reminder", approval: "approval",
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
