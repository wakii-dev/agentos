/**
 * Phần THÂN của một tóm tắt cuối lượt (`RunSummary`, R-14) — MỘT renderer cho cả trang lượt
 * chạy (`RunSummaryCard`) và thẻ `run_result` trong hội thoại (`TeachRunResultCard`) (review
 * UI-11: hai bản vẽ sẽ lệch nhãn / định dạng số).
 *
 * Luật: bảng số là số TẤT ĐỊNH — luôn hiện; câu kể CHỈ khi `narrative_status === "verified"`
 * (`verifiedNarrative`, fail-closed); bị giữ ⇒ nói rõ, chỉ hiện bảng số.
 */
import { countLabel, verifiedNarrative, type RunSummary } from "@/lib/teachRunResultApi";
import { fmtNumber } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  held: { id: "work.runs.summary.narrative-held", defaultMessage: "Phần tóm tắt bằng lời đã bị giữ lại vì chưa khớp số đã tính — chỉ hiện bảng số.", description: "Khi câu kể tóm tắt bị giữ (chưa khớp số)" },
  caption: { id: "work.runs.summary.numbers-caption", defaultMessage: "Số liệu tính tất định từ kết quả lượt chạy", description: "Caption (ẩn) của bảng số tóm tắt" },
  rules: { id: "work.runs.summary.rules-label", defaultMessage: "Tác động từng quy tắc", description: "aria-label danh sách tác động của từng quy tắc" },
  notes: { id: "work.runs.summary.notes-label", defaultMessage: "Lưu ý của các bước", description: "aria-label danh sách lưu ý các bước để lại (vd bước bỏ qua vì không có dữ liệu đầu vào)" },
  ruleImpact: { id: "work.runs.summary.rule-impact", defaultMessage: "{label}: {before} → {after} dòng", description: "Tác động một quy tắc; {label} = tên quy tắc, {before}/{after} = số dòng đã định dạng" },
});

const fmt = (value: number) => fmtNumber(value);

export function RunSummaryNumbers({ summary }: { summary: RunSummary }) {
  const narrative = verifiedNarrative(summary);
  const counts = Object.entries(summary.numbers.counts);
  const rules = summary.numbers.rules ?? [];
  const notes = summary.notes ?? [];
  return (
    <div className="flex flex-col gap-2">
      {narrative && <p className="whitespace-pre-wrap text-sm leading-6 text-ink" data-i18n="user-content">{narrative}</p>}
      {summary.narrative_status === "held" && (
        <p className="text-xs text-muted">{t(MSG.held)}</p>
      )}
      {counts.length > 0 && (
        <table className="text-sm">
          <caption className="sr-only">{t(MSG.caption)}</caption>
          <tbody>
            {counts.map(([key, value]) => (
              <tr key={key} className="border-t border-line-soft first:border-t-0">
                <th scope="row" className="py-1 pr-4 text-left font-normal text-muted">{countLabel(key)}</th>
                <td className="py-1 text-right font-mono text-ink">{fmt(value)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {notes.length > 0 && (
        <ul className="list-disc pl-5 text-sm text-ink" aria-label={t(MSG.notes)}>
          {notes.map((note) => (
            <li key={note} data-i18n="user-content">{note}</li>
          ))}
        </ul>
      )}
      {rules.length > 0 && (
        <ul className="text-xs text-muted" aria-label={t(MSG.rules)}>
          {rules.map((rule) => (
            <li key={rule.rule_id}>{t(MSG.ruleImpact, { label: rule.label, before: fmt(rule.rows_before), after: fmt(rule.rows_after) })}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
