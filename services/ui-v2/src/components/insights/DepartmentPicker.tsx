/**
 * Phòng ban của tab "Tổng quan" (spec insights-ticket-dashboard R-9, R-12, §Design 1b, 4). Danh sách phòng và cờ
 * `can_pick` do backend trả (`GET /insights/departments`: admin = mọi phòng đã khai dashboard, lead = các phòng mình
 * lead); FE không có bảng vai nào. Phòng đang chọn nằm trên URL; thiếu ⇒ phòng đầu tiên. Mã phòng trên URL không
 * thuộc danh sách ⇒ báo rõ, không âm thầm đổi sang phòng khác.
 *
 * Spec platform-overview-dashboard R-1: khi backend trả `can_all` (chỉ admin) ô chọn có thêm "Tất cả" (id URL `all`)
 * ở ĐẦU ⇒ dashboard nền tảng. `all` chỉ được coi là "chọn tất cả" khi `can_all`; ngược lại nó là mã phòng lạ như mọi
 * mã lạ khác ⇒ "Bạn không xem được dashboard của phòng all.".
 */
import { useQuery } from "@tanstack/react-query";
import { defineMessages, t } from "@/lib/i18n";
import { insightsTicketsApi, type InsightsDepartment } from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  label: { id: "misc.insights.tickets.department.label", defaultMessage: "Phòng ban", description: "Nhãn ô chọn phòng ban của tab Tổng quan" },
  all: { id: "misc.insights.platform.department-all", defaultMessage: "Tất cả", description: "Lựa chọn đầu của ô chọn phòng ban (chỉ admin): xem số liệu toàn nền tảng, mọi phòng ban" },
});

export const DEPARTMENTS_KEY = ["insights", "departments"] as const;

/** Id URL của lựa chọn "Tất cả phòng ban" (spec platform-overview-dashboard R-1). */
export const ALL_DEPARTMENTS = "all";

export interface DepartmentState {
  query: ReturnType<typeof useDepartmentsQuery>;
  items: InsightsDepartment[];
  /** `can_pick` của backend; `false` khi chưa tải xong. */
  canPick: boolean;
  /** `can_all` của backend (chỉ admin); `false` khi chưa tải xong hoặc thiếu. */
  canAll: boolean;
  /** `true` = URL đang chọn "Tất cả" VÀ người xem được phép (`can_all`); khi đó `selected` là `null`. */
  isAll: boolean;
  /** Phòng đang xem; `null` khi chưa tải xong, danh sách rỗng, đang chọn "Tất cả", hoặc mã trên URL không hợp lệ. */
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
  const canAll = query.data?.can_all === true;
  if (requested === ALL_DEPARTMENTS && canAll) {
    return { query, items, canPick, canAll, isAll: true, selected: null, unknown: null };
  }
  if (requested) {
    const hit = items.find((d) => d.id === requested) ?? null;
    return { query, items, canPick, canAll, isAll: false, selected: hit, unknown: query.data && !hit ? requested : null };
  }
  return { query, items, canPick, canAll, isAll: false, selected: items[0] ?? null, unknown: null };
}

/** Giá trị của ô chọn: `all` khi đang chọn "Tất cả", ngược lại id phòng đang xem (hoặc `null`). */
export function pickerValue(dep: Pick<DepartmentState, "isAll" | "selected">): string | null {
  return dep.isAll ? ALL_DEPARTMENTS : dep.selected?.id ?? null;
}

/**
 * Ô chọn phòng: hiện khi backend trả `can_pick: true` — admin thấy cả khi mới có một phòng; lead một phòng
 * (`can_pick: false`) không thấy. Danh sách rỗng thì không có gì để chọn, trừ khi có "Tất cả" (`canAll`).
 */
export function DepartmentPicker({ canPick, canAll = false, items, value, onChange }: {
  canPick: boolean;
  /** Thêm "Tất cả" ở đầu danh sách (backend `can_all`, chỉ admin). */
  canAll?: boolean;
  items: InsightsDepartment[];
  value: string | null;
  onChange: (id: string) => void;
}) {
  if (!canPick || (items.length === 0 && !canAll)) return null;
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
        {canAll && <option value={ALL_DEPARTMENTS}>{t(MSG.all)}</option>}
        {items.map((d) => (
          <option key={d.id} value={d.id} data-i18n="user-content">{d.name}</option>
        ))}
      </select>
    </label>
  );
}
