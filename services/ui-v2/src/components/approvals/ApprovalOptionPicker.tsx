/**
 * Ô chọn có tìm cho một ô sửa được của phiếu duyệt (spec access-request-chat-self-service
 * R-6/R-10; hình dạng dropdown: spec approval-picker-dropdown R-1..R-4, R-9): lựa chọn do
 * server nạp từ hệ thống gốc bằng PAT của người duyệt (`approvalAmendmentsApi.options`),
 * không có danh sách chép tay ở FE. Khi đóng là một nút hiện NGƯỜI ĐANG CHỌN (tên đậm, mã
 * nhỏ, nhãn nguồn, mũi tên ▾); mở ra là khung có ô tìm (`ApprovalOptionList`). Mẫu bàn phím:
 * WAI-ARIA APG "select-only combobox" (focus ở ô tìm, `aria-activedescendant`).
 *
 * Danh sách chỉ là ĐỀ XUẤT (R-11, T-22): chữ đã gõ mà không trùng giá trị nào có một dòng
 * "Dùng giá trị đã gõ" — kể cả khi danh sách rỗng hay không nạp được. Chữ gõ mà chưa chọn
 * được báo lên nơi gọi (`onTermChange`) để hộp duyệt không âm thầm bỏ nó (đóng khung KHÔNG
 * xoá chữ đó).
 */
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown } from "lucide-react";
import { defineMessages, t } from "@/lib/i18n";
import { useDebouncedValue } from "@/lib/kbDebounce";
import { OFF_SUGGESTED_LABEL, approvalAmendmentsApi, type ApprovalOption } from "@/lib/approvalAmendments";
import { cn } from "@/lib/format";
import { Badge } from "@/components/ui";
import {
  ApprovalOptionList, LIST_MSG, buildEntries, optionDomId, type ListEntry,
} from "@/components/approvals/ApprovalOptionList";

const MSG = defineMessages({
  choose: { id: "work.approvals.picker.choose", defaultMessage: "— Chọn —", description: "Chữ của ô chọn khi chưa chọn giá trị nào" },
  add: { id: "work.approvals.picker.add", defaultMessage: "+ Thêm", description: "Chữ nút mở danh sách của ô nhiều giá trị (thêm một giá trị)" },
});

export function ApprovalOptionPicker({
  approvalId, inputName, inputId, value, valueLabel, tag, selectedValues, mode = "single",
  values, disabled, describedBy, invalid, onPick, onTermChange,
}: {
  approvalId: string;
  inputName: string;
  /** `id` của nút ô chọn — `<label htmlFor>` của nơi gọi trỏ vào đây. */
  inputId: string;
  /** Giá trị đang chọn ("" = chưa chọn; ô `add` luôn để rỗng). */
  value: string;
  /** Tên của `value` khi biết (`labels`); vắng ⇒ chỉ hiện mã. Không bao giờ đoán. */
  valueLabel?: string | null;
  /** Nhãn nguồn của giá trị đang chọn: quy trình đề xuất / nằm ngoài đề xuất (R-2). */
  tag?: "suggested" | "off" | null;
  /** Các giá trị được đánh dấu ✓ trong danh sách (mặc định `[value]`; ô `add` = các giá trị đã thêm). */
  selectedValues?: string[];
  /** `single` = chọn một giá trị; `add` = nút "+ Thêm" của ô nhiều giá trị (R-6). */
  mode?: "single" | "add";
  /** Các ô đang sửa trên phiếu — danh sách phụ thuộc ô khác đọc theo đó (#1831). */
  values?: Record<string, string>;
  disabled?: boolean;
  describedBy?: string;
  invalid?: boolean;
  onPick: (option: ApprovalOption) => void;
  /** Chữ đang gõ trong ô tìm (rỗng sau khi chọn) — chữ chưa chọn không được mất âm thầm. */
  onTermChange?: (term: string) => void;
}) {
  const uid = useId();
  const listId = `${uid}-list`;
  const searchId = `${uid}-search`;
  const triggerRef = useRef<HTMLButtonElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const [term, setTerm] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const q = useDebouncedValue(term.trim());

  const results = useQuery({
    queryKey: ["approvals", approvalId, "options", inputName, q, values ?? {}],
    queryFn: () => approvalAmendmentsApi.options(approvalId, inputName, q, values),
    enabled: open,
    retry: false,
  });
  const rows = useMemo(() => results.data?.items ?? [], [results.data]);
  const typed = term.trim();
  const entries = useMemo(() => buildEntries(rows, typed), [rows, typed]);
  const selectedKey = (selectedValues ?? (value ? [value] : [])).join("\n");
  const selected = useMemo(() => (selectedKey ? selectedKey.split("\n") : []), [selectedKey]);
  const hasSuggested = rows.some((option) => option.suggested === true);
  const activeIndex = Math.min(active, Math.max(entries.length - 1, 0));

  // Mở / có kết quả mới ⇒ nổi bật giá trị đang chọn (nếu có trong danh sách), không thì dòng đầu.
  useEffect(() => {
    if (!open) return;
    const at = entries.findIndex((e) => e.kind === "option" && selected.includes(e.option.value));
    setActive(Math.max(at, 0));
  }, [open, entries, selected]);

  useEffect(() => {
    if (open) searchRef.current?.focus();
  }, [open]);

  useEffect(() => {
    if (open && entries.length > 0) {
      document.getElementById(optionDomId(listId, activeIndex))?.scrollIntoView?.({ block: "nearest" });
    }
  }, [open, entries.length, activeIndex, listId]);

  function changeTerm(next: string) {
    setTerm(next);
    onTermChange?.(next);
  }

  function close(returnFocus: boolean) {
    setOpen(false);
    if (returnFocus) triggerRef.current?.focus();
  }

  function pick(entry: ListEntry) {
    const { option } = entry;
    // có đề xuất mà chọn giá trị khác ⇒ `suggested: false` để nơi gọi gắn cờ (R-11)
    onPick(hasSuggested ? { ...option, suggested: option.suggested === true } : option);
    changeTerm("");
    close(true);
  }

  function onSearchKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive(Math.min(activeIndex + 1, entries.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive(Math.max(activeIndex - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (entries[activeIndex]) pick(entries[activeIndex]);
    } else if (e.key === "Escape") {
      e.stopPropagation(); // đóng danh sách, không đóng cả hộp duyệt
      close(true);
    } else if (e.key === "Tab") {
      setOpen(false);
    }
  }

  const adding = mode === "add";
  return (
    // Focus rời khỏi cả nút lẫn khung (bấm ra ngoài, Tab đi) ⇒ đóng danh sách (#1968).
    <div className="relative" onBlur={(e) => {
      if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOpen(false);
    }}>
      <button
        ref={triggerRef}
        id={inputId}
        type="button"
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        aria-activedescendant={open && entries.length > 0 ? optionDomId(listId, activeIndex) : undefined}
        aria-describedby={describedBy}
        aria-invalid={invalid ? true : undefined}
        disabled={disabled}
        // Safari / Firefox (macOS) do not focus a button on click: without this the search box
        // would blur first (closing the list) and the click would then reopen it
        onMouseDown={(e) => { if (open) e.preventDefault(); }}
        onClick={() => setOpen((v) => !v)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            setOpen(true);
          }
        }}
        className={cn(
          "flex w-full items-center gap-2 rounded-xl border bg-card-2 px-3 py-2 text-left text-sm text-ink transition duration-200",
          "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-60",
          open ? "border-accent" : "border-line",
        )}>
        <span className="min-w-0 flex-1 truncate">
          {adding ? <span className="text-muted">{t(MSG.add)}</span> : value ? (
            <>
              <span className="font-semibold" data-i18n="user-content">{valueLabel ?? value}</span>
              {valueLabel && <span className="ml-2 text-xs text-muted" data-i18n="user-content">{value}</span>}
            </>
          ) : <span className="text-muted">{t(MSG.choose)}</span>}
        </span>
        {!adding && value && tag === "suggested" && (
          <Badge className="bg-status-ok-bg text-status-ok">{t(LIST_MSG.suggestedTag)}</Badge>
        )}
        {!adding && value && tag === "off" && (
          <Badge className="bg-status-warn-bg text-status-warn">{t(OFF_SUGGESTED_LABEL)}</Badge>
        )}
        <ChevronDown className={cn("h-4 w-4 shrink-0 text-muted transition", open && "rotate-180")} aria-hidden="true" />
      </button>
      {open && (
        // giữ focus ở ô tìm khi bấm vào dòng (một số trình duyệt không focus nút khi click)
        <div onMouseDown={(e) => { if ((e.target as HTMLElement).tagName !== "INPUT") e.preventDefault(); }}>
          <ApprovalOptionList listId={listId} searchId={searchId} term={term} entries={entries}
            activeIndex={activeIndex} selectedValues={selected} query={results}
            onTermChange={changeTerm} onKeyDown={onSearchKey} onActive={setActive} onPick={pick}
            searchRef={searchRef} />
        </div>
      )}
    </div>
  );
}
