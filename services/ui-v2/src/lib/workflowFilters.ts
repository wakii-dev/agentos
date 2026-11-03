/**
 * Mô hình thuần của bộ lọc + sắp xếp danh sách quy trình `/workflows` (#1678 giai đoạn 2).
 *
 * Nguồn sự thật là query string (chia sẻ được, Back/Forward giữ nguyên): `q` · `dept` (slug phòng ban) ·
 * `trigger` (manual|scheduled) · `days` (7|30|90) · `sort` (name_asc|name_desc; vắng = gần nhất). Giá trị
 * lạ trên URL bị bỏ qua (không gửi lên máy chủ). `toApiParams` dịch sang tên tham số của `GET /v2/workflows`.
 */
import type { Department } from "@/lib/adminApi";
import type { WorkflowListParams } from "@/lib/api";

export const WF_PARAM = { q: "q", dept: "dept", trigger: "trigger", days: "days", sort: "sort" } as const;
export const WF_TRIGGERS = ["manual", "scheduled"] as const;
export const WF_DAYS = [7, 30, 90] as const;
export const WF_SORTS = ["name_asc", "name_desc"] as const;

export type WfTrigger = (typeof WF_TRIGGERS)[number];
export type WfDays = (typeof WF_DAYS)[number];
export type WfSort = (typeof WF_SORTS)[number];

export interface WorkflowFilterState {
  dept: string;
  trigger: WfTrigger | "";
  days: WfDays | 0;
  sort: WfSort | "";
}

export type WfFilterKey = "dept" | "trigger" | "days";

const DAY_MS = 86_400_000;

export function parseWorkflowFilters(params: URLSearchParams): WorkflowFilterState {
  const trigger = params.get(WF_PARAM.trigger) ?? "";
  const days = Number(params.get(WF_PARAM.days));
  const sort = params.get(WF_PARAM.sort) ?? "";
  return {
    dept: (params.get(WF_PARAM.dept) ?? "").trim(),
    trigger: (WF_TRIGGERS as readonly string[]).includes(trigger) ? (trigger as WfTrigger) : "",
    days: (WF_DAYS as readonly number[]).includes(days) ? (days as WfDays) : 0,
    sort: (WF_SORTS as readonly string[]).includes(sort) ? (sort as WfSort) : "",
  };
}

/** Ghi một khoá lọc/sắp xếp lên bản sao của query; giá trị rỗng/0 ⇒ xoá khoá. */
export function withWorkflowFilter(prev: URLSearchParams, key: keyof WorkflowFilterState, value: string | number): URLSearchParams {
  const sp = new URLSearchParams(prev);
  if (value === "" || value === 0) sp.delete(WF_PARAM[key]); else sp.set(WF_PARAM[key], String(value));
  return sp;
}

/** Chuỗi con lĩnh vực của một phòng ban: `domain_filters` đã chọn tay, không có thì chính `domain`. */
export function departmentDomains(dep: Department): string[] {
  const filters = (dep.domain_filters ?? []).map((d) => d.trim()).filter(Boolean);
  return filters.length > 0 ? filters : [dep.domain].filter(Boolean);
}

/** Phòng ban đang chọn nếu slug có trong danh mục (slug lạ ⇒ không áp, không chip). */
export function activeDepartment(filters: WorkflowFilterState, departments: readonly Department[]): Department | null {
  return filters.dept ? departments.find((d) => d.slug === filters.dept) ?? null : null;
}

/** Tham số `GET /v2/workflows` cho bộ lọc (không gồm trang/`q`). `now` tiêm được cho test. */
export function toApiParams(
  filters: WorkflowFilterState, department: Department | null, now: number = Date.now(),
): Pick<WorkflowListParams, "domains" | "created_after" | "trigger" | "sort"> {
  return {
    domains: department ? departmentDomains(department).join(",") : undefined,
    created_after: filters.days ? new Date(now - filters.days * DAY_MS).toISOString() : undefined,
    trigger: filters.trigger || undefined,
    sort: filters.sort || undefined,
  };
}

/** Bộ lọc đang bật theo URL — `dept` tính cả khi chưa tra được trong danh mục (chip hiện mã, #1776). */
export function activeFilterKeys(filters: WorkflowFilterState): WfFilterKey[] {
  const keys: WfFilterKey[] = [];
  if (filters.dept) keys.push("dept");
  if (filters.trigger) keys.push("trigger");
  if (filters.days) keys.push("days");
  return keys;
}
