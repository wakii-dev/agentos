/**
 * Ô chọn có tìm cho một ô sửa được của phiếu duyệt (spec access-request-chat-self-service
 * R-6/R-10): lựa chọn do server nạp từ hệ thống gốc bằng PAT của người duyệt
 * (`approvalAmendmentsApi.options`), không có danh sách chép tay ở FE. Giá trị quy trình đề xuất
 * (`suggested: true`) đứng đầu, có nhãn "Đề xuất" (R-11). Cùng khuôn với
 * `components/kb/DocumentPicker.tsx` (combobox + listbox, gõ xong mới gọi API).
 *
 * Danh sách chỉ là ĐỀ XUẤT (R-11, T-22): chữ đã gõ mà không trùng giá trị nào có một dòng
 * "Dùng giá trị đã gõ" — kể cả khi danh sách rỗng hay không nạp được. Chữ gõ mà chưa chọn
 * được báo lên nơi gọi (`onTermChange`) để hộp duyệt không âm thầm bỏ nó.
 */
import { useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { defineMessages, t } from "@/lib/i18n";
import { useDebouncedValue } from "@/lib/kbDebounce";
import { formatApiError } from "@/lib/teachErrors";
import { USE_TYPED_LABEL, approvalAmendmentsApi, type ApprovalOption } from "@/lib/approvalAmendments";
import { cn } from "@/lib/format";
import { Badge, Spinner, TextInput } from "@/components/ui";

const MSG = defineMessages({
  placeholderSelected: { id: "work.approvals.picker.placeholder-selected", defaultMessage: "Đang chọn: {value} — gõ để tìm giá trị khác…", description: "Placeholder ô tìm khi đã có giá trị; {value} = giá trị đang chọn" },
  placeholder: { id: "work.approvals.picker.placeholder", defaultMessage: "Gõ để tìm…", description: "Placeholder ô tìm lựa chọn" },
  results: { id: "work.approvals.picker.results", defaultMessage: "Kết quả tìm", description: "aria-label danh sách kết quả tìm" },
  searching: { id: "work.approvals.picker.searching", defaultMessage: "Đang tìm…", description: "Spinner khi đang tìm lựa chọn" },
  loadError: { id: "work.approvals.picker.load-error", defaultMessage: "Không tải được lựa chọn — kiểm tra kết nối cá nhân của bạn rồi thử lại.", description: "Lỗi khi nạp lựa chọn từ server" },
  noMatch: { id: "work.approvals.picker.no-match", defaultMessage: "Không có lựa chọn nào khớp.", description: "Không có lựa chọn khớp chữ đã gõ" },
  typedHint: { id: "work.approvals.picker.typed-hint", defaultMessage: "Danh sách chỉ là đề xuất — giá trị được kiểm lại khi chạy.", description: "Ghi chú dưới dòng Dùng giá trị đã gõ" },
  suggestedTag: { id: "work.approvals.picker.suggested", defaultMessage: "Đề xuất", description: "Nhãn trên lựa chọn do quy trình đề xuất (đứng đầu danh sách)" },
  hasMore: { id: "work.approvals.picker.has-more", defaultMessage: "Còn nữa — gõ thêm để thu hẹp.", description: "Còn nhiều kết quả hơn — gõ thêm để lọc" },
});

export function ApprovalOptionPicker({
  approvalId, inputName, inputId, value, values, disabled, describedBy, invalid, onPick, onTermChange,
}: {
  approvalId: string;
  inputName: string;
  /** `id` của ô gõ tìm — `<label htmlFor>` của nơi gọi trỏ vào đây. */
  inputId: string;
  value: string;
  /** Các ô đang sửa trên phiếu — danh sách phụ thuộc ô khác đọc theo đó (#1831). */
  values?: Record<string, string>;
  disabled?: boolean;
  describedBy?: string;
  invalid?: boolean;
  onPick: (option: ApprovalOption) => void;
  /** Chữ đang gõ trong ô tìm (rỗng sau khi chọn) — chữ chưa chọn không được mất âm thầm. */
  onTermChange?: (term: string) => void;
}) {
  const listId = `${useId()}-list`;
  const [term, setTerm] = useState("");
  const [open, setOpen] = useState(false);
  const q = useDebouncedValue(term.trim());

  const results = useQuery({
    queryKey: ["approvals", approvalId, "options", inputName, q, values ?? {}],
    queryFn: () => approvalAmendmentsApi.options(approvalId, inputName, q, values),
    enabled: open,
    retry: false,
  });
  const rows = results.data?.items ?? [];
  const reason = typeof results.data?.reason === "string" ? results.data.reason.trim() : "";
  const typed = term.trim();
  const offerTyped = typed !== "" && !rows.some((option) => option.value === typed);

  function changeTerm(next: string) {
    setTerm(next);
    onTermChange?.(next);
  }

  const hasSuggested = rows.some((option) => option.suggested === true);

  function pick(option: ApprovalOption) {
    // có đề xuất mà chọn giá trị khác ⇒ `suggested: false` để nơi gọi gắn cờ (R-11)
    onPick(hasSuggested ? { ...option, suggested: option.suggested === true } : option);
    changeTerm("");
    setOpen(false);
  }

  return (
    // Focus rời khỏi cả ô tìm lẫn danh sách (bấm ra ngoài, Tab đi) ⇒ đóng danh sách (#1968).
    <div className="relative" onBlur={(e) => {
      if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOpen(false);
    }}>
      <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
        aria-hidden="true" />
      <TextInput
        id={inputId}
        className="w-full pl-9"
        role="combobox"
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-describedby={describedBy}
        aria-invalid={invalid ? true : undefined}
        autoComplete="off"
        disabled={disabled}
        value={term}
        placeholder={value ? t(MSG.placeholderSelected, { value }) : t(MSG.placeholder)}
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          changeTerm(e.target.value);
          setOpen(true);
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape" && open) {
            e.stopPropagation(); // đóng danh sách, không đóng cả hộp duyệt
            setOpen(false);
          }
        }}
      />
      {open && (
        <ul id={listId} role="listbox" aria-label={t(MSG.results)}
          className="absolute z-20 mt-1 max-h-64 w-full scrollbar-ui overflow-auto rounded-xl border border-line bg-card p-1 shadow-[var(--shadow-card)]">
          {results.isLoading && <li className="px-3 py-2"><Spinner label={t(MSG.searching)} /></li>}
          {results.isError && (
            <li className="px-3 py-2 text-xs text-status-err" role="alert">
              {formatApiError(results.error, t(MSG.loadError))}
            </li>
          )}
          {results.isSuccess && rows.length === 0 && (reason ? (
            // Server trả 200 + `reason` khi không nạp được nguồn (vd thiếu PAT) — nêu lý do,
            // KHÔNG giả làm "không khớp".
            <li className="px-3 py-2 text-xs text-status-warn" role="status" aria-live="polite" data-i18n="user-content">
              {reason}
            </li>
          ) : (
            <li className="px-3 py-2 text-xs text-muted">{t(MSG.noMatch)}</li>
          ))}
          {rows.map((option) => (
            <li key={option.value} role="option" aria-selected={option.value === value}>
              <button type="button" onClick={() => pick(option)}
                className={cn(
                  "w-full rounded-lg px-3 py-2 text-left text-sm text-ink transition",
                  "hover:bg-card-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                )}>
                <span className="flex items-center gap-2">
                  <span className="truncate font-medium" data-i18n="user-content">{option.label}</span>
                  {option.suggested && (
                    <Badge className="bg-status-ok-bg text-status-ok">{t(MSG.suggestedTag)}</Badge>
                  )}
                </span>
                {option.label !== option.value && <span className="block text-xs text-muted">{option.value}</span>}
              </button>
            </li>
          ))}
          {offerTyped && (
            <li role="option" aria-selected={false}>
              <button type="button" onClick={() => pick({ value: typed, label: typed })}
                className={cn(
                  "w-full rounded-lg px-3 py-2 text-left text-sm text-ink transition",
                  "hover:bg-card-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                )}>
                <span className="block truncate font-medium">{t(USE_TYPED_LABEL)}: «{typed}»</span>
                <span className="block text-xs text-muted">{t(MSG.typedHint)}</span>
              </button>
            </li>
          )}
          {results.data?.has_more && (
            <li className="px-3 py-2 text-xs text-muted">{t(MSG.hasMore)}</li>
          )}
        </ul>
      )}
    </div>
  );
}
