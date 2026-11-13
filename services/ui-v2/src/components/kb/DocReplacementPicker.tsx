/**
 * Ô "Văn bản thay thế" lúc tải lên (spec kb-doc-faq-lifecycle UC8, R-11, BR-09): người
 * tải lên CHỌN văn bản cũ — không còn tự thay theo số hiệu. Tìm theo mã hiệu / tên
 * (`GET /kb/documents?q=`, bỏ dấu 2 chiều, cùng khuôn `DocumentPicker`).
 *
 * Chỉ văn bản Chờ hiệu lực / Hiệu lực chọn được (đúng điều kiện server kiểm ở upload);
 * các văn bản khác vẫn hiện, bị khoá kèm trạng thái để người dùng hiểu vì sao. "Đang có
 * bản thay thế khác" (BR-09) chỉ server biết ⇒ 409 `REPLACEMENT_IN_PROGRESS` lúc gửi.
 * Chọn xong, văn bản cũ CHƯA bị thay: Cấp 2 xác nhận ở văn bản mới.
 */
import { useEffect, useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Search, X } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { cn } from "@/lib/format";
import { docLifecycleLabel } from "@/lib/kbLabels";
import type { KbLifecycleDocument } from "@/lib/kbDocTypes";
import { Spinner, TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  docN: { id: "kb.doc-replacement-picker.doc-n", defaultMessage: "Văn bản #{id}", description: "Tên thay thế" },
  label: { id: "kb.doc-replacement-picker.label", defaultMessage: "Thay cho văn bản", description: "Nhãn" },
  clearAria: { id: "kb.doc-replacement-picker.clear-aria", defaultMessage: "Bỏ chọn văn bản {line}", description: "aria-label" },
  ph: { id: "kb.doc-replacement-picker.ph", defaultMessage: "Gõ mã hiệu hoặc tên văn bản cũ…", description: "Placeholder" },
  list: { id: "kb.doc-replacement-picker.list", defaultMessage: "Văn bản có thể bị thay", description: "aria-label" },
  searching: { id: "kb.doc-replacement-picker.searching", defaultMessage: "Đang tìm…", description: "Spinner" },
  searchError: { id: "kb.doc-replacement-picker.search-error", defaultMessage: "Không tìm được văn bản.", description: "Lỗi" },
  none: { id: "kb.doc-replacement-picker.none", defaultMessage: "Không có văn bản nào khớp.", description: "Rỗng" },
  notPickable: { id: "kb.doc-replacement-picker.not-pickable", defaultMessage: " — không chọn được", description: "Hậu tố (giữ dấu cách đầu)" },
  hint: { id: "kb.doc-replacement-picker.hint", defaultMessage: "Chỉ chọn được văn bản Chờ hiệu lực / Hiệu lực. Văn bản cũ chỉ bị thay sau khi Cấp 2 xác nhận ở văn bản mới.", description: "Gợi ý" },
});

const SUGGEST_LIMIT = 20;
const DEBOUNCE_MS = 300;
/** Trạng thái văn bản cũ được phép bị thay (BR-09 — server kiểm lại). */
const ELIGIBLE = new Set(["pending_effective", "effective"]);

function docLine(d: KbLifecycleDocument): string {
  return [d.display_code ?? d.doc_code, d.title].filter(Boolean).join(" · ") || t(MSG.docN, { id: d.id });
}

export function DocReplacementPicker({
  value, label, onChange,
}: {
  value: string;
  /** Nhãn của `value` khi nó được chọn từ NGOÀI ô (vd "Chọn … làm văn bản thay thế" ở cảnh báo trùng). */
  label?: string;
  onChange: (id: string, label?: string) => void;
}) {
  const inputId = useId();
  const listId = `${inputId}-list`;
  const [term, setTerm] = useState("");
  const [debounced, setDebounced] = useState("");
  const [picked, setPicked] = useState<{ id: number; line: string } | null>(null);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(term.trim()), DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [term]);

  // Form dọn giá trị sau khi gửi ⇒ bỏ chọn theo; giá trị đặt từ ngoài ⇒ hiện nhãn đi kèm.
  useEffect(() => {
    if (!value) setPicked(null);
    else setPicked((cur) => (cur && String(cur.id) === value ? cur
      : { id: Number(value), line: label || t(MSG.docN, { id: value }) }));
  }, [value, label]);

  const results = useQuery({
    queryKey: ["kb", "documents", "search", debounced],
    queryFn: () => kbApi.listDocuments({ q: debounced, limit: SUGGEST_LIMIT }),
    enabled: debounced.length >= 2 && !picked,
  });
  const rows = results.data?.documents ?? [];
  const open = !picked && debounced.length >= 2;

  const pick = (d: KbLifecycleDocument) => {
    const line = docLine(d);
    setPicked({ id: d.id, line });
    setTerm("");
    onChange(String(d.id), line);
  };

  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={inputId} className="text-sm font-medium text-ink">{t(MSG.label)}</label>
      {picked ? (
        <div className="flex items-center gap-2 rounded-xl border border-line bg-card-2 px-3 py-2">
          <span className="min-w-0 flex-1 truncate text-sm text-ink" data-i18n="user-content">
            {picked.line} <span className="text-muted">· #{picked.id}</span>
          </span>
          <button
            type="button"
            onClick={() => { setPicked(null); onChange(""); }}
            aria-label={t(MSG.clearAria, { line: picked.line })}
            className="rounded-lg p-1 text-muted hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      ) : (
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" aria-hidden="true" />
          <TextInput
            id={inputId} className="w-full pl-9" role="combobox" aria-expanded={open}
            aria-controls={listId} aria-autocomplete="list" autoComplete="off"
            value={term} onChange={(e) => setTerm(e.target.value)}
            placeholder={t(MSG.ph)}
          />
          {open && (
            <ul
              id={listId} role="listbox" aria-label={t(MSG.list)}
              className="absolute z-20 mt-1 max-h-64 w-full scrollbar-ui overflow-auto rounded-xl border border-line bg-card p-1 shadow-[var(--shadow-card)]"
            >
              {results.isLoading && <li className="px-3 py-2"><Spinner label={t(MSG.searching)} /></li>}
              {results.isError && <li className="px-3 py-2 text-xs text-status-err">{t(MSG.searchError)}</li>}
              {!results.isLoading && !results.isError && rows.length === 0 && (
                <li className="px-3 py-2 text-xs text-muted">{t(MSG.none)}</li>
              )}
              {rows.map((d) => {
                const ok = ELIGIBLE.has(d.lifecycle_status ?? "");
                return (
                  <li key={d.id} role="option" aria-selected={String(d.id) === value} aria-disabled={!ok}>
                    <button
                      type="button" disabled={!ok} onClick={() => pick(d)}
                      className={cn(
                        "w-full rounded-lg px-3 py-2 text-left text-sm text-ink transition disabled:opacity-50",
                        "hover:bg-card-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                      )}
                    >
                      <span className="block truncate font-medium" data-i18n="user-content">{docLine(d)}</span>
                      <span className="block text-xs text-muted">
                        #{d.id} · {docLifecycleLabel(d.lifecycle_status).text}
                        {ok ? "" : t(MSG.notPickable)}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}
      <p className="text-xs text-muted">
        {t(MSG.hint)}
      </p>
    </div>
  );
}
