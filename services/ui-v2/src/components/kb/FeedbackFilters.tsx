/**
 * Bộ lọc tab "Đánh giá" (spec kb-feedback-wave R-9) — tách khỏi `FeedbackTab.tsx` (budget
 * 300 LOC, v2 T-23 thêm cột Nguồn trả lời + Phòng ban). Presentational, không gọi API.
 */
import { useId } from "react";
import { FEEDBACK_REASONS, type KbFeedbackFilters } from "@/lib/kbFeedbackTypes";
import type { KbFeedbackReason } from "@/lib/kbTypes";
import { TextInput } from "@/components/ui";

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
        <label htmlFor={`${ids}-value`} className="text-xs font-medium text-ink">Đánh giá</label>
        <select
          id={`${ids}-value`}
          className={SELECT_CLS}
          value={value.value ?? ""}
          onChange={(e) =>
            onChange({ ...value, value: e.target.value ? (Number(e.target.value) as 1 | -1) : undefined })
          }
        >
          <option value="">Tất cả</option>
          <option value="1">Hữu ích 👍</option>
          <option value="-1">Chưa hữu ích 👎</option>
        </select>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-reason`} className="text-xs font-medium text-ink">Lý do</label>
        <select
          id={`${ids}-reason`}
          className={SELECT_CLS}
          value={value.reason ?? ""}
          onChange={(e) =>
            onChange({ ...value, reason: (e.target.value || undefined) as KbFeedbackReason | undefined })
          }
        >
          <option value="">Mọi lý do</option>
          {FEEDBACK_REASONS.map((r) => (
            <option key={r.id} value={r.id}>{r.label}</option>
          ))}
        </select>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-from`} className="text-xs font-medium text-ink">Từ ngày</label>
        <TextInput
          id={`${ids}-from`}
          type="date"
          value={value.from ?? ""}
          onChange={(e) => onChange({ ...value, from: e.target.value || undefined })}
        />
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-to`} className="text-xs font-medium text-ink">Đến ngày</label>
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
