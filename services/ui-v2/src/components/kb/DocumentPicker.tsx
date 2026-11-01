/**
 * Ô chọn văn bản bằng cách TÌM theo mã hiệu / tên (spec kb-feedback-wave **R-7**, #13).
 *
 * Thay ô nhập `supersedes_id` dạng số: không ai nhớ ID, và gõ sai một chữ số thì
 * văn bản khác bị cho nghỉ. Gọi `GET /kb/documents?q=` — backend khớp ID chính xác,
 * `doc_code` và `title`, **bỏ dấu 2 chiều** (gõ "quyet dinh" ra "Quyết định").
 *
 * Giá trị ra ngoài vẫn là CHUỖI ID (đúng field Form của backend) — component này
 * chỉ đổi cách CHỌN, không đổi hợp đồng gửi lên.
 */
import { useEffect, useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Search, X } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { cn } from "@/lib/format";
import type { KbDocument } from "@/lib/kbTypes";
import { Spinner, TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  docN: { id: "kb.document-picker.doc-n", defaultMessage: "Văn bản #{id}", description: "Tên thay thế" },
  clearAria: { id: "kb.document-picker.clear-aria", defaultMessage: "Bỏ chọn văn bản {line}", description: "aria-label" },
  ph: { id: "kb.document-picker.ph", defaultMessage: "Gõ mã hiệu hoặc tên văn bản…", description: "Placeholder" },
  results: { id: "kb.document-picker.results", defaultMessage: "Kết quả tìm văn bản", description: "aria-label" },
  searching: { id: "kb.document-picker.searching", defaultMessage: "Đang tìm…", description: "Spinner" },
  error: { id: "kb.document-picker.error", defaultMessage: "Không tìm được — có thể bạn thiếu quyền kb.admin.", description: "Lỗi" },
  none: { id: "kb.document-picker.none", defaultMessage: "Không có văn bản nào khớp.", description: "Rỗng" },
  effective: { id: "kb.document-picker.effective", defaultMessage: " · hiệu lực từ {d}", description: "Hậu tố" },
});

/** Số kết quả gợi ý — đủ để chọn, không biến ô tìm thành bảng thứ hai. */
const SUGGEST_LIMIT = 20;

/** Chờ người dùng gõ xong mới gọi API (mỗi phím một request là tự DDoS). */
const DEBOUNCE_MS = 300;

function docLine(d: KbDocument): string {
  return [d.doc_code, d.title].filter(Boolean).join(" · ") || t(MSG.docN, { id: d.id });
}

export function DocumentPicker({
  value, onChange, label, hint,
}: {
  /** ID đang chọn, dạng chuỗi ("" = chưa chọn). */
  value: string;
  onChange: (id: string) => void;
  label: string;
  hint?: string;
}) {
  const inputId = useId();
  const listId = `${inputId}-list`;
  const [term, setTerm] = useState("");
  const [debounced, setDebounced] = useState("");
  const [picked, setPicked] = useState<KbDocument | null>(null);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(term.trim()), DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [term]);

  const results = useQuery({
    queryKey: ["kb", "documents", "search", debounced],
    queryFn: () => kbApi.listDocuments({ q: debounced, limit: SUGGEST_LIMIT }),
    // Một chữ thì kết quả vô nghĩa; chờ tới khi gõ đủ để lọc được.
    enabled: debounced.length >= 2 && !picked,
  });

  const rows = results.data?.documents ?? [];
  const open = !picked && debounced.length >= 2;

  const pick = (d: KbDocument) => {
    setPicked(d);
    setTerm("");
    onChange(String(d.id));
  };

  const clear = () => {
    setPicked(null);
    setTerm("");
    onChange("");
  };

  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={inputId} className="text-sm font-medium text-ink">{label}</label>

      {picked ? (
        <div className="flex items-center gap-2 rounded-xl border border-line bg-card-2 px-3 py-2">
          <span className="min-w-0 flex-1 truncate text-sm text-ink">
            <span data-i18n="user-content">{docLine(picked)}</span> <span className="text-muted">· #{picked.id}</span>
          </span>
          <button
            type="button"
            onClick={clear}
            aria-label={t(MSG.clearAria, { line: docLine(picked) })}
            className="rounded-lg p-1 text-muted transition hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      ) : (
        <div className="relative">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
            aria-hidden="true"
          />
          <TextInput
            id={inputId}
            className="w-full pl-9"
            role="combobox"
            aria-expanded={open}
            aria-controls={listId}
            aria-autocomplete="list"
            autoComplete="off"
            value={term}
            onChange={(e) => setTerm(e.target.value)}
            placeholder={t(MSG.ph)}
          />
          {open && (
            <ul
              id={listId}
              role="listbox"
              aria-label={t(MSG.results)}
              className="absolute z-20 mt-1 max-h-64 w-full scrollbar-ui overflow-auto rounded-xl border border-line bg-card p-1 shadow-[var(--shadow-card)]"
            >
              {results.isLoading && <li className="px-3 py-2"><Spinner label={t(MSG.searching)} /></li>}
              {results.isError && (
                <li className="px-3 py-2 text-xs text-status-err">
                  {t(MSG.error)}
                </li>
              )}
              {!results.isLoading && !results.isError && rows.length === 0 && (
                <li className="px-3 py-2 text-xs text-muted">{t(MSG.none)}</li>
              )}
              {rows.map((d) => (
                <li key={d.id} role="option" aria-selected={String(d.id) === value}>
                  <button
                    type="button"
                    onClick={() => pick(d)}
                    className={cn(
                      "w-full rounded-lg px-3 py-2 text-left text-sm text-ink transition",
                      "hover:bg-card-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                    )}
                  >
                    <span className="block truncate font-medium" data-i18n="user-content">{docLine(d)}</span>
                    <span className="block text-xs text-muted">
                      #{d.id}
                      {d.effective_from ? t(MSG.effective, { d: d.effective_from }) : ""}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {hint && <p className="text-xs text-muted">{hint}</p>}
    </div>
  );
}
