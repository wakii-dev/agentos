/**
 * Bộ lọc trạng thái + loại của "Báo lỗi & góp ý" (spec platform-feedback R-21, R-22): dùng chung cho tab
 * "Của mảng" và khối "Xuất Excel" — cùng một luật lọc với backend (`listing.filters`, AD-40).
 */
import { useId } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { enumLabel } from "@/lib/enumLabel";
import { FEEDBACK_CATEGORIES, FEEDBACK_STATUSES, type FeedbackListFilters } from "@/lib/feedbackTypes";
import { CATEGORY_LABELS, STATUS_LABELS } from "@/components/feedback/feedbackMessages";

const MSG = defineMessages({
  status: { id: "feedback.filters.status", defaultMessage: "Trạng thái", description: "Nhãn ô lọc trạng thái" },
  category: { id: "feedback.filters.category", defaultMessage: "Loại", description: "Nhãn ô lọc loại báo cáo" },
  anyStatus: { id: "feedback.filters.any-status", defaultMessage: "Mọi trạng thái", description: "Lựa chọn: không lọc trạng thái" },
  anyCategory: { id: "feedback.filters.any-category", defaultMessage: "Mọi loại", description: "Lựa chọn: không lọc loại" },
});

export const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

export function FeedbackFilters({ value, onChange }: {
  value: FeedbackListFilters;
  onChange: (next: FeedbackListFilters) => void;
}) {
  const ids = useId();
  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-status`} className="text-xs font-medium text-ink">{t(MSG.status)}</label>
        <select
          id={`${ids}-status`} className={SELECT_CLS} value={value.status ?? ""}
          onChange={(e) => onChange({ ...value, status: (e.target.value || undefined) as FeedbackListFilters["status"] })}
        >
          <option value="">{t(MSG.anyStatus)}</option>
          {FEEDBACK_STATUSES.map((s) => <option key={s} value={s}>{enumLabel(STATUS_LABELS, s, "feedback.status")}</option>)}
        </select>
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-category`} className="text-xs font-medium text-ink">{t(MSG.category)}</label>
        <select
          id={`${ids}-category`} className={SELECT_CLS} value={value.category ?? ""}
          onChange={(e) => onChange({ ...value, category: (e.target.value || undefined) as FeedbackListFilters["category"] })}
        >
          <option value="">{t(MSG.anyCategory)}</option>
          {FEEDBACK_CATEGORIES.map((c) => <option key={c} value={c}>{enumLabel(CATEGORY_LABELS, c, "feedback.category")}</option>)}
        </select>
      </div>
    </div>
  );
}
