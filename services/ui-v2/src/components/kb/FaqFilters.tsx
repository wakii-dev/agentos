/**
 * Thanh lọc tab FAQ (spec kb-feedback-wave **R-6** · **R-12** · wave-4 **R-25**).
 *
 * Trạng thái lấy từ `statuses` mà `GET /kb/faq` trả kèm dữ liệu — FE **không**
 * hardcode từ vựng (backend thêm trạng thái mới là màn này có ngay; hai bản copy là
 * cách chúng lệch nhau). Lọc theo VĂN BẢN dùng lại ô tìm của R-7 thay vì nhập ID.
 *
 * R-25 — **MỘT** ô tìm: gõ số thuần là tra theo MÃ FAQ, gõ chữ là tìm trong câu
 * hỏi/đáp án. Cả hai đi qua đúng tham số `q` (backend quyết cách khớp), nên không có
 * ô `?id=` và không có đường tìm thứ hai.
 */
import { useEffect, useId, useState } from "react";
import { Search } from "lucide-react";
import { faqStatusLabel } from "@/lib/kbFaqApi";
import type { KbFaqFilters } from "@/lib/kbFaqApi";
import type { KbCategory } from "@/lib/kbDocTypes";
import { TextInput } from "@/components/ui";
import { DocumentPicker } from "@/components/kb/DocumentPicker";

const DEBOUNCE_MS = 300;

const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

export function FaqFilters({
  value, onChange, statuses, categories,
}: {
  value: KbFaqFilters;
  onChange: (next: KbFaqFilters) => void;
  /** Từ vựng trạng thái do backend gửi kèm danh sách. */
  statuses: string[];
  categories: KbCategory[];
}) {
  const ids = useId();
  const [term, setTerm] = useState(value.q ?? "");

  useEffect(() => {
    const t = setTimeout(() => {
      const next = term.trim();
      if (next !== (value.q ?? "")) onChange({ ...value, q: next || undefined });
    }, DEBOUNCE_MS);
    return () => clearTimeout(t);
    // Chỉ phản ứng với chữ người dùng gõ (xem DocumentFilters).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [term]);

  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="min-w-56 flex-1">
        <label htmlFor={`${ids}-q`} className="text-xs font-medium text-ink">
          Tìm theo mã, câu hỏi hoặc đáp án
        </label>
        <div className="relative mt-1">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
            aria-hidden="true"
          />
          <TextInput
            id={`${ids}-q`}
            className="w-full pl-9"
            value={term}
            onChange={(e) => setTerm(e.target.value)}
            placeholder="Nhập mã FAQ hoặc từ khoá trong câu hỏi / đáp án…"
            data-testid="faq-search"
          />
        </div>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-status`} className="text-xs font-medium text-ink">Trạng thái</label>
        <select
          id={`${ids}-status`}
          className={SELECT_CLS}
          value={value.status ?? ""}
          onChange={(e) => onChange({ ...value, status: e.target.value || undefined })}
        >
          <option value="">Mọi trạng thái</option>
          {statuses.map((s) => (
            <option key={s} value={s}>{faqStatusLabel(s)}</option>
          ))}
        </select>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-category`} className="text-xs font-medium text-ink">Danh mục</label>
        <select
          id={`${ids}-category`}
          className={SELECT_CLS}
          value={value.category_id ?? ""}
          onChange={(e) =>
            onChange({ ...value, category_id: e.target.value ? Number(e.target.value) : undefined })
          }
        >
          <option value="">Mọi danh mục</option>
          {categories.map((c) => (
            <option key={c.id} value={c.id}>{c.label}</option>
          ))}
        </select>
      </div>

      {/* R-11 — hàng chờ kiểm trùng của HR. Bỏ tick = mọi FAQ (không lọc), KHÔNG
          phải "chỉ FAQ không nghi trùng": ô tick chỉ có hai trạng thái, nên gửi
          `false` sẽ ẩn mất đúng phần việc người ta vừa mở màn này để làm. */}
      <label className="flex items-center gap-2 pb-2 text-sm text-muted">
        <input
          type="checkbox"
          checked={value.needs_dup_review === true}
          onChange={(e) =>
            onChange({ ...value, needs_dup_review: e.target.checked ? true : undefined })
          }
          className="h-4 w-4 rounded border-line text-accent focus:ring-accent"
        />
        Chỉ FAQ cần kiểm trùng
      </label>

      <div className="min-w-56">
        {/* Dùng lại ô tìm văn bản của R-7: lọc FAQ theo văn bản nguồn mà không nhập ID. */}
        <DocumentPicker
          label="Văn bản nguồn"
          value={value.document_id ? String(value.document_id) : ""}
          onChange={(id) => onChange({ ...value, document_id: id ? Number(id) : undefined })}
          hint="Để trống = mọi văn bản."
        />
      </div>
    </div>
  );
}
