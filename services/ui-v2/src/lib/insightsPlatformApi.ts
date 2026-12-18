/**
 * Typed client của dashboard nền tảng "Tất cả phòng ban" trong tab "Tổng quan" (spec platform-overview-dashboard
 * R-2, R-9, §Design "Hợp đồng GET /insights/platform/summary").
 *
 * Route core đăng ký TRẦN (ingress strip `/api`), chỉ admin nền tảng. MỘT lần gọi trả mọi khối của trang; FE không
 * tính lại số nào ngoài tỉ lệ để vẽ (phần trăm của một đoạn so với tổng cùng khối). Kỳ dùng chung luật với dashboard
 * ticket (`window` HOẶC `from` + `to`); `tenant` bỏ trống = mọi tenant, hoặc một `id` có trong `tenants` của chính
 * phản hồi này.
 *
 * Quy ước đọc (hợp đồng ghi `[n]`/`{...}` chưa nêu đơn vị, FE giữ MỘT chỗ đọc — `components/insights/platform/
 * platformFormat.ts`): thời gian tính bằng GIÂY; tỉ lệ là PHÂN SỐ 0–1 (`null` khi không có lượt nào để chia).
 */
import { call, qs } from "@/lib/http";
import type { DateRange, TicketWindow } from "@/lib/insightsTicketsApi";

export interface PlatformTenant {
  id: string;
  name: string;
}

/** Một chỉ số đếm kỳ này / kỳ trước + chuỗi theo mốc (`buckets`). */
export interface PlatformCount {
  current: number;
  previous: number;
  series: number[];
}

/** Một tỉ lệ (phân số 0–1) kỳ này / kỳ trước + chuỗi theo mốc; `null` = không có lượt nào để chia. */
export interface PlatformRate {
  current: number | null;
  previous: number | null;
  series: (number | null)[];
}

export interface PlatformDuration {
  /** p50 thời gian mỗi lượt đã kết thúc, giây. */
  current: number | null;
  previous: number | null;
  /** Phần máy chạy / phần chờ người duyệt của p50 kỳ này, giây. */
  machine: number | null;
  wait: number | null;
  series: (number | null)[];
}

export interface PlatformKpis {
  workers_active: { current: number; previous: number; total: number };
  workflows: { published: number; ran: number; previous_ran: number };
  runs: PlatformCount;
  full_auto_rate: PlatformRate;
  error_rate: PlatformRate;
  duration_p50_s: PlatformDuration;
}

/** Kết quả của các lượt trong kỳ (R-4): một lượt thuộc đúng một nhóm. */
export interface PlatformOutcomes {
  full_auto: number;
  human: number;
  failed: number;
  running: number;
}

export interface PlatformRunsBucket extends PlatformOutcomes {
  bucket: string;
}

export interface PlatformTimingBucket {
  bucket: string;
  machine_p50_s: number | null;
  wait_p50_s: number | null;
  total_p90_s: number | null;
}

export interface PlatformDepartment {
  /** Slug gói phòng ban; nhóm quy trình không xác định được phòng có `id` riêng do backend đặt. */
  id: string;
  name: string;
  /** `true` = gói phòng khai dashboard ⇒ bấm thẻ mở `?department=<id>`. */
  has_dashboard: boolean;
  /** Tenant có lượt trong kỳ (mỗi phần tử là `id` hoặc tên — FE tra bảng `tenants` rồi mới in). */
  tenants: string[];
  workers: number;
  workflows: number;
  runs: number;
  full_auto: number;
  human: number;
  failed: number;
  p50_s: number | null;
  /** Số lượt theo mốc (`buckets`). */
  series: number[];
}

export interface PlatformTopWorkflow {
  id: string;
  name: string;
  /** Phòng / tenant: `id` hoặc tên — FE tra bảng `departments` / `tenants` rồi mới in. */
  department: string;
  tenant: string;
  runs: number;
  full_auto: number;
  human: number;
  failed: number;
  machine_p50_s: number | null;
  wait_p50_s: number | null;
}

export interface PlatformGrowthPoint {
  /** `YYYY-MM`. */
  month: string;
  workers: number;
  workflows: number;
}

export const ATTENTION_KINDS = ["idle_workflow", "idle_department", "high_error"] as const;
export type AttentionKind = (typeof ATTENTION_KINDS)[number];

export interface PlatformAttention {
  kind: AttentionKind;
  id: string;
  name: string;
  /** `high_error`: tỉ lệ lỗi (phân số 0–1). Hai loại còn lại không dùng. */
  value: number | null;
}

export const PLATFORM_GRANULARITIES = ["hour", "day", "week", "month"] as const;
/** Độ hạt của mốc (R-12 b): `hour` = kỳ Hôm nay, `day` ≤ 92 ngày, `week` ≤ 731 ngày (thứ Hai đầu tuần), dài hơn `month`. */
export type PlatformGranularity = (typeof PLATFORM_GRANULARITIES)[number];

/** `window = null` khi kỳ là một khoảng ngày tự chọn; `tenant = null` = mọi tenant. */
export interface PlatformSummary {
  period: DateRange;
  previous: DateRange;
  window: TicketWindow | null;
  tenant: string | null;
  tenants: PlatformTenant[];
  as_of: string;
  /** `true` = mốc theo giờ (kỳ "Hôm nay"), `false` = không (tương đương `granularity === "hour"`). */
  hourly: boolean;
  /** Độ hạt của `buckets` — FE ghi nhãn trục theo đây, không tự đoán từ độ dài kỳ. */
  granularity: PlatformGranularity;
  /**
   * Nhãn mốc, đồng bộ với mọi `series`: giờ `YYYY-MM-DDTHH:00`, ngày `YYYY-MM-DD`, tuần `YYYY-MM-DD` (thứ Hai của
   * tuần đó, có thể trước ngày đầu kỳ), tháng `YYYY-MM`.
   */
  buckets: string[];
  kpis: PlatformKpis;
  outcomes: PlatformOutcomes;
  runs_by_bucket: PlatformRunsBucket[];
  timing_by_bucket: PlatformTimingBucket[];
  departments: PlatformDepartment[];
  top_workflows: PlatformTopWorkflow[];
  /** Top quy trình có lịch bật, chỉ tính lượt chạy tự động (cùng dạng phần tử với `top_workflows`). */
  top_workflows_auto: PlatformTopWorkflow[];
  /** Top quy trình theo lượt kích hoạt tay / ngoài lịch (cùng dạng phần tử với `top_workflows`). */
  top_workflows_manual: PlatformTopWorkflow[];
  growth: PlatformGrowthPoint[];
  /** 7 hàng (thứ 2 … chủ nhật) × 24 cột (giờ 0 … 23, giờ Asia/Ho_Chi_Minh). */
  heatmap: number[][];
  attention: PlatformAttention[];
}

/** Phạm vi một lần gọi: kỳ có sẵn HOẶC khoảng ngày (khoảng ngày thắng), cộng `tenant` tuỳ chọn. */
export interface PlatformScope {
  window?: TicketWindow;
  from?: string;
  to?: string;
  tenant?: string;
}

/** Dựng `PlatformScope`; không để khoá `undefined` nào lọt vào (key của TanStack Query và query string). */
export function platformScope(win: TicketWindow, range: DateRange | null, tenant?: string): PlatformScope {
  const period: PlatformScope = range ? { from: range.from, to: range.to } : { window: win };
  return tenant ? { ...period, tenant } : period;
}

/** `YYYY-MM-DD…` → `YYYYMMDD`: chỉ cắt chuỗi ngày đã có trong `summary.period`, FE không tính ngày. */
const compactDay = (ymd: string): string => ymd.slice(0, 10).replace(/-/g, "");

/**
 * Tên tệp xlsx của dashboard nền tảng, KHỚP tên backend đặt: `<tenant hiệu lực hoặc "all">-platform-<từ>-<đến>.xlsx`.
 * Tenant hiệu lực = `summary.tenant` của phản hồi (`null` ⇒ `all`); kebab = chữ thường, ký tự ngoài `[a-z0-9]` thành
 * `-`, bỏ `-` đầu/cuối (`long_chau` ⇒ `long-chau`). Ngày lấy từ `summary.period`.
 */
export function platformExportFilename(summary: Pick<PlatformSummary, "tenant" | "period">): string {
  const tenant = (summary.tenant ?? "all").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  return `${tenant || "all"}-platform-${compactDay(summary.period.from)}-${compactDay(summary.period.to)}.xlsx`;
}

export const insightsPlatformApi = {
  summary(scope: PlatformScope): Promise<PlatformSummary> {
    return call(`/insights/platform/summary${qs({ ...scope })}`);
  },
  /**
   * Tệp xlsx của đúng phạm vi đang xem (cùng tham số với `summary`). Cùng đường tải với ticket
   * (`insightsTicketsApi.exportBlob`); lỗi (vd 422 tenant lạ) ném `ApiError` như mọi lệnh gọi khác.
   */
  exportBlob(scope: PlatformScope): Promise<Blob> {
    return call<Blob>(`/insights/platform/export${qs({ ...scope })}`);
  },
};
