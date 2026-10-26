/**
 * Đầu ra của lần chạy thử (spec teach-unpivot-honest-build R-4): câu so cột đầu ra
 * với đầu ra mong muốn + bảng xem trước vài dòng đầu. Presentational: chỉ nhận
 * phần đã chiếu từ `teachTrialModel`, mọi chữ ra DOM là text.
 */
import {
  type TrialOutputCheckView,
  type TrialOutputPreviewView,
  trialOutputCheckLabel,
} from "../teachTrialModel";

export function TrialOutputView({
  check,
  preview,
}: {
  check: TrialOutputCheckView | null;
  preview: TrialOutputPreviewView | null;
}) {
  const label = trialOutputCheckLabel(check);
  if (label === "" && preview === null) return null;
  const tone = check?.status === "mismatch" ? "bg-status-warn-bg" : "bg-card-2";
  return (
    <div className="flex flex-col gap-2" data-testid="teach-trial-output">
      {label !== "" && (
        <div className={`rounded-xl px-3 py-2 text-sm leading-6 text-ink ${tone}`} data-testid="teach-trial-output-check">
          <p>{label}</p>
          {check !== null && check.expected.length > 0 && (
            <p className="text-xs leading-5 text-muted">Đầu ra mong muốn: {check.expected.join(", ")}</p>
          )}
          {check !== null && check.actual.length > 0 && (
            <p className="text-xs leading-5 text-muted">Đầu ra thật: {check.actual.join(", ")}</p>
          )}
        </div>
      )}
      {preview !== null && (
        <div className="overflow-x-auto rounded-xl border border-line" data-testid="teach-trial-output-preview">
          <table className="min-w-full text-left text-xs text-ink">
            <caption className="px-3 py-2 text-left text-xs text-muted">
              Xem trước đầu ra ({preview.rows.length} dòng đầu)
            </caption>
            <thead className="bg-card-2">
              <tr>
                {preview.columns.map((c, i) => (
                  <th key={`${c}-${i}`} scope="col" className="whitespace-nowrap px-3 py-1.5 font-medium">{c}</th>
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
