/**
 * Nội dung menu chọn nhiều của thanh lọc phiếu duyệt (spec approvals-filter-v2 R-1, R-4): danh sách
 * checkbox thật, tuỳ chọn có ô tìm (Người duyệt). Thuần trình bày — `selected` + `onChange` do trên cấp.
 */
import { useState } from "react";
import { SearchBox } from "@/components/SearchBox";
import { FILTER_MSG } from "@/components/approvals/ApprovalFilterBar.messages";
import { UNSET_TOKEN } from "@/lib/approvalFilters";
import { cn } from "@/lib/format";
import { t } from "@/lib/i18n";

interface Item {
  value: string;
  label: string;
}

export function ApprovalChoiceMenu({ values, selected, caseInsensitive, hasUnset, searchable, format, onChange }: {
  values: string[];
  selected: string[];
  caseInsensitive: boolean;
  hasUnset: boolean;
  /** Có ô tìm theo tên (khớp cả nhãn lẫn giá trị thô, không phân biệt hoa/thường). */
  searchable?: boolean;
  format?: (value: string) => string;
  onChange: (next: string[]) => void;
}) {
  const [query, setQuery] = useState("");
  const same = (a: string, b: string) => (caseInsensitive ? a.toLowerCase() === b.toLowerCase() : a === b);
  // Giá trị đang chọn (vd từ URL) mà facets không còn: vẫn hiện để bỏ chọn được.
  const extra = selected.filter((s) => s !== UNSET_TOKEN && !values.some((v) => same(v, s)));
  const items: Item[] = [
    ...[...values, ...extra].map((v) => ({ value: v, label: format ? format(v) : v })),
    ...(hasUnset ? [{ value: UNSET_TOKEN, label: t(FILTER_MSG.unset) }] : []),
  ];
  const needle = query.trim().toLowerCase();
  const shown = needle
    ? items.filter((it) => it.label.toLowerCase().includes(needle) || it.value.toLowerCase().includes(needle))
    : items;
  const isOn = (v: string) => selected.some((s) => same(s, v));
  const toggle = (v: string) => onChange(isOn(v) ? selected.filter((s) => !same(s, v)) : [...selected, v]);

  return (
    <>
      {searchable && (
        <SearchBox
          label={t(FILTER_MSG.deciderSearchLabel)}
          hideLabel
          placeholder={t(FILTER_MSG.deciderSearchPlaceholder)}
          value={query}
          onChange={setQuery}
        />
      )}
      {items.length === 0 ? (
        <p className="text-xs text-muted">{t(FILTER_MSG.noOptions)}</p>
      ) : shown.length === 0 ? (
        <p className="text-xs text-muted">{t(FILTER_MSG.deciderNoMatch)}</p>
      ) : (
        <ul className="m-0 flex max-h-60 list-none flex-col gap-1 overflow-auto p-0 scrollbar-ui">
          {shown.map((it) => {
            const on = isOn(it.value);
            return (
              <li key={it.value}>
                <label
                  className={cn(
                    "flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-sm transition hover:bg-card-2",
                    on ? "bg-accent/10 font-semibold text-accent" : "text-ink",
                  )}
                >
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-accent"
                    checked={on}
                    onChange={() => toggle(it.value)}
                  />
                  <span className="min-w-0 break-words">{it.label}</span>
                </label>
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}
