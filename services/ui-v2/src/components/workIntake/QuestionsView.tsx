/**
 * Bước 2 "Oshin số hỏi lại" (spec work-intake T-17; prototype `#v-ask`, P:254-265). Thẻ trùng đứng đầu (R-15),
 * rồi các câu server dựng (`askback.questions`, nguyên shape hợp đồng); câu tệp có bản đồ file + bộ chọn bước
 * thiếu file. Câu trả lời / ghi chú tệp lưu qua hook (debounce). Lệch đã duyệt: bỏ câu cuối của câu dẫn P:256
 * (OQ-16). "Xem phiếu 6 RÕ" không bị chặn (lưu trước khi sang).
 */
import { useNavigate } from "react-router-dom";
import { DuplicateCard, duplicateNeedsChoice } from "@/components/workIntake/DuplicateCard";
import { MarkLegend } from "@/components/workIntake/FieldMarks";
import { FileMap } from "@/components/workIntake/FileMap";
import { MissingFilePicker } from "@/components/workIntake/MissingFilePicker";
import { QuestionCard } from "@/components/workIntake/QuestionCard";
import { QuestionsRail } from "@/components/workIntake/QuestionsRail";
import type { WorkIntakeDraft } from "@/components/workIntake/useWorkIntakeDraft";
import { duplicateAckPending, isAnswered, isPreSubmit, shownSteps, type IntakeModelInput } from "@/components/workIntake/workIntakeModel";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  h1: { id: "work.intake.ask.title", defaultMessage: "Oshin số đã đọc phiếu và cần xác nhận vài điều", description: "Tiêu đề bước 2 (P:255)" },
  lead: { id: "work.intake.ask.lead", defaultMessage: "Mỗi câu là điều Oshin số rút ra từ lời kể và file. Người gửi chỉ cần chọn đáp án, không phải tự mô tả quy tắc.", description: "Câu dẫn bước 2 (P:256, bỏ câu minh hoạ theo OQ-16)" },
  toRo: { id: "work.intake.ask.to-six-clear", defaultMessage: "Xem phiếu 6 RÕ", description: "Nút sang bước 3 (P:258)" },
});

export function QuestionsView({ draft }: { draft: WorkIntakeDraft }) {
  const navigate = useNavigate();
  const { state, dispatch, settings } = draft;
  const input: IntakeModelInput = {
    mode: state.mode, title: state.title, story: state.story, files: state.attachments, questions: state.questions, answers: state.answers,
  };
  const accept = (settings?.allowed_types ?? []).join(",");
  const onFiles = (stepKey: string, role: "input" | "result" | "other", files: File[]) => { void draft.uploadFiles(stepKey, role, files); };
  const dupShown = state.duplicateCheck !== null;
  const total = state.questions.length + (dupShown ? 1 : 0);
  const answered = state.questions.filter((q) => isAnswered(state.answers[q.question_id])).length
    + (dupShown && !duplicateAckPending(state.duplicateCheck, state.duplicateAck) ? 1 : 0);
  const hasSteps = shownSteps(state.story, state.attachments).length > 0;
  const toRo = async () => {
    await draft.flush();
    if (state.intakeId) navigate(`/work-intake/${encodeURIComponent(state.intakeId)}/six-clear`);
  };
  return (
    <div className="wi-view wi-ask" id="wi-v-ask">
      <h1>{t(MSG.h1)}</h1>
      <p className="wi-lead">{t(MSG.lead)}</p>
      {duplicateNeedsChoice(state.duplicateCheck) && <MarkLegend />}
      <div className="wi-main">
        <div>
          <div>
            <DuplicateCard check={state.duplicateCheck} ack={state.duplicateAck} busy={draft.busy} canMerge={isPreSubmit(state.status)}
              onAck={(body) => { void draft.ackDuplicate(body); }}
            />
            {state.questions.map((q) => (
              <QuestionCard
                key={q.question_id} question={q} answer={state.answers[q.question_id]} dispatch={dispatch}
                map={q.kind === "files" ? <FileMap story={state.story} files={state.attachments} mode={state.mode} missingLabel={q.options.at(-1) ?? ""} /> : undefined}
                picker={q.kind === "files" && hasSteps ? (
                  <MissingFilePicker
                    story={state.story} files={state.attachments} marked={state.missingFiles} accept={accept} doneLabel={q.options[0] ?? ""}
                    dispatch={dispatch} onFiles={onFiles} onRemoveFile={(id) => { void draft.removeFile(id); }}
                  />
                ) : undefined}
              />
            ))}
          </div>
          <button type="button" className="wi-btn wi-pri" onClick={() => { void toRo(); }}>{t(MSG.toRo)}</button>
          {(draft.actionError || state.saveError) && (
            <p className="wi-note" role="alert" style={{ marginTop: 10 }}>{draft.actionError ?? state.saveError}</p>
          )}
        </div>
        <QuestionsRail answered={answered} total={total} input={input} />
      </div>
    </div>
  );
}
