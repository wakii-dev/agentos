/**
 * Đầu ra của lần chạy thử (spec teach-unpivot-honest-build R-4): câu so cột đầu ra
 * với đầu ra mong muốn + bảng xem trước vài dòng đầu. Presentational — nhận view đã
 * chiếu từ `teachDraftModel.trialOutputView`; mọi chữ ra DOM là text.
 */
import type { TeachTrialOutputView } from "@/components/teach/teachTrialOutputModel";

export function TeachTrialOutput({ output }: { output: TeachTrialOutputView }) {
  const tone = output.status === "mismatch" ? "bg-status-warn-bg" : "bg-card-2";
  const preview = output.preview;
  return (
    <div className="mt-3 flex flex-col gap-2" data-testid="teach-trial-output">
      {output.label !== "" && (
        <div className={`rounded-xl px-3 py-2 ${tone}`} data-testid="teach-trial-output-check">
          <p className="text-sm leading-6 text-ink">{output.label}</p>
          {output.expected.length > 0 && (
            <p className="text-xs leading-5 text-muted">Đầu ra mong muốn: {output.expected.join(", ")}</p>
          )}
          {output.actual.length > 0 && (
            <p className="text-xs leading-5 text-muted">Đầu ra thật: {output.actual.join(", ")}</p>
          )}
        </div>
      )}
      {preview && (
        <div className="overflow-x-auto rounded-xl border border-line" data-testid="teach-trial-output-preview">
          <table className="min-w-full text-left text-xs text-ink">
            <caption className="px-3 py-2 text-left text-xs text-muted">
              Xem trước đầu ra ({preview.rows.length} dòng đầu)
            </caption>
            <thead className="bg-card-2">
              <tr>
                {preview.columns.map((column, i) => (
                  <th key={`${column}-${i}`} scope="col" className="whitespace-nowrap px-3 py-1.5 font-medium">
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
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
