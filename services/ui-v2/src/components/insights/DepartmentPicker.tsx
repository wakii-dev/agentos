/**
 * Phòng ban của tab "Tổng quan" (spec insights-ticket-dashboard R-9, R-12, §Design 1b, 4). Danh sách phòng và cờ
 * `can_pick` do backend trả (`GET /insights/departments`: admin = mọi phòng đã khai dashboard, lead = các phòng mình
 * lead); FE không có bảng vai nào. Phòng đang chọn nằm trên URL; thiếu ⇒ phòng đầu tiên. Mã phòng trên URL không
 * thuộc danh sách ⇒ báo rõ, không âm thầm đổi sang phòng khác.
 */
import { useQuery } from "@tanstack/react-query";
import { defineMessages, t } from "@/lib/i18n";
import { insightsTicketsApi, type InsightsDepartment } from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  label: { id: "misc.insights.tickets.department.label", defaultMessage: "Phòng ban", description: "Nhãn ô chọn phòng ban của tab Tổng quan" },
});

export const DEPARTMENTS_KEY = ["insights", "departments"] as const;

export interface DepartmentState {
  query: ReturnType<typeof useDepartmentsQuery>;
  items: InsightsDepartment[];
  /** `can_pick` của backend; `false` khi chưa tải xong. */
  canPick: boolean;
  /** Phòng đang xem; `null` khi chưa tải xong, danh sách rỗng, hoặc mã trên URL không hợp lệ. */
  selected: InsightsDepartment | null;
  /** Mã phòng trên URL mà người xem không xem được. */
  unknown: string | null;
}

function useDepartmentsQuery(enabled: boolean) {
  return useQuery({ queryKey: DEPARTMENTS_KEY, queryFn: () => insightsTicketsApi.departments(), enabled });
}

export function useDepartment(requested: string | undefined, enabled = true): DepartmentState {
  const query = useDepartmentsQuery(enabled);
  const items = query.data?.items ?? [];
  const canPick = query.data?.can_pick ?? false;
  if (requested) {
    const hit = items.find((d) => d.id === requested) ?? null;
    return { query, items, canPick, selected: hit, unknown: query.data && !hit ? requested : null };
  }
  return { query, items, canPick, selected: items[0] ?? null, unknown: null };
}

/**
 * Ô chọn phòng: hiện khi backend trả `can_pick: true` — admin thấy cả khi mới có một phòng; lead một phòng
 * (`can_pick: false`) không thấy. Danh sách rỗng thì không có gì để chọn.
 */
export function DepartmentPicker({ canPick, items, value, onChange }: {
  canPick: boolean;
  items: InsightsDepartment[];
  value: string | null;
  onChange: (id: string) => void;
}) {
  if (!canPick || items.length === 0) return null;
  return (
    <label className="flex items-center gap-2 text-sm text-muted">
      <span>{t(MSG.label)}</span>
      <select
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value)}
        data-testid="department-picker"
        className="rounded-xl border border-line-field bg-card px-3 py-1.5 text-sm font-semibold text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        {value === null && <option value="" disabled>—</option>}
        {items.map((d) => (
          <option key={d.id} value={d.id} data-i18n="user-content">{d.name}</option>
        ))}
      </select>
    </label>
  );
}
