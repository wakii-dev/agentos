/**
 * Ô chọn có tìm cho một ô sửa được của phiếu duyệt (spec access-request-chat-self-service
 * R-6/R-10): lựa chọn do server nạp từ hệ thống gốc bằng PAT của người duyệt
 * (`approvalAmendmentsApi.options`), không có danh sách chép tay ở FE. Cùng khuôn với
 * `components/kb/DocumentPicker.tsx` (combobox + listbox, gõ xong mới gọi API).
 *
 * Danh sách chỉ là ĐỀ XUẤT (R-11, T-22): chữ đã gõ mà không trùng giá trị nào có một dòng
 * "Dùng giá trị đã gõ" — kể cả khi danh sách rỗng hay không nạp được. Chữ gõ mà chưa chọn
 * được báo lên nơi gọi (`onTermChange`) để hộp duyệt không âm thầm bỏ nó.
 */
import { useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useDebouncedValue } from "@/lib/kbDebounce";
import { formatApiError } from "@/lib/teachErrors";
import { USE_TYPED_LABEL, approvalAmendmentsApi, type ApprovalOption } from "@/lib/approvalAmendments";
import { cn } from "@/lib/format";
import { Spinner, TextInput } from "@/components/ui";

export function ApprovalOptionPicker({
  approvalId, inputName, inputId, value, disabled, describedBy, invalid, onPick, onTermChange,
}: {
  approvalId: string;
  inputName: string;
  /** `id` của ô gõ tìm — `<label htmlFor>` của nơi gọi trỏ vào đây. */
  inputId: string;
  value: string;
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
    queryKey: ["approvals", approvalId, "options", inputName, q],
    queryFn: () => approvalAmendmentsApi.options(approvalId, inputName, q),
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

  function pick(option: ApprovalOption) {
    onPick(option);
    changeTerm("");
    setOpen(false);
  }

  return (
    <div className="relative">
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
        placeholder={value ? `Đang chọn: ${value} — gõ để tìm giá trị khác…` : "Gõ để tìm…"}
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
        <ul id={listId} role="listbox" aria-label="Kết quả tìm"
          className="absolute z-20 mt-1 max-h-64 w-full overflow-auto rounded-xl border border-line bg-card p-1 shadow-[var(--shadow-card)]">
          {results.isLoading && <li className="px-3 py-2"><Spinner label="Đang tìm…" /></li>}
          {results.isError && (
            <li className="px-3 py-2 text-xs text-status-err" role="alert">
              {formatApiError(results.error, "Không tải được lựa chọn — kiểm tra kết nối cá nhân của bạn rồi thử lại.")}
            </li>
          )}
          {results.isSuccess && rows.length === 0 && (reason ? (
            // Server trả 200 + `reason` khi không nạp được nguồn (vd thiếu PAT) — nêu lý do,
            // KHÔNG giả làm "không khớp".
            <li className="px-3 py-2 text-xs text-status-warn" role="status" aria-live="polite">
              {reason}
            </li>
          ) : (
            <li className="px-3 py-2 text-xs text-muted">Không có lựa chọn nào khớp.</li>
          ))}
          {rows.map((option) => (
            <li key={option.value} role="option" aria-selected={option.value === value}>
              <button type="button" onClick={() => pick(option)}
                className={cn(
                  "w-full rounded-lg px-3 py-2 text-left text-sm text-ink transition",
                  "hover:bg-card-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                )}>
                <span className="block truncate font-medium">{option.label}</span>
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
                <span className="block truncate font-medium">{USE_TYPED_LABEL}: «{typed}»</span>
                <span className="block text-xs text-muted">Danh sách chỉ là đề xuất — giá trị được kiểm lại khi chạy.</span>
              </button>
            </li>
          )}
          {results.data?.has_more && (
            <li className="px-3 py-2 text-xs text-muted">Còn nữa — gõ thêm để thu hẹp.</li>
          )}
        </ul>
      )}
    </div>
  );
}
