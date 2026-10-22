/**
 * Phần THÂN của một tóm tắt cuối lượt (`RunSummary`, R-14) — MỘT renderer cho cả trang lượt
 * chạy (`RunSummaryCard`) và thẻ `run_result` trong hội thoại (`TeachRunResultCard`) (review
 * UI-11: hai bản vẽ sẽ lệch nhãn / định dạng số).
 *
 * Luật: bảng số là số TẤT ĐỊNH — luôn hiện; câu kể CHỈ khi `narrative_status === "verified"`
 * (`verifiedNarrative`, fail-closed); bị giữ ⇒ nói rõ, chỉ hiện bảng số.
 */
import { countLabel, verifiedNarrative, type RunSummary } from "@/lib/teachRunResultApi";

const fmt = (value: number) => value.toLocaleString("vi-VN");

export function RunSummaryNumbers({ summary }: { summary: RunSummary }) {
  const narrative = verifiedNarrative(summary);
  const counts = Object.entries(summary.numbers.counts);
  const rules = summary.numbers.rules ?? [];
  return (
    <div className="flex flex-col gap-2">
      {narrative && <p className="whitespace-pre-wrap text-sm leading-6 text-ink">{narrative}</p>}
      {summary.narrative_status === "held" && (
        <p className="text-xs text-muted">Phần tóm tắt bằng lời đã bị giữ lại vì chưa khớp số đã tính — chỉ hiện bảng số.</p>
      )}
      {counts.length > 0 && (
        <table className="text-sm">
          <caption className="sr-only">Số liệu tính tất định từ kết quả lượt chạy</caption>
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
      {rules.length > 0 && (
        <ul className="text-xs text-muted" aria-label="Tác động từng quy tắc">
          {rules.map((rule) => (
            <li key={rule.rule_id}>{rule.label}: {fmt(rule.rows_before)} → {fmt(rule.rows_after)} dòng</li>
          ))}
        </ul>
      )}
    </div>
  );
}
