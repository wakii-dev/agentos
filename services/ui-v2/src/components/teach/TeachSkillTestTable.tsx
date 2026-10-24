/**
 * Bảng trước/sau của bài kiểm tra MỘT kỹ năng trên dòng mẫu thật (spec `teach-compose-v2` R-18 ·
 * R-19; D-23). PRESENTATIONAL — mỗi dòng: số dòng mẫu người dạy thấy, kết quả (giữ/loại/đổi/…),
 * giá trị ô và lý do. Lý do là chữ server sinh tất định từ chính lượt chạy của executor
 * (`explain_copy.py`), không phải chữ model; `explain_mismatch` ⇒ không có lý do nào được hiện.
 *
 * Giá trị ô chỉ để người dạy xem (R-27): không component nào gửi chúng đi đâu.
 */
import type { TeachSkillTest } from "@/lib/teachLessonApi";
import {
  cellText, ROW_OUTCOME_COPY, ROW_OUTCOME_TONE, TEST_RESULT_COPY, TEST_RESULT_TONE,
} from "@/components/teach/teachLessonModel";

export interface TeachSkillTestTableProps {
  test: TeachSkillTest;
  /** Chữ cái kỹ năng — để đặt nhãn bảng cho trình đọc màn hình. */
  letter: string;
}

export function TeachSkillTestTable({ test, letter }: TeachSkillTestTableProps) {
  const { table } = test;
  const withheld = test.result === "explain_mismatch";
  return (
    <div className="flex flex-col gap-2" data-testid="skill-test" data-test-result={test.result}>
      <p className={`text-xs leading-5 ${TEST_RESULT_TONE[test.result] ?? "text-muted"}`} role="status">
        {TEST_RESULT_COPY[test.result] ?? "Đã chạy kiểm tra."}
      </p>
      <p className="text-xs text-muted">
        Dòng mẫu: {test.rows_before.toLocaleString("vi-VN")} → {test.rows_after.toLocaleString("vi-VN")} dòng
        {test.truncated && " · bảng chỉ hiện một phần (đã cắt bớt)"}
      </p>
      {table.rows.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-line">
          <table className="min-w-full text-left text-xs" aria-label={`Bài kiểm tra bước ${letter} trên dòng mẫu`}>
            <thead className="bg-card-2 text-muted">
              <tr>
                <th scope="col" className="px-2 py-1 font-semibold">Dòng</th>
                <th scope="col" className="px-2 py-1 font-semibold">Kết quả</th>
                {table.columns.map((column) => (
                  <th key={column} scope="col" className="px-2 py-1 font-semibold">{column}</th>
                ))}
                <th scope="col" className="px-2 py-1 font-semibold">Vì sao</th>
              </tr>
            </thead>
            <tbody>
              {table.rows.map((row, index) => (
                <tr key={`${row.row}-${index}`} className="border-t border-line-soft align-top" data-row-outcome={row.outcome}>
                  <td className="px-2 py-1 text-muted">{row.row}</td>
                  <td className={`px-2 py-1 font-semibold ${ROW_OUTCOME_TONE[row.outcome] ?? "text-ink"}`}>
                    {ROW_OUTCOME_COPY[row.outcome] ?? row.outcome}
                  </td>
                  {row.cells.map((cell, cellIndex) => (
                    <td key={cellIndex} className="px-2 py-1 text-ink">{cellText(cell)}</td>
                  ))}
                  <td className="px-2 py-1 text-ink">
                    {withheld || row.reasons.length === 0 ? (
                      <span className="text-muted">—</span>
                    ) : (
                      <ul className="flex flex-col gap-0.5">
                        {row.reasons.map((reason, reasonIndex) => (
                          <li key={`${reason.code}-${reasonIndex}`} data-reason-code={reason.code}>{reason.text}</li>
                        ))}
                      </ul>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
