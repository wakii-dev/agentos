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
        <p className="text-xs text-status-warn">Quy trình đã đổi sau lần thi này — cần thi lại trước khi kích hoạt.</p>
      )}
      <p className="text-xs text-muted">Khớp: {matchPctText(exam)}{exam.keys?.length ? ` · so theo ${exam.keys.join(", ")}` : ""}</p>
      {exam.key_error && <p className="text-xs text-ink">{exam.key_error}</p>}
      {(exam.missing_columns ?? []).length > 0 && (
        <p className="text-xs text-ink">Thiếu cột: {(exam.missing_columns ?? []).join(", ")}</p>
      )}
      {exam.missing.length > 0 && (
        <p className="text-xs text-ink">
          Thiếu {exam.missing.length} dòng: {exam.missing.slice(0, SHOWN).map(rowKeyText).join("; ")}
          {exam.missing.length > SHOWN ? "; …" : ""}
        </p>
      )}
      {exam.extra.length > 0 && (
        <p className="text-xs text-ink">
          Thừa {exam.extra.length} dòng: {exam.extra.slice(0, SHOWN).map(rowKeyText).join("; ")}
          {exam.extra.length > SHOWN ? "; …" : ""}
        </p>
      )}
      {exam.value_differs.length > 0 && (
        <ul className="flex flex-col gap-0.5 text-xs text-ink" aria-label="Ô lệch">
          {exam.value_differs.slice(0, SHOWN).map((diff, index) => (
            <li key={index}>{rowKeyText(diff.key)} · {diff.col}: ra “{cellText(diff.actual)}”, mong muốn “{cellText(diff.expected)}”</li>
          ))}
          {exam.value_differs.length > SHOWN && <li>… và {exam.value_differs.length - SHOWN} ô lệch khác</li>}
        </ul>
      )}
      {exam.truncated && <p className="text-xs text-muted">Danh sách lệch đã được cắt bớt.</p>}
      {exam.suspects.length > 0 && (
        <div className="flex flex-wrap items-center gap-2" data-testid="exam-suspects">
          <span className="text-xs text-ink">Có vẻ ở bước:</span>
          {exam.suspects.map((letter) => {
            const skill = skillByLetter(view, letter);
            return skill ? (
              <Button key={letter} variant="ghost" className="px-2 py-1 text-xs" onClick={() => onReview(skill.element_id)}>
                Xem lại {letter} · {skill.name}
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
        <h3 id="teach-exam-title" className="text-sm font-semibold text-ink">Bài thi cuối</h3>
      </header>
      <p className="text-xs leading-5 text-muted">
        Tải file kết quả anh/chị mong muốn từ chính các file mẫu. Em chạy cả quy trình và so từng dòng — đạt 100 % mới kích hoạt được.
      </p>
      <form className="flex flex-col gap-2" onSubmit={submit}>
        <label htmlFor="teach-exam-file" className="text-xs font-semibold text-ink">File kết quả mong muốn</label>
        <input id="teach-exam-file" name="expected" type="file" accept=".csv,.xlsx,.xls" className="text-xs text-ink" />
        <label htmlFor="teach-exam-keys" className="text-xs font-semibold text-ink">Cột xác định một dòng (cách nhau bằng dấu phẩy)</label>
        <input
          id="teach-exam-keys"
          name="keys"
          type="text"
          className="rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        />
        <Button type="submit" className="self-start px-3 py-1.5 text-xs" disabled={busy}>Chạy bài thi</Button>
      </form>
      {view.exam && <ExamResultView view={view} exam={view.exam} onReview={onReview} />}
    </section>
  );
}
