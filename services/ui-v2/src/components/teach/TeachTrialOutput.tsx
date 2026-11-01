/**
 * Đầu ra của lần chạy thử (spec teach-unpivot-honest-build R-4): câu so cột đầu ra
 * với đầu ra mong muốn + bảng xem trước vài dòng đầu. Presentational — nhận view đã
 * chiếu từ `teachDraftModel.trialOutputView`; mọi chữ ra DOM là text.
 */
import type { TeachTrialOutputView } from "@/components/teach/teachTrialOutputModel";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  expected: { id: "teach.trial-output.expected", defaultMessage: "Đầu ra mong muốn: {columns}", description: "Cột đầu ra mong muốn" },
  actual: { id: "teach.trial-output.actual", defaultMessage: "Đầu ra thật: {columns}", description: "Cột đầu ra thật của lần chạy thử" },
  preview: { id: "teach.trial-output.preview", defaultMessage: "Xem trước đầu ra ({count, plural, other {# dòng}} đầu)", description: "Chú thích bảng xem trước đầu ra; {count} = số dòng" },
});

export function TeachTrialOutput({ output }: { output: TeachTrialOutputView }) {
  const tone = output.status === "mismatch" ? "bg-status-warn-bg" : "bg-card-2";
  const preview = output.preview;
  return (
    <div className="mt-3 flex flex-col gap-2" data-testid="teach-trial-output">
      {output.label !== "" && (
        <div className={`rounded-xl px-3 py-2 ${tone}`} data-testid="teach-trial-output-check">
          <p className="text-sm leading-6 text-ink">{output.label}</p>
          {output.expected.length > 0 && (
            <p className="text-xs leading-5 text-muted">{t(MSG.expected, { columns: output.expected.join(", ") })}</p>
          )}
          {output.actual.length > 0 && (
            <p className="text-xs leading-5 text-muted">{t(MSG.actual, { columns: output.actual.join(", ") })}</p>
          )}
        </div>
      )}
      {preview && (
        <div className="scrollbar-ui overflow-x-auto rounded-xl border border-line" data-testid="teach-trial-output-preview">
          <table className="min-w-full text-left text-xs text-ink">
            <caption className="px-3 py-2 text-left text-xs text-muted">
              {t(MSG.preview, { count: preview.rows.length })}
            </caption>
            <thead className="bg-card-2" data-i18n="user-content">
              <tr>
                {preview.columns.map((column, i) => (
                  <th key={`${column}-${i}`} scope="col" className="whitespace-nowrap px-3 py-1.5 font-medium">
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody data-i18n="user-content">
              {preview.rows.map((row, r) => (
                <tr key={r} className="border-t border-line">
                  {preview.columns.map((_, i) => (
                    <td key={i} className="whitespace-nowrap px-3 py-1.5">{row[i] ?? ""}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
