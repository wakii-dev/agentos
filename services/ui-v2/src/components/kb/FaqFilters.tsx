/**
 * Thanh lọc tab FAQ v2 (spec kb-doc-faq-lifecycle **R-50**; trước đó kb-feedback-wave
 * R-6 · R-12 · wave-4 R-25).
 *
 * Bộ lọc ở trên: mã FAQ / từ khoá, trạng thái (5 trạng thái R-2 + "Còn hoạt động" =
 * Mở + Chờ duyệt, R-50), danh mục, văn bản nguồn, chỉ FAQ nghi trùng, đã vượt cổng, quá SLA
 * duyệt (R-32), nguồn sinh, người huỷ (nhãn vai theo phòng ban, R-27), mã lý do huỷ.
 * Không còn trạng thái cũ (`changes_requested`, `archived`) trong ô lọc.
 *
 * MỘT ô tìm (R-25): số thuần / chữ ⇒ `q` của server; dạng mã `VB-…` ⇒ khớp mã hiển thị
 * trên trang đã tải (`kbFaqFilters.isDisplayCodeTerm`).
 */
import { useId, useState, type ReactNode } from "react";
import { useDebouncedCommit } from "@/lib/kbDebounce";
import { Search } from "lucide-react";
import type { KbCategory } from "@/lib/kbDocTypes";
import type { KbCancelReason } from "@/lib/kbLifecycleTypes";
import type { KbFaqCancelBy } from "@/lib/kbFaqTypes";
import {
  FAQ_LIFECYCLE_STATES, faqLifecycleLabel, faqOriginKindLabel, type FaqRoleLabels,
} from "@/lib/kbFaqLabels";
import {
  DEFAULT_FAQ_STATE_FILTER, type FaqStateFilter, type FaqViewFilters,
} from "@/lib/kbFaqFilters";
import { TextInput } from "@/components/ui";
import { DocumentPicker } from "@/components/kb/DocumentPicker";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  searchLabel: { id: "kb.faq-filters.search-label", defaultMessage: "Tìm theo mã, câu hỏi hoặc đáp án", description: "Nhãn ô tìm FAQ" },
  searchPlaceholder: { id: "kb.faq-filters.search-placeholder", defaultMessage: "Nhập mã FAQ (VB-2026-00015-F001) hoặc từ khoá", description: "Placeholder ô tìm FAQ" },
  status: { id: "kb.faq-filters.status", defaultMessage: "Trạng thái", description: "Nhãn ô lọc trạng thái" },
  active: { id: "kb.faq-filters.active", defaultMessage: "Còn hoạt động", description: "Lựa chọn lọc: Mở + Chờ duyệt" },
  anyStatus: { id: "kb.faq-filters.any-status", defaultMessage: "Mọi trạng thái", description: "Lựa chọn lọc: mọi trạng thái" },
  category: { id: "kb.faq-filters.category", defaultMessage: "Danh mục", description: "Nhãn ô lọc danh mục" },
  anyCategory: { id: "kb.faq-filters.any-category", defaultMessage: "Mọi danh mục", description: "Lựa chọn lọc: mọi danh mục" },
  sourceDoc: { id: "kb.faq-filters.source-doc", defaultMessage: "Văn bản nguồn", description: "Nhãn ô chọn văn bản nguồn" },
  sourceDocHint: { id: "kb.faq-filters.source-doc-hint", defaultMessage: "Để trống = mọi văn bản.", description: "Gợi ý ô văn bản nguồn" },
  origin: { id: "kb.faq-filters.origin", defaultMessage: "Nguồn sinh", description: "Nhãn ô lọc nguồn sinh FAQ" },
  anyOrigin: { id: "kb.faq-filters.any-origin", defaultMessage: "Mọi nguồn sinh", description: "Lựa chọn lọc: mọi nguồn sinh" },
  cancelBy: { id: "kb.faq-filters.cancel-by", defaultMessage: "Người huỷ", description: "Nhãn ô lọc người huỷ" },
  anyCancelBy: { id: "kb.faq-filters.any-cancel-by", defaultMessage: "Mọi người huỷ", description: "Lựa chọn lọc: mọi người huỷ" },
  level1: { id: "kb.faq-filters.level1", defaultMessage: "Cấp 1", description: "Nhãn mặc định vai cấp 1" },
  level2: { id: "kb.faq-filters.level2", defaultMessage: "Cấp 2", description: "Nhãn mặc định vai cấp 2" },
  cancelCode: { id: "kb.faq-filters.cancel-code", defaultMessage: "Mã lý do huỷ", description: "Nhãn ô lọc mã lý do huỷ" },
  anyCancelCode: { id: "kb.faq-filters.any-cancel-code", defaultMessage: "Mọi mã lý do", description: "Lựa chọn lọc: mọi mã lý do" },
  dupOnly: { id: "kb.faq-filters.dup-only", defaultMessage: "Chỉ FAQ cần kiểm trùng", description: "Ô chọn: chỉ FAQ nghi trùng" },
  overridden: { id: "kb.faq-filters.overridden", defaultMessage: "Đã vượt cổng", description: "Ô chọn: FAQ đã vượt cổng" },
  proposedCancel: { id: "kb.faq-filters.proposed-cancel", defaultMessage: "Đề xuất huỷ", description: "Ô chọn: FAQ cổng đề xuất huỷ, chờ HR quyết" },
  overSla: { id: "kb.faq-filters.over-sla", defaultMessage: "Quá hạn duyệt (SLA)", description: "Ô chọn: quá hạn duyệt" },
});

const ORIGIN_KINDS = ["AI", "LEAD", "MANUAL_AUTHOR", "MANUAL_LEAD"] as const;

// `w-full max-w-full min-w-0`: độ rộng ô chọn theo option dài nhất (mã + nhãn lý do huỷ) có thể vượt
// cột 390px của mobile ⇒ co theo thẻ chứa, option dài bị cắt trong ô thay vì đẩy `main` cuộn ngang (#1669).
const SELECT_CLS =
  "w-full max-w-full min-w-0 rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";
const CHECK_CLS = "h-4 w-4 rounded border-line text-accent focus:ring-accent";

function SelectField({ id, label, value, onChange, children }: {
  id: string; label: string; value: string; onChange: (v: string) => void; children: ReactNode;
}) {
  return (
    <div className="flex min-w-0 max-w-full flex-col gap-1">
      <label htmlFor={id} className="text-xs font-medium text-ink">{label}</label>
      <select id={id} className={SELECT_CLS} value={value} onChange={(e) => onChange(e.target.value)}>
        {children}
      </select>
    </div>
  );
}

function Check({ checked, onChange, children }: {
  checked: boolean; onChange: (v: boolean) => void; children: ReactNode;
}) {
  return (
    <label className="flex items-center gap-2 text-sm text-muted">
      <input type="checkbox" className={CHECK_CLS} checked={checked}
        onChange={(e) => onChange(e.target.checked)} />
      {children}
    </label>
  );
}

export function FaqFilters({
  value, onChange, categories, cancelReasons = [], roleLabels,
}: {
  value: FaqViewFilters;
  onChange: (next: FaqViewFilters) => void;
  /** @deprecated v2: trạng thái lọc theo 5 trạng thái R-2; giữ cho nơi gọi cũ biên dịch. */
  statuses?: string[];
  categories: KbCategory[];
  /** Mã lý do huỷ (`GET /kb/admin/cancel-reasons`). */
  cancelReasons?: KbCancelReason[];
  /** Nhãn vai Cấp 1 / Cấp 2 (R-27) cho ô "Người huỷ". */
  roleLabels?: FaqRoleLabels;
}) {
  const ids = useId();
  const [term, setTerm] = useState(value.q ?? "");
  const set = (patch: Partial<FaqViewFilters>) => onChange({ ...value, ...patch });

  useDebouncedCommit(term.trim(), (next) => {
    if (next !== (value.q ?? "")) onChange({ ...value, q: next || undefined });
  });

  const state = value.state ?? DEFAULT_FAQ_STATE_FILTER;

  return (
    <div className="flex flex-col gap-3" data-testid="faq-filters">
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-56 flex-1">
          <label htmlFor={`${ids}-q`} className="text-xs font-medium text-ink">
            {t(MSG.searchLabel)}
          </label>
          <div className="relative mt-1">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
              aria-hidden="true"
            />
            <TextInput
              id={`${ids}-q`} className="w-full pl-9" value={term}
              onChange={(e) => setTerm(e.target.value)}
              placeholder={t(MSG.searchPlaceholder)}
              data-testid="faq-search"
            />
          </div>
        </div>

        <SelectField id={`${ids}-status`} label={t(MSG.status)} value={state}
          onChange={(v) => set({ state: v as FaqStateFilter })}>
          <option value="active">{t(MSG.active)}</option>
          <option value="">{t(MSG.anyStatus)}</option>
          {FAQ_LIFECYCLE_STATES.map((s) => <option key={s} value={s}>{faqLifecycleLabel(s)}</option>)}
        </SelectField>

        <SelectField id={`${ids}-category`} label={t(MSG.category)} value={String(value.category_id ?? "")}
          onChange={(v) => set({ category_id: v ? Number(v) : undefined })}>
          <option value="">{t(MSG.anyCategory)}</option>
          {categories.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
        </SelectField>

        <div className="min-w-56">
          {/* Dùng lại ô tìm văn bản của R-7: lọc FAQ theo văn bản nguồn mà không nhập ID. */}
          <DocumentPicker
            label={t(MSG.sourceDoc)}
            value={value.document_id ? String(value.document_id) : ""}
            onChange={(id) => set({ document_id: id ? Number(id) : undefined })}
            hint={t(MSG.sourceDocHint)}
          />
        </div>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <SelectField id={`${ids}-origin`} label={t(MSG.origin)} value={value.origin_kind ?? ""}
          onChange={(v) => set({ origin_kind: v || undefined })}>
          <option value="">{t(MSG.anyOrigin)}</option>
          {ORIGIN_KINDS.map((k) => <option key={k} value={k}>{faqOriginKindLabel(k)}</option>)}
        </SelectField>

        <SelectField id={`${ids}-cancel-by`} label={t(MSG.cancelBy)} value={value.cancel_by ?? ""}
          onChange={(v) => set({ cancel_by: (v || undefined) as KbFaqCancelBy | undefined })}>
          <option value="">{t(MSG.anyCancelBy)}</option>
          <option value="AUTHOR">{roleLabels?.author ?? t(MSG.level1)}</option>
          <option value="LEAD">{roleLabels?.lead ?? t(MSG.level2)}</option>
        </SelectField>

        <SelectField id={`${ids}-cancel-code`} label={t(MSG.cancelCode)} value={value.cancel_reason_code ?? ""}
          onChange={(v) => set({ cancel_reason_code: v || undefined })}>
          <option value="">{t(MSG.anyCancelCode)}</option>
          {cancelReasons.map((r) => <option key={r.code} value={r.code} data-i18n="user-content">{r.code} — {r.label}</option>)}
        </SelectField>

        <div className="flex flex-wrap items-center gap-4 pb-2">
          {/* R-11 — bỏ tick = mọi FAQ (không lọc), KHÔNG phải "chỉ FAQ không nghi trùng". */}
          <Check checked={value.needs_dup_review === true}
            onChange={(v) => set({ needs_dup_review: v ? true : undefined })}>
            {t(MSG.dupOnly)}
          </Check>
          <Check checked={value.overridden === true} onChange={(v) => set({ overridden: v || undefined })}>
            {t(MSG.overridden)}
          </Check>
          <Check checked={value.proposed_cancel === true}
            onChange={(v) => set({ proposed_cancel: v || undefined })}>
            {t(MSG.proposedCancel)}
          </Check>
          <Check checked={value.over_sla === true} onChange={(v) => set({ over_sla: v || undefined })}>
            {t(MSG.overSla)}
          </Check>
        </div>
      </div>
    </div>
  );
}
