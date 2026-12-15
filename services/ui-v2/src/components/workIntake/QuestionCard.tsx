/**
 * Một thẻ câu hỏi (spec work-intake T-17; prototype `cards`, P:420). Nhãn nguồn theo bảng tất định
 * (`sourceLabelKind`); chip phương án `aria-pressed`; chọn phương án mở (CUỐI, khi `allow_other`, D9) ⇒ ô chữ
 * (focus ngay, P:472) — riêng câu tệp (`kind=files`) mở bộ chọn bước thiếu file. Câu tệp có bản đồ file.
 */
import { useEffect, useRef, type ReactNode } from "react";
import { isAnswered, openOption, sourceLabelKind } from "@/components/workIntake/workIntakeModel";
import { sourceLabel } from "@/components/workIntake/workIntakeCopy";
import type { WorkIntakeAction } from "@/components/workIntake/workIntakeReducer";
import { defineMessages, t } from "@/lib/i18n";
import type { AskBackQuestion, WorkIntakeAnswer } from "@/lib/workIntakeTypes";

const MSG = defineMessages({
  otherPh: { id: "work.intake.question.other-placeholder", defaultMessage: "Ghi rõ câu trả lời", description: "Gợi ý ô chữ của phương án mở (hợp đồng câu hỏi chưa có gợi ý riêng)" },
});

export function QuestionCard({ question, answer, dispatch, map, picker }: {
  question: AskBackQuestion;
  answer: WorkIntakeAnswer | undefined;
  dispatch: (action: WorkIntakeAction) => void;
  /** Bản đồ file (chỉ câu tệp). */
  map?: ReactNode;
  /** Bộ chọn bước thiếu file thay ô chữ (chỉ câu tệp; `null` khi chưa có bước nào ⇒ ô chữ). */
  picker?: ReactNode;
}) {
  const id = question.question_id;
  const open = openOption(question);
  const opened = open !== null && answer?.choice === open;
  const otherRef = useRef<HTMLInputElement | null>(null);
  const focusOther = useRef(false);
  useEffect(() => {
    if (focusOther.current) otherRef.current?.focus();
    focusOther.current = false;
  });
  return (
    <div className={`wi-card${isAnswered(answer) ? " wi-done" : ""}`}>
      <div className="wi-from">{sourceLabel(sourceLabelKind(question))}</div>
      <div className="wi-ask-q">{question.text}</div>
      {map}
      <div className="wi-chips">
        {question.options.map((o) => (
          <button
            key={o} type="button" className="wi-chip" aria-pressed={answer?.choice === o}
            onClick={() => { focusOther.current = o === open; dispatch({ type: "ANSWER", questionId: id, choice: o }); }}
          >{o}</button>
        ))}
      </div>
      {opened && (picker ?? (
        <input
          ref={otherRef} type="text" id={`wi-o-${id}`} value={answer?.other_text ?? ""}
          placeholder={t(MSG.otherPh)} aria-label={`${question.text} — ${open}`}
          onChange={(e) => dispatch({ type: "OTHER_TEXT", questionId: id, text: e.target.value })}
        />
      ))}
    </div>
  );
}
