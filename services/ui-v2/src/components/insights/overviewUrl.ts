/**
 * Trạng thái của tab "Tổng quan" trên URL (spec insights-ticket-dashboard §Design 3, R-12): kỳ (`window`),
 * phòng (`department`) và ngăn nguồn đang mở (`metric`, `value`, `period`). URL là nguồn DUY NHẤT nên F5,
 * Back và gửi link giữ đúng màn; không có state song song trong component. Tham số lạ ⇒ bỏ qua (về mặc định),
 * không làm vỡ trang.
 */
import { useSearchParams } from "react-router-dom";
import {
  TICKET_METRICS, TICKET_WINDOWS, type TicketListTarget, type TicketMetric, type TicketWindow,
} from "@/lib/insightsTicketsApi";

export const WINDOW_PARAM = "window";
export const DEPARTMENT_PARAM = "department";
const DRAWER_PARAMS = ["metric", "value", "period"] as const;

/** Kỳ mặc định của tab Tổng quan. */
export const OVERVIEW_DEFAULT_WINDOW: TicketWindow = "7";

export function parseTicketWindow(raw: string | null): TicketWindow | null {
  return (TICKET_WINDOWS as readonly string[]).includes(raw ?? "") ? (raw as TicketWindow) : null;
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

  return { win, department, drawer, openDrawer, closeDrawer, setDepartment };
}
