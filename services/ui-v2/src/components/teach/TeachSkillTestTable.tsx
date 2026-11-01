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
import { defineMessages, t } from "@/lib/i18n";
import { fmtNumber } from "@/lib/format";

const MSG = defineMessages({
  tested: { id: "teach.skill-test-table.tested", defaultMessage: "Đã chạy kiểm tra.", description: "Kết quả kiểm tra khi không có câu riêng cho mã kết quả" },
  rows: { id: "teach.skill-test-table.rows", defaultMessage: "Dòng mẫu: {before} → {after} dòng", description: "Số dòng mẫu trước → sau; số đã định dạng" },
  truncated: { id: "teach.skill-test-table.truncated", defaultMessage: " · bảng chỉ hiện một phần (đã cắt bớt)", description: "Hậu tố khi bảng bị cắt (giữ dấu cách đầu)" },
  table: { id: "teach.skill-test-table.table", defaultMessage: "Bài kiểm tra bước {letter} trên dòng mẫu", description: "Nhãn bảng kiểm tra; {letter} = chữ cái bước" },
  colRow: { id: "teach.skill-test-table.col-row", defaultMessage: "Dòng", description: "Tiêu đề cột số dòng" },
  colOutcome: { id: "teach.skill-test-table.col-outcome", defaultMessage: "Kết quả", description: "Tiêu đề cột kết quả" },
  colWhy: { id: "teach.skill-test-table.col-why", defaultMessage: "Vì sao", description: "Tiêu đề cột lý do" },
});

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
        {TEST_RESULT_COPY[test.result] ?? t(MSG.tested)}
      </p>
      <p className="text-xs text-muted">
        {t(MSG.rows, { before: fmtNumber(test.rows_before), after: fmtNumber(test.rows_after) })}
        {test.truncated && t(MSG.truncated)}
      </p>
      {table.rows.length > 0 && (
        <div className="scrollbar-ui overflow-x-auto rounded-xl border border-line">
          <table className="min-w-full text-left text-xs" aria-label={t(MSG.table, { letter })}>
            <thead className="bg-card-2 text-muted">
              <tr>
                <th scope="col" className="px-2 py-1 font-semibold">{t(MSG.colRow)}</th>
                <th scope="col" className="px-2 py-1 font-semibold">{t(MSG.colOutcome)}</th>
                {table.columns.map((column) => (
                  <th key={column} scope="col" className="px-2 py-1 font-semibold" data-i18n="user-content">{column}</th>
                ))}
                <th scope="col" className="px-2 py-1 font-semibold">{t(MSG.colWhy)}</th>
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
                    <td key={cellIndex} className="px-2 py-1 text-ink" data-i18n="user-content">{cellText(cell)}</td>
                  ))}
                  <td className="px-2 py-1 text-ink">
                    {withheld || row.reasons.length === 0 ? (
                      <span className="text-muted">—</span>
                    ) : (
                      <ul className="flex flex-col gap-0.5" data-i18n="user-content">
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
