/**
 * Ô tìm kiếm CHUẨN của ui-v2 (landmark `role="search"`, nhãn, nút ✕, Esc xoá): màn mới dùng cái này,
 * KHÔNG tự viết `type="search"` (các ô inline cũ ở Audit/KB/Runs… đã gộp về đây, #1695). Người gọi giữ giá trị
 * đang gõ, tự debounce (`useDebouncedCommit`) trước khi đẩy lên URL/API và đồng bộ ngược khi giá trị đổi
 * từ ngoài. Xoá bằng ✕ trả focus về ô nhập (nút ✕ biến mất khi ô rỗng, focus không được rơi về body).
 */
import { useId, useRef, type ReactNode } from "react";
import { Search, X } from "lucide-react";
import { TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  clear: { id: "shell.search-box.clear", defaultMessage: "Xoá nội dung tìm kiếm", description: "aria-label/tooltip nút xoá ô tìm kiếm" },
});

export function SearchBox({ label, value, onChange, placeholder, className, hideLabel, labelAction }: {
  label: string;
  value: string;
  onChange: (next: string) => void;
  placeholder?: string;
  className?: string;
  /** Nhãn chỉ cho trình đọc màn hình (vd. ô nằm trong thanh công cụ đã có ngữ cảnh). */
  hideLabel?: boolean;
  /** Nút phụ cùng hàng với nhãn (đẩy sang phải). Không truyền ⇒ hành vi cũ. */
  labelAction?: ReactNode;
}) {
  const id = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  return (
    <div role="search" className={className}>
      {labelAction ? (
        <div className="flex items-center justify-between">
          <label htmlFor={id} className={hideLabel ? "sr-only" : "text-xs font-medium text-ink"}>{label}</label>
          {labelAction}
        </div>
      ) : (
        <label htmlFor={id} className={hideLabel ? "sr-only" : "text-xs font-medium text-ink"}>{label}</label>
      )}
      <div className="relative mt-1">
        <Search
          className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
          aria-hidden="true"
        />
        <TextInput
          id={id}
          ref={inputRef}
          type="search"
          className="w-full pl-9 pr-9 [&::-webkit-search-cancel-button]:hidden"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Escape" && value) { e.preventDefault(); onChange(""); } }}
          placeholder={placeholder}
          autoComplete="off"
        />
        {value && (
          <button
            type="button"
            onClick={() => { onChange(""); inputRef.current?.focus(); }}
            aria-label={t(MSG.clear)}
            title={t(MSG.clear)}
            className="absolute right-2 top-1/2 grid h-6 w-6 -translate-y-1/2 place-items-center rounded-full text-muted transition hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
      </div>
    </div>
  );
}
