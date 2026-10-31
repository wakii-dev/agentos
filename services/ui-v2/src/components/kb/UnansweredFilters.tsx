/**
 * Bộ lọc + nút xuất của tab "Câu chưa trả lời được" (spec kb-quality-wave-2 R-26) — tách khỏi
 * `UnansweredTab.tsx` (budget 300 LOC, v2 T-23 thêm phòng ban + "Đã tạo FAQ").
 */
import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { faqErrorMessage, kbFaqApi, saveExportFile } from "@/lib/kbFaqApi";
import type { KbExportFormat, KbUnansweredFilters } from "@/lib/kbFaqTypes";
import type { KbUnansweredGroupDef } from "@/lib/kbLearningTypes";
import { unansweredReasonLabel } from "@/lib/kbLabels";
import { groupLabel } from "@/lib/kbLearningLabels";
import { Button, ErrorNote, TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  from: { id: "kb.unanswered-filters.from", defaultMessage: "Từ ngày", description: "Nhãn ô lọc" },
  to: { id: "kb.unanswered-filters.to", defaultMessage: "Đến ngày", description: "Nhãn ô lọc" },
  reason: { id: "kb.unanswered-filters.reason", defaultMessage: "Lý do", description: "Nhãn ô lọc" },
  group: { id: "kb.unanswered-filters.group", defaultMessage: "Nhóm nguyên nhân", description: "Nhãn ô lọc" },
  category: { id: "kb.unanswered-filters.category", defaultMessage: "Danh mục", description: "Nhãn ô lọc" },
  anyReason: { id: "kb.unanswered-filters.any-reason", defaultMessage: "Mọi lý do", description: "Lựa chọn" },
  anyGroup: { id: "kb.unanswered-filters.any-group", defaultMessage: "Mọi nhóm", description: "Lựa chọn" },
  anyCategory: { id: "kb.unanswered-filters.any-category", defaultMessage: "Mọi danh mục", description: "Lựa chọn" },
  includeResolved: { id: "kb.unanswered-filters.include-resolved", defaultMessage: "Kể cả câu đã xử lý", description: "Ô chọn" },
  exportError: { id: "kb.unanswered-filters.export-error", defaultMessage: "Không xuất được danh sách.", description: "Lỗi" },
  xlsx: { id: "kb.unanswered-filters.xlsx", defaultMessage: "Xuất Excel", description: "Nút" },
  csv: { id: "kb.unanswered-filters.csv", defaultMessage: "Xuất CSV", description: "Nút" },
});

export const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

/** Bộ lọc backlog — presentational, không tự gọi API (một chỗ quyết định query). */
export function BacklogFilters({ value, onChange, reasons, categories, groups }: {
  value: KbUnansweredFilters;
  onChange: (next: KbUnansweredFilters) => void;
  /** Từ vựng lý do do backend gửi kèm dữ liệu. */
  reasons: string[];
  categories: { id: number; label: string }[];
  /** kb-learning-loop R-2 — từ vựng nhóm của bộ luật; bỏ trống ⇒ không có ô lọc nhóm (nhóm cố định). */
  groups?: readonly KbUnansweredGroupDef[];
}) {
  const ids = useId();
  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-from`} className="text-xs font-medium text-ink">{t(MSG.from)}</label>
        <TextInput
          id={`${ids}-from`} type="date" value={value.date_from ?? ""}
          onChange={(e) => onChange({ ...value, date_from: e.target.value || undefined })}
        />
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-to`} className="text-xs font-medium text-ink">{t(MSG.to)}</label>
        <TextInput
          id={`${ids}-to`} type="date" value={value.date_to ?? ""}
          onChange={(e) => onChange({ ...value, date_to: e.target.value || undefined })}
        />
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-reason`} className="text-xs font-medium text-ink">{t(MSG.reason)}</label>
        <select
          id={`${ids}-reason`} className={SELECT_CLS} value={value.reason ?? ""}
          onChange={(e) => onChange({ ...value, reason: e.target.value || undefined })}
        >
          <option value="">{t(MSG.anyReason)}</option>
          {reasons.map((r) => <option key={r} value={r}>{unansweredReasonLabel(r)}</option>)}
        </select>
      </div>
      {groups && (
        <div className="flex flex-col gap-1">
          <label htmlFor={`${ids}-group`} className="text-xs font-medium text-ink">{t(MSG.group)}</label>
          <select
            id={`${ids}-group`} className={SELECT_CLS} value={value.group ?? ""}
            onChange={(e) => onChange({ ...value, group: e.target.value || undefined })}
          >
            <option value="">{t(MSG.anyGroup)}</option>
            {groups.map((g) => <option key={g.code} value={g.code}>{groupLabel(g.code, groups)}</option>)}
          </select>
        </div>
      )}
      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-category`} className="text-xs font-medium text-ink">{t(MSG.category)}</label>
        <select
          id={`${ids}-category`} className={SELECT_CLS} value={value.category_id ?? ""}
          onChange={(e) =>
            onChange({ ...value, category_id: e.target.value ? Number(e.target.value) : undefined })}
        >
          <option value="">{t(MSG.anyCategory)}</option>
          {categories.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
        </select>
      </div>
      <label className="flex items-center gap-2 text-sm text-ink">
        <input
          type="checkbox" className="h-4 w-4 accent-accent"
          checked={!!value.include_resolved}
          onChange={(e) => onChange({ ...value, include_resolved: e.target.checked || undefined })}
        />
        {t(MSG.includeResolved)}
      </label>
    </div>
  );
}

/** Nút xuất Excel/CSV. Lỗi quá trần (422) hiện NGUYÊN VĂN `message_vi`. */
export function ExportButtons({ filters }: { filters: KbUnansweredFilters }) {
  const [error, setError] = useState("");
  const run = useMutation({
    mutationFn: async (format: KbExportFormat) =>
      saveExportFile(await kbFaqApi.exportUnanswered(filters, format)),
    onMutate: () => setError(""),
    onError: (err) => setError(faqErrorMessage(err, t(MSG.exportError))),
  });

  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex gap-2">
        <Button variant="ghost" disabled={run.isPending} onClick={() => run.mutate("xlsx")}>
          <Download className="h-4 w-4" aria-hidden="true" /> {t(MSG.xlsx)}
        </Button>
        <Button variant="ghost" disabled={run.isPending} onClick={() => run.mutate("csv")}>
          <Download className="h-4 w-4" aria-hidden="true" /> {t(MSG.csv)}
        </Button>
      </div>
      {error && <ErrorNote message={error} />}
    </div>
  );
}
