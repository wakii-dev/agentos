/**
 * Bài thi cuối của bài dạy (spec `teach-compose-v2` R-23; D-27). Người dạy tải file kết quả mong
 * muốn (qua cửa upload có sẵn) + nói cột xác định một dòng; hệ thống chạy khô toàn quy trình trên
 * dòng mẫu và so khớp. Trượt ⇒ chỉ ra bước NGHI NGỜ (bước cuối ghi cột lệch) kèm nút "Xem lại" —
 * chỉ mở thẻ để xem, KHÔNG tự mở khoá (khoá là cam kết của người dạy, OQ-12).
 *
 * Form KHÔNG điều khiển (đọc ô file + `FormData` lúc gửi) ⇒ không `useState` song song (INV-1).
 */
import type { FormEvent } from "react";
import { GraduationCap } from "lucide-react";
import { Button } from "@/components/ui";
import type { TeachExamResult, TeachLoopView } from "@/lib/teachLessonApi";
import {
  cellText, EXAM_VERDICT_COPY, matchPctText, parseKeyColumns, rowKeyText, skillByLetter,
} from "@/components/teach/teachLessonModel";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  stale: { id: "teach.exam-panel.stale", defaultMessage: "Quy trình đã đổi sau lần thi này — cần thi lại trước khi kích hoạt.", description: "Cảnh báo kết quả thi đã cũ" },
  match: { id: "teach.exam-panel.match", defaultMessage: "Khớp: {pct}", description: "Tỉ lệ khớp; {pct} = phần trăm đã định dạng" },
  matchKeys: { id: "teach.exam-panel.match-keys", defaultMessage: "Khớp: {pct} · so theo {keys}", description: "Tỉ lệ khớp + cột dùng để so; {keys} = danh sách cột" },
  missingColumns: { id: "teach.exam-panel.missing-columns", defaultMessage: "Thiếu cột: {columns}", description: "Danh sách cột thiếu" },
  missingRows: { id: "teach.exam-panel.missing-rows", defaultMessage: "Thiếu {count, plural, other {# dòng}}: {rows}", description: "Số dòng thiếu + khoá các dòng đầu" },
  extraRows: { id: "teach.exam-panel.extra-rows", defaultMessage: "Thừa {count, plural, other {# dòng}}: {rows}", description: "Số dòng thừa + khoá các dòng đầu" },
  diffCells: { id: "teach.exam-panel.diff-cells", defaultMessage: "Ô lệch", description: "Nhãn danh sách ô lệch" },
  diffCell: { id: "teach.exam-panel.diff-cell", defaultMessage: "{key} · {col}: ra “{actual}”, mong muốn “{expected}”", description: "Một ô lệch: khoá dòng, cột, giá trị ra và mong muốn" },
  moreCells: { id: "teach.exam-panel.more-cells", defaultMessage: "… và {count, plural, other {# ô lệch khác}}", description: "Số ô lệch còn lại không hiện" },
  truncated: { id: "teach.exam-panel.truncated", defaultMessage: "Danh sách lệch đã được cắt bớt.", description: "Ghi chú danh sách lệch bị cắt" },
  suspects: { id: "teach.exam-panel.suspects", defaultMessage: "Có vẻ ở bước:", description: "Nhãn trước danh sách bước nghi ngờ" },
  review: { id: "teach.exam-panel.review", defaultMessage: "Xem lại {letter} · {name}", description: "Nút xem lại bước nghi ngờ; {letter} = chữ cái bước, {name} = tên kỹ năng" },
  title: { id: "teach.exam-panel.title", defaultMessage: "Bài thi cuối", description: "Tiêu đề khung bài thi cuối" },
  intro: { id: "teach.exam-panel.intro", defaultMessage: "Tải file kết quả anh/chị mong muốn từ chính các file mẫu. Em chạy cả quy trình và so từng dòng — đạt 100 % mới kích hoạt được.", description: "Giải thích bài thi cuối" },
  fileLabel: { id: "teach.exam-panel.file-label", defaultMessage: "File kết quả mong muốn", description: "Nhãn ô chọn file kết quả mong muốn" },
  keysLabel: { id: "teach.exam-panel.keys-label", defaultMessage: "Cột xác định một dòng (cách nhau bằng dấu phẩy)", description: "Nhãn ô nhập cột khoá" },
  run: { id: "teach.exam-panel.run", defaultMessage: "Chạy bài thi", description: "Nút chạy bài thi" },
});

export interface TeachExamPanelProps {
  view: TeachLoopView;
  busy: boolean;
  onRun: (file: File, keys: string[]) => void;
  onReview: (elementId: string) => void;
}

/** Số dòng chi tiết hiện cho mỗi loại lệch (phần còn lại chỉ đếm). */
const SHOWN = 5;

function ExamResultView({ view, exam, onReview }: { view: TeachLoopView; exam: TeachExamResult; onReview: (id: string) => void }) {
  const current = exam.ir_digest === view.ir_digest;
  const tone = exam.result === "pass" ? "text-status-ok" : "text-status-err";
  return (
    <div className="flex flex-col gap-2" data-testid="exam-result" data-exam-result={exam.result} data-exam-current={current ? "true" : "false"}>
      <p className={`text-sm font-semibold ${tone}`} role="status">{EXAM_VERDICT_COPY[exam.result]}</p>
      {!current && (
        <p className="text-xs text-status-warn">{t(MSG.stale)}</p>
      )}
      <p className="text-xs text-muted">
        {exam.keys?.length
          ? t(MSG.matchKeys, { pct: matchPctText(exam), keys: exam.keys.join(", ") })
          : t(MSG.match, { pct: matchPctText(exam) })}
      </p>
      {exam.key_error && <p className="text-xs text-ink" data-i18n="user-content">{exam.key_error}</p>}
      {(exam.missing_columns ?? []).length > 0 && (
        <p className="text-xs text-ink">{t(MSG.missingColumns, { columns: (exam.missing_columns ?? []).join(", ") })}</p>
      )}
      {exam.missing.length > 0 && (
        <p className="text-xs text-ink">
          {t(MSG.missingRows, { count: exam.missing.length, rows: exam.missing.slice(0, SHOWN).map(rowKeyText).join("; ") })}
          {exam.missing.length > SHOWN ? "; …" : ""}
        </p>
      )}
      {exam.extra.length > 0 && (
        <p className="text-xs text-ink">
          {t(MSG.extraRows, { count: exam.extra.length, rows: exam.extra.slice(0, SHOWN).map(rowKeyText).join("; ") })}
          {exam.extra.length > SHOWN ? "; …" : ""}
        </p>
      )}
      {exam.value_differs.length > 0 && (
        <ul className="flex flex-col gap-0.5 text-xs text-ink" aria-label={t(MSG.diffCells)}>
          {exam.value_differs.slice(0, SHOWN).map((diff, index) => (
            <li key={index}>{t(MSG.diffCell, { key: rowKeyText(diff.key), col: diff.col, actual: cellText(diff.actual), expected: cellText(diff.expected) })}</li>
          ))}
          {exam.value_differs.length > SHOWN && <li>{t(MSG.moreCells, { count: exam.value_differs.length - SHOWN })}</li>}
        </ul>
      )}
      {exam.truncated && <p className="text-xs text-muted">{t(MSG.truncated)}</p>}
      {exam.suspects.length > 0 && (
        <div className="flex flex-wrap items-center gap-2" data-testid="exam-suspects">
          <span className="text-xs text-ink">{t(MSG.suspects)}</span>
          {exam.suspects.map((letter) => {
            const skill = skillByLetter(view, letter);
            return skill ? (
              <Button key={letter} variant="ghost" className="px-2 py-1 text-xs" onClick={() => onReview(skill.element_id)}>
                {t(MSG.review, { letter, name: skill.name })}
              </Button>
            ) : <span key={letter} className="text-xs font-semibold text-ink">{letter}</span>;
          })}
        </div>
      )}
    </div>
  );
}

export function TeachExamPanel({ view, busy, onRun, onReview }: TeachExamPanelProps) {
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const file = (form.elements.namedItem("expected") as HTMLInputElement | null)?.files?.[0];
    if (!file || file.size === 0) return;
    onRun(file, parseKeyColumns(String(new FormData(form).get("keys") ?? "")));
  };

  return (
    <section className="flex flex-col gap-3 rounded-2xl border border-line bg-card p-4" aria-labelledby="teach-exam-title" data-testid="exam-panel">
      <header className="flex items-center gap-2">
        <GraduationCap className="h-4 w-4 text-accent" aria-hidden="true" />
        <h3 id="teach-exam-title" className="text-sm font-semibold text-ink">{t(MSG.title)}</h3>
      </header>
      <p className="text-xs leading-5 text-muted">
        {t(MSG.intro)}
      </p>
      <form className="flex flex-col gap-2" onSubmit={submit}>
        <label htmlFor="teach-exam-file" className="text-xs font-semibold text-ink">{t(MSG.fileLabel)}</label>
        <input id="teach-exam-file" name="expected" type="file" accept=".csv,.xlsx,.xls" className="text-xs text-ink" />
        <label htmlFor="teach-exam-keys" className="text-xs font-semibold text-ink">{t(MSG.keysLabel)}</label>
        <input
          id="teach-exam-keys"
          name="keys"
          type="text"
          className="rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        />
        <Button type="submit" className="self-start px-3 py-1.5 text-xs" disabled={busy}>{t(MSG.run)}</Button>
      </form>
      {view.exam && <ExamResultView view={view} exam={view.exam} onReview={onReview} />}
    </section>
  );
}
