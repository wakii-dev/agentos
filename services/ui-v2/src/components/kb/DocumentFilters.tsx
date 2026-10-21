/**
 * Thanh tìm + lọc kho văn bản (spec kb-feedback-wave **R-10**, #6).
 *
 * Trước đây màn này chỉ phân trang: tìm một quyết định phải lật từng trang. Bốn
 * bộ lọc ở đây đi THẲNG vào `GET /kb/documents` (backend lọc, không lọc ở FE) nên
 * `total` của trang khớp đúng bộ lọc đang áp.
 *
 * Presentational: không tự gọi API, chỉ báo giá trị ra ngoài — một chỗ quyết định
 * query là `DocumentsTab` (rules.md §13.1: không mở đường thứ hai).
 */
import { useEffect, useId, useState } from "react";
import { Search } from "lucide-react";
import { EFFECTIVE_FILTERS } from "@/lib/kbLabels";
import type { KbScope } from "@/lib/kbTypes";
import type { KbCategory, KbDocumentFilters, KbEffectiveFilter } from "@/lib/kbDocTypes";
import { TextInput } from "@/components/ui";

/** Chờ gõ xong mới đổi query (mỗi phím một request là tự DDoS). */
const DEBOUNCE_MS = 300;

/**
 * Trạng thái vòng đời cho phép lọc — khớp `DOC_STATUSES` của migration (+
 * `WAVE2_DOC_STATUSES`: `incomplete`, `link_only`). Giữ danh sách tường minh (thay
 * vì tự do gõ) để không gửi trạng thái không tồn tại. Hai trạng thái của đợt
 * kb-quality-wave-2 PHẢI lọc được: đó là cách HR tìm ra văn bản đang bị giữ ngoài
 * phần trả lời để nạp tiếp (R-8) và các văn bản chỉ có liên kết (R-17 nhánh b).
 */
const STATUS_OPTIONS = [
  { id: "", label: "Mọi trạng thái" },
  { id: "processing", label: "Đang xử lý" },
  { id: "ready", label: "Sẵn dùng" },
  { id: "ocr_review", label: "Chờ duyệt OCR" },
  { id: "incomplete", label: "Chưa đầy đủ" },
  { id: "link_only", label: "Chỉ có liên kết" },
  { id: "failed", label: "Lỗi xử lý" },
  { id: "superseded", label: "Đã bị thay thế" },
  { id: "archived", label: "Đã gỡ" },
];

const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

export function DocumentFilters({
  value, onChange, scopes, categories,
}: {
  value: KbDocumentFilters;
  onChange: (next: KbDocumentFilters) => void;
  scopes: KbScope[];
  categories: KbCategory[];
}) {
  const ids = useId();
  const [term, setTerm] = useState(value.q ?? "");

  useEffect(() => {
    const t = setTimeout(() => {
      const next = term.trim();
      if (next !== (value.q ?? "")) onChange({ ...value, q: next || undefined, offset: 0 });
    }, DEBOUNCE_MS);
    return () => clearTimeout(t);
    // `value`/`onChange` cố tình không nằm trong deps: effect này chỉ phản ứng với
    // chữ người dùng gõ. Thêm chúng vào sẽ bắn lại mỗi khi trang đổi offset.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [term]);

  /** Mọi lần đổi bộ lọc đều về trang đầu: `offset` cũ gần như luôn vượt `total` mới. */
  const set = (patch: Partial<KbDocumentFilters>) => onChange({ ...value, ...patch, offset: 0 });

  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="min-w-60 flex-1">
        <label htmlFor={`${ids}-q`} className="text-xs font-medium text-ink">
          Tìm văn bản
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
            placeholder="ID, mã hiệu hoặc tên (gõ không dấu cũng được)…"
          />
        </div>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-status`} className="text-xs font-medium text-ink">Trạng thái</label>
        <select
          id={`${ids}-status`}
          className={SELECT_CLS}
          value={value.status ?? ""}
          onChange={(e) => set({ status: e.target.value || undefined })}
        >
          {STATUS_OPTIONS.map((s) => (
            <option key={s.id || "all"} value={s.id}>{s.label}</option>
          ))}
        </select>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-scope`} className="text-xs font-medium text-ink">Phạm vi áp dụng</label>
        <select
          id={`${ids}-scope`}
          className={SELECT_CLS}
          value={value.scope_id ?? ""}
          onChange={(e) => set({ scope_id: e.target.value ? Number(e.target.value) : undefined })}
        >
          <option value="">Mọi phạm vi</option>
          {scopes.map((s) => (
            <option key={s.id} value={s.id}>{s.label}</option>
          ))}
        </select>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-category`} className="text-xs font-medium text-ink">Danh mục</label>
        <select
          id={`${ids}-category`}
          className={SELECT_CLS}
          value={value.category_id ?? ""}
          onChange={(e) => set({ category_id: e.target.value ? Number(e.target.value) : undefined })}
        >
          <option value="">Mọi danh mục</option>
          {categories.map((c) => (
            <option key={c.id} value={c.id}>{c.label}</option>
          ))}
        </select>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-effective`} className="text-xs font-medium text-ink">Hiệu lực</label>
        <select
          id={`${ids}-effective`}
          className={SELECT_CLS}
          value={value.effective ?? ""}
          onChange={(e) =>
            set({ effective: (e.target.value || undefined) as KbEffectiveFilter | undefined })
          }
        >
          <option value="">Mọi khoảng</option>
          {EFFECTIVE_FILTERS.map((f) => (
            <option key={f.id} value={f.id}>{f.label}</option>
          ))}
        </select>
      </div>
    </div>
  );
}
