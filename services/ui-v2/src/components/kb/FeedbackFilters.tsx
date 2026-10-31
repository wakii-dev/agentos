/**
 * Bộ lọc tab "Đánh giá" (spec kb-feedback-wave R-9) — tách khỏi `FeedbackTab.tsx` (budget
 * 300 LOC, v2 T-23 thêm cột Nguồn trả lời + Phòng ban). Presentational, không gọi API.
 */
import { useId } from "react";
import { FEEDBACK_REASONS, type KbFeedbackFilters } from "@/lib/kbFeedbackTypes";
import type { KbFeedbackReason } from "@/lib/kbTypes";
import { TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  rating: { id: "kb.feedback-filters.rating", defaultMessage: "Đánh giá", description: "Nhãn ô lọc" },
  reason: { id: "kb.feedback-filters.reason", defaultMessage: "Lý do", description: "Nhãn ô lọc" },
  from: { id: "kb.feedback-filters.from", defaultMessage: "Từ ngày", description: "Nhãn ô lọc" },
  to: { id: "kb.feedback-filters.to", defaultMessage: "Đến ngày", description: "Nhãn ô lọc" },
  all: { id: "kb.feedback-filters.all", defaultMessage: "Tất cả", description: "Lựa chọn" },
  up: { id: "kb.feedback-filters.up", defaultMessage: "Hữu ích 👍", description: "Lựa chọn" },
  down: { id: "kb.feedback-filters.down", defaultMessage: "Chưa hữu ích 👎", description: "Lựa chọn" },
  anyReason: { id: "kb.feedback-filters.any-reason", defaultMessage: "Mọi lý do", description: "Lựa chọn" },
});

const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

export function FeedbackFilters({
  value, onChange,
}: { value: KbFeedbackFilters; onChange: (next: KbFeedbackFilters) => void }) {
  const ids = useId();
  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-value`} className="text-xs font-medium text-ink">{t(MSG.rating)}</label>
        <select
          id={`${ids}-value`}
          className={SELECT_CLS}
          value={value.value ?? ""}
          onChange={(e) =>
            onChange({ ...value, value: e.target.value ? (Number(e.target.value) as 1 | -1) : undefined })
          }
        >
          <option value="">{t(MSG.all)}</option>
          <option value="1">{t(MSG.up)}</option>
          <option value="-1">{t(MSG.down)}</option>
        </select>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-reason`} className="text-xs font-medium text-ink">{t(MSG.reason)}</label>
        <select
          id={`${ids}-reason`}
          className={SELECT_CLS}
          value={value.reason ?? ""}
          onChange={(e) =>
            onChange({ ...value, reason: (e.target.value || undefined) as KbFeedbackReason | undefined })
          }
        >
          <option value="">{t(MSG.anyReason)}</option>
          {FEEDBACK_REASONS.map((r) => (
            <option key={r.id} value={r.id}>{r.label}</option>
          ))}
        </select>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-from`} className="text-xs font-medium text-ink">{t(MSG.from)}</label>
        <TextInput
          id={`${ids}-from`}
          type="date"
          value={value.from ?? ""}
          onChange={(e) => onChange({ ...value, from: e.target.value || undefined })}
        />
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-to`} className="text-xs font-medium text-ink">{t(MSG.to)}</label>
        <TextInput
          id={`${ids}-to`}
          type="date"
          value={value.to ?? ""}
          onChange={(e) => onChange({ ...value, to: e.target.value || undefined })}
        />
      </div>
    </div>
  );
}
