/**
 * Trạng thái của tab "Tổng quan" trên URL (spec insights-ticket-dashboard §Design 3, R-12, R-18): kỳ (`window`) HOẶC
 * khoảng ngày tự chọn (`from` + `to`), phòng (`department`, `all` = dashboard nền tảng của admin), tenant của dashboard
 * nền tảng (`tenant`) và ngăn nguồn đang mở (`metric`, `value`, `period`).
 * URL là nguồn DUY NHẤT nên F5, Back và gửi link giữ đúng màn; không có state song song trong component. Tham số lạ
 * ⇒ bỏ qua (về mặc định), không làm vỡ trang.
 */
import { useSearchParams } from "react-router-dom";
import {
  TICKET_METRICS, TICKET_WINDOWS, type DateRange, type TicketListTarget, type TicketMetric, type TicketWindow,
} from "@/lib/insightsTicketsApi";

export const WINDOW_PARAM = "window";
export const DEPARTMENT_PARAM = "department";
/** Khoảng ngày tự chọn (`YYYY-MM-DD`, theo ngày tạo trên Jira); có đủ cặp thì thay cho `window`. */
export const FROM_PARAM = "from";
export const TO_PARAM = "to";
/** Lọc tenant của dashboard nền tảng (`department=all`, spec platform-overview-dashboard R-2, R-9); bỏ trống = mọi tenant. */
export const TENANT_PARAM = "tenant";
const DRAWER_PARAMS = ["metric", "value", "period"] as const;

/** Kỳ mặc định của tab Tổng quan. */
export const OVERVIEW_DEFAULT_WINDOW: TicketWindow = "7";

export function parseTicketWindow(raw: string | null): TicketWindow | null {
  return (TICKET_WINDOWS as readonly string[]).includes(raw ?? "") ? (raw as TicketWindow) : null;
}

/** `true` khi `raw` là một ngày lịch có thật dạng `YYYY-MM-DD` (không nhận `2026-02-30`). */
export function isIsoDay(raw: string | null | undefined): raw is string {
  if (!raw || !/^\d{4}-\d{2}-\d{2}$/.test(raw)) return false;
  const [y, m, d] = raw.split("-").map(Number);
  const date = new Date(Date.UTC(y, m - 1, d));
  return date.getUTCFullYear() === y && date.getUTCMonth() === m - 1 && date.getUTCDate() === d;
}

/**
 * Khoảng ngày trên URL; chỉ nhận khi CÓ ĐỦ hai ngày hợp lệ và `from` không sau `to` — thiếu một ngày, ngày hỏng hay
 * đảo ngược thì bỏ qua như mọi tham số lạ khác (về kỳ có sẵn), không gọi API với khoảng sai. So sánh chuỗi
 * `YYYY-MM-DD` cho đúng thứ tự thời gian.
 */
export function rangeFromParams(p: URLSearchParams): DateRange | null {
  const from = p.get(FROM_PARAM);
  const to = p.get(TO_PARAM);
  return isIsoDay(from) && isIsoDay(to) && from <= to ? { from, to } : null;
}

export function drawerFromParams(p: URLSearchParams): TicketListTarget | null {
  const metric = p.get("metric");
  const value = p.get("value");
  if (!metric || !(TICKET_METRICS as readonly string[]).includes(metric) || !value) return null;
  const period = p.get("period") === "previous" ? "previous" : "current";
  return { metric: metric as TicketMetric, value, period };
}

export function useOverviewUrl() {
  const [params, setParams] = useSearchParams();
  const win = parseTicketWindow(params.get(WINDOW_PARAM)) ?? OVERVIEW_DEFAULT_WINDOW;
  const department = params.get(DEPARTMENT_PARAM) || undefined;
  const tenant = params.get(TENANT_PARAM) || undefined;
  const range = rangeFromParams(params);
  const drawer = drawerFromParams(params);

  /** Mở / đổi ngăn: `push` để Back đóng ngăn. */
  const openDrawer = (target: TicketListTarget) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      next.set("metric", target.metric);
      next.set("value", target.value);
      next.set("period", target.period);
      return next;
    });
  const closeDrawer = () =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      DRAWER_PARAMS.forEach((k) => next.delete(k));
      return next;
    });
  const setDepartment = (id: string) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      next.set(DEPARTMENT_PARAM, id);
      DRAWER_PARAMS.forEach((k) => next.delete(k));
      return next;
    });

  /** Chọn tenant của dashboard nền tảng; `undefined` = mọi tenant (bỏ tham số). Kỳ và phòng giữ nguyên. */
  const setTenant = (id: string | undefined) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      if (id) next.set(TENANT_PARAM, id);
      else next.delete(TENANT_PARAM);
      return next;
    });

  return { win, range, department, tenant, drawer, openDrawer, closeDrawer, setDepartment, setTenant };
}
