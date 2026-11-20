/**
 * Khung mở của ô chọn phiếu duyệt (spec approval-picker-dropdown R-3/R-9): ô tìm, các dòng
 * chia nhóm "Đề xuất" / "Tất cả" khi quy trình đề xuất, dấu ✓ ở giá trị đang chọn, dòng
 * "Còn nữa", và dòng "Dùng giá trị đã gõ" (danh sách chỉ là đề xuất — R-11, T-22).
 *
 * Chỉ trình bày: dữ liệu và phím do `ApprovalOptionPicker` giữ. Focus ở lại ô tìm; dòng nổi
 * bật báo bằng `aria-activedescendant` (các dòng không nhận Tab).
 */
import { Fragment, type KeyboardEvent, type Ref } from "react";
import type { UseQueryResult } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { defineMessages, t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { USE_TYPED_LABEL, type ApprovalOption, type ApprovalOptionsPage } from "@/lib/approvalAmendments";
import { cn } from "@/lib/format";
import { Spinner, TextInput } from "@/components/ui";

export const LIST_MSG = defineMessages({
  placeholder: { id: "work.approvals.picker.placeholder", defaultMessage: "Gõ để tìm…", description: "Placeholder ô tìm lựa chọn" },
  searchLabel: { id: "work.approvals.picker.search-label", defaultMessage: "Tìm trong danh sách", description: "aria-label ô tìm trong khung lựa chọn" },
  results: { id: "work.approvals.picker.results", defaultMessage: "Kết quả tìm", description: "aria-label danh sách kết quả tìm" },
  searching: { id: "work.approvals.picker.searching", defaultMessage: "Đang tìm…", description: "Spinner khi đang tìm lựa chọn" },
  loadError: { id: "work.approvals.picker.load-error", defaultMessage: "Không tải được lựa chọn — kiểm tra kết nối cá nhân của bạn rồi thử lại.", description: "Lỗi khi nạp lựa chọn từ server" },
  noMatch: { id: "work.approvals.picker.no-match", defaultMessage: "Không có lựa chọn nào khớp.", description: "Không có lựa chọn khớp chữ đã gõ" },
  typedHint: { id: "work.approvals.picker.typed-hint", defaultMessage: "Danh sách chỉ là đề xuất — giá trị được kiểm lại khi chạy.", description: "Ghi chú dưới dòng Dùng giá trị đã gõ" },
  suggestedTag: { id: "work.approvals.picker.suggested", defaultMessage: "Đề xuất", description: "Nhãn / tiêu đề nhóm các lựa chọn do quy trình đề xuất" },
  groupAll: { id: "work.approvals.picker.group-all", defaultMessage: "Tất cả", description: "Tiêu đề nhóm các lựa chọn còn lại (sau nhóm Đề xuất)" },
  selectedMark: { id: "work.approvals.picker.selected-mark", defaultMessage: "Đang chọn", description: "Chữ cho trình đọc màn hình ở dấu ✓ của lựa chọn đang chọn" },
  hasMore: { id: "work.approvals.picker.has-more", defaultMessage: "Còn nữa — gõ thêm để thu hẹp.", description: "Còn nhiều kết quả hơn — gõ thêm để lọc" },
});

/** Một dòng chọn được: lựa chọn của server, hoặc nguyên chữ đã gõ. */
export interface ListEntry {
  kind: "option" | "typed";
  option: ApprovalOption;
}

/** Thứ tự dòng: đề xuất trước, rồi phần còn lại; thêm dòng "dùng chữ đã gõ" khi không trùng. */
export function buildEntries(rows: ApprovalOption[], typed: string): ListEntry[] {
  const entries: ListEntry[] = [
    ...rows.filter((o) => o.suggested === true),
    ...rows.filter((o) => o.suggested !== true),
  ].map((option) => ({ kind: "option", option }));
  if (typed !== "" && !rows.some((o) => o.value === typed)) {
    entries.push({ kind: "typed", option: { value: typed, label: typed } });
  }
  return entries;
}

export const optionDomId = (listId: string, index: number) => `${listId}-opt-${index}`;

const ROW_CLS = cn(
  "w-full rounded-lg px-3 py-2 text-left text-sm text-ink transition",
  "hover:bg-card-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
);

function Group({ text }: { text: string }) {
  return (
    <li role="presentation" className="px-3 pb-1 pt-2 text-xs font-semibold uppercase tracking-wide text-muted">
      {text}
    </li>
  );
}

export function ApprovalOptionList({
  listId, searchId, term, entries, activeIndex, selectedValues, query, onTermChange, onKeyDown,
  onActive, onPick, searchRef,
}: {
  listId: string;
  searchId: string;
  term: string;
  entries: ListEntry[];
  activeIndex: number;
  selectedValues: string[];
  query: UseQueryResult<ApprovalOptionsPage>;
  onTermChange: (term: string) => void;
  onKeyDown: (e: KeyboardEvent<HTMLInputElement>) => void;
  onActive: (index: number) => void;
  onPick: (entry: ListEntry) => void;
  searchRef: Ref<HTMLInputElement>;
}) {
  const reason = typeof query.data?.reason === "string" ? query.data.reason.trim() : "";
  const hasSuggested = entries.some((e) => e.kind === "option" && e.option.suggested === true);
  const firstOther = entries.findIndex((e) => e.kind === "option" && e.option.suggested !== true);
  const listEmpty = !entries.some((e) => e.kind === "option");

  return (
    <div className="absolute z-20 mt-1 w-full rounded-xl border border-line bg-card p-2 shadow-[var(--shadow-card)]">
      <TextInput
        id={searchId}
        ref={searchRef}
        className="w-full"
        role="searchbox"
        aria-label={t(LIST_MSG.searchLabel)}
        aria-controls={listId}
        aria-activedescendant={entries.length > 0 ? optionDomId(listId, activeIndex) : undefined}
        autoComplete="off"
        value={term}
        placeholder={t(LIST_MSG.placeholder)}
        onChange={(e) => onTermChange(e.target.value)}
        onKeyDown={onKeyDown}
      />
      <ul id={listId} role="listbox" aria-label={t(LIST_MSG.results)}
        className="mt-1 max-h-64 scrollbar-ui overflow-auto">
        {query.isLoading && <li className="px-3 py-2"><Spinner label={t(LIST_MSG.searching)} /></li>}
        {query.isError && (
          <li className="px-3 py-2 text-xs text-status-err" role="alert">
            {formatApiError(query.error, t(LIST_MSG.loadError))}
          </li>
        )}
        {query.isSuccess && listEmpty && (reason ? (
          // Server trả 200 + `reason` khi không nạp được nguồn (vd thiếu PAT) — nêu lý do,
          // KHÔNG giả làm "không khớp".
          <li className="px-3 py-2 text-xs text-status-warn" role="status" aria-live="polite" data-i18n="user-content">
            {reason}
          </li>
        ) : (
          <li className="px-3 py-2 text-xs text-muted">{t(LIST_MSG.noMatch)}</li>
        ))}
        {entries.map((entry, i) => {
          const { option } = entry;
          const selected = entry.kind === "option" && selectedValues.includes(option.value);
          return (
            <Fragment key={`${entry.kind}:${option.value}`}>
              {hasSuggested && i === 0 && entry.kind === "option" && option.suggested === true && (
                <Group text={t(LIST_MSG.suggestedTag)} />
              )}
              {hasSuggested && i === firstOther && <Group text={t(LIST_MSG.groupAll)} />}
              <li id={optionDomId(listId, i)} role="option" aria-selected={selected}
                className={cn("rounded-lg", i === activeIndex && "bg-card-2")}
                onMouseEnter={() => onActive(i)}>
                <button type="button" tabIndex={-1} onClick={() => onPick(entry)} className={ROW_CLS}>
                  {entry.kind === "typed" ? (
                    <>
                      <span className="block truncate font-medium">{t(USE_TYPED_LABEL)}: «{option.value}»</span>
                      <span className="block text-xs text-muted">{t(LIST_MSG.typedHint)}</span>
                    </>
                  ) : (
                    <>
                      <span className="flex items-center gap-2">
                        <span className="w-4 shrink-0" aria-hidden="true">
                          {selected && <Check className="h-4 w-4 text-accent" />}
                        </span>
                        {selected && <span className="sr-only">{t(LIST_MSG.selectedMark)}</span>}
                        <span className="truncate font-medium" data-i18n="user-content">{option.label}</span>
                      </span>
                      {option.label !== option.value && (
                        <span className="block pl-6 text-xs text-muted" data-i18n="user-content">{option.value}</span>
                      )}
                    </>
                  )}
                </button>
              </li>
            </Fragment>
          );
        })}
        {query.data?.has_more && <li className="px-3 py-2 text-xs text-muted">{t(LIST_MSG.hasMore)}</li>}
      </ul>
    </div>
  );
}
