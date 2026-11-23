/**
 * Thanh lọc trang Phiếu duyệt (spec approvals-filter-v2 R-1, R-2, R-5): MỘT hàng = ô tìm mã ticket + các
 * nút nhóm (Priority · Project · Ngày tạo · Người duyệt) mỗi nút mở một menu nhỏ neo dưới nút + nút
 * Sắp xếp + MỘT nút Xoá lọc; bộ lọc đang bật hiện thành chip ngay dưới (không lọc ⇒ không có hàng chip).
 * Thuần trình bày: không lấy dữ liệu, không đụng URL — state + facets do trang/hook cấp, thay đổi đi lên
 * qua `onChange` / `onSort`. `filters.q` là giá trị đang gõ (người gọi tự debounce trước khi gọi API).
 */
import { useId, useState, type ReactNode } from "react";
import { SearchBox } from "@/components/SearchBox";
import { ApprovalChoiceMenu } from "@/components/approvals/ApprovalChoiceMenu";
import { ApprovalDateMenu } from "@/components/approvals/ApprovalDateMenu";
import { ApprovalFilterChips, dateRangeLabel, type FilterGroup } from "@/components/approvals/ApprovalFilterChips";
import { FILTER_MSG } from "@/components/approvals/ApprovalFilterBar.messages";
import { ApprovalSortMenu, sortLabel } from "@/components/approvals/ApprovalSortMenu";
import { FilterMenu } from "@/components/approvals/FilterMenu";
import { deciderLabel } from "@/lib/approvalDecider";
import {
  isFilterActive, tabHasDecider,
  type ApprovalFacets, type ApprovalFilters, type ApprovalSort, type ApprovalTabId,
} from "@/lib/approvalFilters";
import { t } from "@/lib/i18n";

type MenuKey = FilterGroup | "sort";

export function ApprovalFilterBar({ tab, filters, facets, sort, onChange, onClear, onSort }: {
  tab: ApprovalTabId;
  filters: ApprovalFilters;
  facets: ApprovalFacets | null | undefined;
  sort: ApprovalSort;
  onChange: (patch: Partial<ApprovalFilters>) => void;
  onClear: () => void;
  onSort: (next: ApprovalSort) => void;
}) {
  const uid = useId();
  const [openKey, setOpenKey] = useState<MenuKey | null>(null);
  const buttonId = (key: MenuKey) => `${uid}-btn-${key}`;
  const hasDecider = tabHasDecider(tab);
  const groups: FilterGroup[] = hasDecider ? ["priority", "project", "date", "decider"] : ["priority", "project", "date"];

  /** Trả focus về nút nhóm; nút đó không còn trong thanh ⇒ nút nhóm đầu tiên. */
  const focusGroup = (group: FilterGroup) => {
    const target = groups.includes(group) ? group : groups[0];
    document.getElementById(buttonId(target))?.focus();
  };

  const counts: Record<FilterGroup, number> = {
    priority: filters.priority.length,
    project: filters.project.length,
    date: filters.from || filters.to ? 1 : 0,
    decider: filters.by.length,
  };
  const names: Record<FilterGroup, string> = {
    priority: t(FILTER_MSG.groupPriority),
    project: t(FILTER_MSG.groupProject),
    date: t(FILTER_MSG.groupDate),
    decider: t(FILTER_MSG.groupDecider),
  };
  const label = (g: FilterGroup) => (counts[g] > 0 ? t(FILTER_MSG.groupCount, { name: names[g], count: counts[g] }) : names[g]);
  const toggle = (key: MenuKey) => (open: boolean) => setOpenKey(open ? key : (cur) => (cur === key ? null : cur));

  const menu = (g: FilterGroup, children: ReactNode, title?: string) => (
    <FilterMenu
      key={g}
      buttonId={buttonId(g)}
      label={label(g)}
      title={title}
      panelLabel={names[g]}
      active={counts[g] > 0}
      open={openKey === g}
      onOpenChange={toggle(g)}
    >
      {children}
    </FilterMenu>
  );

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end gap-3">
        <SearchBox
          className="min-w-0 flex-1 basis-60"
          label={t(FILTER_MSG.searchLabel)}
          hideLabel
          placeholder={t(FILTER_MSG.searchPlaceholder)}
          value={filters.q}
          onChange={(q) => onChange({ q })}
        />
        <div className="flex flex-wrap items-center gap-2">
          {menu("priority", (
            <ApprovalChoiceMenu
              values={facets?.priorities ?? []}
              selected={filters.priority}
              caseInsensitive
              hasUnset={facets?.has_no_priority === true}
              onChange={(priority) => onChange({ priority })}
            />
          ))}
          {menu("project", (
            <ApprovalChoiceMenu
              values={facets?.projects ?? []}
              selected={filters.project}
              caseInsensitive
              hasUnset={facets?.has_no_project === true}
              onChange={(project) => onChange({ project })}
            />
          ))}
          {menu("date", <ApprovalDateMenu filters={filters} onChange={onChange} />, dateRangeLabel(filters) ?? undefined)}
          {hasDecider && menu("decider", (
            <ApprovalChoiceMenu
              values={facets?.deciders ?? []}
              selected={filters.by}
              caseInsensitive={false}
              hasUnset={false}
              searchable
              format={(v) => deciderLabel(v) ?? v}
              onChange={(by) => onChange({ by })}
            />
          ))}
          <FilterMenu
            buttonId={buttonId("sort")}
            label={t(FILTER_MSG.sortButton, { value: sortLabel(sort) })}
            panelLabel={t(FILTER_MSG.sortMenu)}
            active={false}
            align="right"
            open={openKey === "sort"}
            onOpenChange={toggle("sort")}
          >
            <ApprovalSortMenu tab={tab} sort={sort} onChange={onSort} />
          </FilterMenu>
          {isFilterActive(filters) && (
            <button
              type="button"
              onClick={() => {
                onClear();
                setOpenKey(null);
                focusGroup(groups[0]);
              }}
              className="rounded px-1 text-sm font-semibold text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              {t(FILTER_MSG.clear)}
            </button>
          )}
        </div>
      </div>
      <ApprovalFilterChips tab={tab} filters={filters} onChange={onChange} onRemoved={focusGroup} />
    </div>
  );
}
